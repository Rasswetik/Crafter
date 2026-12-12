/* Persist each section's filters and load market pages as they approach the viewport. */
const viewFields=['query','collection','model','backdrop','symbol','order','minPrice','maxPrice','list'];let viewUser,views={},marketObserver,viewHydrated=false;
function restoreViews(){if(!state.me||viewUser===state.me.user.id)return;viewUser=state.me.user.id;try{views=JSON.parse(localStorage.getItem('crafter-views:'+viewUser)||'{}')}catch{views={}}}
function saveView() {
    restoreViews();
    if (!['market', 'gifts'].includes(state.page)) return;
    views[state.page] = Object.fromEntries(viewFields.map(key => [key, state[key]]));
    if (state.page === 'market') views.marketSource = state.marketSource;
    try { localStorage.setItem('crafter-views:' + viewUser, JSON.stringify(views)); } catch {}
}
const viewsGo = go;
go = async function(page) {
    if (state.crafting) return;
    const oldUser = viewUser;
    restoreViews();
    if (viewHydrated && oldUser === viewUser) saveView();
    viewHydrated = true;
    if (state.page === 'craft' || page === 'craft') saveCraftDraft(page === 'craft');
    marketObserver?.disconnect();
    if (['market', 'gifts'].includes(page)) {
        const values = views[page] || {};
        for (const key of viewFields) state[key] = values[key] ?? (key === 'list' ? false : '');
        if (!state.order || (page === 'market' && views.marketSource !== state.marketSource)) {
            state.order = page === 'market' && state.marketSource === 'crafter' ? 'price asc' : 'listed_at desc';
        }
    }
    await viewsGo(page);
};
async function filterMarketByGiftTrait(key) {
    const gift = state.detailGift;
    if (!['model', 'backdrop', 'symbol'].includes(key) || !gift?.[key]) return;
    if (!giftCollection(gift) && state.catalogReady) await state.catalogReady.catch(() => {});
    if (state.detailGift !== gift || !document.querySelector('#sheet').open) return;
    const collection = giftCollection(gift);
    if (!collection && !gift.collection_id) return toast('Коллекция пока недоступна');
    restoreViews();
    const filter = {
        query: '', collection: collection?.id ?? gift.collection_id,
        model: '', backdrop: '', symbol: '', minPrice: '', maxPrice: '', [key]: gift[key],
    };
    views.market = {...views.market, ...filter};
    if (state.page === 'market') Object.assign(state, filter);
    saveView();
    closeSheet();
    await go('market');
}

const viewFilter=changedFilter;changedFilter=function(){saveView();viewFilter()};
const continuousMarket=renderMarket;renderMarket=function(){const input=document.querySelector('.search-box input'),editing=document.activeElement===input,selection=input?.selectionStart;continuousMarket();document.querySelector('.load-more')?.remove();marketObserver?.disconnect();const sentinel=document.createElement('div');sentinel.id='market-sentinel';sentinel.className='market-sentinel';sentinel.textContent=state.marketLoading?'Загрузка…':'';document.querySelector('#main').appendChild(sentinel);if(editing){const next=document.querySelector('.search-box input');next?.focus();next?.setSelectionRange(selection,selection)}marketObserver=new IntersectionObserver(entries=>{if(entries.some(e=>e.isIntersecting)&&state.marketHasMore!==false)loadMore()},{rootMargin:'180px'});if(state.marketHasMore!==false)marketObserver.observe(sentinel)};
loadMore=async function(){if(state.page!=='market'||state.marketLoading||state.marketFilterPending||state.marketHasMore===false||state.source==='demo')return;const signature=marketParams(0).toString(),ticket=filterRequest,offset=state.marketCursor||20;state.marketLoading=true;const el=document.querySelector('#market-sentinel');if(el)el.textContent='Загрузка…';marketObserver?.disconnect();try{const data=await api('market?'+marketParams(offset));if(state.page!=='market'||ticket!==filterRequest||signature!==marketParams(0).toString())return;const known=new Set(state.gifts.map(g=>g.id));const fresh=data.gifts.filter(g=>!known.has(g.id));const cursor=Number(data.next_offset);const advanced=Number.isFinite(cursor)&&cursor>offset;state.marketCursor=advanced?cursor:offset+data.gifts.length;state.marketHasMore=Boolean((data.has_more??data.gifts.length>=20)&&fresh.length&&state.marketCursor>offset);if(fresh.length){state.gifts.push(...fresh);filterGrid()}if(el){el.textContent=state.marketHasMore?'':'Все подарки загружены';el.onclick=null}if(state.marketHasMore&&state.page==='market'){const sentinel=document.querySelector('#market-sentinel');if(sentinel)marketObserver?.observe(sentinel)}}catch(e){if(el){el.textContent='Повторить загрузку';el.onclick=()=>loadMore()}}finally{state.marketLoading=false}};
const MARKET_REFRESH_INTERVAL = 4000;
const EXTERNAL_MARKET_REFRESH_INTERVAL = 15000;
let marketRefreshInFlight = false;
let nextMarketRefresh = 0;
let lastRefreshSource;
let marketPurchaseRevision = 0;

async function refreshVisibleMarket(resumed = false) {
    const grid = document.querySelector('#gifts-grid.market-lot-grid');
    const active = () => state.page === 'market' && !document.hidden && grid?.isConnected &&
        state.source !== 'demo' && state.source !== 'snapshot' && !state.marketLoading &&
        !state.marketFilterPending && !state.buying && !state.cartBuying && !bulkSelection?.expanded;
    if (marketRefreshInFlight || !active() ||
        (!resumed && lastRefreshSource === state.marketSource && Date.now() < nextMarketRefresh)) return;
    const internal = state.marketSource === 'crafter';
    const signature = marketParams().toString();
    const ticket = filterRequest;
    const purchaseRevision = marketPurchaseRevision;
    const cursor = state.marketCursor || 20;
    const current = () => active() && ticket === filterRequest && purchaseRevision === marketPurchaseRevision &&
        cursor === (state.marketCursor || 20) && signature === marketParams().toString() && grid.id === 'gifts-grid';
    nextMarketRefresh = Date.now() + (internal ? MARKET_REFRESH_INTERVAL : EXTERNAL_MARKET_REFRESH_INTERVAL);
    lastRefreshSource = state.marketSource;
    marketRefreshInFlight = true;
    try {
        const gifts = new Map();
        let first, data, offset = 0;
        do {
            const params = marketParams(offset);
            if (internal) params.set('limit', String(Math.min(120, cursor - offset)));
            else params.set('live', '1');
            data = await api('market?' + params);
            if (!current() || data.stale || data.source !== state.source) return;
            first ??= data;
            for (const gift of data.gifts) gifts.set(gift.id, gift);
            const next = Number(data.next_offset);
            if (!Number.isInteger(next) || next <= offset) return;
            offset = next;
        } while (data.has_more && offset < cursor);

        const rows = [...gifts.values()];
        const changed = rows.length !== state.gifts.length ||
            rows.some((gift, index) => JSON.stringify(gift) !== JSON.stringify(state.gifts[index]));
        state.gifts = rows;
        state.marketFacets = first.facets || {};
        state.marketFloorGram = first.collection_floor_gram;
        state.marketCursor = offset;
        state.marketHasMore = Boolean(data.has_more);
        const floor = internal && document.querySelector('[data-collection-floor]');
        if (floor) floor.textContent = Number(state.marketFloorGram) > 0 ? money(state.marketFloorGram) + ' GRAM' : '—';
        const sentinel = document.querySelector('#market-sentinel');
        if (sentinel) {
            if (state.marketHasMore) {
                sentinel.textContent = '';
                sentinel.onclick = null;
                marketObserver?.observe(sentinel);
            } else {
                marketObserver?.disconnect();
                sentinel.textContent = rows.length >= 20 ? 'Все подарки загружены' : '';
            }
        }
        if (changed) filterGrid(true);
    } catch {
        // Keep the last complete page when the connection drops or an upstream market is unavailable.
    } finally {
        marketRefreshInFlight = false;
    }
}

setInterval(refreshVisibleMarket, MARKET_REFRESH_INTERVAL);
document.addEventListener('visibilitychange', () => {
    if (!document.hidden) refreshVisibleMarket(true);
});

function giftColor(value) {
    if (typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value)) return value;
    if (typeof value === 'string' && /^[0-9]+$/.test(value)) value = Number(value);
    return Number.isInteger(value) ? '#' + (value & 0xffffff).toString(16).padStart(6, '0') : null;
}
function giftBackdropColors(gift) {
    const dark = {'Onyx Black': [0x505658, 0x24282a], Black: [0x343434, 0x101010]}[gift.backdrop];
    return [
        giftColor(gift.background?.center_color) ?? giftColor(dark?.[0]),
        giftColor(gift.background?.edge_color) ?? giftColor(dark?.[1]),
    ];
}
function giftBackdrop(gift) {
    const [center, edge] = giftBackdropColors(gift);
    return `radial-gradient(circle at 50% 40%, ${center || '#4e6289'}, ${edge || '#263346'})`;
}
const backdropCard=card;card=function(g,action='detail'){return backdropCard(g,action).replace('class="art"',`class="art" style="background:${giftBackdrop(g)}"`)};

const catalogReadySheet=openCatalogSheet;openCatalogSheet=async function(kind){if(!state.catalog.collections.length&&state.catalogReady)await state.catalogReady;return catalogReadySheet(kind)};

function craftDraftKey() {
    const userId = state.me?.user?.id;
    if (userId == null) return null;
    return 'crafter-craft:' + (state.me.demo ? 'demo:' : 'user:') + userId;
}

function restoreCraftDraft() {
    const key = craftDraftKey();
    if (!key) return false;
    try {
        const draft = JSON.parse(localStorage.getItem(key));
        if (!draft) return false;
        if (Array.isArray(draft.ids)) {
            state.selected = [...new Set(draft.ids.filter(id => typeof id === 'string'))]
                .slice(0, CRAFT_GIFT_LIMIT);
        }
        const target = draft.target;
        if (target && (typeof target.id === 'string' || Number.isSafeInteger(target.id)) &&
                typeof target.name === 'string') {
            state.target = { id: target.id, name: target.name, image: imageURL(target.image) };
            if (typeof target.listingId === 'string' && /^[1-9]\d*$/.test(String(target.number))) {
                state.target.listingId = target.listingId;
                state.target.number = target.number;
            }
        }
        return draft.resume === true;
    } catch {
        return false;
    }
}

function saveCraftDraft(resume = state.page === 'craft') {
    const key = craftDraftKey();
    if (!key) return;
    try {
        localStorage.setItem(key, JSON.stringify({
            ids: state.selected,
            target: state.target || null,
            resume
        }));
    } catch {}
}
