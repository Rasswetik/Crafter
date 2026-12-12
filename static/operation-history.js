const operationGroups = {
    balance: {label:'Баланс', kinds:{
        deposit:'Пополнение', withdraw_funds:'Вывод средств', withdraw_request:'Заявка на вывод средств', balance_adjustment:'Корректировка баланса',
        nft_withdraw_fee:'Комиссия за вывод NFT', nft_withdraw_fee_refunded:'Возврат комиссии за вывод NFT', referral_withdraw:'Вывод реферальной награды',
    }},
    gifts: {label:'Подарки', kinds:{
        buy:'Покупка подарка', sale:'Продажа подарка', sell:'Выставление подарка на продажу', edit:'Изменение цены подарка',
        listing_price:'Изменение цены подарка', unlist:'Снятие подарка с продажи', gift_granted:'Добавление подарка',
        gift_received:'Получение подарка', gift_removed:'Удаление подарка', gift_taken_over:'Перенос подарка из инвентаря',
        transfer:'Отправка подарка', withdraw:'Подарок выведен', gift_withdraw_requested:'Заявка на вывод подарка',
        transfer_withdraw_requested:'Отправка подарка в Telegram', transfer_withdraw:'Подарок отправлен в Telegram',
        gift_received_telegram:'Подарок получен в Telegram',
        gift_withdraw_failed:'Вывод подарка не выполнен', star_gift_sold:'Продажа подарка Telegram',
        star_gift_withdraw_requested:'Заявка на вывод подарка Telegram', star_gift_withdraw:'Подарок выведен в Telegram',
        star_gift_withdraw_failed:'Вывод подарка Telegram не выполнен', market_test_buy:'Тестовая покупка подарка', market_test_sale:'Тестовая продажа подарка',
        partner_buy:'Покупка через интеграцию', partner_transfer:'Передача через интеграцию', partner_nft_withdraw:'Вывод NFT через интеграцию',
        partner_transfer_withdraw:'Передача и вывод NFT через интеграцию', partner_buy_withdraw:'Покупка и вывод NFT через интеграцию',
    }},
    offers: {label:'Офферы', kinds:{offer_received:'Получение оффера', offer_created:'Создание оффера', offer_cancelled:'Отмена оффера',
        offer_withdrawn:'Отзыв оффера', offer_accepted:'Принятие оффера'}},
    auctions: {label:'Аукционы', kinds:{auction_created:'Создание аукциона', auction_bid:'Ставка на аукционе', auction_outbid:'Возврат перебитой ставки',
        auction_cancelled:'Отмена аукциона', auction_unsold:'Аукцион завершён без продажи'}},
    activities: {label:'Игры и награды', kinds:{
        craft:'Крафт', upgrade:'Апгрейд', escape:'Игра Escape', arena_stake:'Ставка в Arena', arena_refund:'Возврат ставки в Arena',
        arena_result:'Результат Arena', arena_bot_fund:'Перевод в банке бота Arena', arena_bot_grant:'Стартовый баланс бота Arena',
        arena_bot_inventory:'Перенос подарков бота Arena', arena_bot_prize:'Приз бота Arena', event_award_paid:'Покупка приза лидерборда',
        stake_deposit:'Подарки в стейкинге', stake_withdraw:'Возврат подарка из стейкинга', stake_reward:'Начисление за стейкинг',
        stake_claim:'Получение награды стейкинга', advent_open:'Открытие окна адвента', chain_claim:'Награда цепочки заданий',
        community_claim:'Награда сообщества', freebie_claim:'Получение бесплатной награды', new_year_buy:'Новогодняя покупка',
        new_year_grant:'Начисление ёлочных шаров', pack_buy:'Покупка пака', pack_sell:'Продажа пака', pack_open:'Открытие пака',
        pass_level_buy:'Покупка уровня пропуска', pass_plus_buy:'Покупка пропуска Plus', promo_redeem:'Активация промокода',
        shop_exchange:'Обмен в магазине', shop_item_buy:'Покупка в магазине',
    }},
};

const operationNames = Object.assign({}, ...Object.values(operationGroups).map(group => group.kinds));
const operationStatuses = {
    pending:'Ожидает подтверждения', processing:'В процессе', review:'На проверке', queued:'В очереди',
    confirmed:'Подтверждено', complete:'Завершено', completed:'Завершено', success:'Завершено',
    failed:'Не выполнено', rejected:'Отклонено', cancelled:'Отменено', canceled:'Отменено', refunded:'Возвращено',
    reserved:'В резерве', partial:'Частично выполнено',
};

const operationPaths = {
    add:'M10.5 4a1.5 1.5 0 0 1 3 0v6.5H20a1.5 1.5 0 0 1 0 3h-6.5V20a1.5 1.5 0 0 1-3 0v-6.5H4a1.5 1.5 0 0 1 0-3h6.5z',
    up:'M10.6 3.8a2 2 0 0 1 2.8 0l5.2 5.1a1.5 1.5 0 0 1-2.1 2.2l-3-3v12a1.5 1.5 0 0 1-3 0v-12l-3 3a1.5 1.5 0 0 1-2.1-2.2z',
    down:'M10.6 20.2a2 2 0 0 0 2.8 0l5.2-5.1a1.5 1.5 0 0 0-2.1-2.2l-3 3v-12a1.5 1.5 0 0 0-3 0v12l-3-3a1.5 1.5 0 0 0-2.1 2.2z',
    gift:'M7.5 3a3 3 0 0 0-2.8 4H4a2 2 0 0 0-2 2v2h9V7H9.2C6 7 6.4 4.7 7.9 5c1.3.2 2.2 1.5 2.4 2h3.4c.2-.5 1-1.8 2.4-2 1.5-.3 1.9 2-1.3 2H13v4h9V9a2 2 0 0 0-2-2h-.7a3 3 0 0 0-2.8-4c-2.1 0-3.6 1.4-4.5 2.9C11.1 4.4 9.6 3 7.5 3zM4 13h7v8H6a2 2 0 0 1-2-2zm9 0h7v6a2 2 0 0 1-2 2h-5z',
    bag:'M8 7a4 4 0 0 1 8 0h2.5a2 2 0 0 1 2 1.8l1 10A2 2 0 0 1 19.5 21h-15a2 2 0 0 1-2-2.2l1-10a2 2 0 0 1 2-1.8zm2 0h4a2 2 0 0 0-4 0zm1 4v2H9a1 1 0 0 0 0 2h2v2a1 1 0 0 0 2 0v-2h2a1 1 0 0 0 0-2h-2v-2a1 1 0 0 0-2 0z',
    sale:'M3 5a2 2 0 0 1 2-2h6a2 2 0 0 1 1.4.6l8 8a2.3 2.3 0 0 1 0 3.2l-5.6 5.6a2.3 2.3 0 0 1-3.2 0l-8-8A2 2 0 0 1 3 11zm4.8 1.3a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3z',
    plane:'M20.7 3.1a1 1 0 0 1 1.2 1.2l-3.4 15.9a1 1 0 0 1-1.6.6l-5-3.8-2.3 2.2a.8.8 0 0 1-1.3-.5l.5-4.8L17.6 6a.3.3 0 0 0-.4-.4l-10.6 6.7-4.4-1.4a1 1 0 0 1 0-1.9z',
    swap:'M16 3 21 8a1 1 0 0 1-.7 1.7H4a1.2 1.2 0 0 1 0-2.4h12.3l-2-2.3A1.2 1.2 0 0 1 16 3zM8 21l-5-5a1 1 0 0 1 .7-1.7H20a1.2 1.2 0 0 1 0 2.4H7.7l2 2.3A1.2 1.2 0 0 1 8 21z',
    return:'M10 3a1.2 1.2 0 1 1 1.7 1.7L10 6.5h4a7 7 0 0 1 0 14H8a1.4 1.4 0 1 1 0-2.8h6a4.2 4.2 0 0 0 0-8.4h-4l1.7 1.8a1.2 1.2 0 1 1-1.7 1.7L5 8z',
    alert:'M10.3 4a2 2 0 0 1 3.4 0l8 14a2 2 0 0 1-1.7 3H4a2 2 0 0 1-1.7-3zM11 9v4a1 1 0 0 0 2 0V9a1 1 0 0 0-2 0zm1 6.5a1.25 1.25 0 1 0 0 2.5 1.25 1.25 0 0 0 0-2.5z',
    hammer:'M14 3a1.4 1.4 0 0 1 2 0l5 5a1.4 1.4 0 0 1 0 2l-2.4 2.4a1.4 1.4 0 0 1-2 0l-1.4-1.5-8.9 9a1.6 1.6 0 1 1-2.3-2.3l9-8.9-1.4-1.3a1.4 1.4 0 0 1 0-2z',
    spark:'M11 3a1 1 0 0 1 2 0l1.9 6.1L21 11a1 1 0 0 1 0 2l-6.1 1.9L13 21a1 1 0 0 1-2 0l-1.9-6.1L3 13a1 1 0 0 1 0-2l6.1-1.9z',
    calendar:'M7 3a1 1 0 0 1 2 0v2h6V3a1 1 0 0 1 2 0v2h1a3 3 0 0 1 3 3v1H3V8a3 3 0 0 1 3-3h1zm-4 8h18v7a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3z',
    wallet:'M3 7a3 3 0 0 1 3-3h11a2 2 0 0 1 2 2H6a1 1 0 0 0 0 2h13a2 2 0 0 1 2 2v2h-5a2 2 0 0 0 0 4h5v2a2 2 0 0 1-2 2H6a3 3 0 0 1-3-3zm13 6h5v2h-5a1 1 0 0 1 0-2z',
    ledger:'M6 3h12a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zm2 5a1 1 0 0 0 1 1h6a1 1 0 1 0 0-2H9a1 1 0 0 0-1 1zm1 3a1 1 0 1 0 0 2h6a1 1 0 1 0 0-2zm0 4a1 1 0 1 0 0 2h3a1 1 0 1 0 0-2z',
};

function operationIcon(name) {
    const shape = name === 'chevron' ? '<path d="m9 6 6 6-6 6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>' :
        `<path fill="currentColor" fill-rule="evenodd" d="${operationPaths[name] || operationPaths.ledger}"/>`;
    return `<svg viewBox="0 0 24 24" aria-hidden="true">${shape}</svg>`;
}

function operationStyle(kind) {
    if (kind === 'deposit') return ['add','mint'];
    if (kind.includes('failed')) return ['alert','amber'];
    if (kind.includes('refund') || kind === 'auction_outbid') return ['return','mint'];
    if (kind.startsWith('offer') || kind.includes('exchange')) return ['swap','violet'];
    if (kind.includes('withdraw')) return ['up','neutral'];
    if (kind.includes('buy')) return ['bag','mint'];
    if (kind === 'sale' || kind.includes('sell') || kind.includes('price') || kind === 'unlist') return ['sale','violet'];
    if (kind.includes('transfer')) return ['plane','aqua'];
    if (kind === 'gift_received' || kind === 'gift_received_telegram') return ['down','aqua'];
    if (kind === 'craft' || kind.startsWith('auction_')) return ['hammer','amber'];
    if (kind.includes('gift') || kind.includes('pack')) return ['gift','aqua'];
    if (kind.startsWith('arena_') || kind.startsWith('stake_') || kind.includes('claim') || kind === 'upgrade') return ['spark','amber'];
    return ['ledger','neutral'];
}

function operationPerson(person) {
    return typeof person === 'string' ? person : person?.username ? '@' + person.username : person?.name || '';
}

function operationAmount({kind, data, status}) {
    const price = data.price;
    let value;
    if (kind === 'buy') value = -(price ?? data.gift?.price ?? NaN);
    if (kind === 'sale') value = data.proceeds;
    if (kind === 'deposit' && status === 'confirmed') value = data.gram;
    if (kind === 'withdraw_funds' && status !== 'cancelled') value = -Number(data.gram);
    if (['balance_adjustment','arena_stake','arena_refund','arena_result','arena_bot_grant','arena_bot_fund'].includes(kind)) value = data.gram;
    if (['offer_created','auction_bid'].includes(kind)) value = -Number(data.amount);
    if (['offer_cancelled','offer_withdrawn','auction_outbid','nft_withdraw_fee_refunded','star_gift_sold'].includes(kind)) value = data.amount;
    if (['gift_withdraw_requested','transfer_withdraw_requested','nft_withdraw_fee'].includes(kind)) value = -Number(data.fee_gram ?? data.amount);
    if (kind === 'stake_claim') value = data.amount_gram;
    const amount = Number(value);
    return Number.isFinite(amount) && amount !== 0 ? amount : null;
}

function operationView(item) {
    const {kind, data, status} = item;
    const gifts = (Array.isArray(data.gifts) && data.gifts.length ? data.gifts :
        [data.gift || (kind === 'buy' && data.name ? data : null)]).filter(gift => gift?.name);
    const label = operationNames[kind] || 'Тип: ' + kind.replaceAll('_', ' ');
    const state = String(status || data.status || '').toLowerCase();
    const stateLabel = operationStatuses[state] || (state ? String(state) : '');
    const reserve = kind === 'buy' && ['processing','review'].includes(state) || kind === 'withdraw_funds' && ['processing','queued','review'].includes(state);
    const amount = operationAmount(item);
    return {gifts, label, state, stateLabel, reserve, amount, title:gifts[0]?.name || label};
}

function operationArt(kind, gift) {
    const [glyph, palette] = operationStyle(kind);
    return `<span class="operation-art" data-palette="${palette}">${gift?.image ?
        `<span class="operation-picture"><img ${giftPicture(gift)} alt="" loading="lazy"></span><span class="operation-badge">${operationIcon(glyph)}</span>` : operationIcon(glyph)}</span>`;
}

function operationMoney(value, reserve = false) {
    return (reserve ? '' : value < 0 ? '−' : '+') + money(Math.abs(value)) + ' GRAM';
}

function operationFeed(root, items, empty = 'История пуста') {
    const days = new Intl.DateTimeFormat('ru-RU', {day:'numeric', month:'long', year:'numeric'});
    const times = new Intl.DateTimeFormat('ru-RU', {hour:'2-digit', minute:'2-digit'});
    const groups = new Map();
    items.forEach((item, index) => {
        const view = operationView(item);
        const date = new Date(item.created * 1000);
        const day = days.format(date);
        if (!groups.has(day)) groups.set(day, []);
        const count = view.gifts.length > 1 ? ` · ${view.gifts.length} шт.` : '';
        const note = view.gifts.length ? view.label + count : times.format(date);
        const tone = view.reserve ? 'held' : view.amount > 0 ? 'credit' : 'debit';
        groups.get(day).push(`<button type="button" class="operation-row" data-operation="${index}">
            ${operationArt(item.kind, view.gifts[0])}
            <span class="operation-label"><strong>${esc(view.title)}</strong><small>${esc(note)}</small></span>
            <span class="operation-values">${view.amount !== null ? `<strong data-tone="${tone}">${esc(operationMoney(view.amount, view.reserve))}</strong>` : ''}
                ${view.stateLabel ? `<span class="purchase-state" data-state="${esc(view.state)}">${esc(view.stateLabel)}</span>` : ''}</span>
            <span class="operation-chevron">${operationIcon('chevron')}</span>
        </button>`);
    });
    root.innerHTML = groups.size ? Array.from(groups, ([day, rows]) =>
        `<section class="operation-day"><h3>${esc(day)}</h3><div>${rows.join('')}</div></section>`).join('') : `<p class="operation-empty">${esc(empty)}</p>`;
    root.onclick = event => {
        const row = event.target.closest('[data-operation]');
        if (row && root.contains(row)) openOperationDetail(items[Number(row.dataset.operation)], root);
    };
}

function openOperationDetail(item, source) {
    const {data, kind, status} = item;
    const view = operationView(item);
    let dialog = document.querySelector('#operation-detail');
    if (!dialog) {
        dialog = document.createElement('dialog');
        dialog.id = 'operation-detail';
        dialog.setAttribute('aria-labelledby', 'operation-heading');
        document.body.append(dialog);
    }
    const date = new Date(item.created * 1000).toLocaleString('ru-RU', {dateStyle:'long', timeStyle:'short'});
    const row = (glyph, name, value) => `<div class="operation-fact">${operationIcon(glyph)}<div><small>${esc(name)}</small><b>${value}</b></div></div>`;
    const hasBalance = data.balance_after != null && Number.isFinite(Number(data.balance_after));
    const after = hasBalance ? Number(data.balance_after) : null;
    const before = data.balance_before != null ? Number(data.balance_before) : after !== null && view.amount !== null ? after - view.amount : null;
    const balance = after !== null ? `${before !== null && Number.isFinite(before) ? `<span>${money(before)} GRAM → </span>` : ''}${money(after)} GRAM` : '';
    const receiver = operationPerson(data.recipient) || (data.receiver_username ? '@' + data.receiver_username : data.receiver || data.receiver_user_id);
    const sender = operationPerson(data.sender);
    const address = value => String(value).length > 24 ? String(value).slice(0, 7) + '…' + String(value).slice(-7) : value;
    const who = (name, value) => row('wallet', name, `${esc(address(value))}${String(value).length > 24 ?
        ` <button type="button" class="operation-copy" data-copy="${esc(value)}">Копировать</button>` : ''}`);
    const explorer = /^https:\/\/(?:testnet\.)?tonscan\.org\/tx\/[a-f0-9]{64}$/.test(data.transaction_url || '') ? data.transaction_url : '';
    const action = kind === 'deposit' && status === 'pending' ? 'Проверить перевод' :
        kind === 'withdraw_funds' && status === 'queued' ? 'Отменить заявку' : '';
    dialog.innerHTML = `<article class="operation-receipt">
        <header>${operationArt(kind, view.gifts[0])}<div><small>${esc(view.label)}</small>
        <h2 id="operation-heading" data-tone="${view.reserve ? 'held' : view.amount > 0 ? 'credit' : view.amount < 0 ? 'debit' : ''}">${esc(view.amount !== null ? operationMoney(view.amount, view.reserve) : view.title)}</h2>
        ${view.stateLabel ? `<span class="purchase-state" data-state="${esc(view.state)}">${esc(view.stateLabel)}</span>` : ''}</div></header>
        <div class="operation-facts">
            ${row('calendar', 'Дата и время', esc(date))}
            ${receiver ? who('Кому', receiver) : ''}
            ${sender ? who('От кого', sender) : kind === 'gift_received' && data.anonymous ? row('wallet', 'От кого', 'Анонимный отправитель') : ''}
            ${kind === 'transfer' && typeof data.anonymous === 'boolean' ? row('ledger', 'Способ', data.anonymous ? 'Анонимно, внутри Crafter' : 'Внутри Crafter, с вашим именем') : ''}
            ${['transfer_withdraw_requested','transfer_withdraw','gift_received_telegram'].includes(kind) ? row('plane', 'Способ', 'Сразу в Telegram получателя') : ''}
            ${kind === 'transfer_withdraw_requested' && data.fee_gram ? row('ledger', 'Комиссия за вывод', esc(money(data.fee_gram) + ' GRAM')) : ''}
            ${balance ? row('wallet', view.reserve ? 'Баланс после резерва' : 'Баланс', balance) : ''}
            ${view.reserve && view.amount !== null ? row('ledger', 'В резерве', esc(money(Math.abs(view.amount)) + ' GRAM')) : ''}
            ${kind === 'deposit' && status === 'pending' && data.gram != null ? row('down', 'Сумма пополнения', esc(money(data.gram) + ' GRAM')) : ''}
            ${data.reason || data.message ? row('ledger', data.reason ? 'Причина' : 'Сообщение', esc(data.reason || data.message)) : ''}
            ${data.op ? row('ledger', 'Номер операции', esc(data.op)) : ''}
            ${typeof data.success === 'boolean' ? row('spark', 'Результат', data.success ? 'Успешно' : kind === 'arena_result' ? 'Без выигрыша' : 'Не удалось') : ''}
            ${kind === 'stake_reward' && data.amount != null ? row('spark', 'Начисленная награда', esc(money(data.amount) + ' GRAM')) : ''}
            ${data.fee != null && Number(data.fee) > 0 && kind === 'sale' ? row('ledger','Комиссия',esc(money(data.fee) + ' GRAM')) : ''}
        </div>
        ${view.gifts.length ? `<div class="operation-receipt-gifts">${view.gifts.map((gift, index) => {
            const description = `${operationArt(kind, gift)}<span><b>${esc(gift.name)}</b>${gift.number ? `<small>#${esc(gift.number)}</small>` : ''}</span>`;
            return gift.image ? `<button type="button" data-gift="${index}">${description}${operationIcon('chevron')}</button>` : `<div>${description}</div>`;
        }).join('')}</div>` : ''}
        <footer><button type="button" data-operation-close autofocus>Назад</button>${explorer ? `<a href="${esc(explorer)}" target="_blank" rel="noopener noreferrer">Открыть в Tonscan</a>` : ''}
        ${action ? `<button type="button" class="operation-primary" data-operation-action>${action}</button>` : ''}</footer>
    </article>`;
    dialog.onclick = async event => {
        const button = event.target.closest('button');
        if (event.target === dialog || button?.hasAttribute('data-operation-close')) dialog.close();
        if (button?.hasAttribute('data-copy')) {
            try { await navigator.clipboard.writeText(button.dataset.copy); button.textContent = 'Скопировано'; }
            catch { toast('Не удалось скопировать'); }
        }
        if (button?.hasAttribute('data-gift')) {
            dialog.close();
            showGiftDetail(view.gifts[Number(button.dataset.gift)], 'history');
        }
        if (button?.hasAttribute('data-operation-action')) {
            const updated = kind === 'deposit' ? await checkDeposit(item.id, button) : await cancelQueuedWithdrawal(item.id, button);
            if (updated) {
                dialog.close();
                source.dispatchEvent(new Event('operation-updated', {bubbles:true}));
            }
        }
    };
    if (!dialog.open) dialog.showModal();
}
