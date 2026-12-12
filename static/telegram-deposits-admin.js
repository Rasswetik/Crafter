let relayerProfileRefreshAttempted = false;
const relayerFallbackAvatar = '/static/assets/anvil-mark.webp';

function relayerStatusText(item) {
    return ({
        credited: 'Зачислено',
        baseline: 'Был до подключения',
        anonymous: 'Анонимный перевод',
        unmatched: 'Отправитель не зарегистрирован',
        duplicate: 'Уже в инвентаре'
    })[item] || item;
}
function relayerHistoryItem(item) {
    const gift = item.gift || {};
    const photo = imageURL(gift.image) || relayerFallbackAvatar;
    const name = [gift.name, gift.number ? '#' + gift.number : ''].filter(Boolean).join(' ');
    const url = /^https:\/\/(?:t\.me|telegram\.me)\/nft\/[a-zA-Z0-9_-]+$/.test(gift.telegram_url || '')
        ? gift.telegram_url : '';
    const time = new Date((Number(item.received) || 0) * 1000);
    const date = Number.isFinite(time.getTime()) ? time.toLocaleString('ru-RU', {
        day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'
    }) : '';
    const status = relayerStatusText(item.status);
    return `<div class="relayer-history-row">
        <div class="relayer-gift-image"><img src="${esc(photo)}" alt="" loading="lazy" onerror="this.src='/static/assets/anvil-mark.webp';this.onerror=null"></div>
        <div class="relayer-gift-copy">
            <b>${url ? `<a href="${esc(url)}" rel="noopener noreferrer" target="_blank">${esc(name)}</a>` : esc(name)}</b>
            <small>${esc(status)}${item.sender_id ? ' · ID ' + esc(item.sender_id) : ''}</small>
        </div>
        <time>${esc(date)}</time>
    </div>`;
}
function relayerConfiguration(info) {
    const label = info.api_credentials_source === 'relayer' ? 'Сохранены в Relayer' :
        info.api_credentials_source === 'render' ? 'Заданы на сервере' : 'Не указаны';
    return `<details class="relayer-config" ${info.api_credentials_source === 'missing' ? 'open' : ''}>
        <summary>
            <span class="relayer-summary-icon">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
                  <path d="M12 2v2m0 16v2M4 12H2m20 0h-2M5 5l1.5 1.5m11 11L19 19M19 5l-1.5 1.5m-11 11L5 19"/><circle cx="12" cy="12" r="5"/>
                </svg>
            </span>
            <span><strong>Настройки подключения</strong><small>API, эмодзи и авторизация</small></span>
            <svg class="relayer-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>
        </summary>
        <div class="relayer-config-inner">
            <p class="relayer-config-description">API ID и API Hash: ${esc(label)}. Ключ шифрования сессии: ${info.session_key_configured ? 'настроен' : 'не настроен'}.</p>
            <form id="relayer-settings-form" autocomplete="off" onsubmit="event.preventDefault();saveRelayerSettings()">
                <label class="form-label">API ID<input class="field" id="relayer-api-id" type="text" inputmode="numeric" pattern="[0-9]*" maxlength="16" autocomplete="off" placeholder="Ваш API ID"></label>
                <label class="form-label">API Hash<input class="field" id="relayer-api-hash" type="password" minlength="32" maxlength="32" autocomplete="new-password" autocapitalize="off" spellcheck="false" placeholder="${info.api_credentials_source === 'missing' ? '32 символа' : 'Сохранён — для замены введите заново'}"></label>
                <label class="form-label">Эмодзи уведомления<input class="field" id="relayer-emoji" type="text" maxlength="16" value="${esc(info.notification_emoji || '🎁')}" placeholder="🎁"></label>
                <button class="primary" type="submit">Сохранить настройки</button>
            </form>
            <p class="relayer-config-description">API-ключи хранятся зашифрованно. Для замены ключей сначала сбросьте Relayer. Существующую сессию и пароли здесь не показываем.</p>
        </div>
    </details>`;
}

function relayerReadiness(r) {
    if (!r) return '';
    const when = r.ready_at ? new Date(r.ready_at * 1000).toLocaleString('ru-RU', {day:'2-digit', month:'long', hour:'2-digit', minute:'2-digit'}) : '';
    const age = r.session_age_days != null ? 'Возраст сессии: ' + r.session_age_days + ' дн.' : '';
    const extra = [age, when ? 'Станет готов: ' + when : ''].filter(Boolean).join(' · ');
    return `<section class="relayer-readiness ${r.ready ? 'is-ready' : 'is-wait'}">
        <span class="relayer-readiness-dot" aria-hidden="true"></span>
        <div><b>${r.ready ? 'Релейер готов: вывод подарков в Telegram работает' : 'Релейер не готов: вывод подарков с маркета в Telegram недоступен'}</b>
        <small>${esc(r.ready ? (extra || r.message) : r.message + (extra ? '. ' + extra : ''))}. Партнёры видят это в API (GET /relayer).</small></div>
    </section>`;
}

let relayerLoginMethod = 'qr';
let relayerResendTimer = null;
let relayerQrTimer = null;
let relayerQrShown = '';

function relayerQrLibrary() {
    if (window.QRCode) return Promise.resolve();
    return new Promise((resolve, reject) => {
        const script = document.createElement('script');
        script.src = 'https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js';
        script.onload = resolve;
        script.onerror = () => reject(Error('Не удалось загрузить генератор QR (cdnjs). Проверьте интернет или используйте вход по номеру'));
        document.head.appendChild(script);
    });
}
async function relayerQrStart() {
    relayerLoginBusy(true, 'Готовим QR-код…');
    try {
        await relayerQrLibrary();
        relayerQrShown = '';
        await relayerPost('qr-start', {});
        relayerLoginBusy(false);
        relayerQrPoll();
    } catch (error) {
        relayerLoginError(error);
    }
}
async function relayerQrPoll() {
    clearTimeout(relayerQrTimer);
    const box = document.querySelector('#relayer-qr-box');
    if (!box) return;
    let state;
    try {
        state = await api('admin/telegram-deposits/qr-status');
    } catch (_) {
        relayerQrTimer = setTimeout(relayerQrPoll, 3000);
        return;
    }
    const note = document.querySelector('#relayer-qr-note');
    const start = document.querySelector('#relayer-qr-start');
    if (!box.isConnected) return;
    if (state.status === 'password' || state.status === 'done') {
        relayerQrShown = '';
        await renderTelegramDeposits();
        toast(state.status === 'done' ? 'Relayer подключён по QR' : 'QR принят. Введите пароль 2FA');
        return;
    }
    if (state.status === 'waiting' && state.url) {
        if (state.url !== relayerQrShown) {
            await relayerQrLibrary().catch(() => {});
            box.innerHTML = '';
            if (window.QRCode) {
                new QRCode(box, {text: state.url, width: 224, height: 224, colorDark: '#111216', colorLight: '#ffffff',
                                 correctLevel: QRCode.CorrectLevel.M});
            } else {
                box.textContent = 'Генератор QR не загрузился';
            }
            relayerQrShown = state.url;
        }
        box.classList.add('is-live');
        if (note) note.textContent = 'Ждём сканирования… QR обновится через ' + state.expires_in + ' с';
        if (start) start.hidden = true;
    } else if (state.status === 'starting') {
        if (note) note.textContent = 'Подключаемся к Telegram…';
        if (start) start.hidden = true;
    } else {
        box.classList.remove('is-live');
        box.innerHTML = '<span>QR появится здесь</span>';
        relayerQrShown = '';
        if (start) start.hidden = false;
        if (note) {
            note.textContent = state.status === 'expired' ? 'Время ожидания вышло. Покажите QR ещё раз.' :
                               state.status === 'error' ? state.error : '';
            note.classList.toggle('is-error', state.status === 'error');
        }
        return;
    }
    relayerQrTimer = setTimeout(relayerQrPoll, 2000);
}

function relayerStep(number, title, state) {
    return `<li class="relayer-step is-${state}"><span>${state === 'done' ? '✓' : number}</span><b>${esc(title)}</b></li>`;
}
function relayerConnectCard(info) {
    const login = info.login || {step: 'phone'};
    const keys = info.api_credentials_source !== 'missing';
    const stage = !keys ? 1 : login.step === 'phone' ? 2 : login.step === 'code' ? 3 : 4;
    const steps = `<ol class="relayer-steps">
        ${relayerStep(1, 'API-ключи', stage > 1 ? 'done' : 'current')}
        ${relayerStep(2, 'Аккаунт', stage > 2 ? 'done' : stage === 2 ? 'current' : 'todo')}
        ${relayerStep(3, 'Код', stage > 3 ? 'done' : stage === 3 ? 'current' : 'todo')}
        ${relayerStep(4, '2FA', stage === 4 ? 'current' : 'todo')}
    </ol>`;
    let body;
    if (!keys) {
        body = `<p class="relayer-config-description">Сначала укажите API ID и API Hash (их выдаёт my.telegram.org → API development tools) в настройках подключения ниже.</p>
            <button type="button" class="primary" onclick="const d=document.querySelector('.relayer-config');d.open=true;d.scrollIntoView({behavior:'smooth'})">Открыть настройки</button>`;
    } else if (login.step === 'code') {
        body = `<div class="relayer-sent">
                <b>Код отправлен на ${esc(login.phone || '')}</b>
                <span>${esc(login.destination || '')}</span>
                ${String(login.destination || '').startsWith('в приложение') ? `<span class="relayer-sent-tip">Не пришло? Telegram иногда не доставляет такие коды сторонним приложениям. Нажмите «Другой номер» и войдите через вкладку «QR-код».</span>` : ''}
            </div>
            <label class="form-label">Код из Telegram<input id="tg-deposit-code" class="field relayer-code-field" inputmode="numeric" autocomplete="one-time-code" maxlength="8" placeholder="•••••" onkeydown="if(event.key==='Enter')telegramDepositLogin('verify-code')"></label>
            <button type="button" class="primary" data-login-busy onclick="telegramDepositLogin('verify-code')">Подтвердить код</button>
            <div class="relayer-login-row">
                <button type="button" class="secondary" id="relayer-resend" data-login-busy data-resend-in="${Number(login.resend_in) || 0}" onclick="telegramDepositLogin('resend')">Отправить ещё раз</button>
                <button type="button" class="secondary" data-login-busy onclick="telegramDepositCancel()">Другой номер</button>
            </div>
            <p class="relayer-config-description">Не вводите код в чатах и не пересылайте его — Telegram сразу аннулирует такой код. Повторная отправка не создаёт новый вход, поэтому полученный код остаётся рабочим до переотправки.</p>`;
    } else if (login.step === 'password') {
        body = `<div class="relayer-sent"><b>Включена двухэтапная проверка</b><span>Код принят. Введите облачный пароль аккаунта${login.password_hint ? ' (подсказка: ' + esc(login.password_hint) + ')' : ''}.</span></div>
            <label class="form-label">Пароль 2FA<input id="tg-deposit-password" class="field" type="password" autocomplete="current-password" onkeydown="if(event.key==='Enter')telegramDepositLogin('verify-password')"></label>
            <button type="button" class="primary" data-login-busy onclick="telegramDepositLogin('verify-password')">Войти</button>
            <button type="button" class="secondary relayer-wide" data-login-busy onclick="telegramDepositCancel()">Отменить вход</button>`;
    } else {
        const phone = relayerLoginMethod === 'phone';
        const tab = (key, title) => `<button type="button" role="tab" class="${relayerLoginMethod === key ? 'is-active' : ''}" onclick="relayerLoginMethod='${key}';renderTelegramDeposits()">${title}</button>`;
        body = `<div class="relayer-tabs" role="tablist">${tab('qr', 'QR-код')}${tab('phone', 'По номеру')}${tab('session', 'Сессия')}</div>
            ${relayerLoginMethod === 'qr' ? `<div class="relayer-qr">
                    <div id="relayer-qr-box" class="relayer-qr-box"><span>QR появится здесь</span></div>
                    <p id="relayer-qr-note" class="relayer-qr-note"></p>
                </div>
                <button type="button" class="primary" id="relayer-qr-start" data-login-busy onclick="relayerQrStart()">Показать QR-код</button>
                <ol class="relayer-qr-steps">
                    <li>Откройте Telegram на телефоне, где этот аккаунт уже открыт</li>
                    <li>Настройки → Устройства → <b>Подключить устройство</b></li>
                    <li>Наведите камеру на QR. Код обновляется сам каждые ~30 с</li>
                </ol>`
            : phone ? `<label class="form-label">Номер телефона аккаунта<input id="tg-deposit-phone" class="field" type="tel" autocomplete="tel" placeholder="+79990000000" onkeydown="if(event.key==='Enter')telegramDepositLogin('send-code')"></label>
                <button type="button" class="primary" data-login-busy onclick="telegramDepositLogin('send-code')">Получить код</button>
                <p class="relayer-config-description">Нажмите один раз и дождитесь ответа — до 30 секунд. Каждый новый запрос аннулирует предыдущий код.</p>`
            : `<label class="form-label">StringSession (Telethon)<textarea id="tg-deposit-session" class="field relayer-session-field" rows="3" autocomplete="off" spellcheck="false" placeholder="1BVts..."></textarea></label>
                <button type="button" class="primary" data-login-busy onclick="telegramDepositImport()">Подключить сессию</button>
                <p class="relayer-config-description">Сессия должна быть создана с теми же API ID / API Hash. После подключения больше нигде её не запускайте — иначе Telegram её отзовёт.</p>`}`;
    }
    return `<section class="relayer-connect">
        <div class="relayer-connect-head"><h3>Подключение Relayer</h3><span>Аккаунт, на который пользователи отправляют подарки</span></div>
        ${steps}
        <p id="tg-login-feedback" class="relayer-login-feedback" role="alert"></p>
        ${body}
    </section>`;
}
function relayerStartResendTimer() {
    clearInterval(relayerResendTimer);
    const button = document.querySelector('#relayer-resend');
    if (!button) return;
    let left = Number(button.dataset.resendIn) || 0;
    const tick = () => {
        if (!button.isConnected) return clearInterval(relayerResendTimer);
        button.disabled = left > 0 || button.dataset.busy === '1';
        button.textContent = left > 0 ? 'Ещё раз через ' + left + ' с' : 'Отправить ещё раз';
        left -= 1;
        if (left < -1) clearInterval(relayerResendTimer);
    };
    tick();
    relayerResendTimer = setInterval(tick, 1000);
}
// Login steps wait for Telegram (connection, a possible move to another data centre): the shared api() gives up after 12 s,
// the browser then shows an error while the server has already sent the code, and a second click invalidates it.
async function relayerPost(path, body) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 75000);
    try {
        const headers = {'Content-Type': 'application/json', 'X-Telegram-Init-Data': telegramInitData()};
        if (!headers['X-Telegram-Init-Data'] && crafterWebSession()) headers['X-Crafter-Web-Session'] = crafterWebSession();
        const response = await fetch('/api/admin/telegram-deposits/' + path, {
            method: 'POST', signal: controller.signal, headers, body: JSON.stringify(body || {})});
        let data = {};
        try { data = await response.json(); } catch (_) {}
        if (!response.ok) {
            const error = Error(data.error || data.description || 'Ошибка запроса (' + response.status + ')');
            error.status = response.status;
            throw error;
        }
        return data;
    } catch (error) {
        if (error.name === 'AbortError') throw Error('Telegram долго не отвечает. Обновите страницу, прежде чем запрашивать код снова — он мог уже прийти.');
        throw error;
    } finally {
        clearTimeout(timer);
    }
}
function relayerLoginBusy(busy, text) {
    document.querySelectorAll('[data-login-busy]').forEach(button => {
        button.dataset.busy = busy ? '1' : '';
        button.disabled = busy;
    });
    if (!busy) relayerStartResendTimer();
    const out = document.querySelector('#tg-login-feedback');
    if (out) { out.textContent = text || ''; out.classList.toggle('is-error', false); }
}
function relayerLoginError(error) {
    relayerLoginBusy(false);
    const out = document.querySelector('#tg-login-feedback');
    const text = relayerErrorText(error);
    if (out) { out.textContent = text; out.classList.add('is-error'); }
    toast(text);
}
async function renderTelegramDeposits(content = document.querySelector('#admin-content')) {
    if (!content) return;
    let info = await api('admin/telegram-deposits');
    const history = await api('admin/telegram-deposits/history');
    if (!content.isConnected) return;
    // Refresh the verified @username once for sessions connected on older versions.
    if (info.connected && !info.account_username && !relayerProfileRefreshAttempted) {
        relayerProfileRefreshAttempted = true;
        try {
            const checked = await api('admin/telegram-deposits/check', {});
            if (checked.connected) info = {...info, ...checked};
        } catch (_) {}
    }
    const username = String(info.account_username || '').replace(/^@/, '').trim();
    const handle = username ? '@' + username : (info.account_id ? 'ID ' + info.account_id : 'Аккаунт не подключён');
    const credited = Number(info.totals.credited || 0);
    const unmatched = Number(info.totals.unmatched || 0) + Number(info.totals.anonymous || 0);
    const total = credited + unmatched + Number(info.totals.baseline || 0) + Number(info.totals.duplicate || 0);
    const lastCheck = info.last_scan ? new Date(info.last_scan * 1000).toLocaleString('ru-RU', {
        day:'2-digit',month:'long',hour:'2-digit',minute:'2-digit'
    }) : 'Ещё не проверялось';
    const connected = Boolean(info.connected);
    const avatar = relayerFallbackAvatar;
    content.innerHTML = `<div class="relayer-dashboard">
        <section class="relayer-hero">
            <div class="relayer-overline">
                <span>CRAFTER <span class="relayer-overline-sep">/</span> RELAYER</span>
                <span class="relayer-state ${connected ? 'is-online' : 'is-offline'}">
                    <span></span> ${connected ? 'Активен' : 'Не подключён'}
                </span>
            </div>
            <div class="relayer-account">
                <div class="relayer-avatar">
                    <img src="${avatar}" alt="Аватар Crafter" width="92" height="92">
                    ${connected ? '<span class="relayer-avatar-online" aria-hidden="true"></span>' : ''}
                </div>
                <h3>Crafter Relayer</h3>
                <p class="relayer-username">${esc(handle)}</p>
                <div class="relayer-account-status">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                        <path d="M20 6 9 17l-5-5"/>
                    </svg>
                    <span>${connected ? 'Telegram подключён' : 'Подключите Telegram, чтобы принимать подарки'}</span>
                </div>
            </div>
            <div class="relayer-hero-bottom">
                <span class="relayer-detail-label">СТАТУС МОНИТОРИНГА</span>
                <strong>${connected ? (info.baseline_done ? 'Мониторинг включён' : 'Ожидает первую синхронизацию') : 'Нет подключения'}</strong>
                <small>${connected ? 'Отслеживаем новые коллекционные NFT-подарки' : 'История сохраняется после подключения'}</small>
            </div>
        </section>
        ${relayerReadiness(info.readiness)}
        ${connected ? '' : relayerConnectCard(info)}

        <section class="relayer-overview" aria-label="Статистика Relayer">
            <div><strong>${credited}</strong><span>Зачислено</span></div>
            <div><strong>${unmatched}</strong><span>Без получателя</span></div>
            <div><strong>${total}</strong><span>Всего записей</span></div>
        </section>

        <div class="relayer-actions">
            <button class="primary relayer-check-deposits" type="button" onclick="telegramDepositAction('sync')" ${connected ? '' : 'disabled'}>
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2.3 6M20 4v7h-7"/></svg>
                Проверить пополнения
            </button>
            <button class="relayer-check-connect" type="button" onclick="telegramDepositAction('check')" ${connected ? '' : 'disabled'}>
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>
                Проверить связь
            </button>
        </div>
        <p class="relayer-checked">Последняя проверка: ${esc(lastCheck)}.</p>
        ${info.last_error ? `<p class="relayer-issue">${esc(info.last_error)}</p>` : ''}
        <p id="tg-deposit-feedback" class="relayer-feedback" role="status"></p>

        <section class="relayer-credit">
            <h4>Зачислить NFT по ссылке</h4>
            <p class="relayer-config-description">Подарок добавится в инвентарь игрока, только если он действительно лежит на аккаунте Relayer (проверяется сейчас) или в инвентаре Thermos.</p>
            <label class="form-label">Telegram ID игрока<input id="credit-user" class="field" inputmode="numeric" autocomplete="off" placeholder="например 5257227756"></label>
            <label class="form-label">Ссылка на NFT<input id="credit-url" class="field" autocomplete="off" spellcheck="false" placeholder="https://t.me/nft/Название-123"></label>
            <button type="button" class="primary" onclick="relayerCreditLink()">Зачислить игроку</button>
            <button type="button" class="secondary" onclick="relayerRecover()">Найти и зачислить пропущенные подарки</button>
            <p class="relayer-config-description">Кнопка выше просматривает все подарки на релейере, которые ещё никому не зачислены (например, переданные до обновления), и возвращает их тем, кто их отправил. Отправитель должен хотя бы раз открыть приложение.</p>
            <p id="credit-feedback" class="relayer-feedback" role="status"></p>
        </section>

        <section class="relayer-history">
            <div class="relayer-history-head">
                <div><h3>История пополнений</h3><span>Все принятые NFT-подарки</span></div>
                <button type="button" class="relayer-refresh-history" aria-label="Обновить историю" title="Обновить" onclick="renderTelegramDeposits()">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2.3 6M20 4v7h-7"/></svg>
                </button>
            </div>
            <div class="relayer-history-list">
                ${history.items.length ? history.items.map(relayerHistoryItem).join('') :
                    `<div class="relayer-empty">
                        <span class="relayer-empty-gift">
                          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="3" y="9" width="18" height="12" rx="2"/><path d="M2 9h20M12 9v12M12 9C4 9 6 3 10 5c1 .5 2 3 2 4Zm0 0c8 0 6-6 2-4-1 .5-2 3-2 4Z"/></svg>
                        </span>
                        <b>Подарков пока нет</b>
                        <span>Новые пополнения появятся здесь автоматически</span>
                    </div>`}
            </div>
        </section>
        ${relayerConfiguration(info)}
        ${connected || (info.login && info.login.step !== 'phone') ? `<button type="button" class="relayer-disconnect" onclick="telegramDepositAction('disconnect')">Сбросить Relayer</button>` : ''}
        <p class="relayer-footnote">Подарки зачисляются только зарегистрированным отправителям с подтверждённым Telegram ID. Анонимные поступления сохраняются в истории для проверки.</p>
    </div>`;
    relayerStartResendTimer();
    relayerQrShown = '';
    if (document.querySelector('#relayer-qr-box')) relayerQrPoll();   // resume a QR login that is already running
}

async function telegramDepositAction(action) {
    if (action === 'disconnect' && !confirm('Сбросить Relayer? Сессия и незавершённый вход будут удалены, приём подарков остановится до нового подключения. История и API-ключи останутся.')) return;
    const status = document.querySelector('#tg-deposit-feedback');
    if (status) status.textContent = 'Проверяем…';
    try {
        const result = await api('admin/telegram-deposits/' + action, {});
        if (action === 'check' && !result.connected) throw Error('Сессия недействительна');
        const message = action === 'sync' ? (result.busy ? 'Мониторинг уже выполняется' : 'Проверено: ' + result.scanned + ', зачислено: ' + result.credited) :
             action === 'check' ? 'Telegram подключён' : 'Relayer сброшен — можно подключить заново';
        await renderTelegramDeposits();
        document.querySelector('#tg-deposit-feedback').textContent = message;
        toast(message);
    } catch (error) {
        if (status) status.textContent = relayerErrorText(error);
        toast(relayerErrorText(error));
    }
}

async function relayerRecover() {
    const out = document.querySelector('#credit-feedback');
    if (out) out.textContent = 'Проверяем релейер…';
    try {
        const r = await api('admin/telegram-deposits/recover', {});
        const list = r.credited.map(x => x.name + ' #' + x.number + ' → ' + x.user_id).join('; ');
        const text = r.credited.length ? 'Зачислено: ' + r.credited.length + ' (' + list + ')'
            : 'Новых подарков для зачисления нет. Пропущено: без отправителя ' + r.skipped.no_sender +
              ', отправитель не открывал приложение ' + r.skipped.not_registered + ', уже зачислены ' + r.skipped.already;
        if (out) out.textContent = text;
        toast(text);
    } catch (error) {
        if (out) out.textContent = error.message;
        toast(error.message);
    }
}
async function relayerCreditLink() {
    const out = document.querySelector('#credit-feedback');
    if (out) out.textContent = 'Проверяем подарок…';
    try {
        const r = await api('admin/telegram-deposits/credit-link', {
            user_id: document.querySelector('#credit-user').value.trim(), url: document.querySelector('#credit-url').value.trim()});
        const text = 'Готово: ' + r.gift.name + ' #' + r.gift.number + ' зачислен (' + (r.where === 'relayer' ? 'найден на релейере' : 'найден в Thermos') + ')';
        if (out) out.textContent = text;
        toast(text);
        document.querySelector('#credit-url').value = '';
    } catch (error) {
        if (out) out.textContent = error.message;
        toast(error.message);
    }
}
async function telegramDepositImport() {
    const input = document.querySelector('#tg-deposit-session');
    const session = (input?.value || '').replace(/\s+/g, '');
    if (!session) return relayerLoginError(Error('Вставьте строку сессии'));
    relayerLoginBusy(true, 'Проверяем сессию в Telegram…');
    try {
        await relayerPost('import-session', {session});
        await renderTelegramDeposits();
        toast('Relayer подключён');
    } catch (error) {
        relayerLoginError(error);
    }
}
async function telegramDepositCancel() {
    relayerLoginBusy(true, 'Отменяем вход…');
    try {
        await relayerPost('cancel-login', {});
        await renderTelegramDeposits();
    } catch (error) {
        relayerLoginError(error);
    }
}
async function telegramDepositLogin(action) {
    const value = selector => (document.querySelector(selector)?.value || '').trim();
    let body, wait;
    if (action === 'send-code') {
        body = {phone: value('#tg-deposit-phone')};
        if (!/^\+[1-9][\d\s()\-]{6,20}$/.test(body.phone)) return relayerLoginError(Error('Укажите номер в формате +79990000000'));
        wait = 'Запрашиваем код у Telegram… не нажимайте повторно';
    } else if (action === 'resend') {
        action = 'send-code'; body = {resend: true}; wait = 'Просим Telegram отправить код ещё раз…';
    } else if (action === 'verify-code') {
        body = {code: value('#tg-deposit-code').replace(/\D/g, '')};
        if (body.code.length < 4) return relayerLoginError(Error('Введите код из Telegram'));
        wait = 'Проверяем код…';
    } else {
        body = {password: document.querySelector('#tg-deposit-password')?.value || ''};
        if (!body.password) return relayerLoginError(Error('Введите пароль 2FA'));
        wait = 'Проверяем пароль…';
    }
    relayerLoginBusy(true, wait);
    try {
        const result = await relayerPost(action, body);
        const message = result.step === 'password' ? 'Код принят. Введите пароль 2FA' :
                        result.step === 'code' ? 'Код отправлен' : 'Relayer подключён';
        await renderTelegramDeposits();
        const out = document.querySelector('#tg-login-feedback') || document.querySelector('#tg-deposit-feedback');
        if (out) out.textContent = message;
        document.querySelector('#tg-deposit-code, #tg-deposit-password')?.focus();
        toast(message);
    } catch (error) {
        relayerLoginError(error);
        // An expired code ends the login on the server: redraw so the phone step comes back.
        if (error.status === 400 || error.status === 409) {
            const state = await api('admin/telegram-deposits').catch(() => null);
            if (state && state.login && state.login.step === 'phone' && document.querySelector('#tg-deposit-code, #tg-deposit-password')) {
                await renderTelegramDeposits();
                const out = document.querySelector('#tg-login-feedback');
                if (out) { out.textContent = relayerErrorText(error); out.classList.add('is-error'); }
            }
        }
    }
}

function relayerErrorText(error) {
    if (error.status === 401) return 'Авторизация админки Telegram истекла. Заново откройте Crafter через Telegram и перейдите в админ-панель.';
    return error.message || 'Не удалось выполнить запрос';
}

async function saveRelayerSettings() {
    const form = document.querySelector('#relayer-settings-form');
    if (!form || !form.reportValidity()) return;
    const id = document.querySelector('#relayer-api-id').value.trim();
    const hash = document.querySelector('#relayer-api-hash').value.trim();
    const emoji = document.querySelector('#relayer-emoji').value.trim();
    if (!!id !== !!hash) {
        toast('Введите API ID и API Hash вместе или оставьте оба поля пустыми.');
        return;
    }
    if (id && (!/^[1-9][0-9]{0,15}$/.test(id) || !/^[a-fA-F0-9]{32}$/.test(hash))) {
        toast('API ID должен быть числом, а API Hash — 32 шестнадцатеричных символа.');
        return;
    }
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    try {
        await api('admin/telegram-deposits/credentials', {api_id: id, api_hash: hash, emoji});
        toast('Настройки Relayer сохранены');
        await renderTelegramDeposits();
    } catch (error) {
        toast(relayerErrorText(error));
        const status = document.querySelector('#tg-deposit-feedback');
        if (status) status.textContent = relayerErrorText(error);
    } finally {
        if (button.isConnected) button.disabled = false;
    }
}
