let transferDraft;

function inventoryToolbarAction(action) {
    if (action === 'transfer') return startGiftTransfer();
    if (action === 'craft') return go('craft');
    if (action === 'add') return openGiftDeposit();
    if (action === 'sell' || action === 'unlist') return startResale(action);
}


let giftDepositTarget = '';
let giftDepositRequest = 0;
const depositInstructionIcons = {
    telegram: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="m21.3 3.1-3.1 17c-.2 1-.8 1.3-1.6.8l-4.7-3.4-2.2 2.1c-.2.2-.5.4-1 .4l.3-4.8L18 6.9c.4-.4-.1-.6-.6-.3L6.7 13.4l-4.6-1.5c-1-.3-1-1 .2-1.5L20.1 2.8c.9-.3 1.5.2 1.2.3Z"/></svg>',
    gift: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="9" width="18" height="12" rx="2"/><path d="M2 9h20M12 9v12M12 9C4 9 6 3 10 5c1 .5 2 3 2 4Zm0 0c8 0 6-6 2-4-1 .5-2 3-2 4Z"/></svg>',
    check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="5"/><path d="m7 12 3.2 3 6.5-7"/></svg>',
    warning: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 2 2 20h20L12 2Z"/><path d="M12 9v5m0 3v.1"/></svg>',
    chevron: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg>'
};
function depositInstructionRow(iconName, title, description, variant = '') {
    return `<div class="gift-deposit-step ${variant}">
        <span class="gift-deposit-step-icon">${depositInstructionIcons[iconName]}</span>
        <div><b>${title}</b><small>${description}</small></div>
    </div>`;
}
const crafterDepositPNG = [
    '/static/assets/splash-watch-platinum.png',
    '/static/assets/splash-ring-chrome.png',
    '/static/assets/splash-bonded-silver.png',
    '/static/assets/lucky-craft.png'
];
const crafterDepositBackgrounds = [
    'linear-gradient(145deg,#c04bca,#5a2ea1)',
    'linear-gradient(145deg,#32b8d6,#1862bb)',
    'linear-gradient(145deg,#72cc7c,#18837e)',
    'linear-gradient(145deg,#efaf65,#c05e4e)',
    'linear-gradient(145deg,#698eea,#333e97)',
    'linear-gradient(145deg,#da8fa6,#903a7a)'
];
function randomDepositGift(serial) {
    if (serial !== giftDepositRequest) return;
    const tile = document.querySelector('#sheet .gift-deposit-random-tile');
    if (!tile || !tile.isConnected || !document.querySelector('#sheet')?.open) return;
    const nextGift = crafterDepositPNG[Math.floor(Math.random() * crafterDepositPNG.length)];
    const nextBg = crafterDepositBackgrounds[Math.floor(Math.random() * crafterDepositBackgrounds.length)];
    const img = tile.querySelector('img');
    if (img) {
        tile.style.background = nextBg;
        img.classList.remove('gift-deposit-spawn');
        void img.offsetWidth;
        img.src = nextGift;
        img.classList.add('gift-deposit-spawn');
    }
    setTimeout(() => randomDepositGift(serial), 3200);
}
function openGiftDeposit() {
    const serial = ++giftDepositRequest;
    giftDepositTarget = '';
    sheet('Добавить подарок', `
        <div class="gift-deposit-content">
            <div class="gift-deposit-hero">
                <div class="gift-deposit-sparkle gift-deposit-sparkle-a"></div>
                <div class="gift-deposit-sparkle gift-deposit-sparkle-b"></div>
                <div class="gift-deposit-sparkle gift-deposit-sparkle-c"></div>
                <div class="gift-deposit-sparkle gift-deposit-sparkle-d"></div>
                <div class="gift-deposit-exchange">
                    <div class="gift-deposit-party">
                        <span class="gift-deposit-random-tile"><img src="/static/assets/splash-watch-platinum.png" alt="Случайный NFT-подарок" width="70" height="70"></span>
                        <strong>Предмет</strong>
                    </div>
                    <span class="gift-deposit-exchange-arrow">${depositInstructionIcons.chevron}</span>
                    <div class="gift-deposit-party">
                        <img src="/static/assets/anvil-mark.webp" alt="" width="70" height="70">
                        <strong>Релейер</strong>
                    </div>
                </div>
            </div>
            <div class="gift-deposit-step-list">
                ${depositInstructionRow('telegram','Откройте аккаунт Relayer',
                    '<span class="gift-deposit-user">Проверяем подключение…</span>')}
                ${depositInstructionRow('gift','Отправьте NFT-подарок',
                    'Переведите коллекционный подарок с вашего личного Telegram-аккаунта.')}
                ${depositInstructionRow('check','Подарок появится в «Не выставленные»',
                    'После проверки пополнения подарок зачислится в инвентарь Crafter.')}
                ${depositInstructionRow('warning','Остерегайтесь мошенников',
                    'Проверяйте username получателя. Не переходите по ссылкам из чужих сообщений.',
                    'is-danger')}
                ${depositInstructionRow('warning','Подарки от каналов не учитываются',
                    'Отправляйте с личного аккаунта, зарегистрированного в Crafter.',
                    'is-alert')}
            </div>
            <p class="gift-deposit-status" id="gift-deposit-status" role="status"></p>
            <button type="button" class="gift-deposit-open" id="gift-deposit-open" onclick="openGiftDepositRecipient()" disabled>
                Добавить подарок
            </button>
        </div>`);
    document.querySelector('#sheet').classList.add('gift-deposit-sheet');
    randomDepositGift(serial);
    api('telegram-deposits/receiver').then(info => {
        if (serial !== giftDepositRequest) return;
        const screen = document.querySelector('#sheet .gift-deposit-content');
        if (!screen || !screen.isConnected) return;
        const username = String(info.username || '').replace(/^@/, '');
        const valid = info.connected && /^[A-Za-z][A-Za-z0-9_]{4,31}$/.test(username);
        const target = screen.querySelector('.gift-deposit-user');
        const status = screen.querySelector('#gift-deposit-status');
        const button = screen.querySelector('#gift-deposit-open');
        if (valid) {
            giftDepositTarget = username;
            target.textContent = '@' + username;
            status.textContent = 'Убедитесь, что отправляете подарок именно этому аккаунту.';
            button.disabled = false;
        } else {
            const syncing = info.status === 'initial_sync';
            target.textContent = syncing ? 'Подготовка Relayer' : 'Relayer пока недоступен';
            status.textContent = syncing
                ? 'Идёт первая синхронизация подарков. До её завершения отправка новых NFT временно недоступна.'
                : 'Приём NFT ещё не настроен. Администратору нужно проверить подключение Relayer и его username.';
        }
    }).catch(() => {
        if (serial !== giftDepositRequest) return;
        const screen = document.querySelector('#sheet .gift-deposit-content');
        const status = screen?.querySelector('#gift-deposit-status');
        if (status) status.textContent = 'Не удалось проверить Relayer. Откройте окно ещё раз.';
    });
}
function openGiftDepositRecipient() {
    if (!/^[A-Za-z][A-Za-z0-9_]{4,31}$/.test(giftDepositTarget)) {
        return toast('Relayer пока не подключён');
    }
    const url = 'https://t.me/' + giftDepositTarget;
    if (tg?.openTelegramLink) tg.openTelegramLink(url);
    else window.open(url, '_blank', 'noopener,noreferrer');
}

function startGiftTransfer(id) {
    if (id != null) {
        const gift = (state.inventory || []).find(item => String(item.id) === String(id));
        if (!gift || gift.status !== 'unlisted' || gift.catalog_only) {
            toast('Этот подарок недоступен для отправки. Сначала снимите его с продажи.');
            return;
        }
    }
    transferDraft = {ids:new Set(id ? [id] : []), username:'', recipient:null, anonymous:false, withdraw:false, fee:'0.55', request:null};
    if (id) renderTransferRecipient();
    else renderTransferPicker(true);
}

function transferArt(gift) {
    return `<span class="transfer-art" style="background:${giftBackdrop(gift)}"><img ${giftPicture(gift)} alt="" loading="lazy"></span>`;
}

const transferPickerTraits = [['name','Коллекция'], ['model','Модель'], ['backdrop','Фон'], ['symbol','Символ']];
const TRANSFER_LIMIT = 100;

function transferPickerRow(gift, index, checked) {
    const traits = [['model', 'models', gift.model], ['backdrop', 'backdrops', gift.backdrop]];
    return `<label class="transfer-option" data-picker-index="${index}">
        <span class="transfer-option-top">
            ${transferArt(gift)}
            <span class="transfer-option-name"><b>${esc(gift.name)}</b><small>${gift.number ? '#' + esc(gift.number) : ''}</small></span>
            <input class="transfer-checkbox" type="checkbox" value="${esc(gift.id)}" aria-label="Выбрать ${esc(gift.name)}" ${checked ? 'checked' : ''}>
        </span>
        <span class="transfer-option-details">
            <span class="transfer-detail"><span>Мин. цена</span><b>${esc(productFloor(gift))}</b></span>
            ${traits.filter(([, , name]) => name).map(([key, group, name]) => {
                const rarity = Number(gift.rarity?.[key]);
                return `<span class="transfer-detail transfer-trait" data-group="${group}" data-trait="${esc(name)}">
                    <span>${esc(name)} <small data-picker-rarity ${rarity > 0 ? '' : 'hidden'}>${rarity > 0 ? money(rarity / 10) + '%' : ''}</small></span>
                    <b data-picker-price>—</b>
                </span>`;
            }).join('')}
        </span>
    </label>`;
}

function renderTransferPicker(first = false) {
    const draft = transferDraft;
    if (!draft || draft.sending) return;
    renderInventoryPicker({
        title: 'Выберите подарки для отправки',
        inventory: state.inventory.filter(gift => gift.status === 'unlisted'),
        ids: draft.ids,
        limit: TRANSFER_LIMIT,
        onCancel: first ? closeSheet : renderTransferRecipient,
        onApply: ids => {
            draft.ids = ids;
            renderTransferRecipient();
        },
    });
}

function renderInventoryPicker({title, inventory, ids, limit, onCancel, onApply}) {
    const selectedIds = new Set(inventory.filter(gift => ids.has(gift.id)).map(gift => gift.id));
    sheet(title, `
        <div class="transfer-picker-controls">
            <label class="search-box">${icon('search')}<input type="search" placeholder="Быстрый поиск" aria-label="Поиск подарков"></label>
            <div class="filter-strip transfer-filter-strip">
                <button type="button" class="sort" data-picker-reset aria-label="Сбросить фильтры">${icon('filter')}</button>
                <button type="button" class="sort" data-picker-sort aria-label="Сортировать по цене" aria-pressed="false">${icon('sortOrder')}</button>
                <span class="filter-divider"></span>
                ${transferPickerTraits.map(([key, label]) => `<button type="button" class="filter-chip transfer-filter-chip"
                    data-picker-filter="${key}" aria-haspopup="dialog">${label}${icon('chevron')}</button>`).join('')}
            </div>
            <div class="transfer-select-tools">
                <label><input class="transfer-checkbox" type="checkbox" data-picker-all> Выбрать всё <small data-picker-count></small></label>
                <button type="button" data-picker-clear>Снять выделение</button>
            </div>
        </div>
        <div class="transfer-picker-list"></div>
        <dialog class="transfer-filter-dialog" aria-labelledby="transfer-filter-title"></dialog>
        <div class="transfer-actions transfer-picker-footer"><button type="button" class="secondary" data-picker-cancel>Отмена</button>
        <button type="button" class="primary" id="transfer-picker-apply">Выбрать</button></div>`);
    const dialog = document.querySelector('#sheet');
    dialog.classList.add('transfer-picker-sheet');
    const panel = document.querySelector('#sheet-body');
    const input = panel.querySelector('input[type=search]');
    const list = panel.querySelector('.transfer-picker-list');
    const filterButtons = [...panel.querySelectorAll('[data-picker-filter]')];
    const filterDialog = panel.querySelector('.transfer-filter-dialog');
    const filters = new Map();
    const all = panel.querySelector('[data-picker-all]');
    const clear = panel.querySelector('[data-picker-clear]');
    const sortButton = panel.querySelector('[data-picker-sort]');
    const count = panel.querySelector('[data-picker-count]');
    const apply = panel.querySelector('#transfer-picker-apply');
    const attributes = new Map();
    let observer, sort = false, visible = [];

    const paintSelection = () => {
        const selected = visible.filter(gift => selectedIds.has(gift.id)).length;
        all.disabled = !visible.length;
        all.checked = !!selected && selected === visible.length;
        all.indeterminate = selected > 0 && !all.checked;
        clear.disabled = !selectedIds.size;
        clear.textContent = 'Снять выделение' + (selectedIds.size ? ' · ' + selectedIds.size : '');
        count.textContent = '· ' + visible.length;
        apply.disabled = !selectedIds.size;
        apply.textContent = selectedIds.size ? 'Выбрать ' + selectedIds.size + ' ' + giftCountWord(selectedIds.size) : 'Выбрать подарки';
    };

    const paint = () => {
        const query = input.value.trim().toLowerCase();
        visible = inventory.filter(gift =>
            [...filters].every(([key, values]) => values.has(gift[key])) &&
            [gift.name, gift.number, gift.model, gift.backdrop].some(value => String(value ?? '').toLowerCase().includes(query)));
        if (sort) visible.sort((a,b) => Number(a.floor_price || a.price || 0) - Number(b.floor_price || b.price || 0));
        list.innerHTML = visible.map((gift, index) => transferPickerRow(gift, index, selectedIds.has(gift.id))).join('') ||
            '<p class="sub">Подходящих подарков нет</p>';
        paintSelection();
        observer?.disconnect();
        const observedGifts = visible;
        observer = new IntersectionObserver((entries, activeObserver) => {
            for (const entry of entries) {
                if (!entry.isIntersecting || !entry.target.isConnected) continue;
                activeObserver.unobserve(entry.target);
                const gift = observedGifts[Number(entry.target.dataset.pickerIndex)];
                const key = gift.collection_id || gift.name;
                if (!attributes.has(key)) {
                    attributes.set(key, Promise.resolve(state.catalogReady).then(() => giftAttributes(gift)).catch(() => null));
                }
                attributes.get(key).then(data => paintTransferTraits(entry.target, data));
            }
        }, {root:list});
        list.querySelectorAll('[data-picker-index]').forEach(row => observer.observe(row));
    };

    input.addEventListener('input', paint);
    const paintFilters = () => {
        filterButtons.forEach((button, index) => {
            const [key, label] = transferPickerTraits[index];
            const values = filters.get(key);
            button.classList.toggle('has-value', Boolean(values?.size));
            button.innerHTML = label + (values?.size ? `<span>${values.size}</span>` : '') + icon('chevron');
        });
        list.scrollTop = 0;
        paint();
    };
    filterButtons.forEach((button, index) => {
        const [key, label] = transferPickerTraits[index];
        button.onclick = () => {
            const rows = new Map();
            for (const gift of inventory) {
                if (gift[key] && (key === 'name' || !filters.has('name') || filters.get('name').has(gift.name))) {
                    if (!rows.has(gift[key])) rows.set(gift[key], gift);
                }
            }
            openTransferFilter(filterDialog, key, label, rows, filters.get(key), selected => {
                if (selected.size) filters.set(key, selected);
                else filters.delete(key);
                if (key === 'name') transferPickerTraits.slice(1).forEach(([trait]) => filters.delete(trait));
                paintFilters();
            });
        };
    });
    sortButton.onclick = () => {
        sort = !sort;
        sortButton.setAttribute('aria-pressed', String(sort));
        paint();
    };
    panel.querySelector('[data-picker-reset]').onclick = () => {
        input.value = '';
        filters.clear();
        paintFilters();
    };
    all.onchange = () => {
        if (all.checked) {
            for (const gift of visible) {
                if (selectedIds.size >= limit) break;
                selectedIds.add(gift.id);
            }
            if (visible.some(gift => !selectedIds.has(gift.id))) toast('Лимит выбора: ' + limit);
        } else {
            visible.forEach(gift => selectedIds.delete(gift.id));
        }
        list.querySelectorAll('input').forEach(box => { box.checked = selectedIds.has(box.value); });
        paintSelection();
    };
    clear.onclick = () => {
        selectedIds.clear();
        list.querySelectorAll('input').forEach(box => { box.checked = false; });
        paintSelection();
    };
    list.addEventListener('change', event => {
        const box = event.target;
        if (!box.matches('input[type=checkbox]')) return;
        if (!box.checked) selectedIds.delete(box.value);
        else if (selectedIds.size < limit) selectedIds.add(box.value);
        else {
            box.checked = false;
            toast('Лимит выбора: ' + limit);
        }
        paintSelection();
    });
    const cleanup = () => {
        observer?.disconnect();
        filterDialog.close();
        dialog.removeEventListener('close', cleanup);
    };
    dialog.addEventListener('close', cleanup, {once:true});
    panel.querySelector('[data-picker-cancel]').onclick = () => {
        cleanup();
        onCancel();
    };
    apply.onclick = () => {
        cleanup();
        onApply(selectedIds);
    };
    paint();
}

function openTransferFilter(dialog, key, label, rows, selection, apply) {
    const selected = new Set(selection);
    dialog.innerHTML = `<div class="sheet-head"><h2 id="transfer-filter-title">${label}</h2>
        <button type="button" class="close" aria-label="Закрыть">×</button></div>
        <label class="catalog-search search-box">${icon('search')}<input type="search" placeholder="Быстрый поиск" aria-label="Быстрый поиск"></label>
        <div class="catalog-rows"></div>
        <div class="catalog-footer"><button type="button" data-reset>Сбросить</button><button type="button" class="apply">Применить</button></div>`;
    const list = dialog.querySelector('.catalog-rows');
    const input = dialog.querySelector('input');
    const paint = () => {
        const query = input.value.trim().toLocaleLowerCase();
        list.innerHTML = [...rows].sort(([a],[b]) => a.localeCompare(b)).filter(([name]) => name.toLocaleLowerCase().includes(query))
            .map(([name, gift]) => {
                const checked = selected.has(name);
                const art = key === 'backdrop' ? `<span class="catalog-thumb" style="background:${giftBackdrop(gift)}"></span>` :
                    key === 'symbol' ? '' : transferArt(gift);
                return `<button type="button" class="catalog-row" data-value="${esc(name)}" aria-pressed="${checked}">
                    <span class="catalog-check ${checked ? 'checked' : ''}">${checked ? '✓' : ''}</span>${art}<strong>${esc(name)}</strong></button>`;
            }).join('') || '<div class="catalog-empty">Ничего не найдено</div>';
    };
    list.onclick = event => {
        const button = event.target.closest('[data-value]');
        if (!button) return;
        const {value} = button.dataset;
        if (selected.has(value)) selected.delete(value);
        else {
            if (key !== 'name') selected.clear();
            selected.add(value);
        }
        paint();
        [...list.querySelectorAll('button')].find(row => row.dataset.value === value)?.focus({preventScroll:true});
    };
    input.oninput = paint;
    dialog.querySelector('.close').onclick = () => dialog.close();
    dialog.querySelector('[data-reset]').onclick = () => { selected.clear(); paint(); };
    dialog.querySelector('.apply').onclick = () => { dialog.close(); apply(selected); };
    paint();
    dialog.showModal();
}

function paintTransferTraits(row, data) {
    if (!row.isConnected || !data) return;
    for (const trait of row.querySelectorAll('[data-group]')) {
        const {group, trait:name} = trait.dataset;
        const item = data[group]?.find(value => value.name === name);
        const price = Number(item?.stats?.floor) / 1e9;
        if (price > 0) trait.querySelector('[data-picker-price]').textContent = money(price) + ' TON';
        const rarity = Number(item?.rarity_per_mille ?? item?.rarity_permille);
        if (rarity > 0) {
            const badge = trait.querySelector('[data-picker-rarity]');
            badge.textContent = money(rarity / 10) + '%';
            badge.hidden = false;
        }
    }
}

function renderTransferRecipient() {
    const draft = transferDraft;
    if (!draft) return;
    const gifts = state.inventory.filter(gift => draft.ids.has(gift.id));
    sheet('Получатель подарков', `
        <div class="transfer-recipient-content">
            <p class="sub">Введите имя пользователя Telegram.</p>
            <div class="transfer-summary"><span>Выбранные подарки</span><b>${money(cartTotal(gifts))} GRAM · ${gifts.length} ${giftCountWord(gifts.length)}</b></div>
            <div class="transfer-preview">
                <div class="transfer-thumbs" tabindex="0" aria-label="Выбранные подарки">${gifts.map(gift => `<div class="transfer-selected">${transferArt(gift)}${gift.number ? `<b>#${esc(gift.number)}</b>` : ''}
                    <button type="button" onclick="removeTransferGift(${arg(gift.id)})" aria-label="Убрать ${esc(gift.name)}${gift.number ? ' #' + esc(gift.number) : ''}">×</button></div>`).join('')}</div>
                <button class="circle transfer-add" onclick="renderTransferPicker()" aria-label="Добавить подарки">${icon('plus')}</button>
            </div>
            <label class="search-box transfer-user"><span aria-hidden="true">@</span><input id="transfer-username" value="${esc(draft.username)}" maxlength="33" autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="Имя пользователя Telegram" aria-label="Имя пользователя Telegram"></label>
            <div id="transfer-recipient"></div>
            <div id="transfer-options"></div>
        </div>
        <div class="transfer-recipient-footer">
            <div class="transfer-actions"><button class="secondary" onclick="closeSheet()">Назад</button>
            <button class="primary" id="transfer-send" onclick="submitGiftTransfer()" disabled>Отправить ${gifts.length} ${giftCountWord(gifts.length)}</button></div>
            <p class="sub" id="transfer-status" role="status">Проверьте имя перед отправкой.</p>
        </div>`);
    document.querySelector('#sheet').classList.add('transfer-recipient-sheet');
    const input = document.querySelector('#transfer-username');
    let timer;
    input.addEventListener('input', () => {
        clearTimeout(timer);
        draft.username = input.value.trim().replace(/^@/, '');
        draft.recipient = null;
        paintTransferRecipient(null);
        paintTransferOptions();
        if (/^[a-z0-9_]{3,32}$/i.test(draft.username)) timer = setTimeout(() => findTransferRecipient(input, draft), 300);
    });
    if (draft.recipient) paintTransferRecipient(draft.recipient);
    else if (draft.username) findTransferRecipient(input, draft);
    paintTransferOptions();
}

function transferFeeText(count) {
    const fee = Number(transferDraft?.fee || 0.55);
    return money(fee * Math.max(1, count)).replace('.', ',') + ' GRAM';
}

// Options under the recipient: «Отправить анонимно» and «Вывести сразу в Telegram». A gift for BoostUp is never anonymous and stays in Crafter.
function paintTransferOptions() {
    const draft = transferDraft;
    const node = document.querySelector('#transfer-options');
    if (!draft || !node) return;
    const boostup = Boolean(draft.recipient?.boostup);
    if (boostup) {
        draft.anonymous = false;
        draft.withdraw = false;
    }
    const count = draft.ids.size;
    node.innerHTML = boostup
        ? '<p class="sub transfer-note">Подарок для BoostUp отправляется не анонимно: по вашему имени BoostUp зачислит его на ваш аккаунт.</p>'
        : `<label class="transfer-anonymous"><input class="transfer-checkbox" type="checkbox" data-option="withdraw" ${draft.withdraw ? 'checked' : ''}> Вывести сразу в Telegram получателя</label>
           ${draft.withdraw ? `<p class="sub transfer-note">Подарок сразу уйдёт в Telegram получателю, в Crafter он к нему не попадёт. Комиссия ${esc(transferFeeText(1))} за подарок, всего ${esc(transferFeeText(count))}. Если вывести не получится, подарок и комиссия вернутся к вам.</p>`
               : `<label class="transfer-anonymous"><input class="transfer-checkbox" type="checkbox" data-option="anonymous" ${draft.anonymous ? 'checked' : ''}> Отправить анонимно</label>`}`;
    node.querySelectorAll('[data-option]').forEach(box => box.onchange = () => {
        draft[box.dataset.option] = box.checked;
        if (box.dataset.option === 'withdraw' && box.checked) draft.anonymous = false;
        paintTransferOptions();
    });
    const send = document.querySelector('#transfer-send');
    if (send) send.textContent = (draft.withdraw ? 'Вывести ' : 'Отправить ') + count + ' ' + giftCountWord(count);
}

function removeTransferGift(id) {
    if (transferDraft.sending) return;
    const scroll = document.querySelector('.transfer-thumbs').scrollLeft;
    transferDraft.ids.delete(id);
    renderTransferRecipient();
    document.querySelector('.transfer-thumbs').scrollLeft = scroll;
}

async function findTransferRecipient(input, draft) {
    const query = draft.username;
    try {
        const data = await api('inventory/recipient?username=' + encodeURIComponent(query));
        if (data.withdraw_fee) draft.fee = data.withdraw_fee;
        if (input.isConnected && draft === transferDraft && query === draft.username) paintTransferRecipient(data.recipient, true);
    } catch (error) {
        if (input.isConnected && query === draft.username) document.querySelector('#transfer-status').textContent = error.message;
    }
}

function paintTransferRecipient(recipient, searched = false) {
    const draft = transferDraft;
    const node = document.querySelector('#transfer-recipient');
    const chosen = recipient && draft.recipient?.id === recipient.id;
    const name = recipient?.name || recipient?.username || '';
    const photo = imageURL(recipient?.photo_url);
    node.innerHTML = recipient ? `<button class="transfer-match ${chosen ? 'selected' : ''}" type="button" aria-pressed="${Boolean(chosen)}">
        <span class="transfer-avatar"><span aria-hidden="true">${esc([...name][0]?.toUpperCase() || '•')}</span>${photo ? `<img src="${esc(photo)}" alt="" referrerpolicy="no-referrer">` : ''}</span>
        <span class="transfer-match-name"><b>${esc(name)}</b><small>@${esc(recipient.username)}</small></span>
        ${chosen ? icon('check') : ''}</button>` : searched ? '<p class="sub">Пользователь не найден в Crafter</p>' : '';
    node.querySelector('img')?.addEventListener('error', event => event.currentTarget.remove());
    if (recipient) node.firstElementChild.onclick = () => {
        draft.recipient = recipient;
        paintTransferRecipient(recipient);
        paintTransferOptions();
    };
    document.querySelector('#transfer-send').disabled = !chosen || !draft.ids.size || draft.sending;
}

async function submitGiftTransfer() {
    const draft = transferDraft;
    if (!draft?.recipient || !draft.ids.size || draft.sending) return;
    const ids = [...draft.ids].sort();
    const withdraw = Boolean(draft.withdraw && !draft.recipient.boostup);
    const anonymous = Boolean(draft.anonymous && !withdraw && !draft.recipient.boostup);
    const key = JSON.stringify([draft.recipient.id, anonymous, withdraw, ids]);
    if (draft.request?.key !== key) draft.request = {key, id:globalThis.crypto?.randomUUID?.() || paymentRequestId('crafter-gift-transfer:' + Date.now() + ':' + ids.join('|'))};
    const panel = document.querySelector('#transfer-status');
    draft.sending = true;
    paintTransferRecipient(draft.recipient);
    try {
        const body = {gift_ids:ids, recipient_id:draft.recipient.id, username:draft.recipient.username, anonymous, request_id:draft.request.id};
        if (withdraw) body.withdraw = true;
        const reply = await api('inventory/transfer', body);
        if (withdraw) {
            state.inventory = state.inventory.map(gift => ids.includes(gift.id) ? {...gift, status:'withdrawing'} : gift);
            if (reply.balance != null && state.me) state.me.balance = reply.balance;
        } else {
            state.inventory = state.inventory.filter(gift => !ids.includes(gift.id));
        }
        if (draft === transferDraft) closeSheet();
        if (state.page === 'gifts') await renderGifts();
        toast(withdraw ? 'Подарки выводятся в Telegram @' + draft.recipient.username + '. Если не получится, подарок и комиссия вернутся к вам.' : 'Подарки отправлены');
    } catch (error) {
        if (panel.isConnected) panel.textContent = error.message;
    } finally {
        draft.sending = false;
        if (panel.isConnected && transferDraft === draft) paintTransferRecipient(draft.recipient);
    }
}

async function renderGiftHistory(body) {
    body.innerHTML = `<label class="search-box">${icon('search')}<input placeholder="Поиск по истории" aria-label="Поиск по истории"></label>
        <div class="gift-history-filters"><select aria-label="Тип операции"><option value="">Все операции</option>
        ${Object.entries(operationGroups).map(([key, group]) => `<option value="${key}">${group.label}</option>`).join('')}</select>
        <select aria-label="Порядок по дате"><option value="recent">Сначала новые</option><option value="older">Сначала старые</option></select></div>
        <div class="activity-feed"></div><button type="button" class="secondary operation-more" hidden>Показать ещё</button>`;
    const feed = body.querySelector('.activity-feed');
    const more = body.querySelector('.operation-more');
    const [search, type, order] = body.querySelectorAll('input, select');
    let rows = [], pending = [], cursor, sequence = 0;
    const paint = () => {
        const query = search.value.trim().toLowerCase();
        const filtered = [...rows, ...pending].filter(item => {
            const view = operationView(item);
            return !query || [view.label, view.stateLabel, operationPerson(item.data.sender), operationPerson(item.data.recipient),
                ...view.gifts.flatMap(gift => [gift.name, gift.number, '#' + gift.number])]
                .some(value => String(value ?? '').toLowerCase().includes(query));
        });
        filtered.sort((a, b) => order.value === 'older' ? a.created - b.created : b.created - a.created);
        operationFeed(feed, filtered, query ? 'Ничего не найдено на загруженных страницах' : 'История пуста');
        more.hidden = !cursor;
    };
    const load = async (append = false, quiet = false) => {
        if (append && !cursor) return;
        const request = ++sequence;
        const params = new URLSearchParams();
        if (type.value) params.set('types', Object.keys(operationGroups[type.value].kinds).join(','));
        if (append) params.set('before', cursor);
        if (!quiet) {
            more.disabled = true;
            if (!append) feed.innerHTML = crafterLoading('gifts');
        }
        try {
            const data = await api('wallet/history?' + params);
            if (!body.isConnected || request !== sequence) return;
            if (quiet && JSON.stringify(data.items) === JSON.stringify(rows) &&
                JSON.stringify(data.pending_purchases || []) === JSON.stringify(pending)) return;
            rows = append ? [...rows, ...data.items] : data.items;
            if (!append) pending = data.pending_purchases || [];
            cursor = data.next_cursor;
            paint();
        } catch (error) {
            if (!body.isConnected || request !== sequence || quiet) return;
            if (append) toast(error.message);
            else {
                feed.innerHTML = `<p class="error">${esc(error.message)}</p><button type="button" class="secondary">Повторить</button>`;
                feed.querySelector('button').onclick = () => load();
            }
        } finally {
            if (request === sequence) more.disabled = false;
        }
    };
    search.addEventListener('input', paint);
    type.addEventListener('change', () => load());
    order.addEventListener('change', paint);
    more.onclick = () => load(true);
    body.addEventListener('operation-updated', () => load());
    await load();
    const refresh = async () => {
        if (!body.isConnected) return;
        if (pending.length && rows.length <= 30 && !more.disabled && !document.hidden) await load(false, true);
        if (body.isConnected) setTimeout(refresh, 12000);
    };
    setTimeout(refresh, 12000);
}
