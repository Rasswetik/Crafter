import json
import sqlite3

from test_app import client, signed


def test_unresolved_purchases_appear_in_both_histories(client):
    headers = signed(43)
    lot = 'test-thermos-lot_108358'
    other_lot = 'other-thermos-lot_234'
    gift = {'id': lot, 'name': 'Happy Brownie', 'number': 108358, 'image': '/static/gift.png'}
    portals_gift = {'id': 'portal-lot', 'name': 'Winter Wreath', 'number': 7}
    with sqlite3.connect(client.application.config['DATABASE']) as conn:
        conn.executemany('INSERT INTO thermos_orders VALUES (?,?,?,?,?,?,?,?)', [
            ('old', 43, 'attempt1', json.dumps([lot]), 'review', '6.82', '{}', 100),
            ('other', 44, 'attempt2', json.dumps([other_lot]), 'processing', '2', '{}', 101),
        ])
        conn.executemany('INSERT INTO thermos_order_items VALUES (?,?,?,?)', [
            (lot, 'old', '6.82', 'review'), (other_lot, 'other', '2', 'processing'),
        ])
        conn.execute('INSERT INTO portals_partner_orders VALUES (?,?,?,?,?,?,?,?)', (
            'portal', 43, 'attempt3', json.dumps([portals_gift['id']]), 'processing', '5',
            json.dumps({'preview': {portals_gift['id']: portals_gift}}), 102,
        ))
        conn.execute('INSERT INTO portals_partner_order_items VALUES (?,?,?,?)', ('portal-lot', 'portal', '5', 'processing'))
        conn.execute('INSERT INTO cache VALUES (?,?,?)', ('public:market:test', json.dumps({'gifts': [gift]}), 103))

    items = client.get('/api/history', headers=headers).json['items']
    assert [(row['data']['gift']['name'], row['status'], row['data']['price']) for row in items] == [
        ('Winter Wreath', 'processing', '5'), ('Happy Brownie', 'review', '6.82'),
    ]
    assert items[1]['data']['gift']['number'] == 108358
    wallet = client.get('/api/wallet/history?types=buy', headers=headers).json
    assert wallet['pending_purchases'] == items and wallet['items'] == []
    assert client.get('/api/wallet/history?types=sale', headers=headers).json['pending_purchases'] == []
    assert client.get('/api/wallet/history?before=200:0:1', headers=headers).json['pending_purchases'] == []

    with sqlite3.connect(client.application.config['DATABASE']) as conn:
        conn.execute("UPDATE thermos_orders SET status='complete' WHERE id='old'")
        conn.execute('INSERT INTO history VALUES (?,?,?,?,?)', (
            'receipt', 43, 'buy', json.dumps({'gift': gift, 'price': '6.82'}), 104,
        ))
    items = client.get('/api/history', headers=headers).json['items']
    assert [item['id'] for item in items if item['data']['gift']['id'] == lot] == ['receipt']


def test_wallet_history_filters_and_verified_transaction_details(client):
    headers = signed(43)
    tx = 'a' * 64
    balance = {'gram': '12', 'network': 'mainnet', 'balance_after': '18.50', 'tx': tx}
    with sqlite3.connect(client.application.config['DATABASE']) as conn:
        conn.executemany('INSERT INTO history VALUES (?,?,?,?,?)', [
            ('ledger-deposit', 43, 'deposit', json.dumps(balance), 105),
            ('bid', 43, 'auction_bid', json.dumps({'amount': '4'}), 106),
            ('stake', 43, 'stake_reward', json.dumps({'amount': '2'}), 107),
        ])
        conn.execute('INSERT INTO ton_deposits VALUES (?,?,?,?,?,?)', (
            'confirmed-deposit', 43, json.dumps({'gram': '12', 'network': 'mainnet'}), 'confirmed', 103, tx,
        ))
        conn.execute('INSERT INTO ton_deposits VALUES (?,?,?,?,?,?)', (
            'unconfirmed-deposit', 43, json.dumps({'gram': '12', 'network': 'mainnet'}), 'pending', 102, 'b' * 64,
        ))
    filtered = client.get('/api/wallet/history?types=auction_bid,stake_reward', headers=headers)
    assert [item['id'] for item in filtered.json['items']] == ['stake', 'bid']
    entries = client.get('/api/wallet/history?types=deposit', headers=headers).json['items']
    assert [item['id'] for item in entries] == ['confirmed-deposit', 'unconfirmed-deposit']
    assert entries[0]['data']['balance_after'] == '18.50'
    assert entries[0]['data']['transaction_url'] == 'https://tonscan.org/tx/' + tx
    assert 'transaction_url' not in entries[1]['data']
