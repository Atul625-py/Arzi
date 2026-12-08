"""Drive the simulated partner portal (/partner/) against the running API: it must say it is simulated, call
POST /api/v1/analyze with the demo key, show the question loop, a repeat, an emergency, and log no errors."""
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

API = os.environ.get('ARZI_URL', 'http://localhost:8000').rstrip('/')
OUT = os.environ.get('ARZI_SHOTS', str(Path(__file__).resolve().parent / 'shots' / 'partner'))
Path(OUT).mkdir(parents=True, exist_ok=True)
errors = []

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={'width': 1360, 'height': 900})
    pg.on('console', lambda m: m.type in ('error', 'warning') and errors.append(f'{m.type}: {m.text}'))
    pg.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
    pg.goto(f'{API}/partner/')
    banner = pg.locator('.banner').inner_text()
    if 'not a government' not in banner or 'Simulated' not in banner:
        errors.append('the portal does not say it is simulated')

    # 1. a road complaint: Arzi asks the kind of road; the answer goes back through the API
    pg.locator('tr.row', has_text='DEPT-2026-0101').click()
    pg.get_by_role('button', name='Ask Arzi').click()
    pg.wait_for_selector('.badge')
    print('road:', pg.locator('.badge').inner_text(), '|', pg.locator('.ask').inner_text().replace('\n', ' ')[:160])
    pg.screenshot(path=f'{OUT}/p1_question.png', full_page=True)
    pg.locator('.ask').get_by_role('button', name='A national highway (NH)').click()
    pg.wait_for_function("document.querySelector('.problem') && document.querySelector('.problem').innerText.includes('ROAD-NATIONAL-HIGHWAY')")
    print('after answer:', pg.locator('.badge').inner_text(), '|', pg.locator('.problem').first.inner_text().replace('\n', ' ')[:200])
    pg.screenshot(path=f'{OUT}/p2_answered.png', full_page=True)
    pg.get_by_role('button', name='Send the same request again').click()
    pg.wait_for_selector('.replay')
    pg.get_by_role('button', name="Save Arzi's suggestion to our register").click()
    print('register row:', pg.locator('tr.row', has_text='DEPT-2026-0101').inner_text().replace('\n', ' | '))

    # 2. an emergency
    pg.locator('tr.row', has_text='DEPT-2026-0104').click()
    pg.get_by_role('button', name='Ask Arzi').click()
    pg.wait_for_selector('.alert')
    print('emergency:', pg.locator('.badge').inner_text(), '|', pg.locator('.alert').first.inner_text().replace('\n', ' '))
    pg.screenshot(path=f'{OUT}/p3_emergency.png', full_page=True)
    b.close()

print('partner errors', errors)
sys.exit(1 if errors else 0)
