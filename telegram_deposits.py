"""Telegram NFT deposit monitor with a durable encrypted MTProto session.

The monitor reads received gifts and can send an onboarding reminder. It never
transfers, converts or sells gifts in the Telegram account.
"""
import asyncio
import json
import os
import re
import threading
import time
from html import escape

from cryptography.fernet import Fernet, InvalidToken
from flask import abort, request
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError
from telethon.sessions import StringSession
from telethon.tl import functions, types

from telegram_bot import TelegramUnsure, bot_api, send_message


def gift_payload(entry):
    """Build a Crafter gift from Telegram's authoritative unique-gift slug."""
    item = getattr(entry, 'gift', None)
    slug = str(getattr(item, 'slug', '') or '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{4,120}', slug):
        return None
    title = str(getattr(item, 'title', '') or '').strip()
    number = int(getattr(item, 'num', 0) or 0)
    if not title or number <= 0:
        return None
    model = symbol = backdrop = ''
    background = {}
    for attribute in (getattr(item, 'attributes', None) or ()):
        kind = type(attribute).__name__
        if kind == 'StarGiftAttributeModel':
            model = str(getattr(attribute, 'name', '') or '')
        elif kind == 'StarGiftAttributePattern':
            symbol = str(getattr(attribute, 'name', '') or '')
        elif kind == 'StarGiftAttributeBackdrop':
            backdrop = str(getattr(attribute, 'name', '') or '')
            background = {
                'name': backdrop,
                'center_color': getattr(attribute, 'center_color', 0),
                'edge_color': getattr(attribute, 'edge_color', 0),
                'pattern_color': getattr(attribute, 'pattern_color', 0),
                'text_color': getattr(attribute, 'text_color', 0),
            }
    return dict(
        id='telegram-' + slug.lower(),
        name=title, collection_id=re.sub(r'[^a-z0-9]', '', title.lower()),
        number=number, source_number=number, model=model, symbol=symbol,
        backdrop=backdrop, background=background, price='0', floor_price='0',
        price_unit='GRAM', origin='telegram-deposit',
        telegram_slug=slug, telegram_url='https://t.me/nft/' + slug,
        image='https://nft.fragment.com/gift/' + slug.lower() + '.webp',
    )


def sender_user_id(entry):
    """Do not trust displayed usernames or guess identity of anonymous senders."""
    peer = getattr(entry, 'from_id', None)
    if isinstance(peer, types.PeerUser):
        return int(peer.user_id)
    return None


def telegram_proxy():
    """Optional proxy for the MTProto connection (servers in some countries cannot reach Telegram directly):
    CRAFTER_TELEGRAM_PROXY=socks5://user:pass@host:port (also socks4:// and http://). Needs the python-socks package."""
    import os
    from urllib.parse import urlparse
    url = os.getenv('CRAFTER_TELEGRAM_PROXY', '').strip()
    if not url:
        return None
    parsed = urlparse(url)
    if parsed.scheme not in ('socks5', 'socks4', 'http') or not parsed.hostname or not parsed.port:
        return None
    return (parsed.scheme, parsed.hostname, parsed.port, True, parsed.username, parsed.password)


DC_ADDRESSES = (('DC1', '149.154.175.53'), ('DC2', '149.154.167.51'), ('DC3', '149.154.175.100'), ('DC4', '149.154.167.91'), ('DC5', '91.108.56.130'))


def telegram_network_report():
    """Can THIS server reach Telegram? A plain TCP connection to every MTProto data centre (port 443) and to the Bot API.
    -> [{'ok': bool, 'text': str}]. The usual reason of «Connection to Telegram failed» is a network that blocks these addresses."""
    import socket
    from urllib.error import HTTPError
    from urllib.request import urlopen
    report = []
    for name, ip in DC_ADDRESSES:
        try:
            socket.create_connection((ip, 443), timeout=4).close()
            report.append({'ok': True, 'text': 'Сервер достаёт до Telegram %s (%s:443)' % (name, ip)})
        except Exception as error:
            report.append({'ok': False, 'text': 'Сервер НЕ достаёт до Telegram %s (%s:443): %s' % (name, ip, type(error).__name__)})
    try:
        urlopen('https://api.telegram.org', timeout=6).close()
        report.append({'ok': True, 'text': 'Bot API (api.telegram.org) отвечает'})
    except HTTPError:
        report.append({'ok': True, 'text': 'Bot API (api.telegram.org) отвечает'})
    except Exception as error:
        report.append({'ok': False, 'text': 'Bot API (api.telegram.org) не отвечает: ' + type(error).__name__})
    proxy = telegram_proxy()
    report.append({'ok': True, 'text': 'Прокси для релейера: ' + (proxy[0] + '://' + proxy[1] + ':' + str(proxy[2]) if proxy else 'не задан (CRAFTER_TELEGRAM_PROXY)')})
    return report


LOGIN_ERRORS = {
    'PhoneNumberInvalidError': 'Telegram не принял номер. Проверьте формат: +79990000000',
    'PhoneNumberBannedError': 'Этот номер заблокирован в Telegram',
    'PhoneNumberUnoccupiedError': 'На этот номер не зарегистрирован аккаунт Telegram',
    'PhoneNumberFloodError': 'Слишком много запросов кода на этот номер. Подождите несколько часов',
    'ApiIdInvalidError': 'Telegram не принял API ID / API Hash. Проверьте их на my.telegram.org',
    'ApiIdPublishedFloodError': 'Эти API ID / API Hash опубликованы и заблокированы Telegram. Создайте свои на my.telegram.org',
    'PhoneCodeInvalidError': 'Неверный код. Проверьте цифры и введите снова',
    'PhoneCodeEmptyError': 'Введите код Telegram',
    'PhoneCodeExpiredError': 'Код устарел (возможно, запрошен новый). Запросите код заново',
    'PhoneCodeHashEmptyError': 'Вход сброшен. Запросите код заново',
    'SendCodeUnavailableError': 'Telegram больше не может переотправить код. Начните вход заново позже',
    'AuthRestartError': 'Telegram попросил начать вход заново. Запросите код ещё раз',
    'PasswordHashInvalidError': 'Неверный пароль двухэтапной проверки',
    'PhonePasswordFloodError': 'Слишком много попыток пароля. Подождите и попробуйте позже',
    'AuthKeyUnregisteredError': 'Сессия недействительна: Telegram её не узнаёт',
    'SessionRevokedError': 'Сессия отозвана в Telegram (её завершили на другом устройстве)',
    'AuthKeyDuplicatedError': 'Сессия используется одновременно в другом месте, Telegram её отозвал',
}

CODE_DESTINATIONS = {
    'SentCodeTypeApp': 'в приложение Telegram — чат «Telegram» на устройстве, где этот аккаунт уже открыт',
    'SentCodeTypeSms': 'по SMS', 'SentCodeTypeFirebaseSms': 'по SMS', 'SentCodeTypeSmsWord': 'по SMS (слово)',
    'SentCodeTypeSmsPhrase': 'по SMS (фраза)', 'SentCodeTypeCall': 'голосовым звонком',
    'SentCodeTypeFlashCall': 'сброс-звонком', 'SentCodeTypeMissedCall': 'пропущенным звонком — код это последние цифры номера',
    'SentCodeTypeFragmentSms': 'через Fragment', 'SentCodeTypeEmailCode': 'на email аккаунта',
}


def telegram_error_text(error):
    """Human-readable reason of a failed Telegram login step (the class name is enough to tell them apart)."""
    name = type(error).__name__
    if name == 'FloodWaitError' or name == 'FloodPremiumWaitError':
        seconds = int(getattr(error, 'seconds', 0) or 0)
        wait = ('%d мин.' % max(1, round(seconds / 60))) if seconds >= 90 else ('%d с' % seconds)
        return 'Telegram временно ограничил вход для этого номера/API. Подождите ' + wait
    if name in LOGIN_ERRORS:
        return LOGIN_ERRORS[name]
    if isinstance(error, (TimeoutError, ConnectionError, OSError, asyncio.TimeoutError)):
        return 'Сервер не дождался ответа Telegram (сеть). Подождите минуту и повторите — код не запрашивайте повторно, если он уже пришёл'
    if isinstance(error, ValueError) and str(error):
        return str(error)[:200]
    return 'Ошибка Telegram: ' + name


# The IPv6 addresses of the Telegram data centres. From this server the IPv4 addresses of DC 5 lose about every seventh connection
# (the relayer then failed with TimeoutError), while IPv6 answers every time. CRAFTER_TELEGRAM_IPV6=0 turns it off.
TELEGRAM_DC_IPV6 = {1: '2001:b28:f23d:f001::a', 2: '2001:67c:4e8:f002::a', 3: '2001:b28:f23d:f003::a',
                    4: '2001:67c:4e8:f004::a', 5: '2001:b28:f23f:f005::a'}


def telegram_ipv6():
    import os
    return os.getenv('CRAFTER_TELEGRAM_IPV6', '1') != '0' and not telegram_proxy()


def telegram_client(session, api_id, api_hash, **options):
    """A Telethon client that reaches Telegram over IPv6 when the server can (the session keeps its data centre and key, only the address changes)."""
    ipv6 = telegram_ipv6()
    client = TelegramClient(StringSession(session), api_id, api_hash, proxy=telegram_proxy(), use_ipv6=ipv6, **options)
    if ipv6:
        dc = client.session.dc_id or 2
        address = TELEGRAM_DC_IPV6.get(dc)
        if address and ':' not in str(client.session.server_address or ''):
            client.session.set_dc(dc, address, 443)
    return client


async def with_client(api_id, api_hash, session, operation, connect_retries=3, flood_sleep=60):
    # connect_retries only repeats the connection handshake; requests are never repeated (request_retries=1)
    client = telegram_client(session, api_id, api_hash, connection_retries=connect_retries, request_retries=1, timeout=10,
                             flood_sleep_threshold=flood_sleep)
    await client.connect()
    try:
        return await operation(client)
    finally:
        await client.disconnect()


async def fetch_received(api_id, api_hash, session):
    async def read(client):
        if not await client.is_user_authorized():
            raise ValueError('Telegram-сессия недействительна: подключите аккаунт заново')
        me = await client.get_me()
        records = []
        offset = ''
        # Page through the entire collection, including unsaved gifts.
        # Never silently interpret a truncated page set as a full baseline.
        for _ in range(100):
            result = await client(functions.payments.GetSavedStarGiftsRequest(
                peer=types.InputPeerSelf(), offset=offset, limit=100,
                exclude_hosted=True,
            ))
            records.extend(result.gifts)
            next_offset = getattr(result, 'next_offset', None)
            if not next_offset or next_offset == offset:
                return int(me.id), (getattr(me, 'username', '') or ''), records
            offset = next_offset
        raise ValueError('Слишком много подарков для одной сверки (>10 000)')
    return await with_client(api_id, api_hash, session, read)


def install_telegram_deposits(app, db, auth, audit, record, bot_settings):
    with app.app_context(), db():
        db().executescript("""
            CREATE TABLE IF NOT EXISTS telegram_gift_receipts (
              slug TEXT PRIMARY KEY, sender_id INTEGER, recipient_id INTEGER,
              status TEXT NOT NULL, payload TEXT NOT NULL, received INTEGER NOT NULL,
              processed INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS telegram_gift_monitor (
              id INTEGER PRIMARY KEY, lease_until INTEGER NOT NULL DEFAULT 0,
              last_scan INTEGER NOT NULL DEFAULT 0, last_error TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS project_gifts (
              slug TEXT PRIMARY KEY, sender_id BIGINT, payload TEXT NOT NULL, received BIGINT NOT NULL, note TEXT NOT NULL DEFAULT ''
            );
        """)
        db().execute("""INSERT INTO telegram_gift_monitor(id,lease_until,last_scan,last_error)
                        VALUES(1,0,0,'') ON CONFLICT(id) DO NOTHING""")

    def config():
        row = db().execute("SELECT payload FROM settings WHERE key='telegram_deposit_connection'").fetchone()
        return json.loads(row[0]) if row else {}

    def relayer_holds():
        """Lower-cased slugs of the gifts that the relayer holds according to the last scan; None when the scan is older than 5 minutes (nothing is filtered then)."""
        row = db().execute("SELECT payload,updated FROM cache WHERE key='relayer:held'").fetchone()
        if not row or time.time() - int(row['updated']) > 900:
            return None                                              # the last scan is too old (15 minutes): nothing is filtered; a shorter limit made lots blink
        try:
            held = set(json.loads(row['payload']))
        except (TypeError, ValueError):
            return None
        return held or None                                          # an empty answer is more likely a failed read than an empty relayer
    app.extensions['crafter_relayer_holds'] = relayer_holds

    def supplier_ids():
        """Telegram IDs of the accounts of the markets (Thermos, Portals ...): what they send to the relayer belongs to the project."""
        row = db().execute("SELECT payload FROM settings WHERE key='relayer_suppliers_v1'").fetchone()
        try:
            return {int(x) for x in json.loads(row['payload']).get('ids', [])} if row else set()
        except (TypeError, ValueError, AttributeError):
            return set()

    @app.get('/api/admin/suppliers')
    @auth(admin=True)
    def suppliers_get():
        count = db().execute('SELECT count(*) n FROM project_gifts').fetchone()['n']
        recent = [{'name': json.loads(r['payload']).get('name'), 'number': json.loads(r['payload']).get('number'), 'sender_id': r['sender_id'], 'received': r['received']}
                  for r in db().execute('SELECT * FROM project_gifts ORDER BY received DESC LIMIT 20').fetchall()]
        return {'ok': True, 'ids': sorted(supplier_ids()), 'project_gifts': count, 'recent': recent}

    @app.post('/api/admin/suppliers')
    @auth(admin=True)
    def suppliers_set():
        body = request.get_json(silent=True) or {}
        raw = body.get('ids')
        if body.get('confirm') != 'SET_SUPPLIERS' or not isinstance(raw, list) or len(raw) > 200:
            abort(400, description='Передайте список Telegram ID и подтвердите')
        try:
            ids = sorted({int(str(x).strip()) for x in raw if str(x).strip()})
        except ValueError:
            abort(400, description='Telegram ID — только цифры')
        if any(not 0 < x < 2 ** 63 for x in ids):
            abort(400, description='Некорректный Telegram ID')
        with db():
            db().execute("INSERT INTO settings(key,payload) VALUES('relayer_suppliers_v1',?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload",
                         (json.dumps({'ids': ids}),))
        audit('Relayer suppliers: %d accounts' % len(ids))
        return suppliers_get()

    def save(settings):
        db().execute("""INSERT INTO settings(key,payload) VALUES('telegram_deposit_connection',?)
                        ON CONFLICT(key) DO UPDATE SET payload=excluded.payload""",
                     (json.dumps(settings),))
        db().commit()

    def credentials():
        # Operator-supplied credentials override legacy Render environment variables.
        # Both are encrypted in the existing persistent settings database.
        c = config()
        if c.get('api_id_encrypted') and c.get('api_hash_encrypted'):
            value = decrypt(c['api_id_encrypted'])
            secret = decrypt(c['api_hash_encrypted'])
        else:
            value = os.getenv('TELEGRAM_API_ID', '').strip()
            secret = os.getenv('TELEGRAM_API_HASH', '').strip()
        if not re.fullmatch(r'[1-9][0-9]{0,15}', value) or not re.fullmatch(r'[a-fA-F0-9]{32}', secret):
            raise ValueError('Укажите API ID и API Hash в разделе Relayer')
        return int(value), secret.lower()

    def session_key():
        """TELEGRAM_SESSION_KEY from the environment, else a key file created once next to the database."""
        key = os.getenv('TELEGRAM_SESSION_KEY', '').strip()
        if key:
            return key
        from pathlib import Path
        path = Path(app.config['DATABASE']).resolve().parent / 'telegram_session.key'
        try:
            if path.exists():
                return path.read_text().strip()
            path.parent.mkdir(parents=True, exist_ok=True)
            fresh = Fernet.generate_key().decode()
            fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'w') as handle:
                handle.write(fresh)
            return fresh
        except OSError:
            return ''

    def cipher():
        key = session_key()
        if not key:
            raise ValueError('Не удалось создать ключ шифрования сессии: нет прав записи в папку базы данных')
        try:
            return Fernet(key.encode('ascii'))
        except (ValueError, TypeError):
            raise ValueError('TELEGRAM_SESSION_KEY должен быть Fernet-ключом')

    def encrypt(value):
        return cipher().encrypt(value.encode()).decode()

    def decrypt(value):
        try:
            return cipher().decrypt(value.encode()).decode()
        except (InvalidToken, ValueError):
            raise ValueError('Не удалось расшифровать сессию. Проверьте TELEGRAM_SESSION_KEY')

    def available():
        c = config()
        stored = bool(c.get('api_id_encrypted') and c.get('api_hash_encrypted'))
        env = bool(os.getenv('TELEGRAM_API_ID') and os.getenv('TELEGRAM_API_HASH'))
        return bool(session_key()) and (stored or env)

    def login_state(c):
        """What the admin page needs to draw the phone login: step, masked phone, where the code went, resend timer."""
        p = c.get('pending') or {}
        now = time.time()
        if c.get('session') or not p.get('hash') or now - int(p.get('created', 0)) > 600:
            return {'step': 'phone'}
        phone = str(p.get('phone') or '')
        masked = phone[:3] + ' ••• ' + phone[-4:-2] + ' ' + phone[-2:] if len(phone) > 7 else phone
        return {'step': 'password' if p.get('password_required') else 'code', 'phone': masked,
                'destination': p.get('destination', ''), 'password_hint': p.get('password_hint', ''),
                'resend_in': max(0, int(p.get('sent', p.get('created', 0))) + int(p.get('resend_after', 60)) - int(now)),
                'expires_in': max(0, int(p.get('created', 0)) + 600 - int(now))}

    def status():
        c = config()
        mon = db().execute('SELECT last_scan,last_error,lease_until FROM telegram_gift_monitor WHERE id=1').fetchone()
        counts = {r['status']: r['count'] for r in db().execute(
            'SELECT status,count(*) count FROM telegram_gift_receipts GROUP BY status')}
        return dict(
            configured=available(), connected=bool(c.get('session')),
            api_credentials_source=('relayer' if c.get('api_id_encrypted') and c.get('api_hash_encrypted')
                                    else 'render' if os.getenv('TELEGRAM_API_ID') and os.getenv('TELEGRAM_API_HASH')
                                    else 'missing'),
            session_key_configured=bool(session_key()),
            notification_emoji=c.get('notification_emoji') or '🎁',
            account_id=c.get('account_id'), account_name=c.get('account_name', ''),
            account_username=c.get('account_username', ''),
            baseline_done=bool(c.get('baseline_done')),
            phone_pending=bool(c.get('pending') and c['pending'].get('hash')
                               and int(c['pending'].get('created', 0)) > time.time() - 600),
            login=login_state(c),
            readiness=relayer_readiness(c),
            last_scan=mon['last_scan'] if mon else 0,
            last_error=mon['last_error'] if mon else '',
            checking=bool(mon and mon['lease_until'] > time.time()),
            totals=counts,
        )

    def relayer_start_hint(uid, gift, bot_url):
        from relayer_transfer import TransferRejected, resolve_recipient, saved_gifts

        user = db().execute('SELECT username FROM users WHERE id=?', (uid,)).fetchone()
        username = user['username'] if user else ''
        label = escape(f"{gift['name']} #{gift['number']}")
        link = escape(bot_url, quote=True)
        text = (f'🎁 <b>Crafter получил ваш подарок</b>\n\n{label} уже у релейера.\n\n'
                f'Откройте <a href="{link}">бот Crafter</a> и нажмите <b>Старт</b> '
                'или отправьте <code>/start</code>. Бот пришлёт кнопки, чтобы вы могли выбрать, куда отправить подарок.')

        async def send(client):
            try:
                peer = await resolve_recipient(client, uid, username)
            except TransferRejected:
                # The gifts response can supply the access hash of a sender unknown to this session.
                await saved_gifts(client)
                peer = await resolve_recipient(client, uid, username)
            await client.send_message(peer, text, parse_mode='html', link_preview=False)

        try:
            api_id, api_hash, session, _account = relayer_credentials()
            asyncio.run(with_client(api_id, api_hash, session, send, connect_retries=1, flood_sleep=0))
        except Exception as error:
            app.logger.warning('Relayer start reminder failed for %s: %s', gift.get('telegram_slug'), type(error).__name__)

    app.extensions['crafter_relayer_start_hint'] = relayer_start_hint

    def notify(uid, gift):
        """Use the BoostUp choice when enabled, or send the standard inventory notice."""
        hook = app.extensions.get('crafter_deposit_notify')          # BoostUp: «Куда отправить подарок?» instead of the standard message
        if hook:
            try:
                if hook(uid, gift):
                    return
            except Exception:
                app.logger.warning('BoostUp offer was not sent for gift %s', gift.get('telegram_slug'))
        settings = bot_settings()
        token = settings.get('token') or app.config['BOT_TOKEN']
        if not token:
            return
        url = escape(gift['telegram_url'], quote=True)
        label = escape(gift['name'] + ' #' + str(gift['number']))
        emoji = escape(config().get('notification_emoji') or '🎁')
        msg = dict(chat_id=uid, parse_mode='HTML', disable_web_page_preview=True,
                   text=f"{emoji} <b>Подарок получен</b>\n\n<a href=\"{url}\">{label}</a> уже в вашем инвентаре Crafter.")
        app_url = settings.get('app_url') or os.getenv('RENDER_EXTERNAL_URL', '')
        if app_url.startswith('https://'):
            from urllib.parse import urlsplit, parse_qsl, urlencode
            u = urlsplit(app_url)
            q = dict(parse_qsl(u.query))
            q['view'] = 'gifts'
            dest = u._replace(query=urlencode(q)).geturl()
            msg['reply_markup'] = {'inline_keyboard': [[
                {'text': 'Открыть инвентарь', 'web_app': {'url': dest}}]]}
        try:
            send_message(token, msg)
        except TelegramUnsure:
            app.logger.warning('Deposit message: Telegram did not answer, it is not repeated')

    def scan():
        api_id, api_hash = credentials()
        c = config()
        if not c.get('session'):
            raise ValueError('Подключите аккаунт Telegram')
        account_id, account_username, received = asyncio.run(fetch_received(api_id, api_hash, decrypt(c['session'])))
        if int(account_id) != int(c['account_id']):
            raise ValueError('Telegram-сессия авторизована от другого аккаунта')
        if c.get('account_username') != account_username:
            c['account_username'] = account_username
            save(c)
        # What the relayer really holds now: the catalogue of the API shows only such gifts (a gift that left the relayer is not for sale).
        holds = sorted({str(getattr(entry.gift, 'slug', '') or '').lower() for entry in received
                        if getattr(entry, 'gift', None) is not None and not getattr(entry, 'refunded', False)} - {''})
        with db():
            db().execute("INSERT INTO cache VALUES(?,?,?) ON CONFLICT (key) DO UPDATE SET payload=excluded.payload,updated=excluded.updated",
                         ('relayer:held', json.dumps(holds), int(time.time())))
        # Baseline: items already owned when monitoring is first enabled are not deposits.
        baseline = not c.get('baseline_done')
        added, hints = [], []
        seen = 0
        for entry in sorted(received, key=lambda x: getattr(x, 'date', 0) or 0):
            if getattr(entry, 'refunded', False):
                continue
            gift = gift_payload(entry)
            if gift is None:
                continue  # Only collectible gifts with an original Telegram slug.
            seen += 1
            sender = sender_user_id(entry)
            received_at = getattr(entry, 'date', None)
            if hasattr(received_at, 'timestamp'):
                received_at = int(received_at.timestamp())
            elif not isinstance(received_at, int):
                received_at = int(time.time())
            with db():
                db().execute('BEGIN IMMEDIATE')
                # One gift can arrive many times (it is withdrawn and sent again): every arrival is an event of its own, told apart by its date.
                plain, arrival = gift['telegram_slug'], gift['telegram_slug'] + '@' + str(received_at)
                known = db().execute('SELECT slug,received,processed,status,sender_id FROM telegram_gift_receipts WHERE slug IN (?,?)',
                                     (plain, arrival)).fetchall()
                if any(row['slug'] == arrival or int(row['received']) == received_at or int(row['processed']) + 2 >= received_at for row in known):
                    waiting = next((row for row in known if int(row['received']) == received_at and
                                    row['status'] == 'unmatched' and row['sender_id'] == sender), None)
                    if (waiting and sender is not None and
                            db().execute('SELECT 1 FROM users WHERE id=?', (sender,)).fetchone() and
                            not db().execute('SELECT 1 FROM inventory WHERE nft_id=? LIMIT 1', (gift['id'],)).fetchone()):
                        db().execute("UPDATE telegram_gift_receipts SET status='credited',recipient_id=?,processed=? WHERE slug=?",
                                     (sender, int(time.time()), waiting['slug']))
                        credit_deposit(sender, gift)
                        added.append((sender, gift))
                    continue                                    # this very arrival was handled before
                key = arrival if known else plain
                # A sender without a verified numeric Telegram ID cannot be attributed.
                registered = (sender is not None and
                              db().execute('SELECT 1 FROM users WHERE id=?', (sender,)).fetchone())
                holders = [dict(row) for row in db().execute('SELECT user_id,status FROM inventory WHERE nft_id=?', (gift['id'],)).fetchall()]
                supplier = sender is not None and sender in supplier_ids()
                already_his = any(row['user_id'] == sender for row in holders)
                pending_out = any(row['user_id'] != sender and row['status'] == 'withdrawing' for row in holders)
                status_code = ('baseline' if baseline else
                               'supplier' if supplier else
                               'duplicate' if already_his or (holders and pending_out) else
                               'credited' if registered else
                               'unmatched' if sender else 'anonymous')
                recipient = sender if status_code == 'credited' else None
                db().execute("""INSERT INTO telegram_gift_receipts
                  (slug,sender_id,recipient_id,status,payload,received,processed)
                  VALUES(?,?,?,?,?,?,?) ON CONFLICT(slug) DO NOTHING""",
                             (key, sender, recipient, status_code,
                              json.dumps(gift), received_at, int(time.time())))
                if status_code in ('supplier', 'credited'):
                    # The gift has just arrived from this account, so an entry of anybody else in the inventories is out of date: it goes away.
                    for row in holders:
                        if row['user_id'] != sender or status_code == 'supplier':
                            db().execute('DELETE FROM inventory WHERE user_id=? AND nft_id=?', (row['user_id'], gift['id']))
                            db().execute('DELETE FROM crafter_listings WHERE seller_id=? AND gift_id=?', (row['user_id'], gift['id']))
                            record('gift_taken_over', dict(gifts=[gift], reason='Подарок снова пришёл на релейер с другого аккаунта'), uid=row['user_id'])
                if status_code == 'supplier':
                    # an account of a market (a supplier): the gift belongs to the project, not to anybody's inventory
                    db().execute("""INSERT INTO project_gifts(slug,sender_id,payload,received) VALUES(?,?,?,?)
                                  ON CONFLICT(slug) DO UPDATE SET sender_id=excluded.sender_id,payload=excluded.payload,received=excluded.received""",
                                 (plain, sender, json.dumps(gift), received_at))
                if recipient:
                    credit_deposit(recipient, gift)
                    added.append((recipient, gift))
                elif status_code == 'unmatched':
                    hints.append((sender, gift))
        if baseline:
            c['baseline_done'] = True
            save(c)
        with db():
            db().execute('UPDATE telegram_gift_monitor SET last_scan=?,last_error=? WHERE id=1',
                         (int(time.time()), ''))
        def tell():
            for uid, gift in added:
                try:
                    notify(uid, gift)
                except Exception:
                    app.logger.warning('Telegram NFT deposit notification failed for gift %s', gift['telegram_slug'])
            hint = app.extensions.get('crafter_boostup_start_hint')
            for uid, gift in hints:
                if hint:
                    try:
                        hint(uid, gift)
                    except Exception:
                        app.logger.warning('Telegram NFT start reminder failed for gift %s', gift['telegram_slug'])
        if (added or hints) and not app.config.get('TESTING'):
            def tell_later():                                   # the messages go out in the background: a slow Telegram does not hold the next scan
                with app.app_context():
                    tell()
            threading.Thread(target=tell_later, daemon=True, name='deposit-notify').start()
        else:
            tell()
        return dict(ok=True, scanned=seen, credited=len(added), initial_baseline=baseline)

    def credit_deposit(uid, gift):
        db().execute("INSERT INTO inventory(user_id,nft_id,payload,status) VALUES(?,?,?,'unlisted')",
                     (uid, gift['id'], json.dumps(gift)))
        record('gift_received', dict(gifts=[gift], sender={'name': 'Telegram deposit',
               'username': ''}, telegram=True), uid=uid)

    def run_scan():
        now = int(time.time())
        with db():
            db().execute('BEGIN IMMEDIATE')
            locked = db().execute(
                'UPDATE telegram_gift_monitor SET lease_until=? WHERE id=1 AND lease_until<=?',
                (now + 150, now)).rowcount
        if not locked:
            return dict(ok=False, busy=True)
        try:
            return scan()
        except Exception as error:
            description = str(error)[:180]
            app.logger.warning('Telegram gift monitor: %s', type(error).__name__)
            with db():
                db().execute('UPDATE telegram_gift_monitor SET last_error=? WHERE id=1',
                             (description,))
            raise
        finally:
            with db():
                db().execute('UPDATE telegram_gift_monitor SET lease_until=0 WHERE id=1')

    @app.get('/api/telegram-deposits/receiver')
    @auth()
    def public_deposit_recipient():
        # Show only the public destination handle; never expose phone, API keys or MTProto session.
        c = config()
        username = str(c.get('account_username') or '').strip().lstrip('@')
        valid = bool(re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{4,31}', username))
        # Do not direct valuable gifts to a receiver before initial reconciliation.
        configured = bool(c.get('session')) and available() and valid
        connected = configured and bool(c.get('baseline_done'))
        response = app.json.response({
            'connected': connected,
            'username': username if connected else '',
            'display_name': 'Crafter Relayer',
            'status': 'ready' if connected else 'initial_sync' if configured else 'not_connected',
        })
        response.headers['Cache-Control'] = 'no-store'
        return response

    @app.get('/api/admin/telegram-deposits')
    @auth(admin=True)
    def deposit_status():
        return status()

    @app.get('/api/admin/telegram-deposits/history')
    @auth(admin=True)
    def deposit_history():
        rows = db().execute('SELECT * FROM telegram_gift_receipts ORDER BY processed DESC LIMIT 100')
        return {'items': [
            dict(slug=r['slug'], sender_id=r['sender_id'], recipient_id=r['recipient_id'],
                 status=r['status'], gift=json.loads(r['payload']),
                 received=r['received'], processed=r['processed']) for r in rows]}

    @app.post('/api/admin/telegram-deposits/credentials')
    @auth(admin=True)
    def save_credentials():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            abort(400, description='Некорректные настройки Relayer')
        api_id = str(data.get('api_id') or '').strip()
        api_hash = str(data.get('api_hash') or '').strip()
        emoji = data.get('emoji')
        if (api_id or api_hash) and (not re.fullmatch(r'[1-9][0-9]{0,15}', api_id)
                                    or not re.fullmatch(r'[a-fA-F0-9]{32}', api_hash)):
            abort(400, description='Для подключения укажите API ID (число) и API Hash (32 символа)')
        if emoji is not None:
            if (not isinstance(emoji, str) or not 1 <= len(emoji.strip()) <= 16
                    or any(ord(char) < 32 or char in '<>' for char in emoji)):
                abort(400, description='Эмодзи должно быть не длиннее 16 символов, без разметки')
        if not api_id and not api_hash and emoji is None:
            abort(400, description='Заполните поля для сохранения')
        c = config()
        if api_id and api_hash:
            pending_login = c.get('pending') or {}
            if c.get('session') or int(pending_login.get('created', 0)) > time.time() - 600:
                abort(409, description='Перед изменением API ID и API Hash отключите Telegram или завершите вход')
            try:
                c['api_id_encrypted'] = encrypt(api_id)
                c['api_hash_encrypted'] = encrypt(api_hash.lower())
            except ValueError:
                abort(409, description='На сервере не задан корректный TELEGRAM_SESSION_KEY')
        if emoji is not None:
            c['notification_emoji'] = emoji.strip()
        save(c)
        audit('Telegram relayer credentials or notification settings updated')
        return {'ok': True, **status()}

    login_lock = threading.Lock()   # one worker (gunicorn.conf.py): no two login requests to Telegram at once

    def login_failed(step, error):
        app.logger.warning('Relayer login %s failed: %s', step, type(error).__name__)
        return telegram_error_text(error)

    def sent_details(sent):
        kind = type(getattr(sent, 'type', None)).__name__
        if kind == 'SentCodeTypeSetUpEmailRequired':
            raise ValueError('Telegram требует сначала привязать email ко входу. Откройте этот аккаунт в официальном приложении, '
                             'привяжите email в настройках (Конфиденциальность → Email для входа) и повторите')
        return dict(hash=sent.phone_code_hash, destination=CODE_DESTINATIONS.get(kind, 'способом Telegram (' + kind + ')'),
                    resend_after=max(30, min(int(getattr(sent, 'timeout', 0) or 60), 300)), sent=int(time.time()))

    @app.post('/api/admin/telegram-deposits/send-code')
    @auth(admin=True)
    def send_code():
        """Request a login code. With resend=true the SAME login asks Telegram for the code again (it may switch to SMS);
        a fresh request would invalidate the code already received."""
        api_id, api_hash = credentials()
        cipher()
        body = request.get_json(silent=True) or {}
        resend = bool(body.get('resend'))
        if not login_lock.acquire(blocking=False):
            abort(429, description='Код уже запрашивается — дождитесь ответа')
        try:
            c = config()
            if c.get('session'):
                abort(409, description='Relayer уже подключён. Сначала сбросьте его')
            p = c.get('pending') or {}
            state = login_state(c)
            if resend:
                if state['step'] == 'phone':
                    abort(409, description='Вход не начат или истёк. Запросите код заново')
                if state['resend_in'] > 0:
                    abort(429, description='Повторная отправка будет доступна через %d с' % state['resend_in'])

                async def again(client):
                    return await client(functions.auth.ResendCodeRequest(p['phone'], p['hash']))
                try:
                    sent = asyncio.run(with_client(api_id, api_hash, decrypt(p['session']), again,
                                                   connect_retries=3, flood_sleep=0))
                    p.update(sent_details(sent))
                except Exception as error:
                    abort(502, description=login_failed('resend', error))
                c['pending'] = p
                save(c)
                audit('Telegram deposit login code resent')
                return {'ok': True, 'step': 'code', **status()}

            phone = re.sub(r'[\s()\-]', '', str(body.get('phone', '')))
            if not re.fullmatch(r'\+[1-9]\d{6,14}', phone):
                abort(400, description='Укажите номер в формате +79990000000')
            if state['step'] != 'phone' and state['resend_in'] > 0:
                abort(429, description='Код уже отправлен. Новый можно запросить через %d с — или отмените вход' % state['resend_in'])

            async def request_code(client):
                sent = await client.send_code_request(phone)
                return sent, client.session.save()
            try:
                sent, session = asyncio.run(with_client(api_id, api_hash, '', request_code, connect_retries=3, flood_sleep=0))
                details = sent_details(sent)
            except Exception as error:
                abort(502, description=login_failed('send-code', error))
            c['pending'] = dict(phone=phone, session=encrypt(session), created=int(time.time()),
                                password_required=False, **details)
            save(c)
            audit('Telegram deposit login code requested')
            return {'ok': True, 'step': 'code', **status()}
        finally:
            login_lock.release()

    # QR login: a background thread keeps ONE MTProto connection open while the admin scans the code with a phone where the
    # account is signed in (Settings → Devices → Link Desktop Device). No code is sent, so nothing can get lost on the way.
    qr = {'status': 'idle', 'url': '', 'expires': 0, 'error': '', 'cancel': False, 'thread': None, 'until': 0}

    def system_audit(action):
        """audit() takes the admin from the request; background threads have none, so they write in the name of the system (0)."""
        try:
            db().execute('INSERT INTO audit(actor,action,created) VALUES(?,?,?)', (0, action, int(time.time())))
            db().commit()
        except Exception:
            app.logger.info('Relayer: %s', action)

    def qr_finish(client_session, profile):
        with app.app_context():
            c = config()
            c.update(session=encrypt(client_session), account_id=profile['id'], account_name=profile['name'],
                     account_username=profile['username'], baseline_done=False)
            c.pop('pending', None)
            save(c)
            system_audit('Telegram deposit account connected by QR')

    def qr_worker(api_id, api_hash):
        async def run():
            client = telegram_client('', api_id, api_hash, connection_retries=3, request_retries=1, timeout=12, flood_sleep_threshold=0)
            await client.connect()
            try:
                login = await client.qr_login()
                while True:
                    qr.update(url=login.url, expires=int(login.expires.timestamp()), status='waiting')
                    task = asyncio.ensure_future(login.wait())
                    while not task.done():
                        await asyncio.sleep(1)
                        if qr['cancel'] or time.time() > qr['until']:
                            task.cancel()
                            qr.update(status='cancelled' if qr['cancel'] else 'expired', url='')
                            return
                    try:
                        task.result()
                        break                                    # scanned and accepted
                    except asyncio.TimeoutError:
                        await login.recreate()                   # the token lives ~30 s: show a fresh one
                    except SessionPasswordNeededError:
                        hint = ''
                        try:
                            hint = str(getattr(await client(functions.account.GetPasswordRequest()), 'hint', '') or '')
                        except Exception:
                            pass
                        with app.app_context():
                            c = config()
                            c['pending'] = dict(phone='', hash='qr', session=encrypt(client.session.save()),
                                                created=int(time.time()), password_required=True, password_hint=hint[:64],
                                                destination='QR', sent=int(time.time()), resend_after=0)
                            save(c)
                        qr.update(status='password', url='')
                        return
                profile = await complete(client)
                qr_finish(client.session.save(), profile)
                qr.update(status='done', url='')
            finally:
                await client.disconnect()
        try:
            asyncio.run(run())
        except Exception as error:
            qr.update(status='error', url='', error=login_failed('qr', error))

    def qr_view():
        return {'status': qr['status'], 'url': qr['url'], 'error': qr['error'],
                'expires_in': max(0, qr['expires'] - int(time.time())) if qr['url'] else 0,
                'left': max(0, int(qr['until'] - time.time()))}

    @app.post('/api/admin/telegram-deposits/qr-start')
    @auth(admin=True)
    def qr_start():
        api_id, api_hash = credentials()
        cipher()
        if config().get('session'):
            abort(409, description='Relayer уже подключён. Сначала сбросьте его')
        thread = qr.get('thread')
        if thread and thread.is_alive():
            qr['until'] = time.time() + 300                       # keep the running login, just extend it
            return {'ok': True, **qr_view()}
        qr.update(status='starting', url='', expires=0, error='', cancel=False, until=time.time() + 300)
        qr['thread'] = threading.Thread(target=qr_worker, args=(api_id, api_hash), daemon=True, name='relayer-qr-login')
        qr['thread'].start()
        audit('Telegram deposit QR login started')
        return {'ok': True, **qr_view()}

    @app.get('/api/admin/telegram-deposits/qr-status')
    @auth(admin=True)
    def qr_status():
        response = app.json.response(qr_view())
        response.headers['Cache-Control'] = 'no-store'
        return response

    @app.post('/api/admin/telegram-deposits/cancel-login')
    @auth(admin=True)
    def cancel_login():
        qr['cancel'] = True
        c = config()
        c.pop('pending', None)
        save(c)
        audit('Telegram deposit login cancelled')
        return {'ok': True, **status()}

    def pending():
        c = config()
        p = c.get('pending') or {}
        if not p.get('hash') or time.time() - int(p.get('created', 0)) > 600:
            abort(409, description='Срок действия входа истёк. Запросите код повторно')
        return c, p

    def complete(client):
        async def result():
            me = await client.get_me()
            if not me or getattr(me, 'bot', False):
                raise ValueError('Необходим пользовательский Telegram-аккаунт')
            return dict(id=int(me.id), name=' '.join(filter(None, (me.first_name, me.last_name))),
                        username=str(me.username or ''))
        return result()

    @app.post('/api/admin/telegram-deposits/verify-code')
    @auth(admin=True)
    def verify_code():
        api_id, api_hash = credentials()
        c, p = pending()
        code = re.sub(r'\s+', '', str((request.get_json(silent=True) or {}).get('code', '')))
        if not re.fullmatch(r'[0-9]{4,8}', code):
            abort(400, description='Введите код Telegram')
        async def login(client):
            try:
                await client.sign_in(phone=p['phone'], code=code, phone_code_hash=p['hash'])
            except SessionPasswordNeededError:
                hint = ''
                try:
                    hint = str(getattr(await client(functions.account.GetPasswordRequest()), 'hint', '') or '')
                except Exception:
                    pass
                return None, hint
            return await complete(client), client.session.save()
        if not login_lock.acquire(blocking=False):
            abort(429, description='Вход уже выполняется — дождитесь ответа')
        try:
            profile, session = asyncio.run(with_client(api_id, api_hash, decrypt(p['session']), login,
                                                       connect_retries=3, flood_sleep=0))
        except Exception as error:
            text = login_failed('verify-code', error)
            if type(error).__name__ in ('PhoneCodeExpiredError', 'PhoneCodeHashEmptyError', 'AuthRestartError'):
                c.pop('pending', None)
                save(c)
            abort(400, description=text)
        finally:
            login_lock.release()
        if profile is None:
            p['password_required'] = True
            p['password_hint'] = session[:64]
            p['created'] = int(time.time())          # the 2FA step gets its own 10 minutes
            save(c)
            return {'ok': True, 'step': 'password', **status()}
        c.update(session=encrypt(session), account_id=profile['id'],
                 account_name=profile['name'], account_username=profile['username'],
                 baseline_done=False)
        c.pop('pending', None)
        save(c)
        audit('Telegram deposit account connected')
        return {'ok': True, 'step': 'connected', **status()}

    @app.post('/api/admin/telegram-deposits/verify-password')
    @auth(admin=True)
    def verify_password():
        api_id, api_hash = credentials()
        c, p = pending()
        if not p.get('password_required'):
            abort(409, description='Сначала подтвердите код')
        password = str((request.get_json(silent=True) or {}).get('password', ''))
        if not password or len(password) > 512:
            abort(400, description='Введите пароль двухэтапной проверки')
        async def login(client):
            await client.sign_in(password=password)
            return await complete(client), client.session.save()
        if not login_lock.acquire(blocking=False):
            abort(429, description='Вход уже выполняется — дождитесь ответа')
        try:
            profile, session = asyncio.run(with_client(api_id, api_hash, decrypt(p['session']), login,
                                                       connect_retries=3, flood_sleep=0))
        except Exception as error:
            abort(400, description=login_failed('verify-password', error))
        finally:
            login_lock.release()
        c.update(session=encrypt(session), account_id=profile['id'],
                 account_name=profile['name'], account_username=profile['username'],
                 baseline_done=False)
        c.pop('pending', None)
        save(c)
        audit('Telegram deposit account connected with 2FA')
        return {'ok': True, 'step': 'connected', **status()}

    @app.post('/api/admin/telegram-deposits/check')
    @auth(admin=True)
    def check_connection():
        api_id, api_hash = credentials()
        c = config()
        if not c.get('session'):
            abort(409, description='Telegram не подключён')
        async def test(client):
            return await client.is_user_authorized(), await client.get_me()
        ok, me = asyncio.run(with_client(api_id, api_hash, decrypt(c['session']), test))
        connected = bool(ok and me and int(me.id) == int(c['account_id']))
        if connected:
            name = ' '.join(filter(None, (me.first_name, me.last_name)))
            username = str(getattr(me, 'username', '') or '')
            if c.get('account_name') != name or c.get('account_username') != username:
                c['account_name'], c['account_username'] = name, username
                save(c)
        return {'connected': connected, 'account_id': c['account_id'],
                'account_name': c.get('account_name', ''),
                'account_username': c.get('account_username', '')}

    @app.post('/api/admin/telegram-deposits/sync')
    @auth(admin=True)
    def sync_deposits():
        if not config().get('session'):
            abort(409, description='Подключите Telegram-аккаунт')
        try:
            return run_scan()
        except Exception:
            abort(502, description='Ошибка сверки. Подробности доступны в статусе подключения')

    @app.post('/api/admin/telegram-deposits/disconnect')
    @auth(admin=True)
    def disconnect_telegram_deposits():
        qr['cancel'] = True
        c = config()
        c.pop('session', None)
        c.pop('pending', None)
        c.update(baseline_done=False, account_id=None, account_name='', account_username='')
        save(c)
        audit('Telegram deposit session disconnected')
        return {'ok': True}

    @app.post('/api/admin/telegram-deposits/import-session')
    @auth(admin=True)
    def import_session():
        """Connect the relayer with an already-authorised Telethon StringSession (no new login, no waiting period).
        The same session must not be used anywhere else at the same time, or Telegram revokes it."""
        api_id, api_hash = credentials()          # must be the API ID/Hash the session was created with
        session = str((request.get_json(silent=True) or {}).get('session', '')).strip()
        if not re.fullmatch(r'1[A-Za-z0-9_\-+/=]{80,600}', session):
            abort(400, description='Это не строка сессии Telethon (StringSession). Она начинается с цифры 1 и длинная.')

        async def check(client):
            if not await client.is_user_authorized():
                raise ValueError('Telegram не признаёт эту сессию: она завершена или создана с другими API ID / API Hash')
            return await complete(client)
        try:
            profile = asyncio.run(with_client(api_id, api_hash, session, check, connect_retries=3, flood_sleep=0))
        except Exception as error:
            abort(400, description=login_failed('import-session', error))
        c = config()
        c.update(session=encrypt(session), account_id=profile['id'], account_name=profile['name'],
                 account_username=profile['username'], baseline_done=False)
        c.pop('pending', None)
        save(c)
        audit('Telegram relayer session imported')
        return {'ok': True, 'step': 'connected', **status()}

    @app.post('/api/admin/telegram-deposits/recover')
    @auth(admin=True)
    def recover_missed():
        """Credit gifts that sit on the relayer but were never credited (sent before this database existed, or recorded
        as the initial baseline): each goes back to the Telegram user who sent it, if that user has opened the app."""
        try:
            api_id, api_hash = credentials()
            c = config()
            if not c.get('session'):
                abort(409, description='Сначала подключите аккаунт Relayer')
            _account, _name, records = asyncio.run(fetch_received(api_id, api_hash, decrypt(c['session'])))
        except ValueError as error:
            abort(409, description=str(error))
        except Exception as error:
            if getattr(error, 'code', None):
                raise
            abort(503, description='Не удалось проверить релейер. Повторите позже.')
        credited, skipped, now = [], {'no_sender': 0, 'not_registered': 0, 'already': 0}, int(time.time())
        for entry in records:
            if getattr(entry, 'refunded', False):
                continue
            gift = gift_payload(entry)
            if gift is None:
                continue
            sender = sender_user_id(entry)
            if sender is None:
                skipped['no_sender'] += 1
                continue
            with db():
                db().execute('BEGIN IMMEDIATE')
                receipt = db().execute('SELECT status FROM telegram_gift_receipts WHERE slug=?',
                                       (gift['telegram_slug'],)).fetchone()
                if (db().execute('SELECT 1 FROM inventory WHERE nft_id=? LIMIT 1', (gift['id'],)).fetchone()
                        or (receipt and receipt['status'] == 'credited')):
                    skipped['already'] += 1
                    continue
                if not db().execute('SELECT 1 FROM users WHERE id=?', (sender,)).fetchone():
                    skipped['not_registered'] += 1
                    continue
                db().execute("""INSERT INTO telegram_gift_receipts(slug,sender_id,recipient_id,status,payload,received,processed)
                    VALUES(?,?,?,?,?,?,?) ON CONFLICT(slug) DO UPDATE SET status='credited',recipient_id=excluded.recipient_id,
                    payload=excluded.payload,processed=excluded.processed""",
                             (gift['telegram_slug'], sender, sender, 'credited', json.dumps(gift), now, now))
                db().execute('INSERT INTO inventory(user_id,nft_id,payload,status) VALUES(?,?,?,?)',
                             (sender, gift['id'], json.dumps(gift), 'unlisted'))
                record('gift_received', dict(gifts=[gift], sender={'name': 'Telegram deposit', 'username': ''}, telegram=True),
                       uid=sender)
            credited.append({'user_id': sender, 'name': gift['name'], 'number': gift['number']})
        audit('Missed relayer gifts recovered: %d' % len(credited))
        return {'ok': True, 'credited': credited, 'skipped': skipped}

    @app.post('/api/admin/telegram-deposits/credit-link')
    @auth(admin=True)
    def credit_by_link():
        """Admin: put an NFT into a player's inventory by its t.me/nft link, but only if the gift really is on the
        relayer account (checked live) or in the Thermos account inventory."""
        body = request.get_json(silent=True) or {}
        match = re.fullmatch(r'(?:https?://)?t\.me/nft/([A-Za-z0-9_-]{4,120})/?', str(body.get('url', '')).strip())
        if not match:
            abort(400, description='Вставьте ссылку вида https://t.me/nft/Название-123')
        slug = match.group(1)
        try:
            uid = int(str(body.get('user_id', '')).strip())
        except ValueError:
            abort(400, description='Укажите числовой Telegram ID игрока')
        if not db().execute('SELECT 1 FROM users WHERE id=?', (uid,)).fetchone():
            abort(404, description='Игрок не найден: он должен хотя бы раз открыть приложение')
        gift_id = 'telegram-' + slug.lower()
        if db().execute('SELECT 1 FROM inventory WHERE nft_id=? LIMIT 1', (gift_id,)).fetchone():
            abort(409, description='Этот подарок уже лежит в чьём-то инвентаре')
        gift, where = None, ''
        try:
            api_id, api_hash = credentials()
            c = config()
            if c.get('session'):
                _account, _name, records = asyncio.run(fetch_received(api_id, api_hash, decrypt(c['session'])))
                for entry in records:
                    candidate = None if getattr(entry, 'refunded', False) else gift_payload(entry)
                    if candidate and candidate['telegram_slug'].lower() == slug.lower():
                        gift, where = candidate, 'relayer'
                        break
        except ValueError as error:
            abort(409, description=str(error))
        except Exception:
            abort(503, description='Не удалось проверить релейер. Повторите позже.')
        if gift is None:
            owns = app.extensions.get('crafter_thermos_owns')
            if owns and owns(slug):
                title, _, number = slug.rpartition('-')
                gift = dict(id=gift_id, name=title or slug, collection_id=re.sub(r'[^a-z0-9]', '', (title or slug).lower()),
                            number=int(number) if number.isdigit() else 0, model='', symbol='', backdrop='',
                            background={}, price='0', floor_price='0', price_unit='GRAM', origin='thermos',
                            relayer_pending=True, telegram_slug=slug, telegram_url='https://t.me/nft/' + slug,
                            image='https://nft.fragment.com/gift/' + slug.lower() + '.webp')
                where = 'thermos'
        if gift is None:
            abort(404, description='Подарок не найден ни на релейере, ни в инвентаре Thermos')
        now = int(time.time())
        with db():
            db().execute('BEGIN IMMEDIATE')
            if db().execute('SELECT 1 FROM inventory WHERE nft_id=? LIMIT 1', (gift['id'],)).fetchone():
                abort(409, description='Этот подарок уже лежит в чьём-то инвентаре')
            db().execute("""INSERT INTO telegram_gift_receipts(slug,sender_id,recipient_id,status,payload,received,processed)
                VALUES(?,?,?,?,?,?,?) ON CONFLICT(slug) DO UPDATE SET status='credited',recipient_id=excluded.recipient_id,
                payload=excluded.payload,processed=excluded.processed""",
                         (slug, None, uid, 'credited', json.dumps(gift), now, now))
            db().execute('INSERT INTO inventory(user_id,nft_id,payload,status) VALUES(?,?,?,?)',
                         (uid, gift['id'], json.dumps(gift), 'unlisted'))
            record('gift_received', dict(gifts=[gift], sender={'name': 'Администратор', 'username': ''}, telegram=True), uid=uid)
        audit('NFT %s credited to %d (%s)' % (slug, uid, where))
        return {'ok': True, 'where': where, 'gift': {'name': gift['name'], 'number': gift['number']}}

    def relayer_credentials():
        """(api_id, api_hash, session, account_id) of the connected relayer account."""
        api_id, api_hash = credentials()
        c = config()
        if not c.get('session') or not c.get('account_id'):
            raise ValueError('Relayer не подключён')
        return api_id, api_hash, decrypt(c['session']), int(c['account_id'])
    app.extensions['crafter_relayer_credentials'] = relayer_credentials

    # ---------------- readiness: can the relayer send gifts out? ----------------
    # Telegram lets a session transfer gifts only when it is old enough. The relayer is «ready» when its session is valid and was
    # created at least READY_AFTER ago (the date comes from Telegram itself, so it is right for imported sessions too).
    # Readiness is information only: nothing is blocked by it, withdrawals are queued as before.
    READY_AFTER = 7 * 86400
    REASONS = {
        'not_connected': 'Релейер не подключён: подарки не могут быть выведены в Telegram',
        'session_invalid': 'Сессия релейера недействительна: нужен повторный вход',
        'session_age_unknown': 'Возраст сессии ещё проверяется',
        'session_too_new': 'Сессия релейера моложе 7 дней: Telegram пока не даёт ей передавать подарки',
    }

    def session_fingerprint(c):
        import hashlib
        return hashlib.sha256(str(c.get('session') or '').encode()).hexdigest()[:16]

    def relayer_readiness(c=None):
        c = config() if c is None else c
        meta = c.get('session_meta') or {}
        now = int(time.time())
        fresh = meta.get('fp') == session_fingerprint(c)
        created = int(meta.get('created') or 0) if fresh else 0
        if not c.get('session'):
            reason = 'not_connected'
        elif fresh and meta.get('valid') is False:
            reason = 'session_invalid'
        elif c.get('ready_override') and c.get('ready_override') == session_fingerprint(c):
            reason = None                       # the administrator declared this session ready (only for this very session)
        elif not created:
            reason = 'session_age_unknown'
        elif now - created < READY_AFTER:
            reason = 'session_too_new'
        else:
            reason = None
        ready_at = created + READY_AFTER if created else None
        return {
            'state': 'ready' if reason is None else 'not_ready',
            'ready': reason is None,
            'reason': reason,
            'message': 'Релейер готов: подарки выводятся в Telegram' if reason is None else REASONS[reason],
            'withdrawals_to_telegram': reason is None,
            'session_created': created or None,
            'session_age_days': round((now - created) / 86400, 1) if created else None,
            'ready_at': ready_at if reason == 'session_too_new' else None,
            'ready_in_seconds': max(0, ready_at - now) if reason == 'session_too_new' else 0,
            'checked': int(meta.get('checked') or 0) if fresh else None,
            'username': str(c.get('account_username') or '') or None,
        }
    app.extensions['crafter_relayer_readiness'] = relayer_readiness

    def refresh_session_meta():
        """Ask Telegram when the current session was created (account.getAuthorizations, the «current» entry)."""
        c = config()
        if not c.get('session') or not available():
            return
        meta = c.get('session_meta') or {}
        fp = session_fingerprint(c)
        if meta.get('fp') == fp and time.time() - int(meta.get('checked') or 0) < 900:
            return
        api_id, api_hash = credentials()

        async def ask(client):
            if not await client.is_user_authorized():
                return False, 0
            result = await client(functions.account.GetAuthorizationsRequest())
            current = next((a for a in result.authorizations if getattr(a, 'current', False)), None)
            stamp = getattr(current, 'date_created', None)
            return True, int(stamp.timestamp()) if hasattr(stamp, 'timestamp') else 0
        try:
            valid, created = asyncio.run(with_client(api_id, api_hash, decrypt(c['session']), ask))
        except Exception as error:
            name = type(error).__name__
            if name in ('AuthKeyUnregisteredError', 'SessionRevokedError', 'AuthKeyDuplicatedError', 'UserDeactivatedError',
                        'UserDeactivatedBanError', 'SessionExpiredError'):
                valid, created = False, 0
            else:
                app.logger.warning('Relayer session age check failed: %s', name)
                return                                                  # a network failure says nothing about the session
        c = config()
        if session_fingerprint(c) != fp:
            return                                                      # the session was replaced meanwhile
        if not created and meta.get('fp') == fp:
            created = int(meta.get('created') or 0)                     # keep the known date if Telegram did not give one
        c['session_meta'] = {'fp': fp, 'valid': valid, 'created': created, 'checked': int(time.time())}
        save(c)

    def announce_readiness():
        """Tell the subscribers (BoostUp webhook) once per change ready <-> not ready."""
        c = config()
        view = relayer_readiness(c)
        if view['reason'] == 'session_age_unknown':
            return                                                      # a transient state right after login: wait for the check
        if c.get('readiness_announced') == view['state']:
            return
        c['readiness_announced'] = view['state']
        save(c)
        system_audit('Relayer readiness: ' + view['state'] + (' (' + view['reason'] + ')' if view['reason'] else ''))
        def deliver():                                                  # webhooks may be slow: never hold up the deposit monitor
            for hook in list(app.extensions.get('crafter_relayer_status_hooks', [])):
                try:
                    with app.app_context():
                        hook(view)
                except Exception as error:
                    app.logger.warning('Relayer status hook failed: %s', type(error).__name__)
        threading.Thread(target=deliver, daemon=True, name='relayer-status-notify').start()

    def background():
        # Gunicorn may spawn multiple workers; the DB lease allows one active poll.
        while True:
            try:
                with app.app_context():
                    if config().get('session') and available():
                        run_scan()
            except Exception:
                app.logger.warning('Telegram background deposit check failed')
            try:
                with app.app_context():
                    refresh_session_meta()
                    announce_readiness()
            except Exception as error:
                app.logger.warning('Relayer readiness check failed: %s', type(error).__name__)
            time.sleep(max(5, int(os.getenv('TELEGRAM_DEPOSIT_POLL_SECONDS', '10'))))

    if not app.config.get('TESTING') and os.getenv('TELEGRAM_DEPOSIT_POLL', '1') == '1':
        threading.Thread(target=background, daemon=True, name='telegram-gift-monitor').start()
