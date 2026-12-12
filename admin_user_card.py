"""Data of the player's card in the admin panel: the operations with their statistics, the whole inventory with its totals,
the access state and the latest grants. Read only; every path is under /api/admin/users/<id>/, so the «users» permission applies."""
import json
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from flask import abort, request

MSK = timezone(timedelta(hours=3))

# kind -> (group, title). Unknown kinds are shown in «other» under their own name, so nothing is hidden.
KINDS = {
    'deposit': ('money', 'Пополнение TON'), 'withdraw_request': ('money', 'Заявка на вывод TON'),
    'balance_adjustment': ('admin', 'Баланс изменён админом'), 'nft_withdraw_fee_refunded': ('money', 'Возврат комиссии за вывод'),
    'gift_received': ('gifts', 'Получен подарок'), 'gift_received_telegram': ('gifts', 'Подарок пришёл в Telegram'),
    'transfer': ('gifts', 'Передал подарок'), 'transfer_withdraw': ('gifts', 'Вывел другому человеку'),
    'transfer_withdraw_requested': ('gifts', 'Запрос: вывод другому человеку'), 'withdraw': ('gifts', 'Вывод подарка'),
    'withdrawing': ('gifts', 'Подарок выводится'), 'gift_withdraw_requested': ('gifts', 'Запрос на вывод подарка'),
    'gift_withdraw_failed': ('gifts', 'Вывод не выполнен'), 'stake_deposit': ('gifts', 'Положил в стейкинг'),
    'stake_withdraw': ('gifts', 'Забрал из стейкинга'), 'stake_reward': ('gifts', 'Награда стейкинга'),
    'buy': ('market', 'Покупка'), 'sale': ('market', 'Продажа'), 'sell': ('market', 'Выставил на продажу'), 'unlist': ('market', 'Снял с продажи'),
    'listing_price': ('market', 'Изменил цену'), 'market_test_buy': ('market', 'Тестовая покупка'), 'partner_buy': ('market', 'Покупка через API'),
    'partner_transfer': ('market', 'Передача через API'), 'partner_nft_withdraw': ('market', 'Вывод через API'),
    'offer_created': ('market', 'Создал оффер'), 'offer_received': ('market', 'Получил оффер'), 'offer_cancelled': ('market', 'Оффер отменён'),
    'auction_created': ('market', 'Создал аукцион'), 'auction_unsold': ('market', 'Аукцион без продажи'), 'auction_bid': ('market', 'Ставка на аукционе'),
    'pack_open': ('games', 'Открыл пак'), 'upgrade': ('games', 'Апгрейд'), 'craft': ('games', 'Крафт'), 'arena_stake': ('games', 'Ставка на арене'),
    'arena_result': ('games', 'Итог арены'), 'escape': ('games', 'Побег'), 'chain_claim': ('games', 'Награда цепочки'),
    'shop_item_buy': ('rewards', 'Покупка в магазине'), 'shop_exchange': ('rewards', 'Обмен в магазине'), 'pass_plus_buy': ('rewards', 'Купил Pass+'),
    'pass_level_buy': ('rewards', 'Купил уровень пропуска'), 'advent_open': ('rewards', 'Адвент'), 'freebie_claim': ('rewards', 'Бесплатная награда'),
    'community_claim': ('rewards', 'Награда сообщества'), 'promo_redeem': ('rewards', 'Промокод'),
    'gift_granted': ('admin', 'Админ выдал подарок'), 'pack_granted': ('admin', 'Админ выдал паки'), 'gift_removed': ('admin', 'Админ удалил подарок'),
    'new_year_grant': ('admin', 'Админ изменил шары'),
}
SIGNED = ('deposit', 'balance_adjustment', 'nft_withdraw_fee_refunded', 'pack_open')      # the amount of these is a change of the balance


def number(value):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return result if result.is_finite() else None


def text(value):
    return format(value.quantize(Decimal('0.01')), 'f') if value is not None else None


def describe(kind, data):
    """One history row as the admin reads it: what, which gift, how much."""
    group, title = KINDS.get(kind, ('other', kind))
    gift = data.get('gift') if isinstance(data.get('gift'), dict) else None
    gifts = data.get('gifts') if isinstance(data.get('gifts'), list) else []
    if gift is None:
        gift = next((x for x in gifts if isinstance(x, dict)), None)
    parts, image = [], ''
    if gift:
        parts.append(str(gift.get('name') or 'Подарок') + (' #' + str(gift['number']) if gift.get('number') else ''))
        image = str(gift.get('image') or '')
        if len(gifts) > 1:
            parts.append('и ещё %d' % (len(gifts) - 1))
    if kind == 'pack_open':
        cards = [str(c.get('title') or '') for c in data.get('cards') or [] if isinstance(c, dict)]
        parts.append(str(data.get('pack') or '') + (': ' + ', '.join(cards[:3]) if cards else ''))
    if kind == 'pack_granted':
        parts.append('%s × %s' % (data.get('title') or data.get('pack_id'), data.get('count')))
    if kind == 'new_year_grant':
        delta = (data.get('delta') or {}).get('balls')
        if delta is not None:
            parts.append('%+d шаров' % int(delta))
    if kind == 'shop_item_buy' and data.get('price_balls') is not None:
        parts.append('%s шаров' % data['price_balls'])
    if kind == 'upgrade' and data.get('chance') is not None:
        parts.append(('успех' if data.get('success') else 'неудача') + ' · шанс %s%%' % data['chance'])
    recipient = data.get('recipient')
    if isinstance(recipient, dict) and recipient.get('username'):
        parts.append('→ @' + str(recipient['username']))
    amount, signed = None, False
    for key in ('gram', 'credited', 'fee_gram', 'price'):
        amount = number(data.get(key))
        if amount is not None:
            signed = kind in SIGNED and key != 'price'
            break
    return {'group': group, 'title': title, 'detail': ' '.join(p for p in parts if p).strip(), 'image': image,
            'amount': text(amount) if amount else None, 'signed': signed, 'balance_after': text(number(data.get('balance_after')))}


def install_admin_user_card(app, db, auth):
    def player(uid):
        if not db().execute('SELECT 1 FROM users WHERE id=?', (uid,)).fetchone():
            abort(404, description='Пользователь не найден')

    def rows_of(uid, since, limit):
        rows = db().execute('SELECT kind,payload,created FROM history WHERE user_id=? AND created>=? ORDER BY created DESC LIMIT ?',
                            (uid, since, limit)).fetchall()
        out = []
        for row in rows:
            try:
                data = json.loads(row['payload'])
            except (ValueError, TypeError):
                data = {}
            out.append({**describe(row['kind'], data if isinstance(data, dict) else {}), 'kind': row['kind'], 'created': int(row['created'])})
        return out

    @app.get('/api/admin/users/<int:uid>/operations')
    @auth(admin=True)
    def admin_user_operations(uid):
        player(uid)
        try:
            days = int(request.args.get('days', 30))
        except (ValueError, TypeError):
            abort(400, description='days — целое число')
        days = max(0, min(days, 3650))
        today = datetime.now(MSK).date()
        since = 0 if not days else int(datetime.combine(today - timedelta(days=days - 1), datetime.min.time(), MSK).timestamp())
        items = rows_of(uid, since, 3001)
        truncated, items = len(items) > 3000, items[:3000]
        by_day = {}
        for item in items:
            day = datetime.fromtimestamp(item['created'], MSK).date()
            bucket = by_day.setdefault(day, {'count': 0, 'balance': None})
            bucket['count'] += 1
            if bucket['balance'] is None and item['balance_after'] is not None:
                bucket['balance'] = item['balance_after']                    # rows come newest first: the balance at the end of the day
        first = min(by_day) if by_day else today
        if days:
            first = today - timedelta(days=days - 1)
        first = max(first, today - timedelta(days=364))
        series, day = [], first
        while day <= today:
            bucket = by_day.get(day, {'count': 0, 'balance': None})
            series.append({'date': day.isoformat(), 'count': bucket['count'], 'balance': bucket['balance']})
            day += timedelta(days=1)
        deposits = sum((Decimal(x['amount']) for x in items if x['kind'] == 'deposit' and x['amount']), Decimal(0))
        return {'items': items, 'series': series, 'truncated': truncated, 'days': days,
                'totals': {'count': len(items), 'deposits': text(deposits),
                           'gifts_out': sum(1 for x in items if x['kind'] in ('withdraw', 'transfer_withdraw')),
                           'packs': sum(1 for x in items if x['kind'] == 'pack_open')}}

    @app.get('/api/admin/users/<int:uid>/stock')
    @auth(admin=True)
    def admin_user_stock(uid):
        """The whole inventory (up to 3000 items) with what each gift is worth in the records of Crafter."""
        player(uid)
        ctx = app.extensions.get('crafter_pack_ctx') or {}
        rate = number(ctx['gram_per_ton']()) if 'gram_per_ton' in ctx else Decimal(1)
        rows = db().execute('SELECT nft_id,payload,status FROM inventory WHERE user_id=? ORDER BY nft_id LIMIT 3001', (uid,)).fetchall()
        floors, canon = {}, ctx.get('canonical_name') or (lambda name: str(name).lower())
        try:
            for c in ctx['public_catalog']():                  # a deposited gift has no price of its own: the floor of its collection
                floor = number(c.get('floor_price'))
                if floor:
                    floors[canon(c.get('name', ''))] = floor * (rate or Decimal(1)) if c.get('price_unit') == 'TON' else floor
        except Exception:
            app.logger.warning('Admin card: collection floors are not available')
        gifts = []
        for row in rows[:3000]:
            try:
                gift = json.loads(row['payload'])
            except (ValueError, TypeError):
                gift = {}
            value, unit = number(gift.get('price')), gift.get('price_unit')
            if not value:
                value, unit = number(gift.get('floor_price')), gift.get('floor_unit') or gift.get('price_unit')
            if value and unit == 'TON':
                value *= rate or Decimal(1)
            kind = 'pack' if gift.get('pack_item') else 'star' if gift.get('star_gift') else 'nft'
            if not value and kind == 'nft':
                value = floors.get(canon(gift.get('name', '')))
            gifts.append({'id': row['nft_id'], 'status': row['status'], 'kind': kind, 'number': gift.get('number'),
                          'name': str((gift.get('model') if kind == 'pack' else gift.get('name')) or 'Подарок'),
                          'model': str(gift.get('model') or '') if kind != 'pack' else '', 'backdrop': str(gift.get('backdrop') or ''),
                          'image': str(gift.get('image') or ''), 'value': text(value) if value and kind != 'pack' else None,
                          'link': str(gift.get('telegram_url') or '')})
        return {'gifts': gifts, 'truncated': len(rows) > 3000}

    @app.get('/api/admin/users/<int:uid>/card')
    @auth(admin=True)
    def admin_user_card(uid):
        player(uid)
        ban = db().execute('SELECT b.reason,b.created,b.actor,u.username FROM user_bans b LEFT JOIN users u ON u.id=b.actor WHERE b.user_id=?', (uid,)).fetchone()
        grants = [x for x in rows_of(uid, int(time.time()) - 90 * 86400, 1500) if x['group'] == 'admin'][:8]
        return {'ban': dict(ban) if ban else None, 'grants': grants}
