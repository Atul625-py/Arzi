"""Drive the built console against the running API: screenshots of every page, real clicks, console errors.

Needs a fresh database with the demo seeded (see README.md in this folder). Exit code 1 if the page logged errors."""
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

API = os.environ.get('ARZI_URL', 'http://localhost:8000').rstrip('/')
BASE = f'{API}/console/'
OUT = os.environ.get('ARZI_SHOTS', str(Path(__file__).resolve().parent / 'shots' / 'console'))
Path(OUT).mkdir(parents=True, exist_ok=True)
errors = []


def ignorable(text: str) -> bool:
    return 'tile.openstreetmap.org' in text or 'ERR_TUNNEL' in text or 'ERR_PROXY' in text or 'Failed to load resource' in text


with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={'width': 1440, 'height': 900}, device_scale_factor=1)
    pg.on('console', lambda m: m.type in ('error', 'warning') and not ignorable(m.text) and errors.append(f'{m.type}: {m.text}'))
    pg.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
    failed = []
    pg.on('requestfailed', lambda r: 'openstreetmap' not in r.url and failed.append(r.url))

    # 1. queue
    pg.goto(BASE)
    pg.wait_for_selector('table.tb tbody tr')
    pg.wait_for_timeout(600)
    pg.screenshot(path=f'{OUT}/1_queue.png', full_page=True)
    rows = pg.locator('table.tb tbody tr').count()
    print('queue rows', rows)
    print('stats', pg.locator('.stats').inner_text().replace('\n', ' | '))
    print('review rail', pg.locator('.rail .card').first.inner_text()[:300].replace('\n', ' | '))

    # search filter
    pg.fill('.search input', 'gomti')
    pg.wait_for_timeout(200)
    print('rows after search "gomti"', pg.locator('table.tb tbody tr').count())
    pg.fill('.search input', '')

    # 2. open the biggest issue (first non-emergency row)
    target = pg.locator('table.tb tbody tr:not(.em)').first
    target.click()
    pg.wait_for_selector('.chart')
    pg.wait_for_timeout(500)
    print('issue url', pg.url)
    print('issue title', pg.locator('h1').inner_text())
    pg.screenshot(path=f'{OUT}/2_issue.png', full_page=True)
    # (v0.5) the words behind each decision, and the responsibility rule with its source
    if not pg.locator('.evd mark.ev').count():
        errors.append('issue page: no highlighted evidence')
    rule = pg.locator('.card', has_text='Responsibility rule')
    if not rule.count():
        errors.append('issue page: no responsibility rule card')
    else:
        print('rule card:', rule.first.inner_text().replace('\n', ' | ')[:160])
    print('facts:', pg.locator('.evd .facts').last.inner_text().replace('\n', ' | ')[:220])

    # post an update to every linked citizen
    pg.get_by_role('button', name='Post update to all').click()
    pg.fill('textarea', 'Team assigned. Pump repair by this evening.')
    pg.get_by_role('button', name='Send to').click()
    pg.wait_for_selector('.toast')
    print('toast', pg.locator('.toast').first.inner_text())
    pg.wait_for_timeout(800)
    print('updates card', pg.locator('.rail .card').nth(2).inner_text()[:200].replace('\n', ' | '))
    pg.screenshot(path=f'{OUT}/2b_issue_after_update.png', full_page=True)

    # 3. map
    pg.goto(BASE + '#/map')
    pg.wait_for_selector('.leaflet-interactive')
    pg.wait_for_timeout(2500)
    print('map markers', pg.locator('path.leaflet-interactive').count())
    print('tile note shown', pg.locator('.map-note').count())
    pg.screenshot(path=f'{OUT}/3_map.png', full_page=False)
    pg.locator('.seg button', has_text='24 h').click()
    pg.wait_for_timeout(800)
    print('map markers 24h', pg.locator('path.leaflet-interactive').count())

    # 4. review
    pg.goto(BASE + '#/review')
    pg.wait_for_timeout(800)
    n_review = pg.locator('.rq').count()
    print('review items', n_review)
    pg.screenshot(path=f'{OUT}/4_review.png', full_page=True)
    if n_review and not pg.locator('.ev-text').count():
        errors.append('review page: no evidence text')
    if n_review:
        print('review reading:', pg.locator('.plain-signals').first.inner_text())
    if n_review:
        print('review detail head', pg.locator('.review .h1').inner_text())
        print('suggestions', [s.replace('\n', ' / ') for s in pg.locator('.sugg').all_inner_texts()])
        # open contact with a reason
        pg.get_by_role('button', name='Call citizen').click()
        pg.fill('#why', 'to confirm the exact lane')
        pg.get_by_role('button', name='Show number').click()
        pg.wait_for_timeout(500)
        print('contact card', pg.locator('.card', has_text='Contact details').inner_text()[:160].replace('\n', ' | '))
        # split panel opens and lists offices
        pg.get_by_role('button', name='Split into two').click()
        pg.wait_for_timeout(200)
        pg.screenshot(path=f'{OUT}/4b_review_split.png', full_page=True)
        pg.get_by_role('button', name='Split into two').click()
        # route with the first suggestion
        pg.locator('.sugg.first button').click()
        pg.wait_for_selector('.toast')
        print('route toast', pg.locator('.toast').last.inner_text())
        pg.wait_for_timeout(800)
        print('review items after', pg.locator('.rq').count())

    # 4c. (v0.5) connected problems: suggestions an officer confirms or rejects; issues are never merged
    pg.goto(BASE + '#/incidents')
    pg.wait_for_selector('.incident')
    pg.wait_for_timeout(500)
    cards = pg.locator('.incident')
    print('incident suggestions:', cards.count(), '|', ' / '.join(cards.nth(k).locator('b').first.inner_text() for k in range(cards.count())))
    pg.screenshot(path=f'{OUT}/4c_incidents.png', full_page=True)
    power = pg.locator('.incident', has_text='Power cut and no water')
    if not power.count():
        errors.append('the Mahanagar power cut and no water suggestion is missing')
    else:
        power.get_by_role('button', name='Confirm: one incident').click()
        pg.wait_for_timeout(700)
    sewer = pg.locator('.incident', has_text='Sewage overflow')
    if sewer.count():
        sewer.get_by_role('button', name='Not related…').click()
        sewer.locator('input').fill('Different lines: the sewer is on the main road, the supply line is inside the colony')
        sewer.get_by_role('button', name='Not related').click()
        pg.wait_for_timeout(700)
    pg.get_by_role('button', name='Confirmed (1)').click()
    pg.wait_for_selector('.incident.confirmed')
    pg.locator('.incident.confirmed a').first.click()
    pg.wait_for_selector('.chart')
    pg.wait_for_timeout(500)
    if not pg.locator('.incident.confirmed').count():
        errors.append('issue page: the confirmed incident is not shown')
    pg.screenshot(path=f'{OUT}/4d_issue_incident.png', full_page=True)

    # 4e. (v0.5) desks: two officers at two departments, each sees its own issues, and both read one database, so
    # a change at one desk shows at the other on its next refresh (every 5 seconds)
    import re
    ctx_a = b.new_context(viewport={'width': 1440, 'height': 900})
    ctx_b = b.new_context(viewport={'width': 1440, 'height': 900})
    ctx_b.add_init_script("localStorage.setItem('arzi.officer.name', 'Meena'); localStorage.setItem('arzi.officer.desk', 'jalkal_lko')")
    a, w = ctx_a.new_page(), ctx_b.new_page()
    for page in (a, w):
        page.on('console', lambda m: m.type in ('error', 'warning') and not ignorable(m.text) and errors.append(f'{m.type}: {m.text}'))
        page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
    a.goto(BASE)
    a.wait_for_selector('table.tb tbody tr')
    a.locator('button.av').click()
    a.fill('#officer-name', 'Ravi')
    a.select_option('#officer-desk', 'mvvnl_lko')
    a.get_by_role('button', name='Save').click()
    a.wait_for_function("document.querySelector('h1') && document.querySelector('h1').innerText.includes('MVVNL')")
    a.wait_for_timeout(600)
    rows_a = a.locator('table.tb tbody tr').all_inner_texts()
    print('MVVNL desk queue:', len(rows_a), 'rows |', a.locator('.jur').inner_text().replace('\n', ' | ')[:80])
    if not rows_a or not all('MVVNL' in r for r in rows_a):
        errors.append('desk view: the MVVNL desk shows issues of other offices')
    if a.locator('nav a', has_text='Human review').count():
        errors.append('desk view: Human review should be the district cell only')
    a.screenshot(path=f'{OUT}/4e_desk_mvvnl_queue.png', full_page=True)

    w.goto(BASE + '#/incidents')
    w.wait_for_selector('.chip')
    w.get_by_role('button', name=re.compile('^Confirmed')).click()
    card_w = w.locator('.incident', has_text='Power cut and no water')
    card_w.wait_for()
    other_w = card_w.locator('tr', has_text='other department')
    print('Jal Kal desk sees:', card_w.locator('tbody').inner_text().replace('\n', ' | ').replace('\t', ' ')[:200])
    if not card_w.locator('tr', has_text='your desk').count() or not other_w.count():
        errors.append('desk view: the connected problem does not mark your desk and the other department')

    a.goto(BASE + '#/incidents')
    a.wait_for_selector('.chip')
    a.get_by_role('button', name=re.compile('^Confirmed')).click()
    card_a = a.locator('.incident', has_text='Power cut and no water')
    card_a.wait_for()
    card_a.locator('tr', has_text='your desk').locator('a').click()
    a.wait_for_selector('.chart')
    a.get_by_role('button', name=re.compile('^Post update')).click()
    a.locator('textarea').fill('Feeder repaired, supply restored by 6 pm')
    a.locator('.chip', has_text='In progress').click()
    a.get_by_role('button', name=re.compile('^Send to')).click()
    a.wait_for_timeout(700)
    try:      # the Jal Kal desk was not reloaded: its next refresh brings MVVNL's new status
        w.wait_for_function("[...document.querySelectorAll('.incident tr')].some(r => r.innerText.includes('other department') && r.innerText.includes('In progress'))", timeout=9000)
        print('synced: the Jal Kal desk now shows the MVVNL issue as', other_w.locator('.chip').last.inner_text())
    except Exception:  # noqa: BLE001
        errors.append('desk view: the update at the MVVNL desk did not reach the Jal Kal desk within 9 seconds')
    w.screenshot(path=f'{OUT}/4e_desk_jalkal_synced.png', full_page=True)

    a.goto(BASE + '#/incidents')
    a.get_by_role('button', name=re.compile('^Confirmed')).click()
    a.locator('.incident', has_text='Power cut and no water').locator('tr', has_text='other department').locator('a').click()
    a.wait_for_selector('.note.other-desk')
    print('other department issue:', a.locator('.note.other-desk').inner_text()[:120].replace('\n', ' '))
    if a.get_by_role('button', name=re.compile('^Post update')).count():
        errors.append('desk view: the MVVNL desk can update a Jal Kal issue')
    a.screenshot(path=f'{OUT}/4e_desk_other_department.png', full_page=True)
    ctx_a.close()
    ctx_b.close()

    # 5. audit
    pg.goto(BASE + '#/audit')
    pg.wait_for_selector('table.tb tbody tr')
    pg.wait_for_timeout(400)
    print('audit chip', pg.locator('.chip').filter(has_text='chain').inner_text())
    print('audit first rows', [r.replace('\t', ' | ') for r in pg.locator('table.tb tbody tr').all_inner_texts()[:4]])
    pg.screenshot(path=f'{OUT}/5_audit.png', full_page=False)

    # 6. demo: file the water outage, then the place-missing one with an answer, then the live wire
    pg.goto(BASE + '#/demo')
    pg.wait_for_selector('textarea')
    pg.get_by_role('button', name='Send to Arzi').click()
    pg.wait_for_selector('.readback')
    pg.wait_for_timeout(300)
    print('draft readback', pg.locator('.readback').inner_text())
    pg.screenshot(path=f'{OUT}/6_demo_draft.png', full_page=True)
    pg.get_by_role('button', name='Confirm and file').click()
    pg.wait_for_selector('.ticket')
    pg.wait_for_timeout(300)
    print('filed', pg.locator('.ticket').inner_text(), '|', pg.locator('.card', has_text='Filed').last.inner_text()[:240].replace('\n', ' | '))
    pg.screenshot(path=f'{OUT}/6b_demo_filed.png', full_page=True)

    pg.locator('button.chip', has_text='Place missing').click()
    pg.get_by_role('button', name='Send to Arzi').click()
    pg.wait_for_selector('text=One question for the citizen')
    pg.fill('input[aria-label="Answer"]', 'Jankipuram')
    pg.get_by_role('button', name='Answer', exact=True).click()
    pg.wait_for_timeout(700)
    print('after answer', pg.locator('table.tb tbody').inner_text().replace('\n', ' | '))

    pg.locator('button.chip', has_text='Live wire').click()
    pg.get_by_role('button', name='Send to Arzi').click()
    pg.wait_for_selector('.note.al')
    pg.wait_for_timeout(300)
    print('emergency', pg.locator('.note.al').first.inner_text()[:220].replace('\n', ' | '))
    pg.screenshot(path=f'{OUT}/6c_demo_emergency.png', full_page=True)

    pg.locator('button.chip', has_text='Court case').click()
    pg.get_by_role('button', name='Send to Arzi').click()
    pg.wait_for_selector('text=This belongs to another channel')
    print('redirect', pg.locator('.note.gy').inner_text()[:200].replace('\n', ' | '))

    # back to the queue: the emergency banner should be at the top
    pg.goto(BASE)
    pg.wait_for_selector('table.tb tbody tr')
    pg.wait_for_timeout(600)
    print('alarms', pg.locator('.alarm').count(), [a.replace('\n', ' ') for a in pg.locator('.alarm').all_inner_texts()])
    pg.screenshot(path=f'{OUT}/7_queue_after.png', full_page=True)

    # officer popover with a Hindi name, then check the audit actor
    pg.locator('button.av').click()
    pg.fill('#officer-name', 'नोडल अधिकारी')
    pg.get_by_role('button', name='Save').click()
    print('sidebar officer', pg.locator('.jur b').inner_text())

    b.close()

print('console errors', errors)
print('failed requests', failed)
sys.exit(1 if errors else 0)
