"""Goshan Store API: a separate key that only withdraws gifts of the store's account by @username."""
import json
import sqlite3

import relayer_transfer
from test_app import client, signed
from test_partner_api import _relayer_gift, key_for, quiet_bot  # noqa: F401

BASE = '/api/goshan/v1'


def test_withdraw_by_username(client, monkeypatch):
    client.get('/api/me', headers=signed(44, username='goshan_store'))
    admin = signed()
    client.application.extensions['crafter_relayer_credentials'] = lambda: (1, 'hash', 'session', 777)
    found = {'newplayer': 999000111}

    async def resolve_user(api_id, api_hash, session, username):
        return found.get(username.lower())
    monkeypatch.setattr(relayer_transfer, 'resolve_user', resolve_user)

    assert client.post('/api/admin/goshan', headers=signed(43), json={'account': '44', 'confirm': 'SET_GOSHAN'}).status_code == 403
    info = client.post('/api/admin/goshan', headers=admin, json={'account': '@goshan_store', 'confirm': 'SET_GOSHAN'}).json
    key = info['key']
    assert key.startswith('GSH/') and info['account']['id'] == '44'
    auth = {'Authorization': 'Bearer ' + key}

    gift = _relayer_gift(client, 44, 'telegram-luckylocket-5469', '2.0')
    assert client.get(BASE + '/gifts').status_code == 401
    assert client.get(BASE + '/gifts', headers={'Authorization': 'Bearer ' + key_for(client, 44)}).status_code == 401       # the partner key does not open it
    assert client.get('/api/partner/v1/account', headers=auth).status_code == 401                                           # and this key opens nothing else
    assert [x['gift_id'] for x in client.get(BASE + '/gifts', headers=auth).json['gifts']] == [gift['id']]

    send = lambda op, username: client.post(BASE + '/withdraw', headers={**auth, 'Idempotency-Key': op}, json={'gift_id': gift['id'], 'username': username})
    assert send('order-000000000001', 'nobody_here').json['code'] == 'username_not_found'
    done = send('order-000000000002', '@NewPlayer')
    assert done.status_code == 200, done.json
    assert done.json['telegram_id'] == '999000111' and done.json['fee'] == '0.55' and done.json['repeat'] is False
    again = send('order-000000000002', 'newplayer')
    assert again.json['repeat'] is True and again.json['withdrawal_id'] == done.json['withdrawal_id']
    assert send('order-000000000002', 'someone_else').status_code == 409
    rows = sqlite3.connect(client.application.config['DATABASE']).execute('SELECT payload FROM gift_withdrawals').fetchall()
    assert len(rows) == 1 and json.loads(rows[0][0])['receiver_user_id'] == 999000111
    assert client.get(BASE + '/withdrawals', headers=auth).json['withdrawals'][0]['username'] == 'NewPlayer'

    new_key = client.post('/api/admin/goshan/rotate', headers=admin, json={'confirm': 'ROTATE_GOSHAN_KEY'}).json['key']
    assert new_key != key and client.get(BASE + '/gifts', headers=auth).status_code == 401
    page = client.get('/goshan-api')
    assert page.status_code == 200 and 'Idempotency-Key' in page.get_data(as_text=True)
