"""Break-it pass for What's Cookin' — a careless, impatient, hostile user. Tries to break the app, not to prove it works.
Serve web/ first:  node tests/serve.mjs &   then:  python3 tests/break.py
Every finding prints as BREAK with what happened. Fix, then add a check to run.py so it stays fixed."""
import sys, json, time, random, datetime
from playwright.sync_api import sync_playwright
BASE = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].startswith('http') else 'http://localhost:8780/index.html'
CHROME = '/usr/bin/google-chrome'
FIND = []
def brk(area, what): FIND.append((area, what)); print('BREAK', area, '—', what)

def new(b, vp=None, tz='America/New_York'):
    ctx = b.new_context(viewport=vp or {'width': 375, 'height': 812}, accept_downloads=True, service_workers='block', timezone_id=tz)
    ctx.route('**/*', lambda r: r.continue_() if r.request.url.startswith('http://localhost') else r.abort())
    p = ctx.new_page(); errs = []
    p.on('pageerror', lambda e: errs.append(str(e))); p.on('console', lambda m: errs.append('console: ' + m.text) if m.type == 'error' else None)
    p.on('dialog', lambda d: d.accept())
    p.goto(BASE); p.wait_for_timeout(150)
    return ctx, p, errs
S = lambda p: p.evaluate("JSON.parse(localStorage.getItem('whats_cookin_v1')||'null')")
def act(p, a, v=None, i=0):
    loc = p.locator(f'[data-a="{a}"]' + (f'[data-v="{v}"]' if v else ''))
    if loc.count() <= i: return False
    loc.nth(i).click(); return True
def screen_junk(p, area):
    t = p.locator('body').inner_text()
    for bad in ['undefined', 'NaN', '[object Object]', 'null days', 'Infinity']:
        if bad in t: brk(area, f'"{bad}" on screen: …{t[max(0,t.find(bad)-60):t.find(bad)+40]!r}…')
    dup = p.evaluate("(()=>{const ids=[...document.querySelectorAll('[id]')].map(e=>e.id);return ids.filter((x,i)=>ids.indexOf(x)!==i)})()")
    if dup: brk(area, f'duplicate page ids {set(dup)}')
    w = p.evaluate('document.documentElement.scrollWidth'); vw = p.evaluate('innerWidth')
    if w > vw + 1: brk(area, f'page wider than the screen ({w} > {vw})')

def form_add(p, name, kind='food', loc=None, days='', qty='', cost=''):
    act(p, 'addHand')
    if kind != 'food': act(p, 'addKind', kind)
    p.fill('#addName', name)
    if kind == 'food':
        if loc: p.select_option('#addLoc', loc)
        p.fill('#addDays', str(days)); p.fill('#addQty', str(qty)); p.fill('#addCost', str(cost))
    act(p, 'saveAdd'); p.wait_for_timeout(15)
    msg = p.locator('#addErr').inner_text() if p.locator('#addErr').count() else ''
    if p.locator('.sheet').count(): act(p, 'close')
    return msg

def run(b):
    # 1) Bulk through the real form: 220 things, every kind and place, weird but valid names
    ctx, p, errs = new(b); act(p, 'startKitchen')
    names = ['Zoë’s Müsli', "O'Brien soda bread", 'جبنة بيضاء', 'חלב', '🍕 pizza night', 'Ham & cheese', 'Milk "2%"', '  padded  ', 'x', 'A' * 80, 'Ünïcödé ñame', 'Ice cream 🍦🍦', '1', '100% juice', '<b>bold</b>', "'; DROP TABLE items;--"]
    kinds = ['food'] * 8 + ['staple', 'household']
    t0 = time.time(); n_ok = 0
    for i in range(220):
        k = kinds[i % len(kinds)]; nm = (f'{i} ' if k != 'food' else '') + names[i % len(names)]
        msg = form_add(p, nm, k, ['fridge', 'freezer', 'counter', 'pantry'][i % 4], random.choice(['', 1, 3, 30, 730]), random.choice(['', 1, 2, 0.5, 12]), random.choice(['', 0, 2.5, 4999]))
        if msg: brk('bulk add', f'valid entry refused: {nm!r} → {msg}')
        else: n_ok += 1
    secs = time.time() - t0
    s = S(p); got = len(s['items'])
    if got != n_ok: brk('bulk add', f'{n_ok} accepted but {got} saved')
    if any(i['name'] != i['name'].strip() for i in s['items']): brk('bulk add', 'names saved with spaces around them')
    for tab in ['kitchen', 'shop', 'report']:
        t1 = time.time(); act(p, 'tab', tab); ms = (time.time() - t1) * 1000
        if ms > 600: brk('speed', f'{tab} took {ms:.0f} ms with {got} items')
        screen_junk(p, f'{tab} with {got} items')
    act(p, 'tab', 'kitchen'); act(p, 'view', 'list'); screen_junk(p, 'list view'); act(p, 'view', 'vault')
    if p.evaluate('!!window.__p') : brk('safety', 'code in a name ran')
    print(f'  bulk: {n_ok} added through the form in {secs:.1f}s')
    # 2) Tap storm: 400 random taps on whatever is on screen (skip file pickers), data must stay sane
    random.seed(7); taps = 0
    for _ in range(600):
        els = p.locator('[data-a]:visible')
        n = els.count()
        if not n: break
        e = els.nth(random.randrange(n)); a = e.get_attribute('data-a')
        if a in ('restorePick', 'backup', 'csv', 'phCam', 'phPick'): continue
        try: e.click(timeout=800); taps += 1
        except Exception: pass
        if random.random() < 0.05: p.keyboard.press('Escape')
        if random.random() < 0.03: p.reload(); p.wait_for_timeout(80)
    s = S(p)
    if s is None: brk('tap storm', 'app data gone after random taps')
    else:
        bad = [i for i in s['items'] if not isinstance(i.get('qty'), (int, float)) or i['qty'] < 0 or i.get('status') not in ('open', 'finished', 'tossed')]
        if bad: brk('tap storm', f'{len(bad)} items left in a broken state, e.g. {bad[0]}')
        if len({i["id"] for i in s['items']}) != len(s['items']): brk('tap storm', 'two items share an id')
    screen_junk(p, 'after tap storm')
    print(f'  tap storm: {taps} taps')
    if errs: brk('tap storm', 'page errors: ' + errs[-1][:150])
    ctx.close()

    # 3) Impatient double taps: the same button twice fast
    ctx, p, errs = new(b); act(p, 'startKitchen')
    p.evaluate("()=>{addItem({name:'Eggs',kind:'food',loc:'fridge',days:5,qty:3});addItem({name:'Milk',kind:'food',loc:'fridge',days:5});const o=addItem({name:'Oil',kind:'staple'});o.stock='out';save();render()}")
    act(p, 'addHand'); p.fill('#addName', 'Butter'); p.locator('[data-a=saveAdd]').dblclick(); p.wait_for_timeout(100)
    if len([i for i in S(p)['items'] if i['name'] == 'Butter']) != 1: brk('double tap', 'double-tapping Add to kitchen added it twice (or not at all)')
    if p.locator('.sheet').count(): act(p, 'close')
    eid = next(i['id'] for i in S(p)['items'] if i['name'] == 'Eggs')
    p.evaluate("(id)=>sheet('item',{id})", eid); p.locator('[data-a=useSome]').dblclick(); p.wait_for_timeout(100)
    q = next(i for i in S(p)['items'] if i['name'] == 'Eggs')['qty']
    if q not in (1, 2): brk('double tap', f'double-tap Used one: qty {q}')
    if p.locator('.sheet').count(): act(p, 'close')
    mid = next(i['id'] for i in S(p)['items'] if i['name'] == 'Milk')
    p.evaluate("(id)=>sheet('item',{id})", mid); p.locator('[data-a=toss]').dblclick(); p.wait_for_timeout(100)
    m = next(i for i in S(p)['items'] if i['name'] == 'Milk')
    if len([h for h in m['hist'] if h['t'] == 'tossed']) > 1: brk('double tap', 'Tossed twice logged twice')
    act(p, 'tab', 'shop'); oid = next(i['id'] for i in S(p)['items'] if i['name'] == 'Oil')
    p.locator(f'[data-a=gotAuto][data-id="{oid}"]').click(); p.locator('[data-a=doneShop]').dblclick(); p.wait_for_timeout(100)
    if errs: brk('double tap', 'page errors: ' + errs[-1][:150])
    # undo after things moved on
    act(p, 'tab', 'kitchen')
    p.evaluate("()=>{const it=addItem({name:'Ham',kind:'food',loc:'fridge',days:3});save();render()}")
    hid = next(i['id'] for i in S(p)['items'] if i['name'] == 'Ham')
    p.evaluate("(id)=>sheet('item',{id})", hid); act(p, 'toss')
    p.locator(f'[data-a=open][data-id="{hid}"]').count() == 0
    p.evaluate("()=>{const it=S.items.find(i=>i.name==='Ham');removeItem(it)}")  # removed while the toss Undo is still showing
    p.evaluate("()=>{U.toastAct&&U.toastAct.run()}")
    hams = [i for i in S(p)['items'] if i['name'] == 'Ham']
    if len(hams) > 1: brk('undo', 'Undo after a later change made two copies of Ham')
    screen_junk(p, 'double taps / undo')
    ctx.close()

    # 4) Edge input: numbers and dates people actually type
    ctx, p, errs = new(b); act(p, 'startKitchen')
    for days, want_ok in [('1e3', False), ('0.4', False), ('.5', False), ('2.5', True), ('730', True), ('731', False), ('00007', True)]:
        msg = form_add(p, f'Days {days}', 'food', 'fridge', days)
        if want_ok and msg: brk('edge input', f'"Good for" {days!r} refused: {msg}')
        if not want_ok and not msg:
            it = next((i for i in S(p)['items'] if i['name'] == f'Days {days}'), None)
            d = (datetime.datetime.fromisoformat(it['useBy'].replace('Z', '+00:00')) - datetime.datetime.fromisoformat(it['added'].replace('Z', '+00:00'))).days if it else None
            if d is None or d < 1 or d > 730: brk('edge input', f'"Good for" {days!r} accepted and gave {d} days')
    for qty in ['0.001', '1e2', '99.9999', '-0']:
        msg = form_add(p, f'Qty {qty}', 'food', 'fridge', '', qty)
        it = next((i for i in S(p)['items'] if i['name'] == f'Qty {qty}'), None)
        if it and (it['qty'] <= 0 or it['qty'] > 99): brk('edge input', f'How many {qty!r} saved as {it["qty"]}')
    for cost in ['1e3', '0.001', '4999.999']:
        form_add(p, f'Cost {cost}', 'food', 'fridge', '', '', cost)
        it = next((i for i in S(p)['items'] if i['name'] == f'Cost {cost}'), None)
        if it and it['cost'] is not None and (it['cost'] > 5000 or round(it['cost'], 2) != it['cost']): brk('edge input', f'Cost {cost!r} saved as {it["cost"]}')
    # use-by box: ancient, far future, cleared
    p.evaluate("()=>{addItem({name:'Dated',kind:'food',loc:'fridge',days:5});save();render()}")
    did = next(i['id'] for i in S(p)['items'] if i['name'] == 'Dated')
    for val in ['1800-01-01', '9999-12-31', '']:
        p.evaluate("(id)=>sheet('item',{id})", did)
        p.evaluate("([v])=>{const e=document.getElementById('usebyIn');e.value=v;e.dispatchEvent(new Event('change',{bubbles:true}))}", [val])
        p.wait_for_timeout(60)
        u = next(i for i in S(p)['items'] if i['name'] == 'Dated')['useBy']
        if val == '1800-01-01' and u and u.startswith('1800'): brk('edge input', 'use-by 1800 accepted')
        if val == '9999-12-31' and u and u.startswith('9999'): brk('edge input', 'use-by 9999 accepted')
        if p.locator('.sheet').count(): act(p, 'close')
    screen_junk(p, 'edge input')
    # shopping box: very long, emoji-only, invisible
    act(p, 'tab', 'shop')
    for t in ['\u200b\u200b', '🍌', 'B' * 300]:
        p.fill('#list-in', t); p.press('#list-in', 'Enter'); p.wait_for_timeout(40)
    L = S(p)['list']
    if any(len(x['name']) > 80 for x in L): brk('shopping list', 'name over 80 characters saved')
    if any(not x['name'].strip('\u200b') for x in L): brk('shopping list', 'invisible-only item saved')
    screen_junk(p, 'shopping list edge')
    if errs: brk('edge input', 'page errors: ' + errs[-1][:150])
    ctx.close()

    # 5) Hostile and huge backups
    ctx, p, errs = new(b); act(p, 'startKitchen')
    p.evaluate("()=>{addItem({name:'Keep me',kind:'food',loc:'fridge',days:5});save()}")
    hostile = [
        ('proto pollution', {"app": "whats-cookin", "kind": "kitchen-backup", "version": 2, "data": json.loads('{"items":[{"id":"__proto__","name":"x"}],"__proto__":{"polluted":1},"settings":{"__proto__":{"polluted":1}}}')}),
        ('wrong types', {"app": "whats-cookin", "kind": "kitchen-backup", "version": 2, "data": {"items": "nope", "list": {"a": 1}, "settings": [1, 2], "onboarded": "yes"}}),
        ('item garbage', {"app": "whats-cookin", "kind": "kitchen-backup", "version": 2, "data": {"items": [None, 5, "x", {"id": 1, "name": {"a": 1}}, {"id": "ok1", "name": "Good", "qty": "abc", "cost": -5, "useBy": "not a date", "added": "garbage", "loc": "garage", "kind": "weapon", "stock": "lots", "hist": "x"}], "list": [None, {"name": None}, {"name": "<img src=x onerror=window.__p=1>"}]}}),
        ('settings garbage', {"app": "whats-cookin", "kind": "kitchen-backup", "version": 2, "data": {"items": [], "settings": {"adults": -4, "children": 1e9, "theme": "<script>", "trackStaples": "no"}}}),
        ('old app garbage', {"app": "whats-cookin", "kind": "kitchen-backup", "version": 1, "collections": {"lots": {"a": {"name": "Lot", "qty_remaining": -3, "cost_total": "free", "expires_on": "soon", "locationKind": 7}}, "products": {"p": {"name": ["arr"], "stock": {"x": 1}}}, "list": "nope", "settings": {"household": {"adults": "lots"}}}}),
    ]
    for label, bk in hostile:
        try: r = p.evaluate("(t)=>{try{const d=parseBackup(t);mergeIn(d);save();render();return 'ok'}catch(e){return 'refused: '+e.message}}", json.dumps(bk))
        except Exception as e: r = 'crash ' + str(e)[:100]
        if r.startswith('crash'): brk('hostile backup', f'{label}: {r}')
        if p.evaluate('({}).polluted'): brk('hostile backup', f'{label}: polluted Object.prototype')
        if p.evaluate('!!window.__p'): brk('hostile backup', f'{label}: code from a backup ran')
        st = S(p)['settings']
        if not (1 <= st['adults'] <= 20 and 0 <= st['children'] <= 20): brk('hostile backup', f'{label}: household became adults={st["adults"]} children={st["children"]}')
        if st['theme'] not in ('night', 'cream', 'graphite'): brk('hostile backup', f'{label}: theme became {st["theme"]!r}')
        if not isinstance(st['trackStaples'], bool): brk('hostile backup', f'{label}: trackStaples became {st["trackStaples"]!r}')
        screen_junk(p, f'after hostile backup "{label}"')
    for tab in ['kitchen', 'shop', 'report']: act(p, 'tab', tab); screen_junk(p, f'{tab} after hostile backups')
    if not any(i['name'] == 'Keep me' for i in S(p)['items']): brk('hostile backup', 'a restore threw away existing items')
    # 5,000-item backup
    big = {"app": "whats-cookin", "kind": "kitchen-backup", "version": 2, "data": {"items": [{"id": f"b{i}", "name": f"Bulk {i}", "loc": "pantry", "useBy": None} for i in range(5000)], "list": []}}
    t0 = time.time(); r = p.evaluate("(t)=>{try{mergeIn(parseBackup(t));return save()}catch(e){return e.message}}", json.dumps(big)); secs = time.time() - t0
    act(p, 'tab', 'kitchen'); t1 = time.time(); act(p, 'view', 'list'); ms = (time.time() - t1) * 1000
    if secs > 5: brk('huge backup', f'5,000-item restore took {secs:.1f}s')
    if ms > 1500: brk('huge backup', f'list view with 5,000 items took {ms:.0f} ms')
    if errs: brk('hostile backup', 'page errors: ' + errs[-1][:150])
    ctx.close()

    # 6) Clock: daylight saving, New Year, the app open across midnight, a phone in another time zone
    for tz in ['America/New_York', 'America/Los_Angeles', 'Pacific/Kiritimati', 'Pacific/Pago_Pago']:
        ctx, p, errs = new(b, tz=tz); act(p, 'startKitchen')
        p.evaluate("()=>{const D=864e5;const it=addItem({name:'Clock milk',kind:'food',loc:'fridge',days:3});save();render()}")
        lab = p.evaluate("life(S.items[0]).label")
        if lab != '3 days left': brk('clock', f'{tz}: new 3-day item says {lab!r}')
        ctx.close()
    ctx, p, errs = new(b); act(p, 'startKitchen')
    for when, days in [('2027-03-13T23:30:00', 1), ('2027-11-06T23:30:00', 1), ('2026-12-31T23:59:00', 1)]:
        lab = p.evaluate("""([w,d])=>{const now=new Date(w).getTime();const it={added:new Date(now).toISOString(),useBy:addDays(now,d).toISOString()};return life(it,now).label}""", [when, days])
        if lab not in ('1 day left',): brk('clock', f'{when} + {days} day says {lab!r}')
    ctx.close()

    # 7) Small screen + big text + landscape on every screen and sheet
    for vp, label in [({'width': 320, 'height': 568}, '320'), ({'width': 568, 'height': 320}, 'landscape')]:
        ctx, p, errs = new(b, vp=vp); act(p, 'startKitchen')
        p.evaluate("()=>{document.documentElement.style.fontSize='22px';document.body.style.fontSize='22px';addItem({name:'W'.repeat(80),kind:'food',loc:'fridge',days:2});const o=addItem({name:'Supercalifragilisticexpialidocious oil',kind:'staple'});o.stock='low';save();render()}")
        for tab in ['kitchen', 'shop', 'scan', 'report']: act(p, 'tab', tab); screen_junk(p, f'{label} big text {tab}')
        act(p, 'tab', 'kitchen')
        for op in ['settings', 'addHand', 'leftovers']:
            act(p, op); bx = p.locator('.sheet').bounding_box()
            if bx and (bx['x'] < 0 or bx['x'] + bx['width'] > vp['width'] + 1): brk('layout', f'{label}: {op} sheet off screen sideways')
            last = p.locator('.sheet button').last
            last.scroll_into_view_if_needed(); lb = last.bounding_box()
            if not lb or lb['y'] + lb['height'] > vp['height'] + 1: brk('layout', f'{label}: last button in {op} unreachable')
            act(p, 'close')
        ctx.close()

def fake(p, mode='ok', **k): return p.request.post(BASE.rsplit('/', 1)[0] + '/__test', data=json.dumps({'mode': mode, **k})).json()
PNG = __file__.rsplit('/', 1)[0] + '/../web/icon-512.png'
def give(p, files):
    with p.expect_file_chooser() as fc: act(p, 'phPick')
    fc.value.set_files(files); p.wait_for_timeout(300)
def scan_text(p, text, area):
    """Claude answers with `text`; returns True if a review opened."""
    fake(p, 'custom', text=text); act(p, 'tab', 'scan')
    if not p.locator('.ph').count(): give(p, PNG)
    act(p, 'scanGo')
    try: p.wait_for_function("!U.scan.busy&&(U.scan.err||U.sheet)", timeout=8000)
    except Exception: brk(area, 'scan never finished'); return False
    p.wait_for_timeout(60); screen_junk(p, area); return p.locator('.sheet').count() > 0

def run_scan(b):
    # A) Hostile / nonsense answers from Claude: must never crash, never add anything by itself
    ctx, p, errs = new(b); act(p, 'startKitchen')
    L = lambda **k: {'r': 'X', 'n': 'Thing', 'p': 1, 'c': 'Pantry', 'l': 'Pantry', 'm': 'Exact', 's': 5, 'k': .9, **k}
    R = lambda lines, **k: json.dumps({'retailer_name': 'Shop', 'line_items': lines, **k})
    deep = '{"a":' * 3000
    answers = {
        'empty': '', 'just text': 'I cannot see a receipt.', 'null': 'null', 'list': '[1,2]', 'no lines': R([]), 'lines not a list': '{"line_items":{"a":1}}',
        'deep nesting': deep, 'cut in a string': '{"retailer_name":"A","line_items":[{"r":"a","n":"b","p":1},{"r":"c\\"', 'brackets in names': '{"retailer_name":"A","line_items":[{"r":"]}","n":"Tricky ]} name","p":1},{"r":"x',
        'code': R([L(n='<img src=x onerror="window.__p=1">', r='<script>window.__p=1</script>', a=['"><svg onload=window.__p=1>'], k=.1)], retailer_name='<img src=x onerror=window.__p=1>'),
        'wrong types': R([L(n={'x': 1}, r=['y']), L(n=None, r=None), None, 5, 'str', L(p='2.50', q='3', s='7', k='0.9'), L(p={}, q=[], s={}, k=None, a='abc', c=9, l=9, m=9, u=9)], total='abc', subtotal={}, tax=[], purchased_at=12345),
        'crazy numbers': R([L(p=1e308, q=1e308, s=1e308), L(p=-0.0, q=-5, s=-5), L(p=0.1 + 0.2, q=.0001), L(p=1e-9)], total=1e308, subtotal=-5, order_discount=-99),
        'proto': '{"retailer_name":"__proto__","__proto__":{"polluted":1},"line_items":[{"r":"__proto__","n":"constructor","p":1,"__proto__":{"polluted":1}},{"r":"toString","n":"__proto__","p":2}]}',
        'dates': R([L()], purchased_at='9999-99-99'), 'old date': R([L()], purchased_at='1999-01-01'), 'future': R([L()], purchased_at='2199-01-01'),
        'unicode': R([L(n='جبنة بيضاء', r='🍕🍕'), L(n='\u202eevil\u200b', r='\u0000')]), 'long words': R([L(n='W' * 5000, r='M' * 5000, a=['Q' * 500] * 9, k=.1)], retailer_name='S' * 5000),
        'sql-ish': R([L(n="'; DROP TABLE items;--")]), 'same id trap': R([L()] * 30)}
    for name, t in answers.items():
        try: opened = scan_text(p, t, f'answer: {name}')
        except Exception as e: brk(f'answer: {name}', str(e)[:150]); p.reload(); continue
        if opened:
            act(p, 'rcSave'); p.wait_for_timeout(60)
            if p.locator('.sheet').count(): act(p, 'rcDiscard')
            for tab in ['scan', 'kitchen', 'report']: act(p, 'tab', tab); screen_junk(p, f'after saving: {name}')
            act(p, 'tab', 'scan')
            if p.locator('[data-a=trip]').count(): act(p, 'trip'); screen_junk(p, f'trip: {name}'); act(p, 'close')
    if p.evaluate('!!window.__p'): brk('safety', 'code from a receipt ran')
    if p.evaluate('({}).polluted!==undefined'): brk('safety', 'receipt text changed the app itself')
    s1 = S(p); p.reload(); p.wait_for_timeout(200); p.evaluate('save()'); s2 = S(p)
    if json.dumps(s1, sort_keys=True) != json.dumps(s2, sort_keys=True): brk('scan data', 'receipts or items changed just by reopening the app')
    if errs: brk('answers', 'page errors: ' + errs[-1][:200])
    print(f'  {len(answers)} hostile answers'); ctx.close()

    # B) Bad photos
    ctx, p, errs = new(b); fake(p); act(p, 'startKitchen'); act(p, 'tab', 'scan')
    for nm, mt, buf in [('empty.jpg', 'image/jpeg', b''), ('fake.jpg', 'image/jpeg', b'not a photo' * 50), ('page.html', 'text/html', b'<script>1</script>')]:
        give(p, [{'name': nm, 'mimeType': mt, 'buffer': buf}])
        if p.locator('.ph').count(): brk('bad photo', f'{nm} accepted'); act(p, 'phDel')
        elif not p.locator('#scanErr').count(): brk('bad photo', f'{nm}: no message')
    dims = p.evaluate("async()=>{const o=[];for(const [w,h] of [[1,1],[1,5000],[9000,300],[700,9000]]){const c=document.createElement('canvas');c.width=w;c.height=h;const f=await new Promise(r=>c.toBlob(r,'image/png'));try{const d=await shrink(f);o.push(d.length>100)}catch(e){o.push('E:'+e.message)}}return o}")
    if dims != [True] * 4: brk('odd photo shapes', str(dims))

    # C) Impatient taps: Read ×2, Save ×2, switching tabs, reset while reading
    give(p, PNG); fake(p, 'slow'); p.locator('[data-a=scanGo]').dblclick(); p.wait_for_function("S.receipts.length>0", timeout=15000); p.wait_for_timeout(300)
    n = len(p.request.get(BASE.rsplit('/', 1)[0] + '/__test').json()['sent'])
    if n != 1: brk('double tap', f'Read receipt tapped twice sent {n} scans')
    p.locator('[data-a=rcAdd]').dblclick(); p.wait_for_timeout(60)
    if sum(1 for l in S(p)['receipts'][0]['lines'] if l['added']) != 1: brk('double tap', 'Add a missed item made two empty lines')
    p.fill('#rcName', 'Limes'); p.locator('[data-a=rcSave]').dblclick(); p.wait_for_timeout(150)
    s = S(p)
    if len([i for i in s['items'] if i['name'] == 'Limes']) != 1 or len([i for i in s['items'] if i['name'] == 'Bananas']) != 1: brk('double tap', f"Save tapped twice: {[i['name'] for i in s['items']]}")
    if p.locator('.sheet').count(): act(p, 'close')
    act(p, 'tab', 'scan'); give(p, PNG); act(p, 'scanGo'); p.wait_for_timeout(250); act(p, 'settings'); act(p, 'reset'); act(p, 'reset'); p.wait_for_timeout(3500)
    if S(p)['receipts'] or S(p)['items']: brk('start over', 'a scan still running came back after Start over')
    act(p, 'startKitchen'); act(p, 'tab', 'scan'); give(p, PNG); act(p, 'scanGo'); p.wait_for_timeout(300); act(p, 'scanStop'); act(p, 'scanGo'); p.wait_for_function("S.receipts.length>0", timeout=15000); p.wait_for_timeout(2500)
    if len(S(p)['receipts']) != 1: brk('stop then read', f"{len(S(p)['receipts'])} receipts instead of 1")
    if errs: brk('taps', 'page errors: ' + errs[-1][:200])
    ctx.close()

    # D) A 300-line receipt, 150+ trips, storage full
    ctx, p, errs = new(b); act(p, 'startKitchen'); t = time.time()
    scan_text(p, R([L(n=f'Item {i}', r=f'ITM {i}', k=.9 if i % 3 else .4, a=['Alt'] if not i % 3 else []) for i in range(400)]), '400 lines')
    t0 = time.time(); act(p, 'rcOpen', None, 50); act(p, 'rcSave'); ms = (time.time() - t0) * 1000
    if ms > 2500: brk('speed', f'300-line receipt: {ms:.0f} ms to open a line and save')
    p.evaluate("()=>{const r=S.receipts[0];for(let i=0;i<400;i++)S.receipts.push(normReceipt({...r,id:'t'+i,at:new Date(Date.now()-i*36e5*20).toISOString(),lines:r.lines.slice(0,40)}));save()}")
    scan_text(p, R([L(n='Newest')]), 'many trips'); act(p, 'rcSave'); s = S(p)
    if len(s['receipts']) > 151 or not any(r['lines'][0]['name'] == 'Newest' for r in s['receipts']): brk('many trips', f"{len(s['receipts'])} kept")
    act(p, 'tab', 'scan'); act(p, 'allTrips'); screen_junk(p, 'all trips')
    fake(p, 'custom', text=R([L(n='After full')])); give(p, PNG); act(p, 'scanGo'); p.wait_for_selector('.sheet')
    before = p.evaluate("()=>{const f=localStorage.setItem.bind(localStorage);Storage.prototype.setItem=function(){throw new DOMException('full','QuotaExceededError')};return S.items.length}")
    act(p, 'rcSave'); p.wait_for_timeout(80); after = p.evaluate('S.items.length'); st = p.evaluate("S.receipts.filter(r=>r.status==='review').length")
    if after != before or st != 1: brk('storage full', f'save half-happened: {before}→{after} items, {st} waiting')
    if 'NOT saved' not in p.locator('#toastbox').inner_text(): brk('storage full', 'no message')
    if errs: brk('big receipts', 'page errors: ' + errs[-1][:200])
    ctx.close()

    # E) Hostile backups with receipts
    ctx, p, errs = new(b); act(p, 'startKitchen')
    for d in [{'receipts': 'x'}, {'receipts': [None, 5, {'id': 1}, {'id': 2, 'lines': 'x'}, {'id': {'a': 1}, 'lines': [None, {'id': {}, 'name': {'x': 1}, 'price': 'NaN', 'alts': {}}], 'at': 'never', 'total': 'x', 'store': {}}]}, {'aliases': [1, 2]}, {'aliases': {'a|b': 5, 'nopipe': {}, '__proto__|x': {'name': 'P', 'mode': 'food'}, 'S|T': {'name': {'x': 1}, 'mode': 'food'}}}, {'receipts': [{'id': 'd', 'lines': [{'id': 'same', 'name': 'A'}, {'id': 'same', 'name': 'B'}]}] * 2}]:
        try: p.evaluate("(d)=>{mergeIn(parseBackup(JSON.stringify({app:'whats-cookin',kind:'kitchen-backup',version:2,data:d})));save();render()}", d)
        except Exception as e: brk('hostile backup', str(e)[:160])
        for tab in ['scan', 'kitchen']: act(p, 'tab', tab); screen_junk(p, 'hostile backup')
        act(p, 'tab', 'scan')
        for i in range(p.locator('[data-a=rcReview]').count()): act(p, 'rcReview', None, i); screen_junk(p, 'hostile receipt'); act(p, 'close')
    if errs: brk('hostile backup', 'page errors: ' + errs[-1][:200])
    ctx.close()

    # F) Tap storm inside scanning and review
    ctx, p, errs = new(b); fake(p, limits={'phone': 9999}); act(p, 'startKitchen'); random.seed(11); taps = 0
    for k in range(500):
        if k % 25 == 0:
            if p.locator('.sheet').count(): p.keyboard.press('Escape')
            act(p, 'tab', 'scan')
            if p.locator('[data-a=phPick]').count(): give(p, PNG)
            act(p, 'scanGo'); p.wait_for_timeout(250)
        els = p.locator('.sheet [data-a]:visible') if p.locator('.sheet').count() and random.random() < .9 else p.locator('[data-a]:visible'); n = els.count()
        if not n: continue
        e = els.nth(random.randrange(n)); a = e.get_attribute('data-a')
        if a in ('restorePick', 'backup', 'csv', 'phCam', 'phPick', 'reset', 'ovClose'): continue
        try: e.click(timeout=500); taps += 1
        except Exception: pass
        if random.random() < .03: p.reload(); p.wait_for_timeout(80)
        if random.random() < .15 and not p.locator('.sheet').count() and p.locator('[data-v=scan]').count(): act(p, 'tab', 'scan')
    s = S(p); ids = [i['id'] for i in s['items']]
    if len(ids) != len(set(ids)) or any(not i['name'] for i in s['items']): brk('scan tap storm', 'broken items')
    screen_junk(p, 'scan tap storm')
    if errs: brk('scan tap storm', 'page errors: ' + errs[-1][:200])
    n = len(p.request.get(BASE.rsplit('/', 1)[0] + '/__test').json()['sent'])
    if n < 3: brk('scan tap storm', f'only {n} scans happened, so this attack proved nothing')
    print(f"  scan tap storm: {taps} taps, {n} scans, {len(s['receipts'])} trips, {len(ids)} items"); ctx.close()

    # G) Small screens + big text on scan, review (line open) and trip
    for vp, label in [({'width': 320, 'height': 568}, '320'), ({'width': 568, 'height': 320}, 'landscape')]:
        ctx, p, errs = new(b, vp=vp); act(p, 'startKitchen'); p.evaluate("()=>{document.documentElement.style.fontSize='22px';document.body.style.fontSize='22px'}")
        scan_text(p, R([L(n='W' * 80, r='M' * 80, a=['Q' * 80], k=.1), L(n='Cheese', p=1234.56)], retailer_name='Supercalifragilistic' * 4, total=99999.99), label + ' review')
        act(p, 'rcOpen'); screen_junk(p, label + ' line open')
        w = p.evaluate("(()=>{const s=document.querySelector('.sheet');return s.scrollWidth-s.clientWidth})()")
        if w > 1: brk('layout', f'{label}: review scrolls sideways by {w}px')
        bx = p.locator('[data-a=rcSave]').bounding_box()
        if not bx or bx['y'] + bx['height'] > vp['height'] + 1: brk('layout', f'{label}: Save off screen')
        act(p, 'rcSave'); act(p, 'tab', 'scan'); screen_junk(p, label + ' trips'); act(p, 'trip'); screen_junk(p, label + ' trip'); ctx.close()

def main():
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
        if 'scan' not in sys.argv: run(b)
        run_scan(b); b.close()
    print(f'\n{len(FIND)} breaking points found')
    sys.exit(1 if FIND else 0)
if __name__ == '__main__': main()
