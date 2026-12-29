"""Break-it pass for What's Cookin' — a careless, impatient, hostile user. Tries to break the app, not to prove it works.
Serve web/ first:  (cd web && python3 -m http.server 8780 &)   then:  python3 tests/break.py
Every finding prints as BREAK with what happened. Fix, then add a check to run.py so it stays fixed."""
import sys, json, time, random, datetime
from playwright.sync_api import sync_playwright
BASE = sys.argv[1] if len(sys.argv) > 1 else 'http://localhost:8780/index.html'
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
        if a in ('restorePick', 'backup', 'csv'): continue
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

def main():
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
        run(b); b.close()
    print(f'\n{len(FIND)} breaking points found')
    sys.exit(1 if FIND else 0)
if __name__ == '__main__': main()
