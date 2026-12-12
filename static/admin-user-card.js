/* The player's card: «Управление» (grants, balance, access), «Инвентарь» and «Операции» with their statistics. */
(function () {
'use strict';
const STATUS = {unlisted: 'В инвентаре', listed: 'На продаже', staked: 'В стейкинге', withdrawing: 'Выводится'};
const GROUPS = [['all', 'Все'], ['money', 'Деньги'], ['gifts', 'Подарки'], ['market', 'Маркет'], ['games', 'Игры'], ['rewards', 'Награды'], ['admin', 'Админ'], ['other', 'Прочее']];
const view = {days: 30, group: 'all', query: '', shown: 60, status: 'all', kind: 'all', find: '', sort: 'value', limit: 48};
const alive = (root, tab) => root.isConnected && adminConsoleState.userTab === tab;
const fmt = v => adminFmt(v);
const picture = src => { const url = src ? (imageURL(src) || (/^(https:\/\/|\/static\/)/.test(src) ? src : '')) : ''; return url ? '<img src="' + esc(url) + '" alt="" loading="lazy">' : '<span class="uc-noimg">◇</span>'; };
const day = iso => iso.slice(8, 10) + '.' + iso.slice(5, 7);

async function refreshHeader(uid) {
    try {
        const info = await api('admin/user/' + uid);
        adminConsoleState.activeUser = info;
        const cards = document.querySelectorAll('.admin-user-stats .admin-metric-card strong');
        if (cards[0]) cards[0].innerHTML = esc(fmt(info.user.balance)) + '<em> GRAM</em>';
        if (cards[1]) cards[1].innerHTML = Number(info.user.gifts) + '<em> шт.</em>';
    } catch (_) {}
}

/* a button of a dangerous action asks to be pressed twice (Telegram windows may block confirm()) */
function twice(button, question, action) {
    const label = button.textContent;
    let armed = null;
    button.onclick = async () => {
        if (!armed) {
            button.textContent = question; button.classList.add('is-armed');
            armed = setTimeout(() => { armed = null; button.textContent = label; button.classList.remove('is-armed'); }, 4000);
            return;
        }
        clearTimeout(armed); armed = null; button.disabled = true;
        try { await action(); } catch (error) { toast(error.message); }
        if (button.isConnected) { button.disabled = false; button.textContent = label; button.classList.remove('is-armed'); }
    };
}

const done = (box, text) => { box.className = 'uc-result is-ok'; box.textContent = '✓ ' + text; };
const failed = (box, text) => { box.className = 'uc-result is-bad'; box.textContent = text; };

/* ---------------- Управление ---------------- */
window.adminCardManage = async function (uid, root) {
    const u = adminConsoleState.activeUser.user;
    root.innerHTML = `<div class="uc-grid">
        <section class="admin-glass-panel uc-card uc-wide">
            <h3>Выдать NFT по ссылке</h3>
            <input class="uc-input" id="uc-link" placeholder="https://t.me/nft/PlushPepe-1234" autocomplete="off" inputmode="url">
            <div id="uc-preview" class="uc-preview-empty">Вставьте ссылку — подарок появится здесь. Выдать можно только то, что лежит на релейере или в Thermos.</div>
            <div id="uc-nft-result" class="uc-result" role="status"></div>
        </section>
        <section class="admin-glass-panel uc-card uc-wide">
            <h3>Выдать паки</h3>
            <div class="uc-packs" id="uc-packs"><p class="uc-muted">Загрузка паков…</p></div>
            <div class="uc-row"><div class="uc-stepper"><button type="button" data-step="-1" aria-label="Меньше">−</button><input id="uc-count" type="number" min="1" max="50" value="1" aria-label="Количество"><button type="button" data-step="1" aria-label="Больше">+</button></div>
            <div class="uc-chips">${[1, 3, 5, 10, 25].map(n => '<button type="button" data-count="' + n + '">' + n + '</button>').join('')}</div></div>
            <button type="button" class="uc-primary" id="uc-pack-go" disabled>Выберите пак</button>
            <div id="uc-pack-result" class="uc-result" role="status"></div>
        </section>
        <section class="admin-glass-panel uc-card">
            <h3>Баланс GRAM</h3><div class="uc-big" id="uc-balance">${esc(fmt(u.balance))}</div>
            <div class="uc-seg" id="uc-mode"><button type="button" data-mode="add" class="on">Начислить</button><button type="button" data-mode="take">Списать</button><button type="button" data-mode="set">Установить</button></div>
            <input class="uc-input" id="uc-amount" type="number" min="0" step="0.01" placeholder="Сумма" inputmode="decimal">
            <div class="uc-chips">${[1, 5, 10, 50, 100].map(n => '<button type="button" data-amount="' + n + '">' + n + '</button>').join('')}</div>
            <p class="uc-muted" id="uc-after">Перевод TON не выполняется, меняется только баланс Crafter.</p>
            <button type="button" class="uc-primary" id="uc-balance-go">Применить</button>
            <div id="uc-balance-result" class="uc-result" role="status"></div>
        </section>
        <section class="admin-glass-panel uc-card">
            <h3>Новогодние шары</h3><div class="uc-big"><span id="admin-user-ny-balance">…</span></div>
            <input class="uc-input" id="uc-balls" type="number" step="1" placeholder="Сколько шаров" inputmode="numeric">
            <div class="uc-chips">${[100, 1000, 10000].map(n => '<button type="button" data-balls="' + n + '">' + n.toLocaleString('ru-RU') + '</button>').join('')}</div>
            <div class="uc-two"><button type="button" class="uc-primary" id="uc-balls-add">Начислить</button><button type="button" class="uc-plain" id="uc-balls-take">Списать</button></div>
            <div id="uc-balls-result" class="uc-result" role="status"></div>
        </section>
        <section class="admin-glass-panel uc-card" id="uc-access"><h3>Доступ</h3><p class="uc-muted">Загрузка…</p></section>
        <section class="admin-glass-panel uc-card uc-danger-zone">
            <h3>Очистка инвентаря</h3>
            <p class="uc-muted">Удалит все подарки и паки и снимет лоты. Подарки в стейкинге, арене и на выводе останутся. Отменить нельзя.</p>
            <input class="uc-input" id="uc-clear-word" placeholder="Введите слово ОЧИСТИТЬ" autocomplete="off">
            <button type="button" class="uc-danger" id="uc-clear" disabled>Очистить инвентарь</button>
        </section>
        <section class="admin-glass-panel uc-card uc-wide"><h3>Последние действия админов</h3><div id="uc-grants"><p class="uc-muted">Загрузка…</p></div></section>
    </div>`;
    const $ = s => root.querySelector(s);
    if (typeof adminLoadUserNewYearBalls === 'function') adminLoadUserNewYearBalls(uid);

    async function loadCard() {
        let card;
        try { card = await api('admin/users/' + uid + '/card'); } catch (error) { if (root.isConnected) $('#uc-grants').textContent = error.message; return; }
        if (!alive(root, 'settings')) return;
        $('#uc-grants').innerHTML = card.grants.length ? '<div class="uc-feed">' + card.grants.map(feedRow).join('') + '</div>' : '<p class="uc-muted">За 90 дней ничего не выдавалось и не менялось.</p>';
        const ban = card.ban, box = $('#uc-access');
        box.innerHTML = '<h3>Доступ</h3><div class="uc-state ' + (ban ? 'is-bad' : 'is-ok') + '"><i></i><div><b>' + (ban ? 'Заблокирован' : 'Активен') + '</b><small>' +
            (ban ? esc(adminWhen(ban.created) + (ban.username ? ' · @' + ban.username : '')) : 'Игрок пользуется Crafter без ограничений') + '</small></div></div>' +
            (ban ? '<p class="uc-muted">Причина: ' + esc(ban.reason || 'не указана') + '</p><button type="button" class="uc-primary" id="uc-ban">Разблокировать</button>'
                 : '<input class="uc-input" id="uc-reason" maxlength="200" placeholder="Причина блокировки (необязательно)"><button type="button" class="uc-danger" id="uc-ban">Заблокировать</button>');
        twice(box.querySelector('#uc-ban'), ban ? 'Нажмите ещё раз' : 'Точно? Нажмите ещё раз', async () => {
            const reason = ban ? '' : (box.querySelector('#uc-reason').value.trim() || 'Заблокирован администратором');
            await api('admin/users/' + uid + '/ban', {banned: !ban, reason});
            toast(ban ? 'Пользователь разблокирован' : 'Пользователь заблокирован');
            await renderAdminUserDetail(uid);
        });
    }
    const changed = () => { refreshHeader(uid); loadCard(); };
    loadCard();

    /* NFT: the preview appears as soon as a whole link is in the field */
    let typing = null, asked = 0;
    function preview() {
        const link = $('#uc-link').value.trim().replace(/^(t\.me|telegram\.me)\//i, 'https://$1/').split('?')[0].replace(/\/$/, '');
        const box = $('#uc-preview'), result = $('#uc-nft-result');
        result.className = 'uc-result'; result.textContent = '';
        const found = /^https:\/\/(?:t\.me|telegram\.me)\/nft\/([A-Za-z0-9]+)-([1-9][0-9]{0,9})$/.exec(link);
        const stamp = ++asked;
        if (!found) { box.className = 'uc-preview-empty'; box.textContent = link ? 'Это не ссылка на NFT-подарок.' : 'Вставьте ссылку — подарок появится здесь.'; return; }
        const slug = found[1] + '-' + found[2];
        box.className = 'uc-preview';
        box.innerHTML = '<div class="uc-art"><img src="https://nft.fragment.com/gift/' + esc(slug.toLowerCase()) + '.webp" alt="' + esc(slug) + '"></div>' +
            '<div class="uc-meta"><b>' + esc(found[1].replace(/([a-z])([A-Z])/g, '$1 $2')) + ' #' + esc(found[2]) + '</b><small id="uc-traits"></small>' +
            '<span class="uc-tag" id="uc-where">Проверяем, где лежит подарок…</span><button type="button" class="uc-primary" id="uc-nft-go" disabled>Выдать</button></div>';
        api('admin/users/' + uid + '/nft-gift/preview?link=' + encodeURIComponent(link)).then(info => {
            if (stamp !== asked || !root.isConnected) return;
            const where = box.querySelector('#uc-where'), go = box.querySelector('#uc-nft-go');
            box.querySelector('#uc-traits').textContent = [info.model, info.backdrop].filter(Boolean).join(' · ');
            if (info.owner) { where.className = 'uc-tag is-bad'; where.textContent = 'Уже в инвентаре: ' + (info.owner.username ? '@' + info.owner.username : 'ID ' + info.owner.id); return; }
            if (!info.source) { where.className = 'uc-tag is-bad'; where.textContent = info.relayer_error ? 'Релейер не ответил, в Thermos подарка нет' : 'Нет ни на релейере, ни в Thermos'; return; }
            where.className = 'uc-tag is-ok'; where.textContent = info.source === 'relayer' ? 'Лежит на релейере' : 'Лежит в Thermos';
            go.disabled = false;
            go.onclick = async () => {
                go.disabled = true; go.textContent = 'Выдаём…';
                try {
                    await api('admin/users/' + uid + '/nft-gift', {link});
                    go.textContent = 'Выдано ✓'; go.classList.add('is-done');
                    done(result, 'Выдано: ' + slug + ' — подарок уже в инвентаре игрока');
                    changed();
                } catch (error) { go.disabled = false; go.textContent = 'Выдать'; failed(result, error.message); }
            };
        }).catch(error => {
            if (stamp !== asked || !root.isConnected) return;
            const where = box.querySelector('#uc-where'); where.className = 'uc-tag is-bad'; where.textContent = error.message;
        });
    }
    $('#uc-link').addEventListener('input', () => { clearTimeout(typing); typing = setTimeout(preview, 350); });

    /* Packs: pictures to tap, a counter, one button that says what will happen */
    let packs = [], chosen = null;
    const count = () => Math.max(1, Math.min(50, parseInt($('#uc-count').value, 10) || 1));
    function packButton() {
        const go = $('#uc-pack-go');
        go.disabled = !chosen;
        go.textContent = chosen ? 'Выдать ' + count() + ' × ' + chosen.title : 'Выберите пак';
    }
    api('admin/new-year/packs').then(data => {
        if (!root.isConnected) return;
        packs = data.packs || [];
        $('#uc-packs').innerHTML = packs.length ? packs.map((p, i) => '<button type="button" class="uc-pack" data-pack="' + i + '">' + picture(p.image_url || p.image) + '<b>' + esc(p.title) + '</b></button>').join('') : '<p class="uc-muted">Паков нет.</p>';
    }).catch(error => { if (root.isConnected) $('#uc-packs').textContent = error.message; });
    $('#uc-pack-go').onclick = async () => {
        const go = $('#uc-pack-go'), result = $('#uc-pack-result'), n = count(), pack = chosen;
        go.disabled = true; go.textContent = 'Выдаём…';
        try {
            await api('admin/users/' + uid + '/packs', {pack_id: pack.id, count: n});
            done(result, 'Выдано: ' + n + ' × ' + pack.title);
            changed();
        } catch (error) { failed(result, error.message); }
        packButton();
    };

    /* GRAM */
    let mode = 'add';
    const target = balance => { const v = Number($('#uc-amount').value); return mode === 'set' ? v : mode === 'add' ? balance + v : balance - v; };
    function after() {
        const raw = $('#uc-amount').value;
        $('#uc-after').textContent = raw === '' ? 'Перевод TON не выполняется, меняется только баланс Crafter.' : 'Станет: ' + fmt(target(Number(adminConsoleState.activeUser.user.balance))) + ' GRAM';
    }
    $('#uc-amount').oninput = after;
    twice($('#uc-balance-go'), 'Подтвердить изменение', async () => {
        const result = $('#uc-balance-result'), raw = $('#uc-amount').value;
        if (raw === '' || !(Number(raw) >= 0) || (mode !== 'set' && Number(raw) === 0)) return failed(result, 'Введите сумму');
        const fresh = await api('admin/user/' + uid);            // count from the balance of this very moment, not of the opened page
        const next = Math.round(target(Number(fresh.user.balance)) * 100) / 100;
        if (next < 0) return failed(result, 'Нельзя списать больше, чем есть: на балансе ' + fmt(fresh.user.balance));
        await api('admin/users/' + uid + '/balance', {balance: next.toFixed(2)});
        $('#uc-balance').textContent = fmt(next); $('#uc-amount').value = '';
        done(result, 'Баланс: ' + fmt(next) + ' GRAM');
        await refreshHeader(uid); after(); loadCard();
    });

    /* New Year balls */
    async function balls(sign) {
        const amount = Math.trunc(Number($('#uc-balls').value)), result = $('#uc-balls-result');
        if (!(amount > 0) || amount > 1000000000) return failed(result, 'Введите количество шаров');
        const answer = await api('admin/new-year/wallet', {user_id: uid, balls: String(sign * amount), donate: '0', tinsel: '0'});
        $('#admin-user-ny-balance').textContent = Number(answer.balance.balls).toLocaleString('ru-RU') + ' шаров';
        $('#uc-balls').value = '';
        done(result, (sign > 0 ? 'Начислено ' : 'Списано ') + amount.toLocaleString('ru-RU') + ' шаров');
        loadCard();
    }
    twice($('#uc-balls-add'), 'Подтвердить', () => balls(1));
    twice($('#uc-balls-take'), 'Подтвердить', () => balls(-1));

    /* Clearing */
    $('#uc-clear-word').oninput = e => { $('#uc-clear').disabled = e.target.value.trim().toUpperCase() !== 'ОЧИСТИТЬ'; };
    $('#uc-clear').onclick = async () => {
        $('#uc-clear').disabled = true;
        try {
            const r = await api('admin/users/' + uid + '/inventory/clear', {confirm: 'CLEAR_INVENTORY'});
            toast('Удалено: ' + r.removed + (r.kept ? ', осталось в работе: ' + r.kept : ''));
            await renderAdminUserDetail(uid);
        } catch (error) { toast(error.message); }
    };

    root.querySelector('.uc-grid').addEventListener('click', event => {
        const b = event.target.closest('button');
        if (!b) return;
        if (b.dataset.pack !== undefined) { chosen = packs[Number(b.dataset.pack)]; root.querySelectorAll('.uc-pack').forEach(x => x.classList.toggle('on', x === b)); $('#uc-pack-result').textContent = ''; $('#uc-pack-result').className = 'uc-result'; packButton(); }
        if (b.dataset.step) { $('#uc-count').value = Math.max(1, Math.min(50, count() + Number(b.dataset.step))); packButton(); }
        if (b.dataset.count) { $('#uc-count').value = b.dataset.count; packButton(); }
        if (b.dataset.mode) { mode = b.dataset.mode; root.querySelectorAll('#uc-mode button').forEach(x => x.classList.toggle('on', x === b)); after(); }
        if (b.dataset.amount) { $('#uc-amount').value = b.dataset.amount; after(); }
        if (b.dataset.balls) $('#uc-balls').value = b.dataset.balls;
    });
    $('#uc-count').oninput = packButton;
};

/* ---------------- charts (one series each, so no legend: the title names it) ---------------- */
function chart(series, value, kind, label) {
    const points = series.map((x, i) => ({i, date: x.date, v: value(x)}));
    if (!points.some(p => p.v !== null && p.v !== 0)) return '<p class="uc-muted uc-chart-none">За этот период данных нет.</p>';
    const W = 640, H = 170, L = 42, R = 8, T = 10, B = 22, n = points.length;
    const max = Math.max(...points.map(p => p.v || 0), 1);
    const x = i => L + (W - L - R) * (i + 0.5) / n, y = v => T + (H - T - B) * (1 - v / max);
    const grid = [0, 0.5, 1].map(f => '<line x1="' + L + '" x2="' + (W - R) + '" y1="' + y(max * f) + '" y2="' + y(max * f) + '" class="uc-grid-line"/><text x="' + (L - 6) + '" y="' + (y(max * f) + 4) + '" text-anchor="end">' + esc(fmt(max * f)) + '</text>').join('');
    let marks = '';
    if (kind === 'bar') {
        const width = Math.max(1.5, Math.min(22, (W - L - R) / n - 2)), base = y(0);
        marks = points.filter(p => p.v > 0).map(p => { const top = y(p.v), r = Math.min(4, width / 2, base - top), l = x(p.i) - width / 2;
            return '<path class="uc-mark" d="M' + l + ' ' + base + 'V' + (top + r) + 'Q' + l + ' ' + top + ' ' + (l + r) + ' ' + top + 'H' + (l + width - r) + 'Q' + (l + width) + ' ' + top + ' ' + (l + width) + ' ' + (top + r) + 'V' + base + 'Z"/>'; }).join('');
    } else {
        const known = points.filter(p => p.v !== null);
        marks = '<polyline class="uc-line" points="' + known.map(p => x(p.i) + ',' + y(p.v)).join(' ') + '"/>' + (known.length < 20 ? known.map(p => '<circle class="uc-dot" cx="' + x(p.i) + '" cy="' + y(p.v) + '" r="4"/>').join('') : '');
    }
    const hits = points.map(p => '<rect class="uc-hit" x="' + (x(p.i) - (W - L - R) / n / 2) + '" y="' + T + '" width="' + ((W - L - R) / n) + '" height="' + (H - T - B) + '" data-tip="' + esc(day(p.date) + ' · ' + (p.v === null ? 'нет записей' : fmt(p.v) + ' ' + label)) + '"/>').join('');
    const ticks = points.filter(p => p.i % Math.max(1, Math.ceil(n / 7)) === 0).map(p => '<text x="' + x(p.i) + '" y="' + (H - 6) + '" text-anchor="middle">' + day(p.date) + '</text>').join('');
    return '<svg class="uc-chart" viewBox="0 0 ' + W + ' ' + H + '" role="img">' + grid + marks + ticks + hits + '</svg><div class="uc-tip">Наведите или нажмите на день</div>';
}
function hovers(root) {
    root.querySelectorAll('.uc-chart').forEach(svg => {
        const tip = svg.nextElementSibling;
        const show = event => { const t = event.target.closest('.uc-hit'); if (t) tip.textContent = t.dataset.tip; };
        svg.addEventListener('pointermove', show); svg.addEventListener('pointerdown', show);
    });
}
const bars = rows => { const max = Math.max(...rows.map(r => r[1]), 1); return '<div class="uc-bars">' + rows.map(([name, v]) => '<div class="uc-bar"><span>' + esc(name) + '</span><i><b style="width:' + (v / max * 100).toFixed(1) + '%"></b></i><em>' + esc(fmt(v)) + '</em></div>').join('') + '</div>'; };

function feedRow(x) {
    const amount = x.amount ? (x.signed && Number(x.amount) > 0 ? '+' : '') + fmt(x.amount) + ' GRAM' : '';
    return '<div class="uc-op"><div class="uc-op-art">' + picture(x.image) + '</div><div class="uc-op-main"><b>' + esc(x.title) + '</b><small>' + esc(x.detail || '') + '</small></div>' +
        '<div class="uc-op-side"><b class="' + (x.signed ? (Number(x.amount) < 0 ? 'is-minus' : 'is-plus') : '') + '">' + esc(amount) + '</b><small>' + esc(adminWhen(x.created)) + '</small></div></div>';
}

/* ---------------- Операции ---------------- */
window.adminCardOperations = async function (uid, root) {
    root.innerHTML = '<div class="admin-loading-panel">Загружаем операции…</div>';
    let data;
    try { data = await api('admin/users/' + uid + '/operations?days=' + view.days); } catch (error) { if (root.isConnected) root.textContent = error.message; return; }
    if (!alive(root, 'operations')) return;
    const counts = data.items.reduce((m, x) => (m[x.group] = (m[x.group] || 0) + 1, m), {});
    if (view.group !== 'all' && !counts[view.group]) view.group = 'all';
    root.innerHTML = `<div class="uc-seg uc-period">${[[7, '7 дней'], [30, '30 дней'], [90, '90 дней'], [0, 'Всё время']].map(([d, t]) => '<button type="button" data-days="' + d + '" class="' + (view.days === d ? 'on' : '') + '">' + t + '</button>').join('')}</div>
        <div class="uc-tiles">${adminMetric('Операций', data.totals.count, '')}${adminMetric('Пополнил', fmt(data.totals.deposits), 'GRAM')}${adminMetric('Вывел подарков', data.totals.gifts_out, '')}${adminMetric('Открыл паков', data.totals.packs, '')}</div>
        <div class="uc-grid">
            <section class="admin-glass-panel uc-card"><h3>Операций по дням</h3>${chart(data.series, x => x.count, 'bar', 'оп.')}</section>
            <section class="admin-glass-panel uc-card"><h3>Баланс GRAM на конец дня</h3>${chart(data.series, x => x.balance === null ? null : Number(x.balance), 'line', 'GRAM')}</section>
        </div>
        <section class="admin-glass-panel uc-card">
            <div class="uc-chips uc-filter">${GROUPS.filter(([k]) => k === 'all' || counts[k]).map(([k, t]) => '<button type="button" data-group="' + k + '" class="' + (view.group === k ? 'on' : '') + '">' + t + ' <em>' + (k === 'all' ? data.items.length : counts[k]) + '</em></button>').join('')}</div>
            <input class="uc-input" id="uc-find" placeholder="Поиск: подарок, номер, действие" value="${esc(view.query)}">
            <div id="uc-list"></div>
        </section>`;
    function list() {
        const q = view.query.trim().toLowerCase();
        const rows = data.items.filter(x => (view.group === 'all' || x.group === view.group) && (!q || (x.title + ' ' + x.detail).toLowerCase().includes(q)));
        root.querySelector('#uc-list').innerHTML = rows.length ? '<div class="uc-feed">' + rows.slice(0, view.shown).map(feedRow).join('') + '</div>' +
            (rows.length > view.shown ? '<button type="button" class="uc-plain" data-more="1">Показать ещё (' + (rows.length - view.shown) + ')</button>' : '') +
            (data.truncated ? '<p class="uc-muted">Показаны последние 3000 записей.</p>' : '') : '<p class="uc-muted">Таких операций нет.</p>';
    }
    list(); hovers(root);
    root.querySelector('#uc-find').oninput = e => { view.query = e.target.value; view.shown = 60; list(); };
    root.onclick = event => {
        const b = event.target.closest('button');
        if (!b || adminConsoleState.userTab !== 'operations') return;
        if (b.dataset.days !== undefined) { view.days = Number(b.dataset.days); view.shown = 60; adminCardOperations(uid, root); }
        else if (b.dataset.group) { view.group = b.dataset.group; view.shown = 60; root.querySelectorAll('.uc-filter button').forEach(x => x.classList.toggle('on', x === b)); list(); }
        else if (b.dataset.more) { view.shown += 100; list(); }
    };
};

/* ---------------- Инвентарь ---------------- */
window.adminCardInventory = async function (uid, root) {
    root.innerHTML = '<div class="admin-loading-panel">Загружаем инвентарь…</div>';
    let data;
    try { data = await api('admin/users/' + uid + '/stock'); } catch (error) { if (root.isConnected) root.textContent = error.message; return; }
    if (!alive(root, 'inventory')) return;
    const all = data.gifts, nfts = all.filter(x => x.kind === 'nft'), packs = all.filter(x => x.kind === 'pack');
    const worth = nfts.reduce((s, x) => s + Number(x.value || 0), 0);
    const tally = (items, key) => Object.entries(items.reduce((m, x) => (m[key(x)] = (m[key(x)] || 0) + 1, m), {})).sort((a, b) => b[1] - a[1]);
    const byValue = Object.entries(nfts.reduce((m, x) => (m[x.name] = (m[x.name] || 0) + Number(x.value || 0), m), {})).filter(x => x[1] > 0).sort((a, b) => b[1] - a[1]).slice(0, 6);
    root.innerHTML = `<div class="uc-tiles">${adminMetric('Всего предметов', all.length, '')}${adminMetric('NFT', nfts.length, '')}${adminMetric('Паки', packs.length, '')}${adminMetric('Оценка NFT', fmt(worth), 'GRAM', 'Цена из учёта или floor')}</div>
        <div class="uc-grid">
            <section class="admin-glass-panel uc-card"><h3>Где лежат (шт.)</h3>${all.length ? bars(tally(all, x => STATUS[x.status] || x.status)) : '<p class="uc-muted">Инвентарь пуст.</p>'}</section>
            <section class="admin-glass-panel uc-card"><h3>Самые дорогие коллекции (GRAM)</h3>${byValue.length ? bars(byValue) : '<p class="uc-muted">Оценить нечего.</p>'}</section>
        </div>
        <section class="admin-glass-panel uc-card">
            <div class="uc-chips uc-filter" id="uc-kinds">${[['all', 'Все'], ['nft', 'NFT'], ['pack', 'Паки'], ['star', 'Обычные']].filter(([k]) => k === 'all' || all.some(x => x.kind === k)).map(([k, t]) => '<button type="button" data-kind="' + k + '">' + t + '</button>').join('')}</div>
            <div class="uc-row uc-controls"><input class="uc-input" id="uc-find" placeholder="Поиск: название, модель, номер" value="${esc(view.find)}">
            <select class="uc-input" id="uc-status"><option value="all">Любой статус</option>${Object.entries(STATUS).map(([k, t]) => '<option value="' + k + '">' + t + '</option>').join('')}</select>
            <select class="uc-input" id="uc-sort"><option value="value">Сначала дорогие</option><option value="name">По названию</option></select></div>
            <div id="uc-items"></div>
        </section>`;
    root.querySelector('#uc-status').value = view.status;
    root.querySelector('#uc-sort').value = view.sort;
    if (view.kind !== 'all' && !all.some(x => x.kind === view.kind)) view.kind = 'all';
    function list() {
        root.querySelectorAll('#uc-kinds button').forEach(b => b.classList.toggle('on', b.dataset.kind === view.kind));
        const q = view.find.trim().toLowerCase();
        const rows = all.filter(x => (view.kind === 'all' || x.kind === view.kind) && (view.status === 'all' || x.status === view.status) &&
            (!q || (x.name + ' ' + x.model + ' ' + x.backdrop + ' #' + x.number).toLowerCase().includes(q)));
        rows.sort(view.sort === 'name' ? (a, b) => a.name.localeCompare(b.name) : (a, b) => Number(b.value || 0) - Number(a.value || 0));
        root.querySelector('#uc-items').innerHTML = rows.length ? '<div class="uc-items">' + rows.slice(0, view.limit).map(x =>
            '<article class="uc-item"><div class="uc-item-art">' + picture(x.image) + '<span class="uc-badge is-' + esc(x.status) + '">' + esc(STATUS[x.status] || x.status) + '</span></div>' +
            '<b>' + esc(x.name) + (x.number ? ' <small>#' + esc(x.number) + '</small>' : '') + '</b><small>' + esc([x.model, x.backdrop].filter(Boolean).join(' · ')) + '</small>' +
            '<em>' + (x.value ? fmt(x.value) + ' GRAM' : '') + '</em>' +
            (x.status === 'unlisted' ? '<button type="button" class="uc-plain" data-remove="' + esc(x.id) + '">Удалить</button>' : '') +
            (x.status === 'staked' ? '<button type="button" class="uc-plain" data-unstake="' + esc(x.id) + '">Из стейкинга</button>' : '') + '</article>').join('') + '</div>' +
            (rows.length > view.limit ? '<button type="button" class="uc-plain" data-more="1">Показать ещё (' + (rows.length - view.limit) + ')</button>' : '') : '<p class="uc-muted">Ничего не найдено.</p>';
        root.querySelectorAll('[data-remove]').forEach(b => twice(b, 'Точно удалить?', async () => {
            await api('admin/users/' + uid + '/gifts/remove', {gift_id: b.dataset.remove, confirm: 'REMOVE_GIFT'});
            toast('Удалено из учёта Crafter'); await refreshHeader(uid); await adminCardInventory(uid, root);
        }));
        root.querySelectorAll('[data-unstake]').forEach(b => twice(b, 'Точно?', async () => {
            await api('admin/users/' + uid + '/gifts/unstake', {gift_id: b.dataset.unstake, confirm: 'UNSTAKE_GIFT'});
            toast('Подарок разблокирован'); await adminCardInventory(uid, root);
        }));
    }
    list();
    root.querySelector('#uc-find').oninput = e => { view.find = e.target.value; view.limit = 48; list(); };
    root.querySelector('#uc-status').onchange = e => { view.status = e.target.value; list(); };
    root.querySelector('#uc-sort').onchange = e => { view.sort = e.target.value; list(); };
    root.onclick = event => {
        const b = event.target.closest('button');
        if (!b || adminConsoleState.userTab !== 'inventory') return;
        if (b.dataset.kind) { view.kind = b.dataset.kind; view.limit = 48; list(); }
        else if (b.dataset.more) { view.limit += 96; list(); }
    };
};
})();
