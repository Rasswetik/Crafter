"""Read unresolved purchase reservations without creating ledger entries."""

import json


def purchase_preview(gifts):
    keys = ('id', 'name', 'number', 'source_number', 'model', 'image', 'background', 'backdrop', 'telegram_url')
    return {gift_id: {key: gift[key] for key in keys if key in gift} for gift_id, gift in gifts.items()}


def pending_purchase_history(connection, user_id):
    rows = connection.execute("""
        SELECT 'thermos' AS market, o.id, o.created, o.status, o.response, i.gift_id, i.price
        FROM thermos_orders o JOIN thermos_order_items i ON i.order_id=o.id
        WHERE o.user_id=? AND o.status IN ('processing','review')
        UNION ALL
        SELECT 'portals', o.id, o.created, o.status, o.response, i.nft_id, i.price
        FROM portals_partner_orders o JOIN portals_partner_order_items i ON i.order_id=o.id
        WHERE o.user_id=? AND o.status IN ('processing','review')
        ORDER BY created DESC, id, gift_id LIMIT 100
    """, (user_id, user_id)).fetchall()
    previews = {row['gift_id']: json.loads(row['response']).get('preview', {}).get(row['gift_id']) for row in rows}
    missing = {gift_id for gift_id, gift in previews.items() if not gift}
    if missing:
        # Older orders kept only the lot IDs. Recover display metadata from the local catalogue cache.
        conditions = ' OR '.join('payload LIKE ?' for _ in missing)
        params = ['%"' + gift_id + '"%' for gift_id in missing]
        for row in connection.execute("SELECT payload FROM cache WHERE key LIKE 'public:market:%' AND (" +
                                      conditions + ') ORDER BY updated DESC LIMIT 100', params):
            for gift in json.loads(row['payload']).get('gifts', []):
                if gift.get('id') in missing:
                    gift_id = gift['id']
                    previews.update(purchase_preview({gift_id: gift}))
                    missing.remove(gift_id)
            if not missing:
                break

    items = []
    for row in rows:
        gift_id = row['gift_id']
        gift = previews[gift_id]
        if not gift:
            serial = gift_id.rsplit('_', 1)[-1] if '_' in gift_id else ''
            gift = {'id': gift_id, 'name': 'Подарок', 'number': serial if serial.isdecimal() else ''}
        price = row['price']
        items.append({
            'id': f"purchase:{row['market']}:{row['id']}:{gift_id}", 'kind': 'buy',
            'status': row['status'], 'created': row['created'],
            'data': {'gift': {**gift, 'price': price, 'price_unit': 'GRAM'}, 'price': price},
        })
    return items
