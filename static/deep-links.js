/* Links to the sections of the app from Telegram: https://t.me/<bot>?startapp=market opens the market, ...=gifts the gifts, and so on.
   The parameter is the name of the section; an unknown parameter is ignored. Only the main page is redirected, so there is no loop. */
(function () {
    var SECTIONS = {
        market: '/market', gifts: '/gifts', hub: '/hub', craft: '/craft', upgrade: '/upgrade', arena: '/arena',
        staking: '/staking', profile: '/profile', season: '/season', wallet: '/wallet', deposit: '/deposit',
        withdraw: '/withdraw', cart: '/cart', auctions: '/auctions', author: '/author', season_market: '/season/market'
    };
    function go(param) {
        var path = Object.prototype.hasOwnProperty.call(SECTIONS, param) ? SECTIONS[param] : '';
        if (path && location.pathname === '/') location.replace(path + location.hash);
        return !!path;
    }
    try {
        var raw = new URLSearchParams(location.hash.slice(1) + '&' + location.search.slice(1)).get('tgWebAppStartParam');
        if (raw && go(raw)) return;
    } catch (e) {}
    var tries = 0, timer = setInterval(function () {
        tries++;
        try {
            var tg = window.Telegram && window.Telegram.WebApp;
            if (tg && tg.initDataUnsafe) {
                clearInterval(timer);
                if (tg.initDataUnsafe.start_param) go(tg.initDataUnsafe.start_param);
            }
        } catch (e) {}
        if (tries > 40) clearInterval(timer);
    }, 100);
})();