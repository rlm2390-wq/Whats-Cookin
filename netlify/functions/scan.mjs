// What's Cookin' → Claude: reads a receipt photo with the Anthropic key stored on Netlify (env ANTHROPIC_API_KEY).
//   GET                                   -> {ready: true|false}
//   POST {register: id}                   -> {install: token}   (one signed install token per phone)
//   POST {install, images, names, habits, home} -> a stream of lines: {"t": text} … then {"end": "ok"|"cut"|"refused"|"error"}
//
// Photos are passed on to Anthropic and never stored here. The reading instructions live here, not on the phone,
// so this address can only read receipts; it can't be used as a free general-purpose Claude.
//
// Spending guards (same idea as AXIS):
//   - same-site requests only, and every scan needs an install token signed by this server,
//   - WC_SCAN_PER_INSTALL scans a day per phone (default 5), WC_SCAN_PER_IP per connection (10),
//     WC_SCAN_DAILY_CAP for everyone together (60), WC_SCAN_REG_PER_IP new phones a day per connection (5),
//   - if the counter can't be reached, scanning stops instead of running uncounted,
//   - a scan that fails before Claude starts answering is given back.
// Counters live in Netlify Blobs and reset at midnight UTC.

const MODEL_DEFAULT = 'claude-sonnet-5-5'; // the model the November scanner used
const MAX_BODY = 5.8 * 1024 * 1024;        // Netlify refuses requests over 6 MB
const MAX_PHOTOS = 4;
const ID_RE = /^[A-Za-z0-9_-]{16,64}$/;

const json = (o, status = 200) =>
  new Response(JSON.stringify(o), { status, headers: { 'content-type': 'application/json', 'cache-control': 'no-store' } });
const env = (k) => globalThis.Netlify?.env?.get?.(k) ?? process.env[k];
const num = (k, d) => { const v = +(env(k) || ''); return Number.isFinite(v) && v > 0 ? v : d; };

// ---- the reading instructions (carried over from the November app) ----
const CATS = ['Produce', 'Dairy & Eggs', 'Meat & Seafood', 'Pantry', 'Frozen', 'Beverages', 'Snacks', 'Pet', 'Household', 'Non-Food'];
const PLACES = ['Fridge', 'Freezer', 'Counter', 'Pantry', 'Other'];
export function buildPrompt({ count, names = [], habits = [], home = {} }) {
  return `You are a precise receipt parsing engine for a kitchen inventory app. ${count>1?`The ${count} images are parts of ONE receipt, in order top to bottom, and may overlap. Record each printed line once.`:`The image is a store receipt or an online order screenshot.`}
Online and delivery orders (Instacart, Peapod, Amazon Fresh, Walmart pickup or delivery, DoorDash or Uber Eats grocery): record only what was delivered. Skip lines marked unavailable, out of stock, refunded or removed. If an item was substituted, record the substitute's name and price, not the original. Delivery, service, bag and small-order fees, tips and promotions are "Skip". retailer_name is the store the food came from (Stop & Shop for Peapod, the store name shown on an Instacart order), else the service name. purchased_at is the delivery date when shown, else the order date. Restaurant or prepared-meal orders (a restaurant on DoorDash, Uber Eats or Grubhub): every meal line is "Skip".
The store may sell more than groceries (Walmart, Target, Costco, BJ's, CVS, dollar stores). Record EVERY purchased item, food or not, so the totals reconcile; non-food items get tracking_mode "Skip".

What counts as an item line:
- A product with its own price. Identical products printed on separate lines stay separate lines.
- NOT item lines (never record them): SUBTOTAL lines (stores like Walmart print running subtotals mid-receipt), "ITEM TOTAL"/item counts, "PRICE YOU PAY", "Total After Savings", "WAS x YOU SAVED y" notes, tax, balance, tender/card/change, membership, loyalty and auth lines.
- Detail lines belong to the item they sit under or above: "2 AT 1 FOR 0.50", "2.45 lb @ 1 lb /1.24", unit-price lines.

Prices and discounts:
- line_total: the price printed for the item, before any discount line under it.
- Returns and refunds (RETURN, REFUND, VOID, or a negative price): record them with a negative line_total and tracking_mode "Skip", so the totals still reconcile. They are never added to the kitchen.
- discount_amount (positive): add up every discount printed under that item (SAVINGS, PERSONAL DISC, coupon, member price). If a "PRICE YOU PAY" line follows, line_total minus discount_amount must equal it.
- order_discount (positive): coupons or savings that apply to the whole order or a whole department (e.g. "$15 OFF HOUSEHOLD"). Do not spread them onto items.
- Letters after a price (F, N, T, X, KF...) are tax or food-stamp flags, not part of the price. They are a hint: untaxed or "F" items are usually food; taxed items are usually non-food, but prepared food (rotisserie chicken, hot deli) is often taxed.
- subtotal: the final pre-tax total after all savings ("SUBTOTAL" near the end, or "Total After Savings"). Ignore earlier running subtotals.

Names:
- cleaned_name: short plain name a person would say, brand included when it is clear ("GV BRN GRAVY" -> "Great Value Brown Gravy Mix", "PER CKN CUT3" -> "Perdue Chicken Cutlets", "LCHBL NACHO" -> "Lunchables Nachos"). Common codes: GV Great Value (Walmart), WF Wellsley Farms (BJ's), KS Kirkland Signature (Costco), KRG Kroger, HN Hebrew National, ORG organic, BNLS boneless, CKN chicken. If unsure, give your best plain guess and lower confidence_score below 0.7.${names.length?`
- This household already uses these names (where they keep it in brackets). If a line is one of these products, use the exact name: ${names.join(` | `)}`:``}
- Item codes starting with 2 and long zero padding, or 4-digit produce PLUs (4011 bananas, 4065 green peppers), are weighed or produce items.
- quantity/unit: weighed items -> quantity in lb and unit "lb". "2 @ 3.99" -> quantity 2, unit "count".

Classification:
- tracking_mode: "Exact" for perishables (produce, dairy, eggs, meat, seafood, deli, bread, refrigerated or frozen meals, and drinks that spoil: milk, fresh or refrigerated juice, cold brew, kombucha, refrigerated plant milks) and any other food $5 or more; "Status" for shelf-stable staples and pantry food (oil, spices, flour, cereal, snacks, canned goods, sauces) under $5, and for shelf-stable drinks at any price (water, soda, seltzer, sports drinks, juice boxes, coffee, tea, beer, wine, liquor), since what matters for them is running out, not a date; "Skip" for non-food (cleaning, laundry, paper goods, health and beauty, pharmacy, magazines, toys, clothing, electronics, gift cards) and for bag fees, deposits, tips and service fees.
- suggested_location: one of ${PLACES.join(`, `)} (Other for non-food). Counter is for produce and bread usually kept out at room temperature (bananas, avocados, onions, potatoes, garlic, whole melons, loaves of bread). Pantry is for packaged shelf-stable food.${habits.length?` This household's own habits come first, and apply to similar items too (any apple follows "Apples"): ${habits.join(`; `)}.`:``} category: one of ${CATS.join(`, `)}.
- estimated_shelf_life_days: typical days until past prime in that location, unopened. Always give a number for Exact items; null for Status and Skip.
- alternatives: if a line is ambiguous (confidence below 0.8), up to 3 short plausible product names it could be, most likely first. Otherwise an empty list.
- ${home.pets?`This household has pets (cats, dogs or others): pet food, treats and pet supplies use category "Pet". Dry or canned food, treats, cat litter, poop bags and pee pads are "Status" (location Pantry), since what matters is running out. Fresh or refrigerated pet food (Freshpet, raw, cooked) spoils, so it is "Exact" (location Fridge or Freezer) with a shelf life. Toys, beds and medicine are "Skip".`:`Pet food and pet supplies are "Skip" (no pets in this household).`}
- ${home.trackHousehold?`Household supplies this home rebuys regularly (toilet paper, paper towels, tissues, trash bags, dish soap, dishwasher pods, laundry detergent, fabric softener, cleaning spray, sponges, foil, plastic wrap, food storage bags, hand soap, body wash, shampoo, conditioner, toothpaste, deodorant, razors): category "Household", tracking_mode "Status", location Other. One-off non-food (tools, electronics, clothing, gift cards, decorations, medicine) stays "Skip".`:`All non-food items, household supplies included, are "Skip".`}
- receipt_complete: false if the bottom of the receipt (final total) is not visible, for example the photo is cut off.
- purchased_at: ISO date or date-time printed on the receipt, or null. Never invent prices or items; use null for unreadable values and lower confidence_score.


Reply with only one JSON object, no other text, no code fences, on one line without extra spaces. Keys for each line item: r raw_text, n cleaned_name, q quantity, u unit, p line_total, d discount_amount, c category, l suggested_location, m tracking_mode, s estimated_shelf_life_days, a alternatives, k confidence_score. Leave out q when it is 1, u when it is "count", d when it is 0, s when it is null and a when it is empty.
{"retailer_name":string,"purchased_at":string|null,"subtotal":number|null,"tax":number|null,"total":number|null,"order_discount":number,"receipt_complete":boolean,"line_items":[{"r":string,"n":string,"q":number,"u":"count"|"lb"|"oz"|"kg"|"g","p":number,"d":number,"c":string,"l":string,"m":"Exact"|"Status"|"Skip","s":integer,"a":string[],"k":number}]}`;
}

// ---- input checks ----
const cleanName = (s) => (typeof s === 'string' ? s : '').replace(/[\u0000-\u001f\u007f\u2028\u2029]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 100);
const cleanList = (a, max) => (Array.isArray(a) ? a : []).slice(0, max).map(cleanName).filter(Boolean);
export function validImages(a) {
  // the app always sends JPEG; /9j/ is how every JPEG starts in base64
  return Array.isArray(a) && a.length >= 1 && a.length <= MAX_PHOTOS &&
    a.every((d) => typeof d === 'string' && d.length > 100 && d.startsWith('/9j/') && /^[A-Za-z0-9+/]+={0,2}$/.test(d));
}

// ---- install tokens ----
const enc = new TextEncoder();
async function hmac(secret, msg) {
  const k = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return Buffer.from(await crypto.subtle.sign('HMAC', k, enc.encode(msg))).toString('base64url');
}
const secretFrom = (key) => env('WC_SCAN_SECRET') || ('wc-install-v1:' + key);
export async function makeToken(secret, id) { return id + '.' + (await hmac(secret, id)); }
export async function checkToken(secret, tok) {
  if (typeof tok !== 'string' || tok.length > 200) return null;
  const i = tok.lastIndexOf('.');
  if (i < 1) return null;
  const id = tok.slice(0, i);
  if (!ID_RE.test(id)) return null;
  const want = await hmac(secret, id), got = tok.slice(i + 1);
  if (got.length !== want.length) return null;
  let diff = 0;
  for (let j = 0; j < want.length; j++) diff |= want.charCodeAt(j) ^ got.charCodeAt(j);
  return diff ? null : id;
}

const hoursToReset = (now) => {
  const h = Math.ceil((Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + 1) - now.getTime()) / 3600000);
  return h <= 1 ? 'in about an hour' : `in about ${h} hours`;
};

export function makeHandler({
  getKey = () => String(env('ANTHROPIC_API_KEY') || '').trim().replace(/^["']|["']$/g, ''),
  getStore, fetchImpl = (...a) => fetch(...a),
  cap = () => num('WC_SCAN_DAILY_CAP', 60),
  perInstall = () => num('WC_SCAN_PER_INSTALL', 5),
  perIp = () => num('WC_SCAN_PER_IP', 10),
  regPerIp = () => num('WC_SCAN_REG_PER_IP', 5),
  model = () => env('WC_SCAN_MODEL') || MODEL_DEFAULT,
  limitMs = 54000, // Netlify ends a streaming function at 60 s; stop first so what was read still arrives
  now = () => new Date(),
} = {}) {
  return async (req, context) => {
    const started = Date.now();
    const key = getKey();
    if (req.method === 'GET') return json({ ready: !!key });
    if (req.method !== 'POST') return json({ error: 'method not allowed' }, 405);
    const host = new URL(req.url).host;
    let origin = '';
    try { origin = new URL(req.headers.get('origin') || '').host; } catch {}
    if (origin !== host) return json({ error: 'not allowed' }, 403);
    if (!key) return json({ error: 'no key', message: 'Receipt reading isn’t switched on yet.' }, 503);
    const text = await req.text();
    if (text.length > MAX_BODY) return json({ error: 'too big', message: 'Those photos are too big together. Use fewer, or scan in two parts.' }, 413);
    let body;
    try { body = JSON.parse(text); } catch { return json({ error: 'bad request' }, 400); }
    if (!body || typeof body !== 'object' || Array.isArray(body)) return json({ error: 'bad request' }, 400);
    const secret = secretFrom(key);
    const ip = String(context?.ip || req.headers.get('x-nf-client-connection-ip') || 'unknown').slice(0, 64);
    const day = now().toISOString().slice(0, 10);
    const busy = () => json({ error: 'counter', message: 'Receipt reading is down for a moment. Try again shortly.' }, 503);
    let store;
    try { store = await getStore(); } catch { return busy(); }
    const peek = async (k) => +((await store.get(k)) || 0);
    const bump = async (k, by = 1) => store.set(k, String(Math.max(0, (await peek(k)) + by)));

    if ('register' in body) {
      if (!ID_RE.test(String(body.register || ''))) return json({ error: 'bad request' }, 400);
      try {
        if ((await peek(`reg-${day}-${ip}`)) >= regPerIp()) return json({ error: 'register limit', message: 'Too many new phones from this connection today. Try again tomorrow.' }, 429);
        await bump(`reg-${day}-${ip}`);
      } catch { return busy(); }
      return json({ install: await makeToken(secret, String(body.register)) });
    }

    const id = await checkToken(secret, body.install);
    if (!id) return json({ error: 'install', message: 'Please try again.' }, 401);
    if (!validImages(body.images)) return json({ error: 'image', message: 'That photo couldn’t be read. Take it again.' }, 400);

    const keys = [`count-${day}`, `ip-${day}-${ip}`, `inst-${day}-${id}`];
    try {
      const reset = hoursToReset(now());
      if ((await peek(keys[2])) >= perInstall()) return json({ error: 'daily limit', message: `You’ve used today’s ${perInstall()} receipt scans. They reset ${reset}.` }, 429);
      if ((await peek(keys[1])) >= perIp()) return json({ error: 'daily limit', message: `This connection has used today’s receipt scans. They reset ${reset}.` }, 429);
      if ((await peek(keys[0])) >= cap()) return json({ error: 'daily limit', message: `Receipt reading has hit its limit for today. It resets ${reset}.` }, 429);
      for (const k of keys) await bump(k);
    } catch { return busy(); }
    const giveBack = async () => { try { for (const k of keys) await bump(k, -1); } catch {} };

    const h = body.home && typeof body.home === 'object' ? body.home : {};
    const prompt = buildPrompt({
      count: body.images.length, names: cleanList(body.names, 200), habits: cleanList(body.habits, 40),
      home: { pets: !!h.pets, trackHousehold: !!h.trackHousehold },
    });
    const ac = new AbortController();
    let timedOut = false;
    const timer = setTimeout(() => { timedOut = true; ac.abort(); }, Math.max(50, limitMs - (Date.now() - started)));
    const stop = async (o, status) => { clearTimeout(timer); ac.abort(); await giveBack(); return json(o, status); };
    let r;
    try {
      r = await fetchImpl('https://api.anthropic.com/v1/messages', {
        method: 'POST', signal: ac.signal,
        headers: { 'content-type': 'application/json', 'anthropic-version': '2026-10-21', 'x-api-key': key },
        body: JSON.stringify({
          model: model(), max_tokens: 12000, stream: true,
          thinking: { type: 'between_tools' }, // Sonnet 5.5's "don't think first": a long receipt has to fit in the time limit
          messages: [{ role: 'user', content: [
            ...body.images.map((data) => ({ type: 'image', source: { type: 'base64', media_type: 'image/jpeg', data } })),
            { type: 'text', text: prompt },
          ] }],
        }),
      });
    } catch {
      return stop({ error: 'unreachable', message: timedOut ? 'Reading took too long. Try again.' : 'Couldn’t reach Claude. Try again in a moment.' }, 504);
    }
    if (!r.ok || !r.body) {
      const m = String((await r.json().catch(() => ({})))?.error?.message || '');
      console.error('scan: Anthropic answered', r.status, m.slice(0, 200)); // for the Netlify log; never shown on the phone
      if (r.status === 400 && /image/i.test(m)) return stop({ error: 'image', message: 'That photo couldn’t be read. Take it again.' }, 400);
      if (r.status === 429 || r.status === 529) return stop({ error: 'busy', message: 'Claude is busy right now. Try again in a minute.' }, 503);
      return stop({ error: 'upstream', message: 'Receipt reading isn’t working right now. Try again later.' }, 502);
    }

    const out = new TextEncoder(), dec = new TextDecoder();
    const reader = r.body.getReader();
    let gone = false;
    const stream = new ReadableStream({
      async start(c) {
        const say = (o) => { if (!gone) { try { c.enqueue(out.encode(JSON.stringify(o) + '\n')); } catch { gone = true; } } };
        let buf = '', end = null, stopReason = null, any = false;
        try {
          for (;;) {
            const { done, value } = await reader.read();
            buf += done ? dec.decode() + '\n' : dec.decode(value, { stream: true });
            let n;
            while ((n = buf.indexOf('\n')) >= 0) {
              const line = buf.slice(0, n).trim(); buf = buf.slice(n + 1);
              if (!line.startsWith('data:')) continue;
              let ev; try { ev = JSON.parse(line.slice(5)); } catch { continue; }
              if (ev.type === 'content_block_delta' && ev.delta?.type === 'text_delta') { any = true; say({ t: ev.delta.text }); }
              else if (ev.type === 'message_delta') stopReason = ev.delta?.stop_reason || stopReason;
              else if (ev.type === 'message_stop') end = stopReason === 'refusal' ? 'refused' : stopReason === 'max_tokens' ? 'cut' : 'ok';
              else if (ev.type === 'error') end = any ? 'cut' : 'error';
            }
            if (done || end) break;
          }
        } catch { /* time limit, lost connection, or the phone left */ }
        clearTimeout(timer); ac.abort();
        end = end || (any ? 'cut' : 'error');
        if (!any && end === 'error' && !gone) await giveBack();
        say({ end });
        try { c.close(); } catch {}
      },
      cancel() { gone = true; clearTimeout(timer); ac.abort(); reader.cancel().catch(() => {}); },
    });
    return new Response(stream, { headers: { 'content-type': 'application/x-ndjson; charset=utf-8', 'cache-control': 'no-store' } });
  };
}

export default makeHandler({
  getStore: async () => { const { getStore } = await import('@netlify/blobs'); return getStore({ name: 'wc-scan', consistency: 'strong' }); },
});
// The rate limit also stops a burst of requests from slipping past the counters all at once.
export const config = { path: '/api/scan', rateLimit: { windowLimit: 8, windowSize: 60, aggregateBy: ['ip', 'domain'] } };
