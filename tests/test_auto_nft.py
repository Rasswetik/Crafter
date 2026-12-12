import asyncio
import json
import sqlite3
import time

import pytest

import relayer_transfer as rt
from test_app import client, signed


GID = '11111111-2222-3333-4444-555555555555'


def make_gift(origin, **extra):
    return {'id': GID, 'name': 'Snoop Dogg', 'number': 77, 'price': '1', 'price_unit': 'GRAM',
            'origin': origin, **extra}


def queue(client, gift):
    client.get('/api/me', headers=signed(43))
    with sqlite3.connect(client.application.config['DATABASE']) as db:
        db.execute("INSERT INTO inventory VALUES (43, ?, ?, 'unlisted')", (gift['id'], json.dumps(gift)))
        db.execute("UPDATE demo_accounts SET balance='5' WHERE user_id=43")
    url = '/api/portals/withdraw' if gift['origin'] == 'portals-partner' else '/api/gifts/withdraw'
    r = client.post(url, headers=signed(43), json={'gift_id': gift['id'], 'request_id': 'w-1'})
    assert r.status_code == 200, r.json
    return r.json['id']


def enable(client, monkeypatch):
    monkeypatch.setitem(client.application.extensions, 'crafter_relayer_credentials', lambda: (1, 'h', 's', 777))
    r = client.post('/api/admin/auto-nft', headers=signed(), json={'enabled': True, 'confirm': 'SET_AUTO_NFT'})
    assert r.status_code == 200 and r.json['enabled'] is True


def run(client):
    with client.application.app_context():
        return client.application.extensions['crafter_auto_nft_process']()


def state(client, wid):
    with sqlite3.connect(client.application.config['DATABASE']) as db:
        job = db.execute('SELECT stage,note FROM auto_nft_jobs WHERE withdrawal_id=?', (wid,)).fetchone()
        inv = db.execute("SELECT status FROM inventory WHERE user_id=43 AND nft_id=?", (GID,)).fetchone()
        wd = db.execute('SELECT status FROM gift_withdrawals WHERE id=?', (wid,)).fetchone()
    return job, inv, wd


def test_enable_needs_connected_relayer_and_admin(client):
    body = {'enabled': True, 'confirm': 'SET_AUTO_NFT'}
    client.get('/api/me', headers=signed(43))
    assert client.post('/api/admin/auto-nft', headers=signed(43), json=body).status_code == 403
    assert client.post('/api/admin/auto-nft', headers=signed(), json=body).status_code == 409
    assert client.get('/api/admin/auto-nft', headers=signed()).json['enabled'] is True                   # on by default


def test_relayer_gift_goes_straight_to_user(client, monkeypatch):
    sent = []

    async def fake_transfer(api_id, api_hash, session, slug, to_user_id, to_username='', **kwargs):
        sent.append((slug, to_user_id))
        return True
    monkeypatch.setattr(rt, 'transfer', fake_transfer)
    wid = queue(client, make_gift('telegram-deposit', telegram_slug='snoop-77',
                                  telegram_url='https://t.me/nft/snoop-77'))
    enable(client, monkeypatch)
    run(client)
    job, inv, wd = state(client, wid)
    assert sent == [('snoop-77', 43)]
    assert job[0] == 'done' and inv is None and wd[0] == 'confirmed'
    run(client)
    assert len(sent) == 1                                  # never transferred twice


def test_portals_gift_path_via_relayer(client, monkeypatch):
    calls = []

    def partner(method, path, body=None, query=None):
        calls.append((method, path))
        if path == 'nfts/withdraw':
            assert body['recipient_id'] == 777 and body['unsafe_transfer'] is False
            return {'withdrawals_ids': [9]}
        return {'statuses': [{'id': 9, 'status': 'completed'}]}
    monkeypatch.setitem(client.application.extensions, 'crafter_portals_partner', partner)
    sent = []

    async def found(*a, **k):
        return 'snoop-77'

    async def fake_transfer(api_id, api_hash, session, slug, to_user_id, to_username='', **kwargs):
        sent.append(slug)
        return True
    monkeypatch.setattr(rt, 'find_on_relayer', found)
    monkeypatch.setattr(rt, 'transfer', fake_transfer)
    enable(client, monkeypatch)
    wid = queue(client, make_gift('portals-partner'))
    for _ in range(5):
        run(client)
    job, inv, wd = state(client, wid)
    assert [c[1] for c in calls] == ['nfts/withdraw', 'nfts/withdrawals/statuses']
    assert sent == ['snoop-77'] and job[0] == 'done' and wd[0] == 'confirmed' and inv is None


def test_unknown_transfer_result_is_never_repeated(client, monkeypatch):
    attempts = []

    async def broken(*a, **k):
        attempts.append(1)
        raise asyncio.TimeoutError()
    monkeypatch.setattr(rt, 'transfer', broken)
    wid = queue(client, make_gift('telegram-deposit', telegram_slug='snoop-77',
                                  telegram_url='https://t.me/nft/snoop-77'))
    enable(client, monkeypatch)
    for _ in range(3):
        run(client)
    job, inv, wd = state(client, wid)
    assert len(attempts) == 1 and job[0] == 'review'
    assert wd[0] == 'queued' and inv[0] == 'withdrawing'     # stays for the operator, nothing refunded


def test_connection_failure_before_transfer_is_retried(client, monkeypatch):
    calls = []

    async def unreachable(*args, **kwargs):
        calls.append(1)
        raise ConnectionError('Telegram connection timed out')

    monkeypatch.setattr(rt, 'with_client', unreachable)
    wid = queue(client, make_gift('telegram-deposit', telegram_slug='snoop-77',
                                  telegram_url='https://t.me/nft/snoop-77'))
    enable(client, monkeypatch)
    run(client)
    run(client)
    job, inv, wd = state(client, wid)
    assert len(calls) == 1 and job[0] == 'transfer'
    assert wd[0] == 'queued' and inv[0] == 'withdrawing'


@pytest.mark.parametrize('stored_name_result', ['missing', 'different_account'])
@pytest.mark.parametrize('queued_name_matches', [True, False])
def test_recipient_lookup_falls_back_to_queued_name(stored_name_result, queued_name_matches):
    candidates = []

    class Relay:
        async def get_input_entity(self, candidate):
            candidates.append(candidate)
            if candidate == 43:
                raise ValueError('access hash missing')
            if candidate == 'stored_name' and stored_name_result == 'missing':
                raise rt.errors.UsernameNotOccupiedError(None)
            account_id = 43 if candidate == 'queued_name' and queued_name_matches else 99
            return rt.types.InputPeerUser(account_id, 123)

    lookup = rt.resolve_recipient(Relay(), 43, 'stored_name', '@Queued_Name')
    if queued_name_matches:
        assert asyncio.run(lookup).user_id == 43
    else:
        with pytest.raises(rt.TransferRejected, match='recipient cannot be resolved'):
            asyncio.run(lookup)
    assert candidates == [43, 'stored_name', 'queued_name']


def test_operator_can_retry_old_recipient_failure(client, monkeypatch):
    sent = []

    async def transfer(api_id, api_hash, session, slug, recipient_id, username, max_stars, fallback_username):
        assert (recipient_id, username, fallback_username) == (43, 'stale_name', 'queued_name')
        sent.append(slug)

    wid = queue(client, make_gift('telegram-deposit', telegram_slug='snoop-77',
                                  telegram_url='https://t.me/nft/snoop-77'))
    enable(client, monkeypatch)
    old = int(time.time()) - 600
    with sqlite3.connect(client.application.config['DATABASE']) as db:
        payload = json.loads(db.execute('SELECT payload FROM gift_withdrawals WHERE id=?', (wid,)).fetchone()[0])
        payload['receiver_username'] = 'queued_name'
        db.execute('UPDATE gift_withdrawals SET created=?, payload=? WHERE id=?', (old, json.dumps(payload), wid))
        db.execute("UPDATE users SET username='stale_name' WHERE id=43")
        db.execute("""INSERT INTO auto_nft_jobs(withdrawal_id,user_id,gift_id,source,stage,slug,created,updated)
                      VALUES (?,43,?,'relayer','transfer_retry','snoop-77',?,?)""", (wid, GID, old, old))

    monkeypatch.setattr(rt, 'transfer', transfer)
    run(client)
    run(client)
    job, inventory, withdrawal = state(client, wid)
    assert sent == ['snoop-77'] and job[0] == 'done' and withdrawal[0] == 'confirmed' and inventory is None


@pytest.mark.parametrize('insufficient', [False, True])
def test_paid_relayer_transfer(client, monkeypatch, insufficient):
    from types import SimpleNamespace
    import telegram_bot

    requests, notifications = [], []
    gift = make_gift('telegram-deposit', telegram_slug='snoop-77', name='Gift & Co',
                     telegram_url='https://t.me/nft/snoop-77')
    entry = SimpleNamespace(gift=SimpleNamespace(slug='snoop-77'), msg_id=7,
                            can_transfer_at=None, transfer_stars=25)

    class Relay:
        async def get_input_entity(self, user_id):
            return rt.types.InputPeerUser(user_id, 123)

        async def __call__(self, request):
            requests.append(type(request).__name__)
            if isinstance(request, rt.functions.payments.GetSavedStarGiftsRequest):
                return SimpleNamespace(gifts=[entry])
            if isinstance(request, rt.functions.payments.GetPaymentFormRequest):
                return SimpleNamespace(form_id=8)
            assert isinstance(request, rt.functions.payments.SendStarsFormRequest)
            if insufficient:
                raise rt.errors.BadRequestError(request, 'BALANCE_TOO_LOW', 400)
            return rt.types.payments.PaymentResult(updates=rt.types.UpdatesTooLong())

    async def with_relay(api_id, api_hash, session, operation):
        return await operation(Relay())

    monkeypatch.setenv('PUBLIC_APP_URL', 'https://market.example')
    monkeypatch.setattr(rt, 'with_client', with_relay)
    monkeypatch.setattr(telegram_bot, 'premium_map', lambda _: {'❌': '10', '⭐': '20', '🎁': '30'})
    monkeypatch.setattr(telegram_bot, 'bot_api', lambda token, method, payload: notifications.append(payload))
    wid = queue(client, gift)
    enable(client, monkeypatch)
    run(client)
    run(client)
    job, inventory, withdrawal = state(client, wid)
    assert requests == ['GetSavedStarGiftsRequest', 'GetPaymentFormRequest', 'SendStarsFormRequest']
    assert len(notifications) == 1
    if insufficient:
        assert job[0] == withdrawal[0] == 'failed' and inventory[0] == 'unlisted'
        assert client.get('/api/me', headers=signed(43)).json['balance'].startswith('5')
        assert '<b>Gift &amp; Co #77</b>' in notifications[0]['text']
        assert 'комиссия вернулась' in notifications[0]['text']
        assert notifications[0]['text'].count('<tg-emoji ') == 3
        button = notifications[0]['reply_markup']['inline_keyboard'][0][0]
        assert button == {'text': 'Хранилище', 'web_app': {'url': f'https://market.example/gifts?gift={GID}'}}
    else:
        assert job[0] == 'done' and withdrawal[0] == 'confirmed' and inventory is None


def test_portals_failure_restores_gift_and_refunds_fee(client, monkeypatch):
    def partner(method, path, body=None, query=None):
        if path == 'nfts/withdraw':
            return {'withdrawals_ids': [9]}
        return {'statuses': [{'id': 9, 'status': 'errored'}]}
    monkeypatch.setitem(client.application.extensions, 'crafter_portals_partner', partner)
    enable(client, monkeypatch)
    wid = queue(client, make_gift('portals-partner'))
    for _ in range(3):
        run(client)
    job, inv, wd = state(client, wid)
    assert job[0] == 'failed' and wd[0] == 'failed' and inv[0] == 'unlisted'
    assert client.get('/api/me', headers=signed(43)).json['balance'].startswith('5')


def test_import_session_connects_the_relayer_and_stores_it_encrypted(client, monkeypatch):
    import telegram_deposits
    from cryptography.fernet import Fernet
    monkeypatch.setenv('TELEGRAM_SESSION_KEY', Fernet.generate_key().decode())
    monkeypatch.setenv('TELEGRAM_API_ID', '12345')
    monkeypatch.setenv('TELEGRAM_API_HASH', 'a' * 32)
    seen = {}

    async def fake_with_client(api_id, api_hash, session, operation, **options):
        seen['session'] = session

        class C:
            async def is_user_authorized(self):
                return True

            async def get_me(self):
                class Me:
                    id, first_name, last_name, username, bot = 777, 'Relay', 'Er', 'relayer', False
                return Me()
        return await operation(C())
    monkeypatch.setattr(telegram_deposits, 'with_client', fake_with_client)
    client.get('/api/me', headers=signed(43))
    good = '1' + 'A' * 120
    assert client.post('/api/admin/telegram-deposits/import-session', headers=signed(43), json={'session': good}).status_code == 403
    assert client.post('/api/admin/telegram-deposits/import-session', headers=signed(), json={'session': 'nope'}).status_code == 400
    r = client.post('/api/admin/telegram-deposits/import-session', headers=signed(), json={'session': good})
    assert r.status_code == 200 and r.json['connected'] is True and r.json['account_id'] == 777
    assert seen['session'] == good
    with sqlite3.connect(client.application.config['DATABASE']) as db:
        stored = db.execute("SELECT payload FROM settings WHERE key='telegram_deposit_connection'").fetchone()[0]
    assert good not in stored                                  # the session is stored encrypted only


def test_relayer_session_key_is_created_automatically_when_env_is_missing(client, monkeypatch):
    import telegram_deposits
    from pathlib import Path
    monkeypatch.delenv('TELEGRAM_SESSION_KEY', raising=False)
    monkeypatch.setenv('TELEGRAM_API_ID', '12345')
    monkeypatch.setenv('TELEGRAM_API_HASH', 'b' * 32)

    async def fake_with_client(api_id, api_hash, session, operation, **options):
        class C:
            async def is_user_authorized(self):
                return True

            async def get_me(self):
                class Me:
                    id, first_name, last_name, username, bot = 5, 'A', 'B', 'rel', False
                return Me()
        return await operation(C())
    monkeypatch.setattr(telegram_deposits, 'with_client', fake_with_client)
    assert client.get('/api/admin/telegram-deposits', headers=signed()).json['session_key_configured'] is True
    r = client.post('/api/admin/telegram-deposits/import-session', headers=signed(), json={'session': '1' + 'B' * 120})
    assert r.status_code == 200 and r.json['connected'] is True
    key_file = Path(client.application.config['DATABASE']).resolve().parent / 'telegram_session.key'
    assert key_file.exists() and len(key_file.read_text().strip()) == 44          # a Fernet key, created once


class _Attr:
    def __init__(self, kind, name):
        self.__class__ = type(kind, (), {})
        self.name = name


def _entry(slug, title, num):
    from types import SimpleNamespace
    gift = SimpleNamespace(slug=slug, title=title, num=num, attributes=[_Attr('StarGiftAttributeModel', 'Emerald')])
    return SimpleNamespace(gift=gift, refunded=False, from_id=None, date=None)


def _credit_setup(client, monkeypatch, records):
    import telegram_deposits
    from cryptography.fernet import Fernet
    monkeypatch.setenv('TELEGRAM_SESSION_KEY', Fernet.generate_key().decode())
    monkeypatch.setenv('TELEGRAM_API_ID', '12345')
    monkeypatch.setenv('TELEGRAM_API_HASH', 'c' * 32)
    client.get('/api/me', headers=signed(43))
    cfg = {'session': telegram_deposits_encrypt(client), 'account_id': 5}
    with sqlite3.connect(client.application.config['DATABASE']) as db:
        db.execute("INSERT INTO settings VALUES ('telegram_deposit_connection', ?)", (json.dumps(cfg),))

    async def fetch(api_id, api_hash, session):
        return 5, 'rel', records
    monkeypatch.setattr(telegram_deposits, 'fetch_received', fetch)


def telegram_deposits_encrypt(client):
    from cryptography.fernet import Fernet
    import os
    return Fernet(os.environ['TELEGRAM_SESSION_KEY'].encode()).encrypt(b'1' + b'A' * 120).decode()


def test_admin_credits_an_nft_by_link_only_if_it_is_on_the_relayer(client, monkeypatch):
    _credit_setup(client, monkeypatch, [_entry('SnoopDogg-77', 'Snoop Dogg', 77)])
    body = {'user_id': '43', 'url': 'https://t.me/nft/SnoopDogg-77'}
    assert client.post('/api/admin/telegram-deposits/credit-link', headers=signed(43), json=body).status_code == 403
    assert client.post('/api/admin/telegram-deposits/credit-link', headers=signed(), json={**body, 'url': 'https://evil.com/x'}).status_code == 400
    missing = client.post('/api/admin/telegram-deposits/credit-link', headers=signed(), json={**body, 'url': 'https://t.me/nft/Other-1'})
    assert missing.status_code == 404                                   # not on the relayer, not in Thermos
    ok = client.post('/api/admin/telegram-deposits/credit-link', headers=signed(), json=body)
    assert ok.status_code == 200 and ok.json['where'] == 'relayer'
    gifts = client.get('/api/inventory', headers=signed(43)).json['gifts']
    assert [(g['origin'], g['number']) for g in gifts] == [('telegram-deposit', 77)]
    again = client.post('/api/admin/telegram-deposits/credit-link', headers=signed(), json=body)
    assert again.status_code == 409                                      # never credited twice
    assert client.post('/api/admin/telegram-deposits/credit-link', headers=signed(),
                       json={'user_id': '999', 'url': 'https://t.me/nft/SnoopDogg-77'}).status_code == 404


def test_admin_can_credit_a_gift_held_in_thermos(client, monkeypatch):
    _credit_setup(client, monkeypatch, [])                                # nothing on the relayer
    monkeypatch.setitem(client.application.extensions, 'crafter_thermos_owns', lambda slug: slug == 'DeskCalendar-1212')
    ok = client.post('/api/admin/telegram-deposits/credit-link', headers=signed(),
                     json={'user_id': '43', 'url': 'https://t.me/nft/DeskCalendar-1212'})
    assert ok.status_code == 200 and ok.json['where'] == 'thermos'
    gift, = client.get('/api/inventory', headers=signed(43)).json['gifts']
    assert gift['origin'] == 'thermos' and gift['number'] == 1212
    nope = client.post('/api/admin/telegram-deposits/credit-link', headers=signed(),
                       json={'user_id': '43', 'url': 'https://t.me/nft/Other-5'})
    assert nope.status_code == 404


def test_recover_returns_missed_relayer_gifts_to_their_senders(client, monkeypatch):
    from telethon.tl import types
    mine, stranger, anon = _entry('Snoop-1', 'Snoop Dogg', 1), _entry('Snoop-2', 'Snoop Dogg', 2), _entry('Snoop-3', 'Snoop Dogg', 3)
    mine.from_id = types.PeerUser(user_id=43)          # sent by a registered player
    stranger.from_id = types.PeerUser(user_id=999)     # sender never opened the app
    _credit_setup(client, monkeypatch, [mine, stranger, anon])
    assert client.post('/api/admin/telegram-deposits/recover', headers=signed(43), json={}).status_code == 403
    r = client.post('/api/admin/telegram-deposits/recover', headers=signed(), json={})
    assert r.status_code == 200
    assert [(x['user_id'], x['number']) for x in r.json['credited']] == [(43, 1)]
    assert r.json['skipped'] == {'no_sender': 1, 'not_registered': 1, 'already': 0}
    gifts = client.get('/api/inventory', headers=signed(43)).json['gifts']
    assert [g['number'] for g in gifts] == [1]
    again = client.post('/api/admin/telegram-deposits/recover', headers=signed(), json={}).json
    assert again['credited'] == [] and again['skipped']['already'] == 1          # never credited twice


def test_relayer_star_limit_is_set_by_the_administrator(client):
    client.get('/api/me', headers=signed(43))
    assert client.get('/api/admin/auto-nft', headers=signed()).json['max_stars'] == 25          # up to 25 Stars by default
    assert client.post('/api/admin/auto-nft/max-stars', headers=signed(43), json={'stars': 30}).status_code == 403
    assert client.post('/api/admin/auto-nft/max-stars', headers=signed(), json={'stars': -1}).status_code == 400
    assert client.post('/api/admin/auto-nft/max-stars', headers=signed(), json={'stars': 30}).json['max_stars'] == 30


def set_delivery(client, mode):
    assert client.post('/api/admin/thermos/delivery', headers=signed(), json={'mode': mode}).status_code in (200, 409)
    with sqlite3.connect(client.application.config['DATABASE']) as db:
        db.execute("INSERT INTO settings(key,payload) VALUES('thermos_delivery_v1',?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload", (json.dumps({'mode': mode}),))


def test_thermos_gift_mode_direct_hands_it_over_inside_thermos(client, monkeypatch):
    handed = []
    monkeypatch.setitem(client.application.extensions, 'crafter_thermos_assign', lambda gift, uid: (handed.append((gift['name'], uid)) or ('ok', '')))
    wid = queue(client, make_gift('thermos'))
    set_delivery(client, 'assign')
    enable(client, monkeypatch)
    run(client)
    job, inv, wd = state(client, wid)
    assert handed == [('Snoop Dogg', 43)] and job[0] == 'done' and wd[0] == 'confirmed' and inv is None


def test_thermos_gift_mode_relayer_goes_thermos_then_relayer_then_player(client, monkeypatch):
    order, paid = [], []
    monkeypatch.setitem(client.application.extensions, 'crafter_thermos_to_telegram', lambda gift: (order.append('thermos->relayer') or ('ok', '')))

    async def found(*a, **k):
        order.append('found on relayer')
        return 'snoop-77'

    async def fake_transfer(api_id, api_hash, session, slug, to_user_id, to_username='', max_stars=0, **kwargs):
        order.append('relayer->player')
        paid.append(max_stars)
        return True
    monkeypatch.setattr(rt, 'find_on_relayer', found)
    monkeypatch.setattr(rt, 'transfer', fake_transfer)
    wid = queue(client, make_gift('thermos'))
    set_delivery(client, 'relayer')
    enable(client, monkeypatch)
    for _ in range(4):
        run(client)
    job, inv, wd = state(client, wid)
    assert order == ['thermos->relayer', 'found on relayer', 'relayer->player']
    assert paid == [25]                                                # the relayer may pay up to 25 Stars (the default limit)
    assert job[0] == 'done' and wd[0] == 'confirmed' and inv is None


def test_dry_run_check_names_every_precondition(client, monkeypatch):
    client.get('/api/me', headers=signed(43))
    r = client.post('/api/admin/auto-nft/check', headers=signed(), json={})
    assert r.status_code == 200 and any('не подключён' in x['text'] for x in r.json['report'])           # no relayer in the test app

    async def broken(*a, **k):
        raise ConnectionError('Connection to Telegram failed 1 time(s)')
    monkeypatch.setitem(client.application.extensions, 'crafter_relayer_credentials', lambda: (1, 'h', 's', 777))
    monkeypatch.setattr(rt, 'held_slugs', broken)
    import telegram_deposits
    monkeypatch.setattr(telegram_deposits, 'telegram_network_report', lambda: [{'ok': False, 'text': 'Сервер НЕ достаёт до Telegram DC2'}])
    monkeypatch.setitem(client.application.extensions, 'crafter_thermos_balance', lambda: __import__('decimal').Decimal('0.4'))
    monkeypatch.setitem(client.application.extensions, 'crafter_thermos_call', lambda *a, **k: [{'id': 'x'}])
    texts = [x['text'] for x in client.post('/api/admin/auto-nft/check', headers=signed(), json={}).json['report']]
    assert any('Нет связи релейера с Telegram: ConnectionError' in t for t in texts) and any('Баланс Thermos 0.4' in t for t in texts)
    assert any('до 25 ★' in t for t in texts) and any('НЕ достаёт до Telegram DC2' in t for t in texts)
