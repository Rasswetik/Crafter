import json
import sqlite3

import telegram_bot
from test_app import client


def test_support_ticket_from_purchase_to_admin_reply(client, monkeypatch):
    bot, player, admin, relayer = 71, 43, 42, 44
    calls = []

    def fake_bot(_token, method, data):
        calls.append((method, data))
        return {'message_id': len(calls) + 100}

    monkeypatch.setattr(telegram_bot, 'bot_api', fake_bot)
    with sqlite3.connect(client.application.config['DATABASE']) as conn:
        config = {'username': 'crafter_test', 'bot_id': bot, 'secret': 'test-support-secret'}
        conn.execute("INSERT INTO settings (key,payload) VALUES ('telegram_bot',?)", (json.dumps(config),))
        conn.execute("INSERT INTO settings (key,payload) VALUES ('telegram_deposit_connection',?)",
                     (json.dumps({'account_id': relayer, 'session': 'linked'}),))
        for owner, order, lot, name in [(player, 'own', 'lot1', 'Happy Brownie'), (77, 'other', 'lot2', 'Private Gift')]:
            preview = json.dumps({'preview': {lot: {'id': lot, 'name': name, 'number': 108358}}})
            conn.execute('INSERT INTO thermos_orders VALUES (?,?,?,?,?,?,?,?)',
                         (order, owner, order + '-req', json.dumps([lot]), 'review', '6.82', preview, 200))
            conn.execute('INSERT INTO thermos_order_items VALUES (?,?,?,?)', (lot, order, '6.82', 'review'))
        conn.execute('INSERT INTO thermos_orders VALUES (?,?,?,?,?,?,?,?)',
                     ('failed', player, 'old', '["fail"]', 'failed', '7', '{}', 100))
        conn.execute('INSERT INTO history VALUES (?,?,?,?,?)', ('buy-ok', player, 'buy', json.dumps({'gift': {'name':'Easter Egg'}}), 100))

    update_id = 0

    def update(key, data, duplicate=False):
        nonlocal update_id
        if not duplicate:
            update_id += 1
        response = client.post(f'/api/telegram/webhook/{bot}', json={'update_id': update_id, key: data},
                               headers={'X-Telegram-Bot-Api-Secret-Token': config['secret']})
        assert response.status_code == 200

    def message(uid, text=None, *, reply_to=None, duplicate=False, **extra):
        update('message', {'from': {'id': uid}, 'chat': {'id': uid, 'type': 'private'}, 'text': text, 'message_id': update_id + 500,
                           'reply_to_message': {'message_id': reply_to} if reply_to else {}, **extra}, duplicate)

    def callback(uid, data, *, chat=None, kind='private'):
        update('callback_query', {'from': {'id': uid}, 'id': str(update_id + 1), 'data': data,
                                  'message': {'chat': {'id': chat or uid, 'type': kind}, 'message_id': 3}})

    def keyboard():
        return [entry for row in calls[-1][1]['reply_markup']['inline_keyboard'] for entry in row]

    message(player, '/support@crafter_test')
    assert keyboard()[0]['text'] == 'Поддержка'
    callback(player, keyboard()[0]['callback_data'])
    assert any('BoostUp' in button['text'] for button in keyboard())
    assert all(button['callback_data'] != 'cs:inbox' for button in keyboard())
    callback(player, 'cs:t:buy')
    buttons = keyboard()
    assert 'Happy Brownie' in buttons[0]['text'] and 'На проверке' in buttons[0]['text']
    assert buttons[0]['style'] == 'primary' and buttons[0]['icon_custom_emoji_id']
    assert buttons[1]['style'] == 'success'
    assert 'Private Gift' not in str(buttons) and 'Попытка покупки' not in str(buttons)
    assert all(len(entry['callback_data'].encode()) <= 64 for entry in buttons)
    operation = buttons[0]['callback_data']
    callback(player, operation)
    assert calls[-1][0] == 'editMessageText' and calls[-1][1]['message_id'] == 3
    assert '<b>Вы выбрали: Happy Brownie' in calls[-1][1]['text']
    assert '<tg-emoji' in calls[-1][1]['text'] and 'Повторно оплачивать' in calls[-1][1]['text']
    callback(player, keyboard()[0]['callback_data'])
    cancel = next(entry['callback_data'] for entry in keyboard() if entry['text'] == 'Отмена')
    callback(player, cancel)
    assert 'Позвать оператора' == keyboard()[0]['text']
    callback(player, keyboard()[0]['callback_data'])
    message(player, 'Подарок пока не пришёл <test>')
    assert calls[-1][0] == 'deleteMessage' and calls[-1][1]['chat_id'] == player
    assert 'Подарок пока не пришёл &lt;test&gt;' in calls[-2][1]['text']
    sent = len(calls)
    message(player, 'Подарок пока не пришёл <test>', duplicate=True)
    assert len(calls) == sent
    message(player, photo=[{'file_id': 'small'}, {'file_id': 'original'}])
    assert calls[-1][0] == 'deleteMessage' and 'Вложений: 1' in calls[-2][1]['text']
    assert not any(payload.get('chat_id') == relayer for _, payload in calls)
    assert not any(payload.get('chat_id') == admin for _, payload in calls)
    escalate = next(entry['callback_data'] for row in calls[-2][1]['reply_markup']['inline_keyboard'] for entry in row if entry['text'] == 'Отправить')
    callback(player, escalate)
    admin_notice = calls[-3][1]
    assert admin_notice['chat_id'] == relayer and 'Happy Brownie' in admin_notice['text']
    assert calls[-2][0] == 'sendPhoto' and calls[-2][1]['photo'] == 'original'
    assert calls[-1][0] == 'editMessageText' and 'принято' in calls[-1][1]['text']
    assert '&lt;test&gt;' in admin_notice['text'] and admin_notice['parse_mode'] == 'HTML'
    answer = admin_notice['reply_markup']['inline_keyboard'][0][0]['callback_data']
    callback(player, escalate)
    with sqlite3.connect(client.application.config['DATABASE']) as conn:
        assert conn.execute('SELECT COUNT(*) FROM telegram_support_tickets').fetchone()[0] == 1
    callback(player, answer)
    assert 'недоступно' in calls[-1][1]['text'] or 'не найдено' in calls[-1][1]['text']
    before = len(calls)
    message(player, '/tickets')
    assert len(calls) == before
    message(admin, '/tickets')
    assert '<b>Тикеты Crafter</b>' in calls[-1][1]['text']
    assert any(entry['callback_data'] == answer for entry in keyboard())
    callback(admin, answer)
    assert 'Happy Brownie' in calls[-1][1]['text']
    quiet = next(entry['callback_data'] for entry in keyboard() if entry['text'] == 'Закрыть без ответа')
    callback(admin, quiet)
    close = next(entry['callback_data'] for entry in keyboard() if entry['text'] == 'Закрыть')
    before = len(calls)
    callback(admin, close)
    assert not any(payload.get('chat_id') == player for _, payload in calls[before:])
    assert 'Закрыт без ответа' in calls[-1][1]['text']
    reopen = next(entry['callback_data'] for entry in keyboard() if entry['text'] == 'Открыть снова')
    callback(admin, reopen)
    assert 'Открыт' in calls[-1][1]['text']
    before = len(calls)
    callback(relayer, answer, kind='group')
    assert len(calls) == before
    callback(relayer, answer)
    resolve = next(entry['callback_data'] for entry in keyboard() if entry['text'] == 'Закрыть с решением')
    callback(relayer, resolve)
    prompt_id = len(calls) + 100
    assert calls[-1][1]['reply_markup']['force_reply']
    message(relayer, 'Произвольное сообщение', reply_to=prompt_id - 1)
    assert len(calls) + 100 == prompt_id
    message(relayer, 'Разбираемся с покупкой.', reply_to=prompt_id)
    assert calls[-2][1]['chat_id'] == player and 'Разбираемся' in calls[-2][1]['text'] and '<tg-emoji' in calls[-2][1]['text']
    with sqlite3.connect(client.application.config['DATABASE']) as conn:
        assert conn.execute('SELECT status,answer FROM telegram_support_tickets').fetchone() == ('resolved', 'Разбираемся с покупкой.')
