"""What's Cookin' test suite — headless phone-size Chrome, network blocked except localhost.
Serve first (real scan function, fake Claude):  node tests/serve.mjs &   then:  python3 tests/run.py [base] [filter]"""
import sys, json, time, os, tempfile, traceback, datetime
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else 'http://localhost:8780/index.html'
FLT = sys.argv[2] if len(sys.argv) > 2 else ''
CHROME = '/usr/bin/google-chrome'
PHONE = {'width': 375, 'height': 812}
CHECKS = []
def check(name, viewport=None):
    def d(f): CHECKS.append((name, f, viewport)); return f
    return d

class App:
    def __init__(self, pw, b, viewport=None):
        self.ctx = b.new_context(viewport=viewport or PHONE, accept_downloads=True, service_workers='block', timezone_id='America/New_York')
        self.ctx.route('**/*', lambda r: r.continue_() if r.request.url.startswith('http://localhost') else r.abort())
        self.p = self.ctx.new_page(); self.errs = []
        self.p.on('pageerror', lambda e: self.errs.append(str(e)))
        self.p.on('dialog', lambda d: d.accept())
        self.p.goto(BASE); self.p.wait_for_timeout(200)
    def S(self): return self.p.evaluate("JSON.parse(localStorage.getItem('whats_cookin_v1')||'null')")
    def act(self, a, v=None, i=0):
        sel = f'[data-a="{a}"]' + (f'[data-v="{v}"]' if v else '')
        loc = self.p.locator(sel)
        if loc.count() <= i: return False
        loc.nth(i).click(); self.p.wait_for_timeout(80); return True
    def text(self, sel='body'): return self.p.locator(sel).first.inner_text() if self.p.locator(sel).count() else ''
    def start(self):
        self.act('startKitchen')
    def add(self, name, loc='fridge', days='', qty='1', cost='', kind=None):
        self.act('addHand')
        if kind: self.act('addKind', kind)
        self.p.fill('#addName', name)
        if self.p.locator('#addLoc').count(): self.p.select_option('#addLoc', loc)
        if days != '' and self.p.locator('#addDays').count(): self.p.fill('#addDays', str(days))
        if self.p.locator('#addQty').count(): self.p.fill('#addQty', str(qty))
        if cost != '' and self.p.locator('#addCost').count(): self.p.fill('#addCost', str(cost))
        self.act('saveAdd')
    def reload(self): self.p.reload(); self.p.wait_for_timeout(200)
    def item(self, name): return next((i for i in self.S()['items'] if i['name'] == name), None)
    def open(self, name):
        it = self.item(name); self.p.locator(f'[data-a="open"][data-id="{it["id"]}"]').first.click(); self.p.wait_for_timeout(80)
    def shift(self, name, days_from_now_useby, added_days_ago=10):
        """Move an item's dates (simulate time passing)."""
        self.p.evaluate("""([n,u,a])=>{const it=S.items.find(i=>i.name===n);const D=864e5;it.useBy=new Date(Date.now()+u*D).toISOString();it.added=new Date(Date.now()-a*D).toISOString();save();render()}""", [name, days_from_now_useby, added_days_ago])

# ---------------- checks ----------------
@check('welcome: first open shows the welcome, Start my kitchen sticks after reload')
def c_welcome(a):
    bad = []
    if 'Start my kitchen' not in a.text(): bad.append('No welcome on first open')
    a.act('step', None, 1)  # + adults
    a.start(); a.reload()
    if 'Start my kitchen' in a.text(): bad.append('Welcome came back after reload')
    if a.S()['settings']['adults'] != 3: bad.append(f"Adults not saved ({a.S()['settings']['adults']})")
    if 'Your shelves are clear' not in a.text(): bad.append('Empty kitchen message missing')
    return bad

@check('add by hand: name, place, days, qty, cost saved; shows in the right place with days left')
def c_add(a):
    bad = []; a.start()
    a.add('Greek Yogurt', 'fridge', 10, 2, '4.99')
    it = a.item('Greek Yogurt')
    if not it: return ['Item not saved']
    if it['loc'] != 'fridge' or it['qty'] != 2 or it['cost'] != 4.99: bad.append(f'Saved wrong: {it}')
    t = a.text('#content')
    if 'Greek Yogurt ×2' not in t: bad.append('Not shown with ×2 in the fridge')
    if '10d' not in t: bad.append('Days left not shown (want 10d): ' + t[:200])
    a.add('Frozen peas', 'freezer')
    if a.item('Frozen peas')['loc'] != 'freezer': bad.append('Freezer choice ignored')
    a.reload()
    if 'Greek Yogurt' not in a.text('#content'): bad.append('Lost after reload')
    return bad

@check('add by hand: smart defaults — produce in the crisper, bananas on the counter, meat 3 days, eggs 3 weeks')
def c_defaults(a):
    bad = []; a.start()
    for n in ['Baby Spinach', 'Ground Beef 80/20', 'Large Eggs (18 ct)']: a.add(n, 'fridge')
    a.add('Bananas', 'counter')
    d = lambda n: round((datetime.datetime.fromisoformat(a.item(n)['useBy'].replace('Z','+00:00')) - datetime.datetime.fromisoformat(a.item(n)['added'].replace('Z','+00:00'))).total_seconds()/86400)
    if d('Ground Beef 80/20') != 3: bad.append(f'Beef default {d("Ground Beef 80/20")} days, want 3')
    if d('Large Eggs (18 ct)') != 21: bad.append(f'Eggs default {d("Large Eggs (18 ct)")} days, want 21')
    if d('Bananas') != 5: bad.append(f'Bananas default {d("Bananas")} days, want 5')
    if a.item('Baby Spinach')['cat'] != 'Produce': bad.append('Spinach not Produce')
    crisp = a.p.locator('.crisper').inner_text()
    if 'Baby Spinach' not in crisp: bad.append('Spinach not in the crisper')
    if 'Ground Beef' in crisp: bad.append('Beef shown in the crisper')
    return bad

@check('add by hand: bad input refused with a clear message (blank, spaces, invisible, 0/−5/9999 days, qty 0, negative cost)')
def c_bad_add(a):
    bad = []; a.start()
    cases = [('', '', '1', '', 'Enter a name'), ('   ', '', '1', '', 'Enter a name'), ('\u200b\u202e', '', '1', '', 'Enter a name'),
             ('Milk', '0', '1', '', 'Good for'), ('Milk', '-5', '1', '', 'Good for'), ('Milk', '9999', '1', '', 'Good for'),
             ('Milk', '', '0', '', 'How many'), ('Milk', '', '1', '-3', 'Cost')]
    for name, days, qty, cost, want in cases:
        a.act('addHand'); a.p.fill('#addName', name); a.p.fill('#addDays', days); a.p.fill('#addQty', qty); a.p.fill('#addCost', cost); a.act('saveAdd')
        msg = a.text('#addErr')
        if want not in msg: bad.append(f'{name!r}/{days}/{qty}/{cost}: message {msg!r}, want {want!r}')
        a.act('close')
    if a.S()['items']: bad.append(f"{len(a.S()['items'])} bad items were saved")
    return bad

@check('safety: code typed into a name shows as text and never runs; 200-character name capped at 80')
def c_code(a):
    bad = []; a.start()
    a.add('<img src=x onerror="window.__p=1">', 'fridge')
    a.add('A' * 200, 'pantry')
    if a.p.evaluate('window.__p'): bad.append('Code in a name ran')
    if not a.p.locator('text=<img src=x').count(): bad.append('Code name not shown as text')
    if len(next(i for i in a.S()['items'] if i['name'].startswith('AAA'))['name']) != 80: bad.append('Long name not capped at 80')
    a.p.goto(BASE); a.p.wait_for_timeout(200)
    if a.p.evaluate('window.__p'): bad.append('Code ran after reload')
    return bad

@check('zones: past prime / use today / few days left / fresh labels and colors are right')
def c_zones(a):
    bad = []; a.start()
    for n in ['Old milk', 'Today cheese', 'Soon ham', 'Fresh kale']: a.add(n, 'fridge', 10)
    a.shift('Old milk', -3); a.shift('Today cheese', 0.2, 5); a.shift('Soon ham', 2); a.shift('Fresh kale', 9, 1)
    a.act('view', 'list'); t = a.text('#content')
    for want in ['Past prime 3d', 'Use today', '2 days left', '9 days left']:
        if want not in t: bad.append(f'Missing label {want!r}')
    if a.p.locator('.z-critical', has_text='Past prime 3d').count() == 0: bad.append('Past prime not red')
    if a.p.locator('.z-warning', has_text='2 days left').count() == 0: bad.append('2 days left not amber')
    a.act('view', 'vault'); t = a.text('#content')
    if '1 item past prime' not in t: bad.append('Past-prime banner missing')
    if 'Use soon' not in t: bad.append('Use-soon banner missing')
    return bad

@check('item sheet: used one, all gone, tossed, undo; removing by mistake is not counted as tossed')
def c_item(a):
    bad = []; a.start()
    a.add('Eggs', 'fridge', '', 3, '6')
    a.open('Eggs'); a.act('useSome')
    if a.item('Eggs')['qty'] != 2: bad.append(f"Used one: qty {a.item('Eggs')['qty']}, want 2")
    a.act('toss')
    if a.item('Eggs')['status'] != 'tossed': bad.append('Toss not saved')
    a.act('toastAct')
    if a.item('Eggs')['status'] != 'open': bad.append('Undo did not bring it back')
    a.add('Typo item', 'pantry'); a.open('Typo item'); a.act('rmItem')
    if 'Tap again' not in a.text('.sheet'): bad.append('Remove did not ask first')
    a.act('rmItem')
    if a.item('Typo item'): bad.append('Remove did nothing')
    if any(i['status'] == 'tossed' for i in a.S()['items']): bad.append('Removed item counted as tossed')
    a.open('Eggs'); a.act('finish')
    if a.item('Eggs')['status'] != 'finished': bad.append('All gone not saved')
    if 'Eggs' in a.text('#content'): bad.append('Finished item still shown in the kitchen')
    return bad

@check('item sheet: "Used one" only shows with more than one; no price shown when none was entered')
def c_sheet_buttons(a):
    bad = []; a.start(); a.add('Butter', 'fridge'); a.add('Eggs', 'fridge', '', 3)
    a.open('Butter')
    if a.p.locator('[data-a=useSome]').count(): bad.append('"Used one" shown for a single item')
    if a.p.locator('.sheet button', has_text='Finished').count() and a.p.locator('.sheet button', has_text='All gone').count(): bad.append('Both Finished and All gone shown')
    if '$0.00' in a.text('.sheet'): bad.append('$0.00 shown although no price was entered')
    a.act('close'); a.open('Eggs')
    if not a.p.locator('[data-a=useSome]').count(): bad.append('"Used one" missing with 3 left')
    return bad

@check('item sheet: move place, change use-by (bad date refused), history shows it')
def c_move(a):
    bad = []; a.start()
    a.add('Chicken', 'fridge')
    a.open('Chicken'); a.p.select_option('#locIn', 'freezer'); a.p.wait_for_timeout(100)
    it = a.item('Chicken')
    if it['loc'] != 'freezer': bad.append('Move not saved')
    left = (datetime.datetime.fromisoformat(it['useBy'].replace('Z','+00:00')) - datetime.datetime.now(datetime.timezone.utc)).days
    if left < 85: bad.append(f'Moving to the freezer kept a fridge date ({left} days)')
    a.p.fill('#usebyIn', '2027-01-15'); a.p.dispatch_event('#usebyIn', 'change'); a.p.wait_for_timeout(100)
    if not a.item('Chicken')['useBy'].startswith('2027-01-15'): bad.append(f"Use-by not changed: {a.item('Chicken')['useBy']}")
    h = a.text('.sheet')
    if 'Moved to Freezer' not in h: bad.append('History missing the move')
    if 'Use-by date changed' not in h: bad.append('History missing the date change')
    return bad

@check('leftovers: one tap, 4-day clock in the fridge, 3 months in the freezer, named "Leftover …"')
def c_left(a):
    bad = []; a.start()
    a.act('leftovers'); a.p.fill('#addName', 'chili'); a.act('saveLeft')
    it = a.item('Leftover chili')
    if not it: return ['Leftover chili not added: ' + str([i['name'] for i in a.S()['items']])]
    d = round((datetime.datetime.fromisoformat(it['useBy'].replace('Z','+00:00')) - datetime.datetime.fromisoformat(it['added'].replace('Z','+00:00'))).total_seconds()/86400)
    if d != 4: bad.append(f'Leftovers {d} days, want 4')
    a.act('leftovers'); a.p.select_option('#addLoc', 'freezer'); a.act('saveLeft')
    it2 = a.item('Leftovers')
    if not it2 or it2['loc'] != 'freezer': bad.append('Unnamed freezer leftovers not added right')
    return bad

@check('review: past-prime items one at a time — keep 2 days, all gone, toss; banner clears')
def c_review(a):
    bad = []; a.start()
    for n in ['Milk', 'Bread', 'Salsa']: a.add(n, 'fridge', 5)
    for n in ['Milk', 'Bread', 'Salsa']: a.shift(n, -2)
    a.act('review')
    if '3 left to check' not in a.text('.sheet'): bad.append('Review count wrong')
    first = a.p.locator('.rev b').inner_text(); a.act('revKeep')
    if a.item(first) and a.p.evaluate("([n])=>life(S.items.find(i=>i.name===n)).zone", [first]) == 'critical': bad.append('Keep did not move the date')
    a.act('revFin'); a.act('revToss')
    if 'All caught up' not in a.text('.sheet'): bad.append('Review did not finish')
    a.act('close')
    if 'past prime' in a.text('#content'): bad.append('Banner still shows after review')
    st = sorted(i['status'] for i in a.S()['items'])
    if st != ['finished', 'open', 'tossed']: bad.append(f'Statuses after review: {st}')
    return bad

@check('staples & household: Have/Low/Out; Low or Out goes on the shopping list; Done shopping restocks')
def c_staples(a):
    bad = []; a.start()
    a.add('Olive oil', kind='staple'); a.add('Trash bags', kind='household')
    a.add('olive oil', kind='staple')
    if 'already track' not in a.text('#addErr'): bad.append('Duplicate staple allowed')
    a.act('close')
    oil = a.item('Olive oil')
    a.p.locator(f'[data-a=stock][data-id="{oil["id"]}"][data-v=low]').first.click()
    tb = a.item('Trash bags'); a.p.locator(f'[data-a=stock][data-id="{tb["id"]}"][data-v=out]').first.click()
    a.act('tab', 'shop'); t = a.text('#content')
    if 'Olive oil' not in t or 'Trash bags' not in t: bad.append('Low/Out items not on the list: ' + t[:200])
    if '2 to get' not in t: bad.append('Count wrong')
    a.p.locator(f'[data-a=gotAuto][data-id="{oil["id"]}"]').click(); a.act('doneShop')
    if a.item('Olive oil')['stock'] != 'have': bad.append('Done shopping did not restock the checked item')
    if a.item('Trash bags')['stock'] != 'out': bad.append('Unchecked item was restocked')
    if 'Olive oil' in a.text('#content'): bad.append('Restocked item still on the list')
    return bad

@check('shopping list: add, duplicate refused, check off, remove, Done shopping clears checked; survives reload')
def c_list(a):
    bad = []; a.start(); a.act('tab', 'shop')
    for n in ['Milk', 'Bread', 'milk ']:
        a.p.fill('#list-in', n); a.p.press('#list-in', 'Enter'); a.p.wait_for_timeout(80)
    names = [x['name'] for x in a.S()['list']]
    if names != ['Milk', 'Bread']: bad.append(f'List: {names}')
    a.p.fill('#list-in', '   '); a.p.press('#list-in', 'Enter')
    if len(a.S()['list']) != 2: bad.append('Blank item added')
    a.act('gotMan'); a.reload(); a.act('tab', 'shop')
    if not a.S()['list'][0]['done']: bad.append('Check-off lost after reload')
    a.act('delList', None, 1)
    if [x['name'] for x in a.S()['list']] != ['Milk']: bad.append('Remove took the wrong item')
    a.act('doneShop')
    if a.S()['list']: bad.append('Done shopping kept checked items')
    return bad

@check('report: this month counts used vs tossed with cost, waste %, most tossed and a suggestion; month switch')
def c_report(a):
    bad = []; a.start()
    for i, n in enumerate(['Spinach', 'Spinach', 'Milk', 'Rice']): a.add(n, 'fridge', 5, 1, ['3', '3', '4', '2'][i])
    sp = [i for i in a.S()['items'] if i['name'] == 'Spinach']
    for it in sp:
        a.p.locator(f'[data-a=open][data-id="{it["id"]}"]').first.click(); a.act('toss')
    a.open('Milk'); a.act('finish')
    a.act('tab', 'report'); t = a.text('#content')
    if 'Tossed' not in t or '$6.00' not in t: bad.append('Tossed cost wrong: ' + t[:250])
    if '$4.00' not in t: bad.append('Used cost wrong')
    if '67%' not in t: bad.append('Waste % wrong (want 67%)')
    if 'smaller pack of Spinach' not in t: bad.append('No suggestion for the most-tossed item')
    a.act('rmonth', None, 0)
    if 'Nothing finished or tossed' not in a.text('#content'): bad.append('Last month not empty')
    return bad

@check('backup: back up → start over → restore brings everything back; same backup again adds nothing')
def c_backup(a):
    bad = []; a.start()
    a.add('Cheese', 'fridge', 20, 1, '5'); a.add('Olive oil', kind='staple')
    a.act('tab', 'shop'); a.p.fill('#list-in', 'Apples'); a.p.press('#list-in', 'Enter'); a.p.wait_for_timeout(80)
    a.act('settings')
    with a.p.expect_download() as dl: a.act('backup')
    path = dl.value.path(); data = open(path).read()
    if '"kitchen-backup"' not in data: bad.append('Backup file wrong')
    a.act('reset'); a.act('reset')
    if a.S()['items']: bad.append('Start over did not clear')
    a.p.evaluate('''(t)=>{const d=parseBackup(t);mergeIn(d);save();render()}''', data)
    if not a.item('Cheese') or not a.item('Olive oil') or [x['name'] for x in a.S()['list']] != ['Apples']: bad.append('Restore lost something')
    n = a.p.evaluate('''(t)=>mergeIn(parseBackup(t))''', data)
    if n != 0: bad.append(f'Same backup again added {n}')
    return bad

@check('restore: wrong files refused (empty {}, a SizeKeeper backup, broken JSON) — nothing changed')
def c_wrong(a):
    bad = []; a.start(); a.add('Cheese', 'fridge')
    for f in ['{}', '{"app":"sizekeeper","people":[]}', '{bad', '[]', 'null']:
        r = a.p.evaluate('''(t)=>{try{parseBackup(t);return 'accepted'}catch(e){return e.message}}''', f)
        if 'isn’t a What’s Cookin’ backup' not in r: bad.append(f'{f}: {r}')
    if len(a.S()['items']) != 1: bad.append('Kitchen changed')
    return bad

@check('restore: a backup from the OLD Claude-artifact app imports lots, staples, list and household')
def c_old(a):
    bad = []
    old = {"app": "whats-cookin", "kind": "kitchen-backup", "version": 1, "exportedAt": "2026-11-12T10:00:00Z", "collections": {
        "products": {"p1": {"name": "Whole Milk (1 gal)", "category": "Dairy & Eggs"}, "p2": {"name": "Olive Oil", "category": "Pantry", "stock": "low"}, "p3": {"name": "Gain Laundry Detergent", "category": "Non-Food", "stock": "out"}},
        "lots": {"l1": {"productId": "p1", "name": "Whole Milk (1 gal)", "category": "Dairy & Eggs", "locationKind": "fridge", "qty_initial": 1, "qty_remaining": 1, "unit": "count", "cost_total": 3.49, "acquired_on": "2026-11-10T12:00:00Z", "expires_on": "2026-11-17T12:00:00Z", "status": "open"},
                 "l2": {"productId": "p9", "name": "Bananas", "category": "Produce", "locationKind": "counter", "qty_initial": 6, "qty_remaining": 4, "unit": "count", "acquired_on": "2026-11-10T12:00:00Z", "expires_on": "2026-11-15T12:00:00Z", "closed_at": "2026-11-14T12:00:00Z", "status": "tossed"},
                 "l3": {"productId": "p1", "name": "<b>x</b>", "locationKind": "garage", "qty_remaining": "abc"}, "l4": None, "l5": {"nothing": 1}},
        "list": {"x1": {"name": "Coffee"}}, "receipts": {}, "aliases": {}, "audits": {},
        "settings": {"household": {"adults": 2, "children": 1, "pets": 1}}}}
    a.start()
    try: d = a.p.evaluate('(t)=>{const d=parseBackup(t);mergeIn(d);save();render();return d.items.length}', json.dumps(old))
    except Exception as e: return ['Old backup crashed: ' + str(e)[:150]]
    S = a.S(); names = {i['name']: i for i in S['items']}
    if 'Whole Milk (1 gal)' not in names or names['Whole Milk (1 gal)']['cost'] != 3.49 or names['Whole Milk (1 gal)']['loc'] != 'fridge': bad.append('Milk lot wrong')
    if names.get('Bananas', {}).get('status') != 'tossed': bad.append('Tossed lot not kept as tossed')
    if names.get('Olive Oil', {}).get('stock') != 'low' or names['Olive Oil']['kind'] != 'staple': bad.append('Staple stock not imported')
    if names.get('Gain Laundry Detergent', {}).get('kind') != 'household': bad.append('Household supply not imported as household')
    if [x['name'] for x in S['list']] != ['Coffee']: bad.append('List not imported')
    odd = names.get('<b>x</b>')
    if not odd or odd['loc'] not in ('fridge', 'freezer', 'counter', 'pantry') or not isinstance(odd['qty'], (int, float)): bad.append(f'Odd lot not cleaned up: {odd}')
    if a.p.locator('b', has_text='x').count() and a.p.evaluate("!!document.querySelector('#content b b')"): bad.append('HTML from a backup rendered')
    t = a.text('body')
    if 'undefined' in t or 'NaN' in t: bad.append('undefined/NaN on screen after import')
    if a.errs: bad.append('Error: ' + a.errs[-1][:100])
    return bad

@check('csv: export has a header and one row per item, commas and quotes escaped')
def c_csv(a):
    bad = []; a.start(); a.add('Ham, honey "baked"', 'fridge', 5, 1, '7.5')
    a.act('settings')
    with a.p.expect_download() as dl: a.act('csv')
    rows = open(dl.value.path()).read().splitlines()
    if not rows[0].startswith('Name,Kind,Category,Where'): bad.append('Header wrong')
    if '"Ham, honey ""baked"""' not in rows[1]: bad.append('Escaping wrong: ' + rows[1])
    return bad

@check('settings: themes apply and stick; track toggles hide/show sections; start over asks first')
def c_settings(a):
    bad = []; a.start(); a.add('Olive oil', kind='staple')
    a.act('settings'); a.act('theme', 'cream')
    if a.p.evaluate('document.documentElement.dataset.theme') != 'cream': bad.append('Theme not applied')
    a.reload()
    if a.p.evaluate('document.documentElement.dataset.theme') != 'cream': bad.append('Theme lost after reload')
    a.act('settings'); a.p.locator('[data-a=tog][data-k=trackStaples]').click(); a.act('close')
    if 'Staples' in a.text('#content'): bad.append('Staples still shown with tracking off')
    a.act('settings'); a.act('reset')
    if 'Tap again' not in a.text('.sheet'): bad.append('Start over did not ask first')
    if not a.S()['items']: bad.append('Start over erased on the first tap')
    return bad

@check('pop-ups: every sheet has a close button and closes with ×, Escape and a tap outside')
def c_sheets(a):
    bad = []; a.start(); a.add('Milk', 'fridge')
    for name, opener in [('add', lambda: a.act('addHand')), ('left', lambda: a.act('leftovers')), ('settings', lambda: a.act('settings')), ('item', lambda: a.open('Milk'))]:
        for how in ['x', 'esc', 'out']:
            opener()
            if not a.p.locator('.sheet').count(): bad.append(f'{name}: did not open'); break
            if how == 'x': a.act('close')
            elif how == 'esc': a.p.keyboard.press('Escape'); a.p.wait_for_timeout(60)
            else: a.p.mouse.click(10, 10); a.p.wait_for_timeout(60)
            if a.p.locator('.sheet').count(): bad.append(f'{name}: {how} did not close')
    return bad

@check('keyboard: Enter in the add form saves; Enter in the shopping box adds')
def c_enter(a):
    bad = []; a.start()
    a.act('addHand'); a.p.fill('#addName', 'Butter'); a.p.press('#addName', 'Enter'); a.p.wait_for_timeout(80)
    if not a.item('Butter'): bad.append('Enter did not save')
    return bad

@check('layout: 320px and landscape — nothing off screen, tabs reachable, long names cut, sheets fit', viewport={'width': 320, 'height': 568})
def c_layout(a):
    bad = []; a.start()
    a.add('Supercalifragilistic organic heirloom tomato medley extra long name', 'counter')
    for n in ['Milk', 'Eggs', 'Butter', 'Ham', 'Cheese']: a.add(n, 'fridge')
    a.add('Olive oil', kind='staple')
    for tab in ['kitchen', 'shop', 'scan', 'report']:
        a.act('tab', tab)
        w = a.p.evaluate('document.documentElement.scrollWidth')
        if w > 321: bad.append(f'{tab}: page {w}px wide at 320')
    a.act('tab', 'kitchen'); a.act('settings')
    box = a.p.locator('.sheet').bounding_box()
    if box['width'] > 320 or box['y'] < 0: bad.append('Settings sheet off screen')
    a.act('close')
    a.p.set_viewport_size({'width': 568, 'height': 320}); a.p.wait_for_timeout(100)
    nb = a.p.locator('nav').bounding_box()
    if nb['y'] + nb['height'] > 321: bad.append('Tabs cut off in landscape')
    return bad

@check('tap everything: every button on every tab and sheet does something, no errors')
def c_crawl(a):
    bad = []; a.start()
    a.add('Milk', 'fridge', 5, 2, '3'); a.add('Olive oil', kind='staple'); a.shift('Milk', -1)
    known = {'phCam','phPick','tab','settings','close','view','lsort','open','step','setPets','startKitchen','restorePick','addHand','leftovers','addKind','saveAdd','saveLeft','useSome','finish','toss','rmItem','stopTrack','stock','review','revKeep','revFin','revToss','gotAuto','gotMan','delList','doneShop','rmonth','tog','theme','backup','csv','reset','toastAct','ovClose','move','useby','nameType'}
    seen = set()
    for tab in ['kitchen', 'shop', 'scan', 'report']:
        a.act('tab', tab)
        for x in a.p.evaluate("[...document.querySelectorAll('[data-a]')].map(e=>e.dataset.a)"): seen.add(x)
    for op in [lambda: a.act('settings'), lambda: a.act('addHand'), lambda: a.act('review'), lambda: a.open('Milk')]:
        a.act('tab', 'kitchen'); op()
        for x in a.p.evaluate("[...document.querySelectorAll('[data-a]')].map(e=>e.dataset.a)"): seen.add(x)
        a.act('close')
    dead = seen - known
    if dead: bad.append('Buttons with no action: ' + ', '.join(sorted(dead)))
    if a.errs: bad.append('Error: ' + a.errs[-1][:100])
    return bad

@check('stress: 400 items — every tab draws fast, reload keeps all')
def c_stress(a):
    bad = []; a.start()
    a.p.evaluate('''()=>{for(let i=0;i<400;i++)addItem({name:'Item '+i,kind:'food',loc:['fridge','freezer','counter','pantry'][i%4],days:(i%30)+1,cost:1});save();render()}''')
    for tab in ['kitchen', 'shop', 'report']:
        t0 = time.time(); a.act('tab', tab); ms = (time.time() - t0) * 1000
        if ms > 900: bad.append(f'{tab} took {ms:.0f} ms')
    a.reload()
    if len(a.S()['items']) != 400: bad.append('Items lost on reload')
    return bad

@check('storage full: a save that fails says NOT saved instead of pretending')
def c_full(a):
    bad = []; a.start()
    a.p.evaluate('''()=>{Storage.prototype._s=Storage.prototype.setItem;Storage.prototype.setItem=function(){throw new Error('QuotaExceededError')}}''')
    a.add('Milk', 'fridge')
    if 'NOT saved' not in a.text('#toastbox'): bad.append('No "not saved" warning')
    return bad

@check('new day: app left open overnight moves the day counts on by itself')
def c_newday(a):
    bad = []; a.start(); a.add('Milk', 'fridge', 3)
    a.p.evaluate('''()=>{const it=S.items[0];const D=864e5;it.useBy=new Date(Date.now()+2*D).toISOString();save();render();
      const real=Date.now;Date.now=()=>real()+D;const R=Date;window.Date=class extends R{constructor(...a){super(...(a.length?a:[Date.now()]))}static now(){return real()+D}};lastDay='x';document.dispatchEvent(new Event('visibilitychange'))}''')
    t = a.text('#content')
    if '1d' not in t: bad.append('Day count did not move on: ' + t[:200])
    return bad

@check('backup: an item whose name is not text (object, list) never shows "[object Object]"')
def c_obj_name(a):
    bad = []; a.start()
    a.p.evaluate('''()=>{const d=parseBackup(JSON.stringify({app:'whats-cookin',kind:'kitchen-backup',version:2,data:{items:[{id:'a',name:{x:1}},{id:'b',name:['arr']},{id:'c',name:42},{id:'d',name:'Good'}]}}));mergeIn(d);save();render()}''')
    t = a.text('#content')
    if '[object Object]' in t or 'arr' in t: bad.append('Non-text name shown: ' + t[:200])
    if 'Good' not in t or '42' not in t: bad.append('Good rows lost')
    return bad

@check('clock: use-by counts calendar days across daylight saving (added the night before clocks jump)')
def c_dst(a):
    bad = []; a.start()
    for when in ['2027-03-13T23:30:00', '2027-11-06T23:30:00', '2026-12-31T23:59:00']:
        lab = a.p.evaluate("([w])=>{const now=new Date(w).getTime();return life({added:new Date(now).toISOString(),useBy:addDays(now,1).toISOString()},now).label}", [when])
        if lab != '1 day left': bad.append(f'{when} +1 day says {lab!r}')
    return bad

@check('files: manifest, icons and offline helper load; no requests to other sites')
def c_files(a):
    bad = []
    for f in ['manifest.json', 'icon-192.png', 'icon-512.png', 'icon-maskable-512.png', 'sw.js']:
        r = a.p.request.get(BASE.rsplit('/', 1)[0] + '/' + f)
        if r.status != 200: bad.append(f'{f}: {r.status}')
    ext = []
    a.p.on('request', lambda r: ext.append(r.url) if not r.url.startswith('http://localhost') and not r.url.startswith('blob:') and not r.url.startswith('data:') else None)
    a.reload(); a.start(); a.add('Milk', 'fridge')
    if ext: bad.append('Requests to other sites: ' + ext[0])
    return bad

@check('accessibility: icon buttons have names; tabs are buttons; item tiles read name and days left')
def c_a11y(a):
    bad = []; a.start(); a.add('Milk', 'fridge', 5)
    for sel in ['[data-a=settings]', 'nav button']:
        for i in range(a.p.locator(sel).count()):
            if not (a.p.locator(sel).nth(i).get_attribute('aria-label') or a.p.locator(sel).nth(i).inner_text().strip()): bad.append(f'{sel} #{i} has no name')
    lab = a.p.locator('.it').first.get_attribute('aria-label') or ''
    if 'Milk' not in lab or 'days left' not in lab: bad.append('Item tile label: ' + lab)
    return bad

# ---------------- receipt scanning (stage 2) ----------------
HERE = os.path.dirname(os.path.abspath(__file__)); PHOTO = os.path.join(HERE, '..', 'web', 'icon-512.png')
def fake(a, mode='ok', **k): return a.p.request.post(BASE.rsplit('/', 1)[0] + '/__test', data=json.dumps({'mode': mode, **k})).json()
def sent(a): return a.p.request.get(BASE.rsplit('/', 1)[0] + '/__test').json()
def photo(a, files=None, btn='phPick'):
    with a.p.expect_file_chooser() as fc: a.p.locator(f'[data-a={btn}]').click()
    fc.value.set_files(files or PHOTO); a.p.wait_for_timeout(350)
def read(a, wait=True):
    a.act('tab', 'scan'); photo(a); a.act('scanGo')
    if wait: a.p.wait_for_selector('.sheet, #scanErr', timeout=8000); a.p.wait_for_timeout(120)
def line(a, name): return next(l for l in a.S()['receipts'][-1]['lines'] if l['name'] == name)
def rc_open(a, name): a.p.locator(f'[data-a=rcOpen][data-l="{line(a, name)["id"]}"]').click(); a.p.wait_for_timeout(60)
def rc_set(a, sel, v): a.p.fill(sel, v); a.p.locator(sel).blur(); a.p.wait_for_timeout(40)

@check('scan: photo → read → review → save puts food, staples and skips in the right places')
def c_scan(a):
    bad = []; fake(a); a.start(); read(a); t = a.text('.sheet')
    for w in ['Stop & Shop', 'Check these', 'Glenda Farms Milk', 'Not tracked', 'Disney Adventures Magazine', 'Return', 'Counter, 5 days']:
        if w not in t: bad.append(f'Review is missing {w!r}')
    if a.p.locator('#rcWarn').is_visible(): bad.append('Warned although the totals match: ' + a.text('#rcWarn'))
    if a.S()['items']: bad.append('Items added before Save')
    a.act('rcSave'); S = a.S(); n = {i['name']: i for i in S['items']}
    if set(n) != {'Perdue Chicken Cutlets', 'Bananas', 'Greek Yogurt', 'Great Value Brown Gravy Mix', 'Glenda Farms Milk', 'Bounty Paper Towels'}: return bad + [f'Wrong items saved: {list(n)}']
    c = n['Perdue Chicken Cutlets']
    if c['cost'] != 7.49 or c['loc'] != 'fridge' or c['kind'] != 'food': bad.append(f'Chicken saved wrong: {c}')
    if n['Bananas']['qty'] != 2.37 or n['Bananas']['unit'] != 'lb' or n['Bananas']['loc'] != 'counter': bad.append(f"Bananas wrong: {n['Bananas']}")
    if n['Greek Yogurt']['qty'] != 2: bad.append('Yogurt quantity')
    if n['Great Value Brown Gravy Mix']['kind'] != 'staple' or n['Bounty Paper Towels']['kind'] != 'household': bad.append('Staple / household kinds wrong')
    if 'Greek Yogurt ×2' not in a.text('#content'): bad.append('Kitchen not shown after Save')
    a.open('Greek Yogurt')
    if 'Bought at Stop & Shop' not in a.text('.sheet'): bad.append('History does not say where it was bought')
    a.act('close'); a.reload(); a.act('tab', 'scan')
    if 'Recent trips' not in a.text('#content') or '$31.68' not in a.text('#content'): bad.append('Trip not listed')
    return bad

@check('scan: several photos shrink, go as JPEG in order, max 4; photos are never saved on the phone')
def c_photos(a):
    bad = []; fake(a); a.start(); a.act('tab', 'scan'); photo(a, [PHOTO] * 3); a.act('phDel', '0'); photo(a, [PHOTO] * 4)
    if a.p.locator('.ph').count() != 4 or 'Up to 4' not in a.text('#scanErr'): bad.append('4-photo limit')
    a.act('scanGo'); a.p.wait_for_selector('.sheet'); q = sent(a)['sent'][-1]
    if q['images'] != 4 or '4 images' not in q['prompt']: bad.append(f"Sent {q['images']} photos")
    big = a.p.evaluate("async()=>{const c=document.createElement('canvas');c.width=4000;c.height=6000;const g=c.getContext('2d');for(let i=0;i<9000;i++){g.fillStyle=`hsl(${i*37%360},80%,50%)`;g.fillRect(i*53%4000,i*97%6000,60,40)}const b=await new Promise(r=>c.toBlob(r,'image/png'));const d=await shrink(b);const i=new Image();i.src=d;await i.decode();return [d.length,i.width,i.height]}")
    if big[0] > 1.38e6 or max(big[1:]) > 2576 or min(big[1:]) < 1000: bad.append(f'Big photo became {big}')
    if 'data:image' in a.p.evaluate('JSON.stringify({...localStorage})'): bad.append('Photo kept in storage')
    return bad

@check('review: fix a name, price, amount, place, days; pick a suggestion; remove; add a missed item; edits survive a reload')
def c_review(a):
    bad = []; fake(a); a.start(); read(a)
    a.act('rcAlt', 'Gouda Cheese')
    if line(a, 'Gouda Cheese')['conf'] and 'Check these' in a.text('.sheet'): bad.append('Still asks after picking')
    rc_open(a, 'Bananas'); rc_set(a, '#rcName', 'Green Bananas'); rc_set(a, '#rcPrice', '2.14'); rc_set(a, '#rcDays', '9')
    if 'add up to' not in a.text('#rcWarn') or not a.p.locator('#rcWarn').is_visible(): bad.append('Price change did not warn that totals are off')
    for sel, v in [('#rcPrice', '-4'), ('#rcPrice', ''), ('#rcQty', '0'), ('#rcDays', '9999'), ('#rcName', '   ')]: rc_set(a, sel, v)
    b = line(a, 'Green Bananas')
    if (b['price'], b['days'], b['qty']) != (2.14, 9, 2.37): bad.append(f'Bad input accepted: {b}')
    a.p.select_option('#rcLoc', 'freezer'); a.p.wait_for_timeout(50)
    if line(a, 'Green Bananas')['days'] != 90: bad.append('Freezer did not reset the days')
    rc_open(a, 'Greek Yogurt'); a.act('rcDrop'); a.act('rcAdd'); a.act('rcSave')
    if not a.p.locator('.sheet').count(): bad.append('Saved with an unnamed item')
    rc_set(a, '#rcName', 'Limes'); a.reload()
    if a.p.locator('.sheet').count(): bad.append('Review reopened by itself')
    a.act('tab', 'scan'); a.act('rcReview'); a.act('rcSave'); n = {i['name'] for i in a.S()['items']}
    if 'Greek Yogurt' in n or not {'Green Bananas', 'Limes', 'Gouda Cheese'} <= n: bad.append(f'Saved: {n}')
    return bad

@check('scan: learns — next receipt uses your name, place and days; staple restocks instead of doubling')
def c_learn(a):
    bad = []; fake(a); a.start(); read(a); rc_open(a, 'Glenda Farms Milk'); rc_set(a, '#rcName', 'Oat Milk'); rc_set(a, '#rcDays', '11'); a.act('rcSave')
    a.p.evaluate("()=>{S.items.find(i=>i.kind==='staple').stock='out';save()}")
    ans = {'retailer_name': 'STOP & SHOP', 'total': 5, 'line_items': [{'r': 'GLNDA', 'n': 'Glenda?', 'p': 3, 'm': 'Exact', 'c': 'Pantry', 'l': 'Pantry', 'k': .3}, {'r': 'GV BRN GRAVY', 'n': 'Gravy', 'p': 2, 'm': 'Exact', 'k': .5}]}
    fake(a, 'custom', text=json.dumps(ans)); read(a); l = line(a, 'Oat Milk')
    if l['days'] != 11 or l['loc'] != 'fridge' or l['match'] != 'alias': bad.append(f'Did not reuse what was learned: {l}')
    if 'Check these' in a.text('.sheet'): bad.append('Asks again about a name already confirmed')
    if 'Oat Milk [Fridge]' not in sent(a)['sent'][-1]['prompt']: bad.append('Known names not sent')
    a.act('rcSave'); st = [i for i in a.S()['items'] if i['kind'] == 'staple']
    if len(st) != 1 or st[0]['stock'] != 'have': bad.append(f'Staple not restocked: {st}')
    return bad

@check('scan: same receipt twice is flagged; removing a trip takes its items out, not counted as tossed, with Undo')
def c_dup(a):
    bad = []; fake(a); a.start(); read(a)
    if 'already scanned' in a.text('#rcWarn'): bad.append('First scan flagged')
    a.act('rcSave'); read(a)
    if 'already scanned' not in a.text('#rcWarn'): bad.append('Duplicate not flagged')
    a.act('rcDiscard')
    if len(a.S()['receipts']) != 1: bad.append('Discard')
    a.act('trip'); a.act('tripDrop')
    if len(a.S()['receipts']) != 1: bad.append('Removed on the first tap')
    a.act('tripDrop'); S = a.S()
    if S['receipts'] or [i for i in S['items'] if i['kind'] == 'food']: bad.append('Trip items left behind')
    a.act('toastAct'); S = a.S()
    if len(S['receipts']) != 1 or len([i for i in S['items'] if i['kind'] == 'food']) != 4: bad.append('Undo')
    return bad

@check('scan: failures say what happened, keep the photos, and a retry works')
def c_fail(a):
    bad = []; a.start(); a.act('tab', 'scan'); photo(a)
    for mode, want in [('down', 'reach Claude'), ('busy', 'busy'), ('badkey', 'isn’t working'), ('nokey', 'switched on'), ('nostore', 'down for a moment'), ('garbled', 'garbled'), ('silent', 'this time'), ('refuse', 'Retake')]:
        fake(a, mode); a.act('scanGo'); a.p.wait_for_function("!U.scan.busy&&U.scan.err", timeout=5000); t = a.text('#scanErr')
        if want not in t or 'SECRET' in t: bad.append(f'{mode}: {t!r}')
        if a.p.locator('.ph').count() != 1: bad.append(f'{mode}: photo lost')
    a.ctx.set_offline(True); a.act('scanGo'); a.p.wait_for_timeout(200)
    if 'No connection' not in a.text('#scanErr'): bad.append('offline: ' + a.text('#scanErr'))
    a.ctx.set_offline(False); fake(a, limits={'phone': 1}); a.act('scanGo'); a.p.wait_for_selector('.sheet'); a.act('rcDiscard'); read(a)
    if 'used today’s 1 receipt' not in a.text('#scanErr'): bad.append('limit: ' + a.text('#scanErr'))
    fake(a, limits={'key': 'sk-ant-NEW'}); a.act('scanGo'); a.p.wait_for_timeout(800)
    if not a.p.locator('.sheet').count(): bad.append('New key on the server: phone did not get a new pass by itself')
    return bad

@check('scan: a cut-off answer keeps every line read and says part is missing')
def c_cut(a):
    bad = []; a.start()
    for m, n in [('cut', 5), ('dies', 4)]:
        fake(a, m); read(a)
        if not a.p.locator('.sheet').count(): bad.append(f'{m}: nothing kept: ' + a.text('#scanErr')); continue
        if len(a.S()['receipts'][-1]['lines']) != n: bad.append(f"{m}: kept {len(a.S()['receipts'][-1]['lines'])}, want {n}")
        if 'missing' not in a.text('#rcWarn'): bad.append(f'{m}: no warning')
        a.act('rcDiscard')
    return bad

@check('scan: Stop stops it (and Claude); other tabs work while it reads, and it waits for review')
def c_stop(a):
    bad = []; fake(a, 'slow'); a.start(); read(a, False); a.p.wait_for_function("/so far/.test(document.getElementById('scanProg').textContent)")
    a.act('scanStop'); a.p.wait_for_timeout(500)
    if 'Stopped' not in a.text('#scanErr') or a.S()['receipts']: bad.append('Stop: ' + a.text('#scanErr'))
    if sent(a)['aborted'] != 1: bad.append('Claude kept running after Stop')
    a.act('scanGo'); a.act('tab', 'kitchen'); a.add('Milk', 'fridge'); a.p.wait_for_function("S.receipts.length===1", timeout=15000); a.p.wait_for_timeout(100)
    if a.p.locator('.sheet').count(): bad.append('Review popped up over another screen')
    a.act('tab', 'scan')
    if 'Waiting for review' not in a.text('#content'): bad.append('Not waiting for review')
    return bad

@check('scan: untracked staples, household and pets are skipped; pet food tracked when pets are on')
def c_track(a):
    bad = []; a.start(); a.p.evaluate("()=>{S.settings.trackStaples=false;S.settings.trackHousehold=false;save()}")
    ans = json.dumps({'retailer_name': 'Petco', 'line_items': [{'r': 'OIL', 'n': 'Olive Oil', 'p': 4, 'm': 'Status', 'c': 'Pantry', 'k': .9}, {'r': 'TP', 'n': 'Toilet Paper', 'p': 9, 'm': 'Status', 'c': 'Household', 'k': .9}, {'r': 'LITTER', 'n': 'Cat Litter', 'p': 9, 'm': 'Status', 'c': 'Pet', 'k': .9}]})
    fake(a, 'custom', text=ans); read(a); a.act('rcSave')
    if a.S()['items']: bad.append('Untracked things were added')
    a.p.evaluate("()=>{S.settings.trackStaples=S.settings.trackHousehold=S.settings.trackPet=true;save()}"); read(a); a.act('rcSave')
    k = sorted(i['kind'] for i in a.S()['items'])
    if k != ['household', 'pet', 'staple']: bad.append(f'After turning tracking on: {k}')
    return bad

@check('backup: receipts and learned names round-trip; old-app backup brings its trips and names')
def c_rc_backup(a):
    bad = []; fake(a); a.start(); read(a); a.act('rcSave')
    r = a.p.evaluate("()=>{const t=JSON.stringify({app:'whats-cookin',kind:'kitchen-backup',version:2,data:S});const d=parseBackup(t);S=DEF();mergeIn(d);save();render();return [S.receipts.length,Object.keys(S.aliases).length,mergeIn(d)]}")
    if r != [1, 7, 0]: bad.append(f'Round trip: {r}')
    old = {'app': 'whats-cookin', 'kind': 'kitchen-backup', 'version': 1, 'collections': {'products': {'p-x': {'name': 'Perdue Cutlets', 'mode': 'Exact', 'category': 'Meat & Seafood', 'location': 'freezer', 'shelfDays': 60}}, 'aliases': {'a': {'retailerKey': 'STOP SHOP', 'rawKey': 'PER CKN CUT3', 'productId': 'p-x'}, 'b': None}, 'receipts': {'r1': {'status': 'committed', 'retailer_name': 'Walmart', 'purchased_at': '2026-11-10T12:00:00Z', 'total': 20, 'lines': [{'id': 'l1', 'name': 'Ham', 'line_total': 5, 'tracking_mode': 'Exact'}, None]}, 'r2': {'status': 'discarded'}, 'r3': 7}}}
    a.p.evaluate("(o)=>{S=DEF();mergeIn(parseBackup(JSON.stringify(o)));save();render()}", old); a.act('tab', 'scan')
    if 'Walmart' not in a.text('#content'): bad.append('Old trip missing')
    read(a); l = a.S()['receipts'][-1]['lines'][0]
    if (l['name'], l['loc'], l['days']) != ('Perdue Cutlets', 'freezer', 60): bad.append(f'Old learned name not used: {l}')
    return bad

@check('scan: absurd numbers on a receipt (or in a backup) never show as Infinity or NaN')
def c_absurd(a):
    bad = []; a.start(); fake(a, 'custom', text='{"retailer_name":"A","total":1e308,"subtotal":1e999,"line_items":[{"r":"x","n":"Ham","p":1e308,"q":1e308,"s":1e308,"k":9},{"r":"y","n":"Jam","p":2,"d":1e200}]}'); read(a)
    t = a.text('.sheet'); a.act('rcSave'); t += a.text(); a.act('tab', 'scan'); t += a.text()
    if 'Infinity' in t or 'NaN' in t: bad.append('Shown: ' + t[:300])
    return bad

# ---------------- runner ----------------
def main():
    passed = 0; run = [c for c in CHECKS if FLT in c[0]]
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
        for name, f, vp in run:
            t0 = time.time()
            a = App(pw, b, vp)
            try: bad = f(a)
            except Exception as e: bad = ['Crashed: ' + ''.join(traceback.format_exception_only(type(e), e)).strip()[:300]]
            if a.errs and not any('Error:' in x for x in bad): bad.append('Page error: ' + a.errs[-1][:120])
            a.ctx.close()
            if bad: print(f'FAIL {name}  ({time.time()-t0:.1f}s)'); [print('   -', x) for x in bad]
            else: passed += 1; print(f'PASS {name}  ({time.time()-t0:.1f}s)')
        b.close()
    print(f'\n{passed}/{len(run)} checks passing')
    sys.exit(0 if passed == len(run) else 1)

if __name__ == '__main__':
    main()
