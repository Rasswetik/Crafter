"""API for Goshan Store: withdraw a gift from the Crafter account of the store to any Telegram account by @username.

A separate key (GSH/...) that can do only this: list the gifts of the store's account, send one of them to a @username (the receiver does not have to
use Crafter) and read the status. The account is set by the administrator («Goshan Store» in the admin panel); the key is derived from the bot token.
The username is resolved through the relayer's Telegram session BEFORE the gift leaves the inventory, so a wrong name changes nothing.
"""
import asyncio
import collections
import hashlib
import hmac
import json
import re
import threading
import time

from flask import abort, g, jsonify, render_template, request

BASE = '/api/goshan/v1'
KEY_PREFIX = 'GSH/'
SETTINGS_KEY = 'goshan_api_v1'
ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZabcdefghjkmnpqrstvwxyz'
RATE_LIMIT, RATE_WINDOW = 30, 10.0
REQUEST_ID = re.compile(r'[A-Za-z0-9_-]{16,80}')
USERNAME = re.compile(r'[A-Za-z][A-Za-z0-9_]{3,31}')


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def install_goshan_api(app, db, auth, audit):
    secret = hashlib.sha256(('crafter-goshan:' + (app.config.get('BOT_TOKEN') or app.config.get('SECRET_KEY') or 'dev-secret')).encode()).digest()
    hits, hits_lock = collections.deque(), threading.Lock()

    def settings():
        row = db().execute("SELECT payload FROM settings WHERE key=?", (SETTINGS_KEY,)).fetchone()
        try:
            data = json.loads(row['payload']) if row else {}
        except (TypeError, ValueError):
            data = {}
        return {'account_id': data.get('account_id'), 'version': int(data.get('version') or 1)}

    def save_settings(data):
        with db():
            db().execute("INSERT INTO settings(key,payload) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload",
                         (SETTINGS_KEY, json.dumps(data)))

    def api_key(version):
        number = int.from_bytes(hmac.new(secret, f'key:{version}'.encode(), hashlib.sha256).digest(), 'big')
        chars = []
        while len(chars) < 40:
            number, rest = divmod(number, len(ALPHABET))
            chars.append(ALPHABET[rest])
        return KEY_PREFIX + ''.join(chars)

    @app.errorhandler(ApiError)
    def goshan_error(error):
        response = jsonify({'ok': False, 'error': error.message, 'code': error.code})
        response.status_code = error.status
        if error.status == 429:
            response.headers['Retry-After'] = '10'
        return response

    def authorize():
        """Checks the key and returns the Crafter account of the store."""
        if request.headers.get('Origin'):
            raise ApiError(403, 'browser_forbidden', 'API работает только с серверов: не вызывайте его из браузера')
        header = request.headers.get('Authorization', '')
        config = settings()
        if not header.startswith('Bearer ') or not hmac.compare_digest(header[7:].strip().encode(), api_key(config['version']).encode()):
            raise ApiError(401, 'unauthorized', 'Ключ не найден или заменён. Заголовок: Authorization: Bearer GSH/…')
        now = time.monotonic()
        with hits_lock:
            while hits and now - hits[0] > RATE_WINDOW:
                hits.popleft()
            if len(hits) >= RATE_LIMIT:
                raise ApiError(429, 'rate_limited', f'Не больше {RATE_LIMIT} запросов за {int(RATE_WINDOW)} секунд')
            hits.append(now)
        user = db().execute("SELECT u.id,u.name,u.username,(SELECT 1 FROM user_bans b WHERE b.user_id=u.id LIMIT 1) AS banned FROM users u WHERE u.id=?",
                            (config['account_id'] or 0,)).fetchone()
        if not user:
            raise ApiError(409, 'not_configured', 'Аккаунт Goshan Store в Crafter ещё не задан администратором')
        if user['banned']:
            raise ApiError(403, 'banned', 'Аккаунт заблокирован')
        account = {'id': int(user['id']), 'first_name': user['name'] or '', 'username': user['username'] or ''}
        g.user = account
        return account

    def internal(account, method, path, body=None):
        """An ordinary Crafter endpoint as the store's account: all checks of the normal app apply."""
        reply = app.test_client().open(path, method=method, json=body, environ_overrides={'crafter.internal_user': dict(account)})
        return reply.status_code, (reply.get_json(silent=True) or {})

    def resolve(username):
        """Telegram ID of the person with this @username; ApiError when there is no such person or Telegram cannot be asked."""
        import relayer_transfer as rt
        try:
            api_id, api_hash, session, _ = app.extensions['crafter_relayer_credentials']()
            receiver = asyncio.run(rt.resolve_user(api_id, api_hash, session, username))
        except Exception:
            app.logger.warning('Goshan API: the username could not be resolved', exc_info=True)
            raise ApiError(503, 'telegram_unavailable', 'Telegram сейчас не отвечает. Ничего не списано: повторите запрос позже')
        if not receiver:
            raise ApiError(404, 'username_not_found', 'Пользователя с таким @username в Telegram нет (каналы и боты не подходят)')
        return receiver

    @app.get(BASE + '/gifts')
    def goshan_gifts():
        account = authorize()
        status, body = internal(account, 'GET', '/api/inventory')
        if status != 200:
            raise ApiError(503, 'failed', 'Инвентарь сейчас недоступен, повторите позже')
        gifts = [{'gift_id': x['id'], 'name': x.get('name'), 'number': x.get('number'), 'model': x.get('model') or '', 'backdrop': x.get('backdrop') or '',
                  'symbol': x.get('symbol') or '', 'image': x.get('image') or '', 'slug': x.get('telegram_slug')}
                 for x in body.get('gifts', [])
                 if x.get('status') == 'unlisted' and not (x.get('pack_item') or x.get('star_gift') or x.get('pack_prize') or x.get('catalog_only') or x.get('test_only'))]
        return jsonify({'ok': True, 'gifts': gifts, 'count': len(gifts)})

    def stored(account, request_id):
        row = db().execute("SELECT gift_id,status,payload FROM gift_withdrawals WHERE id=? AND user_id=?",
                           ('gw-' + str(account['id']) + '-' + request_id, account['id'])).fetchone()
        return (row, json.loads(row['payload'])) if row else (None, None)

    @app.post(BASE + '/withdraw')
    def goshan_withdraw():
        account = authorize()
        request_id = request.headers.get('Idempotency-Key', '')
        if not REQUEST_ID.fullmatch(request_id):
            raise ApiError(400, 'idempotency_required', 'Нужен заголовок Idempotency-Key: 16–80 символов A–Z a–z 0–9 _ -')
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            raise ApiError(400, 'bad_request', 'Тело запроса — JSON-объект')
        gift_id, username = str(body.get('gift_id') or ''), str(body.get('username') or '').strip().lstrip('@')
        if not gift_id or len(gift_id) > 200:
            raise ApiError(400, 'bad_request', 'Укажите gift_id из GET /gifts')
        if not USERNAME.fullmatch(username):
            raise ApiError(400, 'bad_request', 'username: латиница, цифры и _, например durov')

        def answer(row, payload, repeat):
            return jsonify({'ok': True, 'withdrawal_id': 'gw-' + str(account['id']) + '-' + request_id, 'gift_id': row['gift_id'], 'status': row['status'],
                            'username': payload.get('receiver_username'), 'telegram_id': str(payload.get('receiver_user_id')),
                            'fee': payload.get('fee_gram'), 'repeat': repeat})

        row, payload = stored(account, request_id)
        if row:                                                    # a repeated request: the same answer, nothing is sent twice
            if row['gift_id'] != gift_id or str(payload.get('receiver_username', '')).casefold() != username.casefold():
                raise ApiError(409, 'conflict', 'Этот Idempotency-Key уже использован с другим запросом')
            return answer(row, payload, True)
        if not db().execute("SELECT 1 FROM inventory WHERE user_id=? AND nft_id=? AND status='unlisted'", (account['id'], gift_id)).fetchone():
            raise ApiError(404, 'gift_not_found', 'Такого свободного подарка на аккаунте нет: GET /gifts')
        receiver = resolve(username)
        status, reply = internal(account, 'POST', '/api/gifts/withdraw',
                                 {'gift_id': gift_id, 'request_id': request_id, 'receiver_id': receiver, 'receiver_username': username})
        if status != 200:
            message = reply.get('error') or reply.get('message') or 'Вывод отклонён'
            raise ApiError(status if status in (400, 403, 404, 409) else 503, 'rejected' if status < 500 else 'failed', message)
        row, payload = stored(account, request_id)
        return answer(row, payload, False)

    @app.get(BASE + '/withdrawals')
    def goshan_withdrawals():
        account = authorize()
        status, body = internal(account, 'GET', '/api/gifts/withdrawals')
        if status != 200:
            raise ApiError(503, 'failed', 'Список сейчас недоступен, повторите позже')
        receivers = {}
        for row in db().execute("SELECT id,payload FROM gift_withdrawals WHERE user_id=?", (account['id'],)).fetchall():
            receivers[row['id']] = json.loads(row['payload']).get('receiver_username')
        rows = [{'withdrawal_id': x['id'], 'gift_id': x.get('gift_id'), 'name': x.get('name'), 'number': x.get('number'), 'username': receivers.get(x['id']),
                 'status': x['status'], 'text': x.get('text'), 'reason': x.get('reason') or None, 'created': x.get('created')}
                for x in body.get('items', []) if x.get('kind') == 'nft']
        return jsonify({'ok': True, 'withdrawals': rows})

    # ---------------- administration ----------------
    def admin_view():
        config = settings()
        user = db().execute("SELECT name,username FROM users WHERE id=?", (config['account_id'] or 0,)).fetchone()
        origin = request.url_root.rstrip('/')
        return {'ok': True, 'base': origin + BASE, 'docs': origin + '/goshan-api',
                'account': {'id': str(config['account_id']), 'name': user['name'], 'username': user['username']} if user else None,
                'key': api_key(config['version']) if user else None}

    @app.get('/api/admin/goshan')
    @auth(admin=True)
    def goshan_admin():
        return admin_view()

    @app.post('/api/admin/goshan')
    @auth(admin=True)
    def goshan_admin_save():
        body = request.get_json(silent=True) or {}
        if body.get('confirm') != 'SET_GOSHAN':
            abort(400, description='Подтвердите изменение')
        text = str(body.get('account') or '').strip().lstrip('@')
        if text.isdigit():
            row = db().execute("SELECT id FROM users WHERE id=?", (int(text),)).fetchone()
        else:
            row = db().execute("SELECT id FROM users WHERE lower(username)=lower(?)", (text,)).fetchone() if text else None
        if not row:
            abort(400, description='Этот аккаунт ещё не открывал Crafter: откройте приложение с аккаунта Goshan Store и повторите')
        config = settings()
        config['account_id'] = int(row['id'])
        save_settings(config)
        audit('Goshan Store API account: ' + str(row['id']))
        return admin_view()

    @app.post('/api/admin/goshan/rotate')
    @auth(admin=True)
    def goshan_admin_rotate():
        if (request.get_json(silent=True) or {}).get('confirm') != 'ROTATE_GOSHAN_KEY':
            abort(400, description='Подтвердите замену ключа')
        config = settings()
        config['version'] += 1
        save_settings(config)
        audit('Goshan Store API key rotated')
        return admin_view()

    @app.get('/goshan-api')
    def goshan_docs():
        return render_template('goshan_api.html', base=request.url_root.rstrip('/') + BASE, limit=RATE_LIMIT, window=int(RATE_WINDOW))
