"""Manual queue for Telegram NFT withdrawals.

This module intentionally never claims to transfer a Telegram NFT itself.
Only authenticated administrators may mark a request fulfilled after verifying
that the *exact* gift was transferred out of the custody account.
"""
import json
import re
import time
from decimal import Decimal

from flask import abort, g, request

FEE_GRAM = Decimal('0.55')
FEE_TEXT = '0,55 GRAM'
RELAYER_STARS_SHORTAGE = 'У релеера не хватает звёзд для передачи'
_TELEGRAM_NFT = re.compile(r'^https://(?:t\.me|telegram\.me)/nft/[a-z0-9]+-[1-9][0-9]*$', re.I)


def install_gift_withdrawals(app, db, auth, record, audit):
    with app.app_context():
        db().executescript("""
            CREATE TABLE IF NOT EXISTS gift_withdrawals (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                gift_id TEXT NOT NULL,
                payload TEXT NOT NULL,
                status TEXT NOT NULL,
                created INTEGER NOT NULL,
                updated INTEGER NOT NULL,
                note TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS nft_withdraw_fee_receipts(
                id TEXT PRIMARY KEY, user_id BIGINT NOT NULL, amount TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'charged'
            );
            CREATE INDEX IF NOT EXISTS gift_withdrawals_pending
                ON gift_withdrawals(status,created);
            CREATE INDEX IF NOT EXISTS gift_withdrawals_user
                ON gift_withdrawals(user_id,created);
        """)


    def debit_fee(uid,operation_id,receipt_user=None):
        """Takes the fee from `uid`. The receipt belongs to `receipt_user` (default: the same account): a failed withdrawal refunds it to that account."""
        receipt_user=uid if receipt_user is None else receipt_user
        row=db().execute('SELECT balance FROM demo_accounts WHERE user_id=?',(uid,)).fetchone()
        current=Decimal(str(row['balance'])) if row else Decimal('0')
        if current < FEE_GRAM:
            abort(409,description='Для вывода необходимо '+FEE_TEXT+' на балансе Crafter' if receipt_user==uid
                  else 'Для оплаты вывода получателю необходимо '+FEE_TEXT+' на балансе Crafter')
        after=current-FEE_GRAM
        db().execute('INSERT INTO demo_accounts(user_id,balance) VALUES(?,?) '
                     'ON CONFLICT(user_id) DO UPDATE SET balance=excluded.balance',
                     (uid,str(after)))
        db().execute('INSERT INTO nft_withdraw_fee_receipts(id,user_id,amount,status) '
                     'VALUES(?,?,?,?)',(operation_id,receipt_user,str(FEE_GRAM),'charged'))
        return after

    def refund_fee(uid,operation_id):
        receipt=db().execute('SELECT amount,status FROM nft_withdraw_fee_receipts '
                             'WHERE id=? AND user_id=?',(operation_id,uid)).fetchone()
        if not receipt or receipt['status']!='charged':
            return False
        row=db().execute('SELECT balance FROM demo_accounts WHERE user_id=?',(uid,)).fetchone()
        previous=Decimal(str(row['balance'])) if row else Decimal('0')
        db().execute('UPDATE demo_accounts SET balance=? WHERE user_id=?',
                     (str(previous+Decimal(receipt['amount'])),uid))
        db().execute('UPDATE nft_withdraw_fee_receipts SET status=? WHERE id=?',
                     ('refunded',operation_id))
        return True

    def withdrawal_problem(gift,allow_partner=False):
        """Why this gift cannot be withdrawn (text for the player), or '' when it can."""
        if gift.get('catalog_only') or gift.get('test_only') or gift.get('pack_item'):
            return 'Тестовый NFT нельзя вывести'
        relayer=(gift.get('origin')=='telegram-deposit' and
                 _TELEGRAM_NFT.fullmatch(str(gift.get('telegram_url') or '')))
        fallback=(allow_partner and gift.get('origin')=='portals-partner')
        bought=(gift.get('origin')=='thermos')      # bought on Thermos: delivered to the relayer
        if not relayer and not fallback and not bought:
            return 'Нужен подтверждённый подарок Relayer или Portals'
        return ''

    def can_withdraw(uid,gift_id):
        row=db().execute('SELECT payload,status FROM inventory WHERE user_id=? AND nft_id=?',(uid,gift_id)).fetchone()
        if not row or row['status']!='unlisted':
            return 'Подарок недоступен для вывода'
        return withdrawal_problem(json.loads(row['payload']))

    # Used by partner-withdrawal fallback. It only queues verified inventory gifts
    # after a custody lookup, and shares the same transaction/idempotency guard.
    # payer: whose balance pays the fee (default: the owner). username: the Telegram name of the owner when the caller is someone else.
    def queue_manual(uid,gift_id,rid,allow_partner=False,reason='',payer=None,username=None,receiver_id=None,receiver_username=None):
        # receiver_id: the Telegram account that the relayer sends the gift to (default: the owner). The gift leaves the inventory of `uid`, who pays the fee.
        payer=uid if payer is None else payer
        wid='gw-'+str(uid)+'-'+rid
        auto_now=bool(app.extensions.get('crafter_auto_nft_enabled') and app.extensions['crafter_auto_nft_enabled']())
        with db():
            db().execute('BEGIN IMMEDIATE')
            old=db().execute('SELECT gift_id,status,payload FROM gift_withdrawals '
                             'WHERE id=? AND user_id=?',(wid,uid)).fetchone()
            if old:
                if old['gift_id']!=gift_id:
                    abort(409,description='Этот номер заявки уже использован')
                return {'id':wid,'status':old['status'],'mode':'auto' if auto_now else 'manual','fee_gram':str(FEE_GRAM),
                        'balance':json.loads(old['payload']).get('balance_after')}
            row=db().execute('SELECT payload,status FROM inventory WHERE user_id=? AND nft_id=?',
                             (uid,gift_id)).fetchone()
            if not row or row['status']!='unlisted':
                abort(409,description='Подарок недоступен для вывода')
            gift=json.loads(row['payload'])
            problem=withdrawal_problem(gift,allow_partner)
            if problem:
                abort(409,description=problem)
            after=debit_fee(payer,wid,uid)
            now=int(time.time())
            payload={'gift':gift,'receiver_user_id':uid if receiver_id is None else receiver_id,
                     'receiver_username':(receiver_username if receiver_username is not None else
                                          ((g.user.get('username') or '') if username is None else username)),
                     'fee_gram':str(FEE_GRAM),'balance_after':str(after),
                     'custody_check':reason or 'relayer-account'}
            if payer!=uid:
                payload['paid_by']=payer
            if receiver_id is not None and receiver_id!=uid:
                payload['to_other']=True                    # sent to somebody else's account: the owner is not told «sent to you»
                payload['recipient']={'id':receiver_id,'username':payload['receiver_username']}
            db().execute('INSERT INTO gift_withdrawals VALUES(?,?,?,?,?,?,?,?)',
                         (wid,uid,gift_id,json.dumps(payload,ensure_ascii=False),
                          'queued',now,now,reason[:500]))
            db().execute("UPDATE inventory SET status='withdrawing' "
                         "WHERE user_id=? AND nft_id=? AND status='unlisted'",(uid,gift_id))
            # history: «Отправка подарка в Telegram @…» when it goes to somebody else, otherwise the ordinary withdrawal request
            record('transfer_withdraw_requested' if payload.get('to_other') else 'gift_withdraw_requested',payload)
        return {'id':wid,'status':'queued','mode':'auto' if auto_now else 'manual','fee_gram':str(FEE_GRAM),
                'balance':str(after)}

    app.extensions['crafter_nft_queue_manual']=queue_manual
    app.extensions['crafter_nft_can_withdraw']=can_withdraw
    app.extensions['crafter_nft_debit_fee']=debit_fee
    app.extensions['crafter_nft_refund_fee']=refund_fee
    app.extensions['crafter_nft_withdrawal_problem']=withdrawal_problem
    app.extensions['crafter_nft_fee']=lambda: FEE_GRAM


    @app.post('/api/gifts/withdraw')
    @auth()
    def request_gift_withdrawal():
        data=request.get_json(silent=True)
        if not isinstance(data,dict):
            abort(400)
        gift_id,rid=data.get('gift_id'),data.get('request_id')
        if not isinstance(gift_id,str) or not 1<=len(gift_id)<=200:
            abort(400,description='Некорректный подарок')
        if not isinstance(rid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',rid):
            abort(400,description='Некорректный номер заявки')
        if app.config['DEMO_MODE']:
            abort(409,description='Вывод демоподарков недоступен')
        receiver_id,receiver_username=None,None
        if request.environ.get('crafter.internal_user') and data.get('receiver_id') is not None:     # only the Partner API may name another receiver
            receiver_id,receiver_username=data.get('receiver_id'),str(data.get('receiver_username') or '')
            if type(receiver_id) is not int or not 0<receiver_id<2**63 or not re.fullmatch(r'[A-Za-z0-9_]{0,32}',receiver_username):
                abort(400,description='Некорректный получатель')
        return queue_manual(g.user['id'],gift_id,rid,receiver_id=receiver_id,receiver_username=receiver_username)

    @app.post('/api/gifts/withdraw-paid')
    @auth()
    def paid_gift_withdrawal():
        """Only the Partner API calls this (it marks its internal requests): the gift has just been transferred to the receiver, and the sender pays
        the fee of withdrawing it to the receiver's Telegram. A failed withdrawal returns the gift to the receiver's inventory and the fee to the receiver."""
        if not request.environ.get('crafter.internal_user'):
            abort(404)
        data=request.get_json(silent=True)
        if not isinstance(data,dict):
            abort(400)
        gift_id,recipient,username,rid=(data.get(k) for k in ('gift_id','recipient_id','username','request_id'))
        if (not isinstance(gift_id,str) or not 1<=len(gift_id)<=200 or type(recipient) is not int or recipient==g.user['id'] or
                not isinstance(username,str) or not isinstance(rid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',rid)):
            abort(400,description='Некорректный запрос')
        if app.config['DEMO_MODE']:
            abort(409,description='Вывод демоподарков недоступен')
        return queue_manual(recipient,gift_id,rid,False,'paid-by-sender',payer=g.user['id'],username=username)

    STAGES = {
        'portal_withdraw': 'Запрос на вывод с Portals', 'portal_sending': 'Запрос на вывод с Portals',
        'portal_wait': 'Ждём, пока Portals переведёт подарок на релейер',
        'relay_wait': 'Ждём подарок на релейере', 'thermos_assign': 'Передаём подарок в ваш Thermos', 'thermos_withdraw': 'Выводим подарок из Thermos', 'withdraw_sending': 'Выводим подарок из Thermos', 'assign_sending': 'Передаём подарок в ваш Thermos', 'transfer': 'Готов к отправке игроку',
        'transfer_sending': 'Отправка игроку в Telegram', 'review': 'Нужна ручная проверка', 'done': 'Выполнено', 'failed': 'Не выполнено',
    }

    def auto_state(wid):
        try:
            row = db().execute('SELECT stage,note,retry_at FROM auto_nft_jobs WHERE withdrawal_id=?', (wid,)).fetchone()
        except Exception:
            return None
        if not row:
            return None
        return {'stage': row['stage'], 'stage_label': STAGES.get(row['stage'], row['stage']), 'note': row['note'], 'retry_at': row['retry_at']}

    @app.get('/api/gifts/withdrawals')
    @auth()
    def my_withdrawals():
        # The player's own withdrawal requests (NFT and ordinary gifts) with a clear status and reason.
        uid = g.user['id']
        auto_on = bool(app.extensions.get('crafter_auto_nft_enabled') and app.extensions['crafter_auto_nft_enabled']())
        out = []
        for row in db().execute('SELECT id,gift_id,payload,status,note,created,updated FROM gift_withdrawals WHERE user_id=? ORDER BY created DESC LIMIT 30', (uid,)):
            entry = json.loads(row['payload'])
            gift = entry.get('gift', {})
            auto = auto_state(row['id'])
            if row['status'] == 'queued':
                if auto and auto['stage'] == 'review':
                    text = 'Заявка передана администратору на проверку'
                elif auto and auto['stage'] == 'transfer' and int(auto.get('retry_at') or 0) > time.time():
                    # Telegram does not let the relayer send the gift yet: the player sees when it will go out
                    left = max(1, (int(auto['retry_at']) - int(time.time()) + 59) // 60)
                    text = ('Подарок на релейере. Telegram разрешит передачу через ' +
                            (str(left) + ' мин' if left < 120 else str(round(left / 60)) + ' ч') + ', затем он уйдёт автоматически')
                elif auto:
                    text = auto['stage_label']
                else:
                    text = 'Заявка принята и ждёт автоматической обработки' if auto_on else 'Заявка принята и ждёт обработки администратором'
            else:
                sent_to = ('Подарок отправлен в Telegram @' + entry['receiver_username']) if entry.get('to_other') and entry.get('receiver_username') else 'Подарок отправлен вам в Telegram'
                text = {'confirmed': ('Подарок передан в ваш Thermos: откройте бота @thermos → «Мои подарки» и выведите его в Telegram' if str(row['note']).startswith('thermos-assign') else sent_to), 'failed': 'Вывод не выполнен, подарок возвращён в инвентарь'}.get(row['status'], row['status'])
            busy = bool(auto and auto['stage'] in ('portal_sending', 'transfer_sending'))
            out.append({'id': row['id'], 'kind': 'nft', 'gift_id': row['gift_id'], 'name': gift.get('name'), 'number': gift.get('number'),
                        'can_cancel': row['status'] == 'queued' and not busy,
                        'status': row['status'], 'text': text,
                        'reason': row['note'] if row['status'] == 'failed' else '', 'created': row['created'], 'updated': row['updated']})
        star = app.extensions.get('crafter_star_withdrawals')
        if star:
            out += star(uid)
        out.sort(key=lambda item: -int(item['created']))
        return {'items': out[:30]}

    @app.get('/api/admin/withdrawals')
    @app.get('/api/admin/withdrawals/nft')
    @app.get('/api/admin/withdrawals/ton')
    @auth(admin=True)
    def admin_withdrawals():
        ton = []
        for row in db().execute("""SELECT t.id,t.user_id,t.payload,t.status,t.created,t.tx,
                u.name,u.username FROM ton_withdrawals t
                LEFT JOIN users u ON u.id=t.user_id
                ORDER BY t.created DESC,t.id DESC LIMIT 150"""):
            entry = json.loads(row['payload'])
            ton.append({'id': row['id'], 'user_id': row['user_id'],
                        'name': row['name'], 'username': row['username'],
                        'status': row['status'], 'created': row['created'],
                        'tx': row['tx'], 'gram': entry.get('gram'),
                        'ton': entry.get('ton'), 'network': entry.get('network'),
                        'receiver': entry.get('receiver'), 'sender': entry.get('sender')})
        gifts = []
        for row in db().execute("""SELECT w.id,w.user_id,w.gift_id,w.payload,w.status,w.created,
                w.note,u.name,u.username FROM gift_withdrawals w
                LEFT JOIN users u ON u.id=w.user_id
                ORDER BY w.created DESC,w.id DESC LIMIT 150"""):
            entry = json.loads(row['payload'])
            gifts.append({'id': row['id'], 'user_id': row['user_id'],
                          'name': row['name'], 'username': row['username'],
                          'status': row['status'], 'created': row['created'],
                          'note': row['note'],
                          'mode':'manual', 'fee_gram':entry.get('fee_gram','0'),
                          'auto': auto_state(row['id']),
                          'gift': entry.get('gift', {}),
                          'receiver_user_id': entry.get('receiver_user_id'),
                          'receiver_username': entry.get('receiver_username')})
        if request.path.endswith('/nft'):
            return {'ton': [], 'gifts': gifts}
        if request.path.endswith('/ton'):
            return {'ton': ton, 'gifts': []}
        return {'ton': ton, 'gifts': gifts}

    def finalize_withdrawal(wid, decision, note):
        """Shared by the admin resolve endpoint and the automatic relayer pipeline."""
        refunded = False
        with db():
            db().execute('BEGIN IMMEDIATE')
            row = db().execute('SELECT * FROM gift_withdrawals WHERE id=?', (wid,)).fetchone()
            if not row:
                abort(404, description='Заявка не найдена')
            if row['status'] != 'queued':
                abort(409, description='Заявка уже обработана')
            data = json.loads(row['payload'])
            owner = row['user_id']
            gift = data['gift']
            owned = db().execute('SELECT status FROM inventory WHERE user_id=? AND nft_id=?',
                                 (owner, row['gift_id'])).fetchone()
            if not owned or owned['status'] != 'withdrawing':
                abort(409, description='Статус подарка изменился. Требуется ручная проверка.')
            to_other = bool(data.get('to_other'))
            receiver_id = data.get('receiver_user_id')
            recipient = {'id': receiver_id, 'username': data.get('receiver_username') or ''} if to_other else None
            sender_row = db().execute('SELECT name,username FROM users WHERE id=?', (owner,)).fetchone()
            sender = {'name': (sender_row['name'] if sender_row else '') or '', 'username': (sender_row['username'] if sender_row else '') or ''}
            if decision == 'confirmed':
                db().execute("DELETE FROM inventory WHERE user_id=? AND nft_id=? AND status='withdrawing'",
                             (owner, row['gift_id']))
                if to_other:
                    # the sender: «Подарок отправлен в Telegram» to whom; the receiver (when they use Crafter): «Подарок получен в Telegram» from whom
                    record('transfer_withdraw', {'gift': gift, 'recipient': recipient, 'receiver_user_id': receiver_id,
                                                 'receiver_username': recipient['username'], 'confirmation': note}, uid=owner)
                    if db().execute('SELECT 1 FROM users WHERE id=?', (receiver_id,)).fetchone():
                        record('gift_received_telegram', {'gift': gift, 'sender': sender, 'confirmation': note}, uid=receiver_id)
                else:
                    record('withdraw', {'gift': gift, 'receiver_user_id': data['receiver_user_id'],
                                        'confirmation': note}, uid=owner)
            else:
                db().execute("UPDATE inventory SET status='unlisted' WHERE user_id=? AND nft_id=? AND status='withdrawing'",
                             (owner, row['gift_id']))
                refunded = refund_fee(owner,wid)
                if refunded:
                    record('nft_withdraw_fee_refunded',{'withdrawal_id':wid,'amount':data.get('fee_gram') or str(FEE_GRAM)},uid=owner)
                failed = {'gift': gift, 'reason': note}
                if recipient:
                    failed['recipient'] = recipient
                record('gift_withdraw_failed', failed, uid=owner)
            db().execute('UPDATE gift_withdrawals SET status=?,updated=?,note=? WHERE id=?',
                         (decision, int(time.time()), note, wid))
        audit('NFT withdrawal ' + wid + ' marked ' + decision)      # outside the transaction: audit() commits, which PostgreSQL forbids inside it
        tell = app.extensions.get('crafter_notify_withdrawal')
        if tell and to_other and decision == 'confirmed':
            # both sides learn about it: the sender gets the receipt, the receiver is told who sent the gift
            tell(owner, gift, True, '', 'sent_to_other', recipient['username'])
            if receiver_id:
                tell(receiver_id, gift, True, '', 'received', sender['username'])
        elif tell:
            via = 'thermos' if str(note).startswith('thermos-assign') else ''
            if decision == 'failed' and note == RELAYER_STARS_SHORTAGE:
                via = 'relayer-stars-refunded' if refunded else 'relayer-stars'
                gift = {**gift, 'id': row['gift_id']}
            tell(owner, gift, decision == 'confirmed', '' if decision == 'confirmed' else note, via)

    app.extensions['crafter_gift_withdrawal_finalize'] = finalize_withdrawal

    @app.post('/api/gifts/withdrawals/<wid>/cancel')
    @auth()
    def cancel_my_withdrawal(wid):
        """The player takes the request back: the gift returns to the inventory and the fee is refunded.
        Not possible while the gift is being sent (the result of that step is not known yet)."""
        uid = g.user['id']
        row = db().execute('SELECT status FROM gift_withdrawals WHERE id=? AND user_id=?', (wid, uid)).fetchone()
        if not row:
            abort(404, description='Заявка не найдена')
        if row['status'] != 'queued':
            abort(409, description='Заявка уже обработана')
        auto = auto_state(wid)
        if auto and auto['stage'] in ('portal_sending', 'transfer_sending'):
            abort(409, description='Подарок уже отправляется — отменить нельзя. Дождитесь результата.')
        finalize_withdrawal(wid, 'failed', 'Вы отменили вывод')
        try:
            with db():
                db().execute("UPDATE auto_nft_jobs SET stage='failed',note=? WHERE withdrawal_id=?", ('Отменено игроком', wid))
        except Exception:
            pass
        return {'status': 'cancelled'}

    @app.post('/api/admin/withdrawals/gift/<wid>/resolve')
    @auth(admin=True)
    def resolve_gift_withdrawal(wid):
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or data.get('decision') not in ('confirmed', 'failed'):
            abort(400)
        note = str(data.get('note') or '').strip()
        if len(note) > 500:
            abort(400, description='Комментарий слишком длинный')
        decision = data['decision']
        if decision == 'failed' and len(note) < 3:
            abort(400, description='Укажите причину возврата: её увидит игрок')
        if decision == 'confirmed' and len(note) < 8:
            abort(400, description='Укажите ссылку на перевод NFT или идентификатор подтверждения (не менее 8 символов)')
        finalize_withdrawal(wid, decision, note)
        return {'status': decision}
