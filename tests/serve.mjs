// node tests/serve.mjs [port] — serves web/ plus the real scan function with a FAKE Claude (no key, no cost).
// POST /__test {mode, limits, text} picks what the fake Claude does and clears the counters; GET /__test shows what it was sent.
import http from 'node:http';
import { readFile } from 'node:fs/promises';
import { join, normalize, extname, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { makeHandler } from '../netlify/functions/scan.mjs';
const PORT = +(process.argv[2] || 8780), WEB = join(dirname(fileURLToPath(import.meta.url)), '..', 'web');
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json', '.png': 'image/png' };
export const ANSWER = { retailer_name: 'Stop & Shop', purchased_at: null, subtotal: 31.06, tax: 0.62, total: 31.68, order_discount: 1, receipt_complete: true, line_items: [
  { r: 'PER CKN CUT3', n: 'Perdue Chicken Cutlets', p: 9.49, d: 2, c: 'Meat & Seafood', l: 'Fridge', m: 'Exact', s: 3, k: .95 },
  { r: 'BANANA 4011', n: 'Bananas', q: 2.37, u: 'lb', p: 1.14, c: 'Produce', l: 'Counter', m: 'Exact', s: 5, k: .97 },
  { r: 'GRK YOG', n: 'Greek Yogurt', q: 2, p: 5.98, c: 'Dairy & Eggs', l: 'Fridge', m: 'Exact', s: 14, k: .93 },
  { r: 'GV BRN GRAVY', n: 'Great Value Brown Gravy Mix', p: 0.98, c: 'Pantry', l: 'Pantry', m: 'Status', k: .9 },
  { r: 'GLNDA', n: 'Glenda Farms Milk', p: 2.51, c: 'Dairy & Eggs', l: 'Fridge', m: 'Exact', s: 7, a: ['Glenda Farms Cream', 'Gouda Cheese'], k: .42 },
  { r: 'BNTY PPR TWL', n: 'Bounty Paper Towels', p: 12.99, c: 'Household', l: 'Other', m: 'Status', k: .96 },
  { r: 'DISNEY ADVEN', n: 'Disney Adventures Magazine', p: 3.55, c: 'Non-Food', l: 'Other', m: 'Skip', k: .9 },
  { r: 'RETURN SODA', n: 'Soda', p: -2.58, c: 'Beverages', l: 'Pantry', m: 'Skip', k: .9 }] };
let mode = 'ok', custom = null, limits = {}, mem = new Map(), sent = [], aborted = 0;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fake = async (_u, o) => {
  sent.push(JSON.parse(o.body));
  if (mode === 'down') throw new Error('net');
  if (mode === 'busy') return new Response('{"error":{"message":"overloaded"}}', { status: 529 });
  if (mode === 'badkey') return new Response('{"error":{"message":"invalid x-api-key SECRET"}}', { status: 401 });
  const text = mode === 'custom' ? custom : mode === 'garbled' ? 'Sorry, here is the receipt: {"retailer_name": "Sto' : JSON.stringify(ANSWER);
  const cut = mode === 'cut' ? text.indexOf('BNTY') : mode === 'dies' ? text.indexOf('GLNDA') : text.length;
  const e = new TextEncoder(); let dead = false;
  o.signal.addEventListener('abort', () => { if (!dead) aborted++; dead = true; });
  return new Response(new ReadableStream({ async start(c) {
    const ev = (x) => { if (!dead) try { c.enqueue(e.encode(`event: ${x.type}\ndata: ${JSON.stringify(x)}\n\n`)); } catch {} };
    ev({ type: 'message_start', message: {} }); ev({ type: 'ping' });
    if (mode === 'silent') { dead = true; c.close(); return; }
    for (let i = 0; i < cut; i += 37) { ev({ type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: text.slice(i, Math.min(cut, i + 37)) } }); if (mode === 'slow') await sleep(120); if (dead) { try { c.error(new Error('aborted')); } catch {} return; } }
    if (mode === 'dies') { await sleep(60); dead = true; c.error(new Error('lost')); return; }
    ev({ type: 'message_delta', delta: { stop_reason: mode === 'refuse' ? 'refusal' : mode === 'cut' ? 'max_tokens' : 'end_turn' } }); ev({ type: 'message_stop' }); dead = true; c.close();
  } }), { status: 200 });
};
const mk = () => makeHandler({ getKey: () => (mode === 'nokey' ? '' : limits.key || 'sk-ant-SERVER'), fetchImpl: fake, limitMs: limits.ms || 54000, perInstall: () => limits.phone || 5, perIp: () => limits.ip || 1000, cap: () => limits.all || 1000, regPerIp: () => 1000,
  getStore: async () => { if (mode === 'nostore') throw new Error('x'); return { get: async (k) => mem.get(k) ?? null, set: async (k, v) => { mem.set(k, v); } }; } });
http.createServer(async (q, s) => {
  const u = new URL(q.url, `http://${q.headers.host}`), body = await new Promise((r) => { const b = []; q.on('data', (d) => b.push(d)); q.on('end', () => r(Buffer.concat(b))); });
  if (u.pathname === '/__test') { if (q.method === 'POST') { const j = JSON.parse(body.toString()); mode = j.mode || 'ok'; custom = j.text ?? null; limits = j.limits || {}; if (!j.keep) { mem = new Map(); sent = []; aborted = 0; } } s.setHeader('content-type', 'application/json'); return s.end(JSON.stringify({ sent: sent.map((x) => ({ ...x, messages: undefined, images: x.messages[0].content.length - 1, sizes: x.messages[0].content.slice(0, -1).map((i) => i.source.data.length), prompt: x.messages[0].content.at(-1).text })), aborted, mem: [...mem] })); }
  if (u.pathname === '/api/scan') {
    const r = await mk()(new Request(u, { method: q.method, headers: q.headers, body: q.method === 'GET' ? undefined : body }), { ip: '1.2.3.4' });
    s.writeHead(r.status, Object.fromEntries(r.headers)); const rd = r.body.getReader(); s.on('close', () => rd.cancel().catch(() => {}));
    for (;;) { const { done, value } = await rd.read().catch(() => ({ done: true })); if (done) break; s.write(value); } return s.end();
  }
  const f = normalize(u.pathname === '/' ? '/index.html' : u.pathname);
  try { const d = await readFile(join(WEB, f)); s.writeHead(200, { 'content-type': TYPES[extname(f)] || 'application/octet-stream' }); s.end(d); } catch { s.writeHead(404); s.end(); }
}).listen(PORT, () => console.log('serving on ' + PORT));
