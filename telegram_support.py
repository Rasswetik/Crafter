"""Private Crafter support chat, from self-service to an administrator reply."""

import json
import re
import secrets
import threading
import time
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

from purchase_history import pending_purchase_history


COMMANDS = {
    'scope': {'type': 'all_private_chats'},
    'commands': [
        {'command': 'start', 'description': 'Открыть Crafter'},
        {'command': 'support', 'description': 'Помощь с подарками и операциями'},
        {'command': 'api', 'description': 'Ключ и документация партнёрского API'},
    ],
}


def ticket_commands(admin_id):
    return {'scope': {'type': 'chat', 'chat_id': admin_id}, 'commands': [*COMMANDS['commands'],
            {'command': 'tickets', 'description': 'Очередь обращений поддержки'}]}

TOPICS = {
    'buy': ('Подарок не купился', ('buy', 'market_test_buy'),
            'Откройте «Кошелёк → История». Пока покупка в процессе или на проверке, повторно оплачивать её не нужно. Подтверждённый подарок ищите в Хранилище.'),
    'sale': ('Проблема с продажей подарка', ('sale', 'sell', 'listing_price'),
             'Проверьте статус подарка в Хранилище. После продажи поступление отображается в истории Кошелька.'),
    'transfer': ('Не удаётся отправить подарок', ('transfer', 'partner_transfer'),
                 'Откройте подарок в Хранилище и проверьте, что он снят с продажи и доступен для отправки. Перед отправкой проверьте получателя.'),
    'boostup': ('Подарок не дошёл до BoostUp', ('transfer', 'partner_transfer'),
                'Сверьте получателя в операции с аккаунтом, который показал BoostUp. Если передача завершена в Crafter, а BoostUp её не видит, приложите номер подарка и передайте обращение администратору.'),
    'withdraw': ('Как вывести подарок или где вывод?', ('star_gift_withdraw_requested', 'star_gift_withdraw', 'star_gift_withdraw_failed'),
                 'Откройте подарок в Хранилище и нажмите «Вывести NFT». Комиссия показана перед подтверждением. Статус заявки виден в истории.'),
    'unlist': ('Не получается снять подарок с продажи', ('sell', 'unlist', 'listing_price'),
               'Откройте «Хранилище → Выставленные», выберите подарок и нажмите «Снять с продажи».'),
    'deposit': ('Подарок или пополнение не поступили', ('gift_received', 'gift_granted'),
                'Проверьте Хранилище и историю Кошелька. Для пополнения в статусе ожидания можно нажать «Проверить перевод» в карточке операции.'),
    'other': ('Другой вопрос', (), 'Опишите, что произошло и чего вы ожидали. Если есть номер подарка или операции, добавьте его.'),
}
STATUS = {'processing': 'В процессе', 'review': 'На проверке', 'queued': 'В очереди',
          'pending': 'Ожидает подтверждения', 'confirmed': 'Подтверждена', 'complete': 'Завершена',
          'failed': 'Не выполнена', 'cancelled': 'Отменена'}
PAGE_SIZE = 6
MAX_ATTACHMENTS = 5
BUTTON_STYLES = {'processing': 'primary', 'review': 'primary', 'queued': 'primary', 'pending': 'primary',
                 'failed': 'danger', 'cancelled': 'danger', 'confirmed': 'success', 'complete': 'success'}
GIFT_EMOJI = {
    'happy brownie': ('5425116768039373009', '💩'),
    'easter egg': ('5467685516054915438', '🥚'),
}
DEFAULT_GIFT_EMOJI = ('5411480216809792207', '🎁')
HELP_EMOJI = ('5305296139782759646', 'ℹ️')
CHECK_EMOJI = ('5305345952813460799', '✅')
TICKET_STATES = {'open': 'Открыт', 'sending': 'Ответ отправляется', 'delivery_unknown': 'Доставка на проверке',
                 'answered': 'Решение отправлено', 'resolved': 'Решение отправлено', 'closed': 'Закрыт без ответа'}
TICKET_FILTERS = {'all': ('Все', ()), 'open': ('Открытые', ('open',)),
                  'review': ('На проверке', ('sending', 'delivery_unknown')),
                  'closed': ('Закрытые', ('answered', 'resolved', 'closed'))}
MEDIA_METHODS = {'photo': 'sendPhoto', 'video': 'sendVideo', 'document': 'sendDocument',
                 'audio': 'sendAudio', 'voice': 'sendVoice', 'animation': 'sendAnimation'}
MOSCOW = ZoneInfo('Europe/Moscow')


def support_operation_label(data, fallback):
    gift = data.get('gift') or next(iter(data.get('gifts') or []), {})
    if not isinstance(gift, dict) or not gift.get('name'):
        return fallback
    number = gift.get('number') or gift.get('source_number')
    return str(gift['name']) + (f' #{number}' if number else '')


def support_operations(connection, uid, topic):
    title, kinds, _ = TOPICS[topic]
    items = []

    def add(row, fallback, status='complete', data=None):
        payload = data if data is not None else json.loads(row['payload'])
        label = support_operation_label(payload, fallback)
        amount = payload.get('price') or payload.get('gram')
        gift = payload.get('gift') if isinstance(payload.get('gift'), dict) else {}
        unit = str(payload.get('price_unit') or gift.get('price_unit') or 'GRAM')[:8]
        items.append({'id': row['id'], 'created': int(row['created']), 'status': status, 'label': label,
                      'amount': str(amount)[:32] if amount is not None else '', 'unit': unit, 'gift_name': gift.get('name')})

    if kinds:
        placeholders = ','.join('?' for _ in kinds)
        for row in connection.execute(f'SELECT id,kind,payload,created FROM history WHERE user_id=? AND kind IN ({placeholders}) '
                                      'ORDER BY created DESC,id DESC LIMIT 50', (uid, *kinds)):
            add(row, title, 'failed' if row['kind'].endswith('_failed') else 'complete')
    if topic == 'buy':
        for entry in pending_purchase_history(connection, uid):
            add(entry, 'Покупка подарка', entry['status'], entry['data'])
    if topic in ('withdraw', 'deposit'):
        table, label = ('gift_withdrawals', 'Вывод подарка') if topic == 'withdraw' else ('ton_deposits', 'Пополнение GRAM')
        for row in connection.execute(f'SELECT id,status,payload,created FROM {table} WHERE user_id=? '
                                      'ORDER BY created DESC,id DESC LIMIT 50', (uid,)):
            add(row, label, row['status'])
    return sorted(items, key=lambda item: (-item['created'], item['id']))[:60]


def install_telegram_support(app, db, bot_api, primary_admin_id):
    with app.app_context(), db():
        db().executescript('''
            CREATE TABLE IF NOT EXISTS telegram_support_drafts (
                bot_id BIGINT NOT NULL, user_id BIGINT NOT NULL, nonce TEXT NOT NULL, payload TEXT NOT NULL,
                updated BIGINT NOT NULL, PRIMARY KEY(bot_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS telegram_support_tickets (
                id TEXT PRIMARY KEY, bot_id BIGINT NOT NULL, user_id BIGINT NOT NULL, topic TEXT NOT NULL,
                operation TEXT NOT NULL, comment TEXT NOT NULL, status TEXT NOT NULL,
                answer TEXT NOT NULL DEFAULT '', created BIGINT NOT NULL, updated BIGINT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS telegram_support_queue ON telegram_support_tickets(bot_id,status,created);
            CREATE TABLE IF NOT EXISTS telegram_support_delivery (
                ticket_id TEXT PRIMARY KEY, operator_id BIGINT NOT NULL, attachments TEXT NOT NULL
            );
        ''')

    def button(text, action, *, style=None, emoji=None):
        value = {'text': text, 'callback_data': 'cs:' + action}
        if style:
            value['style'] = style
        if emoji:
            value['icon_custom_emoji_id'] = emoji[0]
        return value

    def relayer_id():
        row = db().execute("SELECT payload FROM settings WHERE key='telegram_deposit_connection'").fetchone()
        settings = json.loads(row['payload']) if row else {}
        try:
            return int(settings['account_id']) if settings.get('session') else None
        except (KeyError, ValueError, TypeError):
            return None

    def operation_emoji(operation):
        name = (operation or {}).get('gift_name') or (operation or {}).get('label', '').split(' #')[0]
        return GIFT_EMOJI.get(name.strip().lower(), DEFAULT_GIFT_EMOJI)

    def premium(emoji):
        ident, fallback = emoji
        return f'<tg-emoji emoji-id="{ident}">{escape(fallback)}</tg-emoji>'

    def send(token, chat, text, buttons=(), *, edit=None, prompt=False, html=False):
        payload = {'chat_id': chat, 'text': text, 'link_preview_options': {'is_disabled': True}}
        if html:
            payload['parse_mode'] = 'HTML'
        if prompt:
            payload['reply_markup'] = {'force_reply': True, 'input_field_placeholder': 'Напишите сообщение'}
        elif buttons or edit:
            payload['reply_markup'] = {'inline_keyboard': [[entry] if isinstance(entry, dict) else entry for entry in buttons]}
        if edit:
            payload['message_id'] = edit
        method = 'editMessageText' if edit else 'sendMessage'
        try:
            return bot_api(token, method, payload)
        except Exception as error:
            if type(error).__name__ == 'TelegramUnsure':
                raise
            reduced = re.sub(r'</?tg-emoji\b[^>]*>', '', text) if html else text
            keyboard = payload.get('reply_markup', {}).get('inline_keyboard', [])
            if reduced == text and not any('icon_custom_emoji_id' in entry for row in keyboard for entry in row):
                raise
            payload['text'] = reduced
            for row in keyboard:
                for entry in row:
                    entry.pop('icon_custom_emoji_id', None)
            return bot_api(token, method, payload)

    def private_sender(message):
        chat, sender = message.get('chat') or {}, message.get('from') or {}
        if not isinstance(chat, dict) or not isinstance(sender, dict):
            return None
        uid = chat.get('id')
        return uid if chat.get('type') == 'private' and type(uid) is int and uid > 0 and sender.get('id') == uid and not sender.get('is_bot') else None

    def draft(bot_id, uid):
        row = db().execute('SELECT nonce,payload FROM telegram_support_drafts WHERE bot_id=? AND user_id=? AND updated>=?',
                           (bot_id, uid, int(time.time()) - 86400)).fetchone()
        return (row['nonce'], json.loads(row['payload'])) if row else ('', {})

    def save(bot_id, uid, nonce, payload):
        db().execute('''INSERT INTO telegram_support_drafts(bot_id,user_id,nonce,payload,updated) VALUES(?,?,?,?,?)
                        ON CONFLICT(bot_id,user_id) DO UPDATE SET nonce=excluded.nonce,payload=excluded.payload,updated=excluded.updated''',
                     (bot_id, uid, nonce, json.dumps(payload, ensure_ascii=False), int(time.time())))

    def menu(token, uid, edit=None):
        buttons = [button(label, 't:' + topic) for topic, (label, _, _) in TOPICS.items()]
        if uid in (primary_admin_id, relayer_id()):
            buttons.append(button('Обращения пользователей', 'inbox'))
        send(token, uid, f'{premium(HELP_EMOJI)} <b>Поддержка Crafter</b>\nВыберите тему. Бот подскажет, что проверить, и при необходимости передаст вопрос оператору.', buttons, edit=edit, html=True)

    def operation_page(token, uid, nonce, saved, page, edit):
        items = saved['items']
        start = page * PAGE_SIZE
        rows = []
        for index, item in enumerate(items[start:start + PAGE_SIZE], start):
            date = datetime.fromtimestamp(item['created'], MOSCOW).strftime('%d.%m %H:%M')
            label = f"{item['label'][:29]} · {date} · {STATUS.get(item['status'], 'Операция')}"
            rows.append(button(label, f'o:{nonce}:{index}', style=BUTTON_STYLES.get(item['status']), emoji=operation_emoji(item)))
        pages = []
        if page:
            pages.append(button('‹ Раньше в списке', f'p:{nonce}:{page - 1}'))
        if start + PAGE_SIZE < len(items):
            pages.append(button('Более ранние ›', f'p:{nonce}:{page + 1}'))
        if pages:
            rows.append(pages)
        rows.extend([button('Не вижу свою операцию', f'o:{nonce}:none'), button('К темам', 'menu')])
        text = f"{TOPICS[saved['topic']][0]}\nВыберите свою операцию." if items else 'Подходящих операций в истории нет. Можно описать проблему без выбора.'
        send(token, uid, text, rows, edit=edit)

    def feedback(saved):
        operation = saved.get('operation') or {}
        topic, state = saved['topic'], operation.get('status')
        if topic == 'buy' and state in ('processing', 'review'):
            return f"{operation['label']} — {STATUS[state].lower()} на момент выбора. Проверьте текущий статус в истории. Повторно оплачивать эту покупку не нужно."
        if topic == 'buy' and state == 'failed':
            return 'Эта попытка покупки завершилась с ошибкой. Сверьте баланс в Кошельке. Если сумма всё ещё отсутствует, передайте обращение администратору.'
        if topic == 'withdraw' and state in ('queued', 'processing', 'review'):
            return f"Заявка на вывод — {STATUS[state].lower()}. Создавать ещё одну заявку для того же подарка пока не нужно."
        return TOPICS[topic][2]

    def inbox(token, bot_id, uid, edit=None, page=0, category='all'):
        title, states = TICKET_FILTERS[category]
        condition = ' AND t.status IN (' + ','.join('?' for _ in states) + ')' if states else ''
        rows = db().execute('SELECT t.id,t.topic,t.status FROM telegram_support_tickets t '
                            'LEFT JOIN telegram_support_delivery d ON d.ticket_id=t.id WHERE t.bot_id=? '
                            'AND (d.operator_id=? OR ?=?)' + condition + ' ORDER BY t.updated DESC,t.id LIMIT 9 OFFSET ?',
                            (bot_id, uid, uid, primary_admin_id, *states, page * 8)).fetchall()
        buttons = [[button(label, f'inbox:{name}:0', style='primary' if name == category else None)
                    for name, (label, _) in list(TICKET_FILTERS.items())[:2]],
                   [button(label, f'inbox:{name}:0', style='primary' if name == category else None)
                    for name, (label, _) in list(TICKET_FILTERS.items())[2:]]]
        for row in rows[:8]:
            state = row['status']
            style = 'primary' if state == 'open' else 'danger' if state == 'delivery_unknown' else 'success' if state in ('answered', 'resolved') else None
            buttons.append(button(f"#{row['id']} · {TOPICS[row['topic']][0]}", 'a:' + row['id'], style=style, emoji=HELP_EMOJI if state == 'open' else CHECK_EMOJI if state in ('answered', 'resolved') else None))
        if page:
            buttons.append(button('‹ Предыдущая страница', f'inbox:{category}:{page - 1}'))
        if len(rows) > 8:
            buttons.append(button('Следующая страница ›', f'inbox:{category}:{page + 1}'))
        buttons.append(button('К темам', 'menu'))
        text = f'{premium(HELP_EMOJI)} <b>Тикеты Crafter</b>\n{escape(title)} · страница {page + 1}'
        if not rows:
            text += '\nЗдесь пока нет обращений.'
        send(token, uid, text, buttons, edit=edit, html=True)

    def ticket_text(ticket):
        operation = json.loads(ticket['operation'])
        details = ''
        if operation:
            stamp = datetime.fromtimestamp(operation['created'], MOSCOW).strftime('%d.%m.%Y %H:%M МСК')
            amount = f" · {operation['amount']} {operation.get('unit', 'GRAM')}" if operation.get('amount') else ''
            details = f"\n{operation['label']}{amount} · {stamp}\nID операции: {operation['id']}"
        return f"Обращение #{ticket['id']}\n{TOPICS[ticket['topic']][0]}{details}\n\nКомментарий:\n{ticket['comment']}"

    def operator_ticket(bot_id, uid, ticket_id):
        if uid not in (relayer_id(), primary_admin_id):
            return None
        return db().execute('SELECT t.*,d.attachments FROM telegram_support_tickets t LEFT JOIN telegram_support_delivery d '
                            'ON d.ticket_id=t.id WHERE t.bot_id=? AND t.id=? AND (d.operator_id=? OR ?=?)',
                            (bot_id, ticket_id, uid, uid, primary_admin_id)).fetchone()

    def operator_view(token, uid, ticket, edit):
        state = ticket['status']
        ident = ticket['id']
        text = f"{premium(CHECK_EMOJI if state in ('answered', 'resolved') else HELP_EMOJI)} <b>{escape(TICKET_STATES.get(state, state))}</b>\n\n{escape(ticket_text(ticket))}"
        if ticket['answer']:
            text += '\n\n<b>Решение</b>\n' + escape(ticket['answer'])
        buttons = []
        if state == 'open':
            buttons.append(button('Закрыть с решением', 'resolve:' + ident, style='success', emoji=CHECK_EMOJI))
        if state in ('open', 'delivery_unknown'):
            buttons.append(button('Закрыть без ответа', 'quiet:' + ident, style='danger'))
        if state in ('answered', 'resolved', 'closed'):
            buttons.append(button('Открыть снова', 'reopen:' + ident, style='primary'))
        if ticket['attachments'] and json.loads(ticket['attachments']):
            buttons.append(button('Показать вложения', 'files:' + ident))
        buttons.append(button('К тикетам', 'inbox'))
        send(token, uid, text, buttons, edit=edit, html=True)

    def operator_action(token, bot_id, uid, ident, action, edit):
        ticket = operator_ticket(bot_id, uid, ident)
        if not ticket:
            send(token, uid, 'Обращение не найдено или недоступно.')
            return
        state = ticket['status']
        if action == 'resolve' and state == 'open':
            result = send(token, uid, f'{premium(HELP_EMOJI)} <b>Решение для #{ident}</b>\nОтветьте на это сообщение. Решение придёт пользователю и закроет тикет.', prompt=True, html=True)
            with db():
                save(bot_id, uid, secrets.token_hex(5), {'step': 'admin_reply', 'ticket': ident, 'prompt': result['message_id']})
            return
        if action == 'quiet' and state in ('open', 'delivery_unknown'):
            send(token, uid, f'{premium(HELP_EMOJI)} <b>Закрыть #{ident} без сообщения пользователю?</b>',
                 [[button('Назад', 'a:' + ident), button('Закрыть', 'close:' + ident, style='danger')]], edit=edit, html=True)
            return
        changes = {'close': ('closed', ('open', 'delivery_unknown')), 'reopen': ('open', ('answered', 'resolved', 'closed'))}
        if action in changes and state in changes[action][1]:
            with db():
                db().execute('UPDATE telegram_support_tickets SET status=?,updated=? WHERE bot_id=? AND id=? AND status=?',
                             (changes[action][0], int(time.time()), bot_id, ident, state))
            ticket = operator_ticket(bot_id, uid, ident)
        operator_view(token, uid, ticket, edit)

    def callback(token, bot_id, query):
        data = query.get('data')
        if not isinstance(data, str) or not data.startswith('cs:'):
            return False
        message = query.get('message') or {}
        uid = private_sender({'chat': message.get('chat'), 'from': query.get('from')})
        if not uid or type(message.get('message_id')) is not int:
            return True
        try:
            bot_api(token, 'answerCallbackQuery', {'callback_query_id': query['id']})
        except Exception:
            app.logger.info('Support callback acknowledgment expired')
        action, *args = data[3:].split(':')
        edit = message['message_id']
        nonce, saved = draft(bot_id, uid)
        if action == 'menu':
            with db():
                save(bot_id, uid, secrets.token_hex(5), {})
            menu(token, uid, edit)
        elif action == 'inbox' and uid in (primary_admin_id, relayer_id()):
            category = args[0] if len(args) == 2 and args[0] in TICKET_FILTERS else 'all'
            value = args[-1] if args else ''
            page = int(value) if re.fullmatch(r'[0-9]{1,5}', value) else 0
            inbox(token, bot_id, uid, edit, page, category)
        elif action in ('a', 'resolve', 'quiet', 'close', 'reopen') and len(args) == 1:
            operator_action(token, bot_id, uid, args[0], action, edit)
        elif action == 'files' and len(args) == 1:
            ticket = operator_ticket(bot_id, uid, args[0])
            if ticket and ticket['attachments']:
                deliver_media(token, uid, message['message_id'], json.loads(ticket['attachments']))
        elif action == 't' and len(args) == 1 and args[0] in TOPICS:
            topic = args[0]
            nonce = secrets.token_hex(5)
            saved = {'topic': topic, 'items': support_operations(db(), uid, topic), 'step': 'choose'}
            with db():
                save(bot_id, uid, nonce, saved)
            if topic == 'other':
                select_operation(token, bot_id, uid, nonce, saved, None, edit)
            else:
                operation_page(token, uid, nonce, saved, 0, edit)
        elif action in ('p', 'o') and len(args) == 2 and nonce == args[0] and saved.get('step') == 'choose':
            value = args[1]
            if action == 'o' and value == 'none':
                select_operation(token, bot_id, uid, nonce, saved, None, edit)
            elif value.isascii() and value.isdigit():
                index = int(value)
                if action == 'p' and index * PAGE_SIZE < len(saved['items']):
                    operation_page(token, uid, nonce, saved, index, edit)
                elif action == 'o' and index < len(saved['items']):
                    select_operation(token, bot_id, uid, nonce, saved, saved['items'][index], edit)
        elif action == 'done' and args == [nonce] and saved.get('step') in ('feedback', 'info'):
            with db():
                save(bot_id, uid, nonce, {'step': 'closed'})
            send(token, uid, f'{premium(CHECK_EMOJI)} <b>Вопрос решён</b>', [button('К темам', 'menu')], edit=edit, html=True)
        elif action in ('operator', 'escalate') and args == [nonce] and saved.get('step') in ('feedback', 'info'):
            saved.update(step='compose', message_id=edit, attachments=[])
            with db():
                save(bot_id, uid, nonce, saved)
            composer(token, uid, nonce, saved)
        elif action == 'cancel' and args == [nonce] and saved.get('step') == 'compose':
            select_operation(token, bot_id, uid, nonce, saved, saved.get('operation'), edit)
        elif action == 'resume' and args == [nonce] and saved.get('step') == 'compose':
            previous = saved.get('message_id')
            saved['message_id'] = edit
            with db():
                save(bot_id, uid, nonce, saved)
            composer(token, uid, nonce, saved)
            if previous and previous != edit:
                delete_draft_message(token, uid, previous)
        elif action == 'send' and args == [nonce]:
            escalate(token, bot_id, uid, nonce, edit)
        return True

    def selection_text(saved):
        selected = saved.get('operation')
        if not selected:
            return f"<b>{escape(TOPICS[saved['topic']][0])}</b>"
        return f"{premium(operation_emoji(selected))} <b>Вы выбрали: {escape(selected['label'])}</b>"

    def select_operation(token, bot_id, uid, nonce, saved, selected, edit):
        saved = {'topic': saved['topic'], 'operation': selected, 'step': 'info'}
        with db():
            save(bot_id, uid, nonce, saved)
        send(token, uid, f'{selection_text(saved)}\n\n{premium(HELP_EMOJI)} {escape(feedback(saved))}',
             [button('Позвать оператора', 'operator:' + nonce, style='primary'),
              [button('Вопрос решён', 'done:' + nonce), button('К темам', 'menu')]], edit=edit, html=True)

    def composer(token, uid, nonce, saved, notice=''):
        comment = saved.get('comment') or ''
        media = saved.get('attachments') or []
        text = (f'{selection_text(saved)}\n\n<b>Обращение оператору</b>\n'
                'Напишите комментарий и при необходимости прикрепите фото, видео или файл. '
                'Сообщения будут собраны здесь и переданы оператору после нажатия «Отправить». '
                'Не присылайте пароли, коды входа или API-ключи.')
        if comment:
            text += '\n\n<b>Комментарий</b>\n' + escape(comment)
        if media:
            text += f'\n\nВложений: {len(media)} из {MAX_ATTACHMENTS}'
        if notice:
            text += '\n\n' + escape(notice)
        buttons = [button('Отмена', 'cancel:' + nonce, style='danger')]
        if comment or media:
            buttons.append(button('Отправить', 'send:' + nonce, style='success'))
        send(token, uid, text, [buttons], edit=saved['message_id'], html=True)

    def delete_draft_message(token, uid, message_id):
        if type(message_id) is int:
            try:
                bot_api(token, 'deleteMessage', {'chat_id': uid, 'message_id': message_id})
            except Exception:
                app.logger.info('Support draft item could not be removed from chat')

    def deliver_media(token, recipient, reply_to, attachments):
        for item in attachments:
            kind = item['kind']
            payload = {'chat_id': recipient, kind: item['file_id']}
            if reply_to:
                payload['reply_parameters'] = {'message_id': reply_to, 'allow_sending_without_reply': True}
            bot_api(token, MEDIA_METHODS[kind], payload)

    def escalate(token, bot_id, uid, nonce, edit):
        operator = relayer_id()
        if not operator:
            live_nonce, saved = draft(bot_id, uid)
            if live_nonce == nonce and saved.get('step') == 'compose':
                composer(token, uid, nonce, saved, 'Оператор сейчас недоступен. Черновик сохранён, повторите отправку позже.')
            return
        with db():
            db().execute('BEGIN IMMEDIATE')
            live_nonce, saved = draft(bot_id, uid)
            attachments = saved.get('attachments') or []
            if live_nonce != nonce or saved.get('step') != 'compose' or not (saved.get('comment') or attachments):
                return
            ident, now = secrets.token_hex(6), int(time.time())
            ticket = {'id': ident, 'topic': saved['topic'], 'operation': json.dumps(saved.get('operation')), 'comment': saved.get('comment') or 'Без комментария'}
            db().execute('''INSERT INTO telegram_support_tickets(id,bot_id,user_id,topic,operation,comment,status,created,updated)
                            VALUES(?,?,?,?,?,?,'open',?,?)''',
                         (ident, bot_id, uid, ticket['topic'], ticket['operation'], ticket['comment'], now, now))
            db().execute('INSERT INTO telegram_support_delivery(ticket_id,operator_id,attachments) VALUES(?,?,?)',
                         (ident, operator, json.dumps(attachments)))
            save(bot_id, uid, nonce, {'step': 'submitted'})

        def notify():
            try:
                buttons = [button('Открыть тикет', 'a:' + ident, style='primary', emoji=HELP_EMOJI)]
                if attachments:
                    buttons.append(button(f'Вложения ({len(attachments)})', 'files:' + ident))
                receipt = send(token, operator, f'{premium(HELP_EMOJI)} <b>Новый тикет</b>\n\n{escape(ticket_text(ticket))}', buttons, html=True)
                deliver_media(token, operator, receipt.get('message_id'), attachments)
            except Exception:
                app.logger.warning('Support ticket %s saved; operator notification or attachment delivery failed', ident)

        if app.config.get('TESTING'):
            notify()
        else:
            threading.Thread(target=notify, daemon=True, name='support-operator').start()
        send(token, uid, f'{premium(CHECK_EMOJI)} <b>Обращение #{ident} принято</b>\nОтвет оператора придёт в этот чат.', edit=edit, html=True)

    def admin_reply(token, bot_id, uid, nonce, saved, text):
        ticket = operator_ticket(bot_id, uid, saved['ticket'])
        if not ticket or ticket['status'] != 'open':
            send(token, uid, 'Это обращение уже обработано или недоступно.')
            return
        with db():
            changed = db().execute("UPDATE telegram_support_tickets SET status='sending',answer=?,updated=? "
                                   "WHERE bot_id=? AND id=? AND status='open'", (text, int(time.time()), bot_id, saved['ticket'])).rowcount
        if not changed:
            send(token, uid, 'Это обращение уже обработано.')
            return
        try:
            send(token, ticket['user_id'], f"{premium(CHECK_EMOJI)} <b>Решение по обращению #{saved['ticket']}</b>\n\n{escape(text)}", html=True)
        except Exception as error:
            # A timeout can mean the recipient already received the reply.
            status = 'delivery_unknown' if type(error).__name__ == 'TelegramUnsure' else 'open'
            with db():
                db().execute('UPDATE telegram_support_tickets SET status=? WHERE bot_id=? AND id=?', (status, bot_id, saved['ticket']))
            send(token, uid, 'Telegram не подтвердил доставку. Проверьте обращение перед повтором.' if status == 'delivery_unknown' else 'Ответ не доставлен. Обращение осталось открытым.')
            return
        with db():
            db().execute("UPDATE telegram_support_tickets SET status='resolved',updated=? WHERE bot_id=? AND id=?", (int(time.time()), bot_id, saved['ticket']))
            save(bot_id, uid, nonce, {'step': 'closed'})
        send(token, uid, f'{premium(CHECK_EMOJI)} <b>Решение отправлено. Тикет закрыт.</b>',
             [button('К тикетам', 'inbox')], html=True)

    def message(token, bot_id, update_id, incoming, username):
        uid = private_sender(incoming)
        text = str(incoming.get('text') or incoming.get('caption') or '').strip()
        if not uid:
            return False
        command = text.split(maxsplit=1)[0].lower() if text else ''
        nonce, saved = draft(bot_id, uid)
        is_support = command in ('/support', '/support@' + username)
        is_tickets = command in ('/tickets', '/tickets@' + username) and uid in (primary_admin_id, relayer_id())
        step = saved.get('step')
        if not (is_support or is_tickets) and (command.startswith('/') or step not in ('compose', 'admin_reply')):
            return False
        if step == 'admin_reply' and not (is_support or is_tickets):
            if not text or uid not in (relayer_id(), primary_admin_id) or (incoming.get('reply_to_message') or {}).get('message_id') != saved['prompt']:
                return False
        with db():
            claimed = db().execute('INSERT INTO telegram_start_updates VALUES(?,?,?) ON CONFLICT DO NOTHING',
                                   (bot_id, update_id, int(time.time()))).rowcount
        if not claimed:
            return True
        if is_tickets:
            inbox(token, bot_id, uid)
        elif is_support:
            buttons = [button('Поддержка', 'menu')]
            if step == 'compose':
                buttons.insert(0, button('Вернуться к черновику', 'resume:' + nonce))
            send(token, uid, f'{premium(HELP_EMOJI)} <b>Нужна помощь с Crafter?</b>\nНажмите кнопку ниже.', buttons, html=True)
        elif step == 'admin_reply':
            if len(text) > 1500:
                send(token, uid, 'Сократите сообщение до 1500 символов и отправьте его ещё раз.')
            else:
                admin_reply(token, bot_id, uid, nonce, saved, text)
        else:
            media = None
            for kind in MEDIA_METHODS:
                item = incoming.get(kind)
                if kind == 'photo' and isinstance(item, list) and item:
                    item = item[-1]
                if isinstance(item, dict) and isinstance(item.get('file_id'), str):
                    media = {'kind': kind, 'file_id': item['file_id']}
                    break
            if not (text or media):
                return True
            comment = '\n'.join(filter(None, [saved.get('comment'), text]))
            attachments = saved.get('attachments') or []
            if len(comment) > 1500 or (media and len(attachments) >= MAX_ATTACHMENTS):
                composer(token, uid, nonce, saved, f'Можно добавить до 1500 символов и {MAX_ATTACHMENTS} вложений.')
                return True
            saved.update(comment=comment, attachments=attachments + [media] if media else attachments)
            with db():
                save(bot_id, uid, nonce, saved)
            composer(token, uid, nonce, saved)
            delete_draft_message(token, uid, incoming.get('message_id'))
        return True

    return callback, message
