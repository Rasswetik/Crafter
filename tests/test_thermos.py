import io
import json
import sqlite3
import time
from urllib.error import URLError

import pytest
from cryptography.fernet import Fernet

import thermos
import thermos_market
from test_app import client, signed

LOT = 'lot-thermos-1'


def test_purchase_status_reads_existing_order_only_for_its_buyer(client):
    with sqlite3.connect(client.application.config['DATABASE']) as conn:
        conn.execute('INSERT INTO thermos_orders VALUES (?,?,?,?,?,?,?,?)', (
            'order-1', 43, 'attempt-1', json.dumps([LOT]), 'review', '6.82', '{}', 100,
        ))
    assert client.get('/api/thermos/purchase/attempt-1', headers=signed(42)).status_code == 404
    result = client.get('/api/thermos/purchase/attempt-1', headers=signed(43))
    assert result.json == {'ok': False, 'status': 'review', 'order_id': 'order-1'}
    with sqlite3.connect(client.application.config['DATABASE']) as conn:
        conn.execute("UPDATE thermos_orders SET status='complete',response=? WHERE id='order-1'",
                     (json.dumps({'gifts': [{'id': LOT}], 'balance': '1.00'}),))
    receipt = client.get('/api/thermos/purchase/attempt-1', headers=signed(43)).json
    assert receipt['ok'] and receipt['gifts'] == [{'id': LOT}]


def test_broken_cheap_lots_are_recognised_by_the_real_floor_of_the_collection():
    from decimal import Decimal as D
    snow = [{'name': 'Snow Mittens', 'price': p} for p in ('3.1605', '4.578', '4.6305', '9.975', '9.975', '9.975', '10.05', '10.08')]
    assert thermos.robust_floor([D(x['price']) for x in snow]) == D('9.975')              # the broken lots do not form a group of three
    thermos._ROBUST.clear()
    thermos.remember_floors(snow)
    assert [x['price'] for x in snow if thermos.plausible_price(x['name'], x['price'], {})] == ['9.975', '9.975', '9.975', '10.05', '10.08']
    assert thermos.plausible_price('Snow Mittens', '8.1', {})                              # a real small discount stays
    # a group of broken lots of ONE market is not a floor: Snow Mittens, three broken MRKT lots at 4.6-4.9 next to the real lots of two markets from 9.975
    thermos._ROBUST.clear()
    mixed = [('3.16', 'MRKT'), ('4.578', 'MRKT'), ('4.63', 'MRKT'), ('4.872', 'MRKT'), ('9.975', 'PORTALS'), ('9.975', 'PORTALS'), ('10.04', 'MRKT'), ('10.08', 'PORTALS')]
    thermos.remember_floors([{'name': 'Snow Mittens', 'price': p, 'marketplace': m} for p, m in mixed])
    assert thermos._ROBUST['snowmittens'][0] == D('9.975')
    assert [p for p, _m in mixed if thermos.plausible_price('Snow Mittens', p, {})] == ['9.975', '9.975', '10.04', '10.08']
    # no real floor from the lots, but the old rule still hides a lot far below the reference floor of the catalogue snapshot (13 TON)
    thermos._ROBUST.clear()
    assert thermos.plausible_price('Snow Mittens', '8', {}) and not thermos.plausible_price('Snow Mittens', '4.6', {})
    # a new collection without a snapshot: only the real floor protects it (Chill Flame: one broken MRKT lot at 3.87 next to the lots from 5.2)
    thermos.remember_floors([{'name': 'Chill Flame', 'price': p, 'marketplace': m} for p, m in
                             [('3.87', 'MRKT'), ('5.208', 'PORTALS'), ('5.25', 'MRKT'), ('5.3', 'PORTALS'), ('5.4', 'MRKT')]])
    assert not thermos.plausible_price('Chill Flame', '3.87', {}) and thermos.plausible_price('Chill Flame', '5.25', {})
    # no group of three lots: nothing is known, the old rule (40 % of the reference floor) decides
    thermos._ROBUST.clear()
    thermos.remember_floors([{'name': 'Rare', 'price': '100'}, {'name': 'Rare', 'price': '300'}])
    assert 'rare' not in thermos._ROBUST
    # a market that really fell: the new cheapest page replaces the old floor
    thermos.remember_floors([{'name': 'Snow Mittens', 'price': p} for p in ('6.0', '6.1', '6.2', '9.9')])
    assert thermos.plausible_price('Snow Mittens', '6.0', {}) and not thermos.plausible_price('Snow Mittens', '4.7', {})
    thermos._ROBUST.clear()


def test_floors_found_by_the_sweep_protect_every_list(client, monkeypatch):
    from decimal import Decimal
    thermos._ROBUST.clear()
    client.get('/api/me', headers=signed(42))
    ext = client.application.extensions
    now = int(time.time())
    catalog = [{'id': 'chill', 'short_name': 'chill', 'name': 'Chill Flame', 'photo_url': '', 'floor_price': '3.68', 'price_unit': 'TON'}]
    with sqlite3.connect(client.application.config['DATABASE']) as db:
        db.execute("INSERT INTO cache VALUES (?,?,?)", ('thermos:collections', json.dumps(catalog), now))
    items = [('3.87', 'MRKT'), ('5.208', 'PORTALS'), ('5.25', 'MRKT'), ('5.3', 'PORTALS'), ('5.4', 'MRKT')]

    def fake_request(path, body=None):
        assert path == 'gifts'
        return {'count': 5, 'items': [{'external_id': 'lot-%d' % i, 'collection': 'Chill Flame', 'model': {'name': 'M'}, 'symbol': {'name': 'S'}, 'backdrop': {'name': 'B'},
                                       'number': 100 + i, 'price': str(int(Decimal(p) * 10 ** 9)), 'image_url': 'x', 'marketplace': m} for i, (p, m) in enumerate(items)]}
    monkeypatch.setattr(thermos, 'request', fake_request)
    with client.application.app_context():
        assert ext['crafter_thermos_floor_sweep'](delay=0) == 1
    with sqlite3.connect(client.application.config['DATABASE']) as db:
        saved = json.loads(db.execute("SELECT payload FROM cache WHERE key='thermos:floors'").fetchone()[0])
    assert Decimal(saved['chillflame'][0]) == Decimal('5.208')                                           # stored for every worker
    thermos._ROBUST.clear()                                                                              # another worker: nothing in its memory, the stored floor decides
    page = {'source': 'thermos', 'price_unit': 'TON', 'gifts': [{'id': 'a', 'name': 'Chill Flame', 'price': '3.87', 'price_unit': 'TON'}, {'id': 'b', 'name': 'Chill Flame', 'price': '5.25', 'price_unit': 'TON'}]}
    with client.application.app_context():
        assert thermos.known_floor('chillflame') == Decimal('5.208')
        assert [g['id'] for g in thermos.drop_broken(page['gifts'])] == ['b']
    with sqlite3.connect(client.application.config['DATABASE']) as db:                                   # a cached page of the shop from before the sweep
        db.execute("INSERT INTO cache VALUES (?,?,?)", ('public:market:old', json.dumps({'gifts': [{'id': 'a', 'name': 'Chill Flame', 'number': 1, 'price': '3.87', 'price_unit': 'TON', 'marketplace': 'MRKT'},
                                                                                              {'id': 'b', 'name': 'Chill Flame', 'number': 2, 'price': '5.25', 'price_unit': 'TON', 'marketplace': 'MRKT'}]}), now))
    with client.application.app_context():
        assert [g['id'] for g, _ in ext['crafter_pack_ctx']['market_candidates']({'id': 'chill', 'name': 'Chill Flame'})] == ['b']
    thermos._ROBUST.clear()


def test_a_lot_that_thermos_refused_is_hidden_from_every_list(client):
    client.get('/api/me', headers=signed(42))
    ext = client.application.extensions
    target = {'id': '5170594532177215681', 'name': 'Lol Pop'}
    lot = lambda n: {'id': 'lot-%d' % n, 'name': 'Lol Pop', 'number': 100 + n, 'price': '5.1', 'price_unit': 'TON', 'marketplace': 'MRKT', 'image': 'x'}
    with sqlite3.connect(client.application.config['DATABASE']) as db:
        db.execute("INSERT INTO cache VALUES (?,?,?)", ('public:market:t', json.dumps({'gifts': [lot(1), lot(2)]}), int(time.time())))
    with client.application.app_context():
        assert sorted(g['id'] for g, _ in ext['crafter_pack_ctx']['market_candidates'](target)) == ['lot-1', 'lot-2']
        ext['crafter_hide_lots'](['lot-2'])
        assert [g['id'] for g, _ in ext['crafter_pack_ctx']['market_candidates'](target)] == ['lot-1']


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def wired(client, monkeypatch):
    monkeypatch.setenv('CRAFTER_PORTALS_FERNET_KEY', Fernet.generate_key().decode())
    monkeypatch.setenv('THERMOS_API_TOKEN', 'thermos-test-token')
    monkeypatch.setattr('thermos_market.time.sleep', lambda _s: None)
    monkeypatch.setitem(client.application.extensions, 'crafter_relayer_credentials', lambda: (1, 'h', 's', 777))
    monkeypatch.setattr(thermos, 'collections', lambda: [])
    monkeypatch.setattr(thermos, 'gifts', lambda *a, **k: {'gifts': [{'id': LOT, 'price': '2'}]})
    client.get('/api/me', headers=signed(43))
    gift = {'id': LOT, 'name': 'Snoop Dogg', 'collection_id': 'snoop', 'number': 7, 'price': '2', 'price_unit': 'TON',
            'marketplace': 'PORTALS', 'model': 'Emerald', 'image': 'https://x/y.png'}
    with sqlite3.connect(client.application.config['DATABASE']) as db:
        db.execute("INSERT INTO settings VALUES ('purchase_mode_v1', ?)", (json.dumps({'mode': 'work'}),))
        db.execute("INSERT INTO settings VALUES ('market_backend_v1', ?)", (json.dumps({'backend': 'thermos'}),))
        db.execute("INSERT INTO cache VALUES (?,?,?)", ('public:market:t', json.dumps(
            {'source': 'thermos', 'price_unit': 'TON', 'gifts': [gift]}), int(time.time())))
        db.execute("UPDATE demo_accounts SET balance='100' WHERE user_id=43")
    return client


def fake_api(balance_ton='10', buy='success', calls=None):
    def opener(req, timeout=None):
        url, method = req.full_url, req.get_method()
        if calls is not None:
            calls.append((method, url.split('/api/v1')[1].split('?')[0], req.data))
        if '/auth/api-token' in url:
            return Resp(json.dumps({'account': {'effective_balance': int(float(balance_ton) * 1e9), 'telegram_user_id': 5},
                                    'token': 'jwt'}).encode())
        if url.endswith('/gifts/buy'):
            if buy == 'network':
                raise URLError('down')
            return Resp(json.dumps({'task_id': 't1'}).encode())
        if '/tasks/' in url:
            state = 'SUCCESS' if buy == 'success' else 'FAILURE'
            return Resp(json.dumps({'combined_state': state,
                                    'sub_tasks': [{'state': state, 'error_message': 'sold'}]}).encode())
        if '/balance/deposit' in url:
            return Resp(json.dumps({'address': 'EQdeposit', 'memo': 'm1'}).encode())
        raise AssertionError(url)
    return opener


def buy(client, **extra):
    return client.post('/api/thermos/buy', headers=signed(43),
                       json={'gift_ids': [LOT], 'request_id': 'req-thermos-1', 'expected_total_ton': '2', **extra})


def balance(client):
    return client.get('/api/me', headers=signed(43)).json['balance']


def test_admin_token_is_encrypted_and_never_returned(client, monkeypatch):
    monkeypatch.setenv('CRAFTER_PORTALS_FERNET_KEY', Fernet.generate_key().decode())
    monkeypatch.delenv('THERMOS_API_TOKEN', raising=False)
    client.get('/api/me', headers=signed(43))
    assert client.post('/api/admin/thermos/token', headers=signed(43), json={'token': 'abcdefgh1234'}).status_code == 403
    r = client.post('/api/admin/thermos/token', headers=signed(), json={'token': 'abcdefgh1234'})
    assert r.status_code == 200 and r.json['token_configured'] is True and 'abcdefgh1234' not in json.dumps(r.json)
    with sqlite3.connect(client.application.config['DATABASE']) as db:
        stored = db.execute("SELECT payload FROM settings WHERE key='thermos_token_v1'").fetchone()[0]
    assert 'abcdefgh1234' not in stored


def test_check_shows_balance_and_deposit_address(wired, monkeypatch):
    monkeypatch.setattr(thermos_market, 'urlopen', fake_api())
    r = wired.post('/api/admin/thermos/check', headers=signed(), json={})
    assert r.status_code == 200 and r.json['balance_ton'] == '10' and r.json['deposit_address'] == 'EQdeposit'


def test_buy_delivers_to_relayer_and_credits_inventory(wired, monkeypatch):
    monkeypatch.setitem(wired.application.extensions, 'crafter_new_year_trade_conversion', lambda: 10)
    calls = []
    monkeypatch.setattr(thermos_market, 'urlopen', fake_api(calls=calls))
    r = buy(wired)
    assert r.status_code == 200 and r.json['status'] == 'complete', r.json
    sent = json.loads(next(c[2] for c in calls if c[1] == '/gifts/buy'))
    action = sent['gifts'][0]['action']
    assert action['type'] == 'WITHDRAW_OTHER' and action['recipient_telegram_id'] == 777
    assert sent['gifts'][0]['market_source'] == 'PORTALS' and sent['gifts'][0]['price'] == '2000000000'
    gifts = wired.get('/api/inventory', headers=signed(43)).json['gifts']
    assert [g['origin'] for g in gifts] == ['thermos']
    assert balance(wired).startswith('80')                       # 2 TON * 10 GRAM/TON reserved
    assert buy(wired).json['order_id'] == r.json['order_id']       # idempotent, no second purchase
    assert len([c for c in calls if c[1] == '/gifts/buy']) == 1


def test_buy_refused_when_thermos_balance_too_low_or_lot_gone(wired, monkeypatch):
    monkeypatch.setitem(wired.application.extensions, 'crafter_new_year_trade_conversion', lambda: 10)
    monkeypatch.setattr(thermos_market, 'urlopen', fake_api(balance_ton='1'))
    assert buy(wired).status_code == 409
    monkeypatch.setattr(thermos_market, 'urlopen', fake_api(balance_ton='10'))
    monkeypatch.setattr(thermos, 'gifts', lambda *a, **k: {'gifts': []})
    r = buy(wired, request_id='x')
    assert r.status_code in (400, 409) and balance(wired).startswith('100')


def test_failed_purchase_refunds_and_unknown_is_held(wired, monkeypatch):
    monkeypatch.setitem(wired.application.extensions, 'crafter_new_year_trade_conversion', lambda: 10)
    monkeypatch.setattr(thermos_market, 'urlopen', fake_api(buy='failure'))
    assert buy(wired).status_code == 409 and balance(wired).startswith('100')       # refunded
    monkeypatch.setattr(thermos_market, 'urlopen', fake_api(buy='network'))
    r = buy(wired, request_id='req-thermos-2')
    assert r.status_code == 409 and 'сверки' in r.json['error']
    assert balance(wired).startswith('80')                                          # reserve stays held
    with sqlite3.connect(wired.application.config['DATABASE']) as db:
        assert db.execute("SELECT status FROM thermos_orders WHERE request_id='req-thermos-2'").fetchone()[0] == 'review'


def test_games_can_buy_gate_uses_thermos_in_work_mode(wired, monkeypatch):
    monkeypatch.setitem(wired.application.extensions, 'crafter_new_year_trade_conversion', lambda: 10)
    gate = wired.application.extensions['crafter_portals_can_buy']
    gift = {'id': LOT, 'collection_id': 'snoop', 'number': 7, 'price': '2', 'price_unit': 'TON'}
    monkeypatch.setattr(thermos_market, 'urlopen', fake_api(balance_ton='10'))
    with wired.application.app_context():
        gate(gift, 20)                                         # listed + funded: passes silently
        monkeypatch.setattr(thermos_market, 'urlopen', fake_api(balance_ton='0.5'))
        from werkzeug.exceptions import HTTPException
        with pytest.raises(HTTPException):
            gate(gift, 20)


def setup_upgrade(wired, monkeypatch, buy):
    from app import DEMO_GIFTS
    monkeypatch.setitem(wired.application.extensions, 'crafter_new_year_trade_conversion', lambda: 10)
    monkeypatch.setattr(thermos, 'collections', lambda: [{'id': 'snoop', 'name': 'Snoop Dogg', 'floor_price': '2', 'photo_url': ''}])
    monkeypatch.setattr(thermos_market, 'urlopen', fake_api(buy=buy))
    monkeypatch.setattr('upgrade.secrets.randbelow', lambda _n: 0)       # always a win
    stake = {**DEMO_GIFTS[1], 'id': 'stk-1', 'origin': 'local-purchase', 'price': '5.00', 'price_unit': 'GRAM'}
    with sqlite3.connect(wired.application.config['DATABASE']) as db:
        db.execute("INSERT INTO inventory VALUES (43, ?, ?, 'unlisted')", (stake['id'], json.dumps(stake)))
    quote = wired.post('/api/upgrade/quote', headers=signed(43), json={
        'stake_id': 'stk-1', 'collection_id': 'snoop', 'listing_id': LOT})
    assert quote.status_code == 200, quote.json
    return quote.json['quote_id']


def spin(wired, quote_id):
    return wired.post('/api/upgrade', headers=signed(43), json={'quote_id': quote_id, 'request_id': 'up-1'})


def test_upgrade_win_buys_the_lot_on_thermos_for_real(wired, monkeypatch):
    result = spin(wired, setup_upgrade(wired, monkeypatch, 'success'))
    assert result.status_code == 200 and result.json['success'] is True and result.json['gift']['origin'] == 'thermos'
    ids = [g['origin'] for g in wired.get('/api/inventory', headers=signed(43)).json['gifts']]
    assert ids == ['thermos']                    # stake burned, purchased lot credited (waiting on the relayer)


def test_upgrade_win_with_failed_purchase_returns_the_stake(wired, monkeypatch):
    result = spin(wired, setup_upgrade(wired, monkeypatch, 'failure'))
    assert result.json['success'] is False and result.json['refunded'] is True
    ids = [g['id'] for g in wired.get('/api/inventory', headers=signed(43)).json['gifts']]
    assert ids == ['stk-1']


def test_work_mode_with_thermos_needs_no_portals_or_render_settings(wired, monkeypatch):
    """With Thermos as the market, WORK mode depends only on the Thermos token/balance and the relayer."""
    monkeypatch.setattr(thermos_market, 'urlopen', fake_api(balance_ton='5'))
    with sqlite3.connect(wired.application.config['DATABASE']) as db:
        db.execute("DELETE FROM settings WHERE key='purchase_mode_v1'")
    info = wired.get('/api/admin/purchase-mode', headers=signed()).json
    assert info['backend'] == 'thermos' and info['missing'] == [] and info['can_work'] is True
    r = wired.post('/api/admin/purchase-mode', headers=signed(), json={'mode': 'work', 'confirm': 'SET_PURCHASE_MODE'})
    assert r.status_code == 200 and r.json['mode'] == 'work'


def test_work_mode_with_thermos_explains_what_is_missing(wired, monkeypatch):
    monkeypatch.setattr(thermos_market, 'urlopen', fake_api(balance_ton='0'))
    monkeypatch.setitem(wired.application.extensions, 'crafter_relayer_credentials',
                        lambda: (_ for _ in ()).throw(ValueError('no relayer')))
    r = wired.post('/api/admin/purchase-mode', headers=signed(), json={'mode': 'work', 'confirm': 'SET_PURCHASE_MODE'})
    assert r.status_code == 409
    text = r.json['error']
    assert 'Relayer' in text and 'CRAFTER_PORTALS_LIVE_PURCHASES' not in text
    assert 'Баланс Thermos' not in text            # an empty Thermos balance never blocks WORK mode


def test_empty_thermos_balance_does_not_block_work_mode_and_players_get_a_generic_error(wired, monkeypatch):
    monkeypatch.setitem(wired.application.extensions, 'crafter_new_year_trade_conversion', lambda: 10)
    monkeypatch.setattr(thermos_market, 'urlopen', fake_api(balance_ton='0'))
    with sqlite3.connect(wired.application.config['DATABASE']) as db:
        db.execute("DELETE FROM settings WHERE key='purchase_mode_v1'")
    r = wired.post('/api/admin/purchase-mode', headers=signed(), json={'mode': 'work', 'confirm': 'SET_PURCHASE_MODE'})
    assert r.status_code == 200 and r.json['mode'] == 'work'
    bought = buy(wired)
    assert bought.status_code == 409 and bought.json['error'] == 'Ошибка покупки. Попробуйте позже.'
    assert balance(wired).startswith('100')                     # nothing was charged


def test_lots_priced_far_below_the_floor_are_dropped(monkeypatch):
    import thermos
    item = lambda ext, price: {'external_id': ext, 'collection': 'Snow Mittens', 'model': {'name': 'Frost Fingers'}, 'backdrop': {'name': 'Black'},
                               'symbol': {'name': 'Star'}, 'price': str(int(price * 10**9)), 'number': 1, 'image_url': 'https://i/x.png', 'marketplace': 'TONNEL'}
    monkeypatch.setattr(thermos, 'request', lambda path, body=None: {'items': [item('bad', 3.16), item('good', 9.5), item('edge', 5.3), item('low', 5.1)], 'count': 4})
    catalog = [{'id': '1', 'name': 'Snow Mittens', 'floor_price': '9'}]
    ids = [g['id'] for g in thermos.gifts({'collection_id': '1'}, catalog)['gifts']]
    assert ids == ['good', 'edge'] or ids == ['good', 'edge', 'low'][:len(ids)] and 'bad' not in ids      # 3.16 is not a real price
    assert 'bad' not in ids and 'good' in ids


def test_a_broken_collection_floor_is_repaired_from_real_lots(monkeypatch):
    import thermos
    lot = lambda ext, price: {'external_id': ext, 'collection': 'Snow Mittens', 'model': {'name': 'Frost Fingers'}, 'backdrop': {'name': 'Black'},
                              'symbol': {'name': 'Star'}, 'price': str(int(price * 10**9)), 'number': 1, 'image_url': 'https://i/x.png', 'marketplace': 'TONNEL'}

    def request(path, body=None):
        if path == 'collections':
            return [{'id': 'snowmittens', 'name': 'Snow Mittens', 'image_url': 'x', 'stats': {'floor': str(int(3.16 * 10**9))}},
                    {'id': 'other', 'name': 'Some Other Gift', 'image_url': 'x', 'stats': {'floor': str(int(2 * 10**9))}}]
        return {'items': [lot('bad', 3.16), lot('real', 9.2), lot('more', 11)], 'count': 3}
    monkeypatch.setattr(thermos, 'request', request)
    floors = {c['id']: c['floor_price'] for c in thermos.collections()}
    assert float(floors['snowmittens']) == 9.2          # not 3.16
    assert float(floors['other']) == 2                  # unknown collections keep what Thermos reports


def test_assign_hands_the_exact_gift_to_the_player(wired, monkeypatch):
    UUID_A, UUID_B = '11111111-1111-1111-1111-111111111111', '22222222-2222-2222-2222-222222222222'
    calls = []

    def opener(req, timeout=None):
        url, method = req.full_url, req.get_method()
        calls.append((method, url.split('/api/v1')[1].split('?')[0], req.data))
        if '/auth/api-token' in url:
            return Resp(json.dumps({'account': {'effective_balance': 10 * 10**9}, 'token': 'jwt'}).encode())
        if url.endswith('/gifts/me'):
            return Resp(json.dumps([
                {'id': UUID_A, 'ownership_status': 'RECEIVED', 'meta': {'id': 'f334386e-475d-4237-8016-b95f93c4e13d', 'name': 'Lol Pop', 'number': 168447, 'unique_name': 'LolPop-168447'}},
                {'id': UUID_B, 'ownership_status': 'RECEIVED', 'meta': {'id': 'f334386e-475d-4237-8016-b95f93c4e13d', 'name': 'Lol Pop', 'number': 5, 'unique_name': 'LolPop-5'}},
            ]).encode())
        if url.endswith('/gifts/assign'):
            return Resp(json.dumps({'task_id': 't9'}).encode())
        if '/tasks/' in url:
            return Resp(json.dumps({'combined_state': 'SUCCESS', 'sub_tasks': []}).encode())
        raise AssertionError(url)
    monkeypatch.setattr(thermos_market, 'urlopen', opener)
    assign = wired.application.extensions['crafter_thermos_assign']
    with wired.application.app_context():
        assert assign({'name': 'Lol Pop', 'number': 168447, 'telegram_slug': 'LolPop-168447'}, 43) == ('ok', '')
        sent = json.loads(next(c[2] for c in calls if c[1] == '/gifts/assign'))
        assert sent == {'owned_gift_ids': [UUID_A], 'recipient_telegram_id': 43, 'anonymous': False}
        calls.clear()
        assert assign({'name': 'Other', 'number': 999, 'telegram_slug': 'Other-999'}, 43)[0] == 'missing'       # unclear -> nothing is sent
        assert not [c for c in calls if c[1] == '/gifts/assign']


def test_withdraw_from_thermos_to_the_relayers_telegram(wired, monkeypatch):
    UUID_A = '11111111-1111-1111-1111-111111111111'
    calls = []

    def opener(req, timeout=None):
        url, method = req.full_url, req.get_method()
        calls.append((method, url.split('/api/v1')[1].split('?')[0], req.data))
        if '/auth/api-token' in url:
            return Resp(json.dumps({'account': {'effective_balance': 10 * 10**9}, 'token': 'jwt'}).encode())
        if url.endswith('/gifts/me'):
            return Resp(json.dumps([{'id': UUID_A, 'ownership_status': 'RECEIVED', 'meta': {'name': 'Lol Pop', 'number': 168447, 'unique_name': 'LolPop-168447'}}]).encode())
        if url.endswith('/gifts/transfer'):
            return Resp(json.dumps({'task_id': 't7'}).encode())
        if '/tasks/' in url:
            return Resp(json.dumps({'combined_state': 'SUCCESS', 'sub_tasks': []}).encode())
        raise AssertionError(url)
    monkeypatch.setattr(thermos_market, 'urlopen', opener)
    withdraw = wired.application.extensions['crafter_thermos_to_telegram']
    with wired.application.app_context():
        assert withdraw({'name': 'Lol Pop', 'number': 168447}) == ('ok', '')
        assert json.loads(next(c[2] for c in calls if c[1] == '/gifts/transfer')) == {'owned_gift_ids': [UUID_A]}
        calls.clear()
        assert withdraw({'name': 'Lol Pop', 'number': 1})[0] == 'missing'                     # not in Thermos: nothing is sent
        assert not [c for c in calls if c[1] == '/gifts/transfer']
