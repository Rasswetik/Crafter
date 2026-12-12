/* Admin → «Goshan Store»: the account of the store and its separate API key (it can only withdraw gifts of that account by @username). */
(function () {
'use strict';
const e = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const box = 'padding:16px 18px;margin:0 0 14px';
const field = 'width:100%;padding:11px 13px;border-radius:14px;border:1px solid #303030;background:#1a1a1a;color:#fff;font:inherit';

function draw(content, d) {
    const account = d.account ? e(d.account.name || '') + (d.account.username ? ' @' + e(d.account.username) : '') + ' · ID ' + e(d.account.id) : 'не задан';
    content.innerHTML =
        '<div class="admin-section-intro"><h3>Goshan Store</h3><p>Отдельный API-ключ: вывод подарков с аккаунта магазина любому человеку по @username.</p></div>' +
        '<section class="admin-glass-panel" style="' + box + '"><h3 style="margin:0 0 8px">Аккаунт магазина</h3><p style="margin:0 0 10px;color:#87878b">Сейчас: ' + account + '</p>' +
        '<input data-account style="' + field + '" placeholder="@username или Telegram ID"><button type="button" class="primary" data-save style="margin-top:12px">Сохранить</button></section>' +
        '<section class="admin-glass-panel" style="' + box + '"><h3 style="margin:0 0 8px">Ключ и инструкция</h3>' +
        (d.key ? '<input data-key type="password" readonly style="' + field + '" value="' + e(d.key) + '">' +
            '<div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:12px"><button type="button" class="primary" data-copy>Скопировать ключ</button>' +
            '<button type="button" class="secondary" data-show>Показать</button><button type="button" class="secondary" data-rotate>Заменить ключ</button></div>'
            : '<p style="margin:0;color:#87878b">Ключ появится после того, как будет задан аккаунт.</p>') +
        '<p style="margin:12px 0 0;word-break:break-all">Инструкция: <a href="' + e(d.docs) + '" target="_blank" rel="noopener">' + e(d.docs) + '</a></p></section>';
    content.querySelector('[data-save]').addEventListener('click', async () => {
        const value = content.querySelector('[data-account]').value.trim();
        try { draw(content, await api('admin/goshan', {account: value, confirm: 'SET_GOSHAN'})); toast('Сохранено'); } catch (err) { toast(err.message); }
    });
    content.querySelector('[data-show]')?.addEventListener('click', () => { const k = content.querySelector('[data-key]'); k.type = k.type === 'password' ? 'text' : 'password'; });
    content.querySelector('[data-copy]')?.addEventListener('click', async () => {
        try { await navigator.clipboard.writeText(d.key); toast('Ключ скопирован'); } catch (err) { const k = content.querySelector('[data-key]'); k.type = 'text'; k.select(); }
    });
    content.querySelector('[data-rotate]')?.addEventListener('click', async () => {
        if (!confirm('Заменить ключ? Старый перестанет работать сразу.')) return;
        try { draw(content, await api('admin/goshan/rotate', {confirm: 'ROTATE_GOSHAN_KEY'})); toast('Ключ заменён'); } catch (err) { toast(err.message); }
    });
}

window.renderAdminGoshan = async function (content) {
    content.innerHTML = '<p class="admin-loading-panel">Загрузка…</p>';
    try { draw(content, await api('admin/goshan')); } catch (err) { content.innerHTML = '<p class="admin-loading-panel">' + e(err.message) + '</p>'; }
};

if (typeof adminSections === 'object') {
    adminSections.goshan = {label: 'Goshan Store', detail: 'API-ключ магазина: вывод по @username', group: 'money', glyph: 'send', render: window.renderAdminGoshan};
}
})();
