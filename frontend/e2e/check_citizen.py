"""Drive the citizen app at phone size against the running API: every path, real clicks, console errors.

Needs a fresh database with the demo seeded and ARZI_RATE_LIMIT=0 (see README.md in this folder).
Without an OpenAI key it checks the honest voice and photo fallbacks; with a key it skips those two steps."""
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
API = os.environ.get('ARZI_URL', 'http://localhost:8000').rstrip('/')
BASE = f'{API}/app/'
OUT = os.environ.get('ARZI_SHOTS', str(HERE / 'shots' / 'citizen'))
Path(OUT).mkdir(parents=True, exist_ok=True)
errors = []
WATER = 'Gomti Nagar mein chaar din se paani nahi aa raha hai. Kai gharon mein supply band hai aur buzurg logon ko bahut dikkat ho rahi hai.'
WIRE = 'Charbagh ke paas sadak par bijli ka taar gira hua hai, log wahan se guzar rahe hain'
FIRE = 'Gomti Nagar mein aag lag gayi hai, jaldi aao'
NOPLACE = 'Teen din se bijli nahi hai, bachche pareshan hain'
COURT = 'Mere bhai ka high court mein case chal raha hai, uski tareekh jaldi lagwa dijiye'
RISK = 'Aliganj mein deewar kabhi bhi gir sakti hai, bachche paas mein khelte hain'
ROADQ = 'Aliganj mein sadak toot gayi hai, bade bade gaddhe hain'


_session = {}


def api(path, body=None, officer=False):
    headers = {'Content-Type': 'application/json'}
    if officer:      # (v0.5) officer accounts: log in once with the demo nodal account (synthetic data only)
        if 'token' not in _session:
            _session['token'] = api('/api/login', {'username': 'nodal', 'password': 'arzi-demo'})['token']
        headers['Authorization'] = f"Bearer {_session['token']}"
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers=headers, method='POST' if body is not None else 'GET')
    return json.loads(urllib.request.urlopen(req).read())


def ignorable(text):
    # the voice and photo paths deliberately hit 503 (no AI key here); the browser logs those failed loads
    return 'Failed to load resource' in text


def start_typed(pg, text):
    pg.goto(BASE)
    pg.wait_for_selector('.speak')
    pg.get_by_role('button', name=re.compile('लिखकर')).click()
    pg.wait_for_selector('textarea.big-input')
    pg.fill('textarea.big-input', text)


HAS_AI = bool(api('/api/health')['llm'])

with sync_playwright() as p:
    b = p.chromium.launch(args=['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'])
    ctx = b.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
                        permissions=['microphone', 'geolocation'], geolocation={'latitude': 26.8601, 'longitude': 81.0031})
    pg = ctx.new_page()
    pg.on('console', lambda m: m.type in ('error', 'warning') and not ignorable(m.text) and errors.append(f'{m.type}: {m.text}'))
    pg.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))

    # 1. home, then the privacy notice before the first complaint
    pg.goto(BASE)
    pg.wait_for_selector('.speak')
    pg.wait_for_timeout(400)
    pg.screenshot(path=f'{OUT}/c01_home.png')
    pg.get_by_role('button', name=re.compile('लिखकर')).click()
    pg.wait_for_selector('.privacy')
    pg.screenshot(path=f'{OUT}/c02_privacy.png')
    pg.get_by_role('button', name='समझ गया, आगे बढ़ें').click()

    # 2. typed complaint with live chips, read-back, phone, filing, tracking
    pg.wait_for_selector('textarea.big-input')
    pg.fill('textarea.big-input', WATER)
    pg.wait_for_selector('.chips .chip')
    pg.wait_for_timeout(700)
    print('chips:', pg.locator('.chips').inner_text().replace('\n', ' | '))
    print('place card:', pg.locator('.card.place').inner_text().replace('\n', ' | '))
    pg.screenshot(path=f'{OUT}/c03_type.png')
    pg.get_by_role('button', name='आगे बढ़ें').click()
    pg.wait_for_selector('.rb')
    pg.wait_for_timeout(300)
    print('read-back:', pg.locator('.rb').first.inner_text().replace('\n', ' | '))
    pg.screenshot(path=f'{OUT}/c04_check.png', full_page=True)
    pg.fill('#phone', '12345')
    pg.get_by_role('button', name='हाँ, सही है').click()
    pg.wait_for_selector('.phonebox .alarm')
    print('bad phone:', pg.locator('.phonebox .alarm').inner_text())
    pg.fill('#phone', '98765 43210')
    pg.get_by_role('button', name='हाँ, सही है').click()
    pg.wait_for_selector('.ticket')
    pg.wait_for_timeout(300)
    ticket = pg.locator('.ticket').inner_text().strip()
    code = pg.locator('.code b').inner_text().strip()
    print('filed:', ticket, code, '|', pg.locator('.done').inner_text()[:260].replace('\n', ' | '))
    # (v0.6) while you wait: how long similar complaints took, the helpline, the same problem fixed nearby
    if not pg.locator('.relief').count():
        errors.append('done screen: no while-you-wait card')
    else:
        print('relief:', pg.locator('.relief').first.inner_text().replace('\n', ' | ')[:400])
        pg.locator('.relief').first.scroll_into_view_if_needed()
        pg.screenshot(path=f'{OUT}/c05b_relief.png', full_page=True)
    pg.screenshot(path=f'{OUT}/c05_done.png', full_page=True)
    pg.get_by_role('link', name='स्थिति देखें').click()
    pg.wait_for_selector('.timeline li')
    pg.wait_for_timeout(300)
    print('timeline:', [x.replace('\n', ' / ') for x in pg.locator('.timeline li').all_inner_texts()])
    pg.screenshot(path=f'{OUT}/c06_track.png', full_page=True)

    # 3. emergency: helplines while typing, filed at once, phone added afterwards
    start_typed(pg, WIRE)
    pg.wait_for_selector('.em-card')
    pg.wait_for_timeout(300)
    pg.screenshot(path=f'{OUT}/c07_type_emergency.png')
    pg.get_by_role('button', name='आगे बढ़ें').click()
    pg.wait_for_selector('.em-filed')
    pg.wait_for_timeout(500)
    print('emergency:', pg.locator('.calls').inner_text().replace('\n', ' '), '|', pg.locator('.em-filed').inner_text())
    pg.screenshot(path=f'{OUT}/c08_emergency.png', full_page=True)
    pg.fill('#phone', '9876543210')
    pg.get_by_role('button', name='नंबर सहेजें').click()
    pg.wait_for_selector('.ok-text')
    print('emergency phone:', pg.locator('.ok-text').inner_text())

    # 3b. an emergency no department covers (fire): named as such, never "problem not clear" (bug of 7 Dec)
    start_typed(pg, FIRE)
    pg.wait_for_selector('.em-card')
    pg.get_by_role('button', name='आगे बढ़ें').click()
    pg.wait_for_selector('.em-filed')
    pg.wait_for_timeout(400)
    if 'समस्या स्पष्ट नहीं' in pg.locator('body').inner_text():
        errors.append('fire emergency shown to the citizen as "problem not clear"')
    print('fire:', pg.locator('.calls').inner_text().replace('\n', ' '), '|', pg.locator('.em-filed').inner_text())
    pg.screenshot(path=f'{OUT}/c08b_fire.png', full_page=True)

    # 3c. a possible danger (v0.5): Arzi asks "is anyone in danger right now?" with buttons; "yes" files an emergency
    start_typed(pg, RISK)
    pg.get_by_role('button', name='आगे बढ़ें').click()
    pg.wait_for_selector('.qcard.danger')
    pg.wait_for_timeout(300)
    print('danger question:', pg.locator('.qcard').inner_text().replace('\n', ' | '))
    pg.screenshot(path=f'{OUT}/c08c_danger_question.png', full_page=True)
    pg.locator('.qcard').get_by_role('button', name=re.compile('हाँ')).click()
    pg.wait_for_selector('.em-filed')
    pg.wait_for_timeout(400)
    print('danger confirmed:', pg.locator('.em-filed').inner_text())
    pg.screenshot(path=f'{OUT}/c08d_danger_yes.png', full_page=True)

    # 4. missing place: one question, answered from the place list
    start_typed(pg, NOPLACE)
    pg.get_by_role('button', name='आगे बढ़ें').click()
    pg.wait_for_selector('.ask')
    pg.screenshot(path=f'{OUT}/c09_question.png', full_page=True)
    pg.locator('.ask').get_by_role('button', name=re.compile('सूची से चुनें')).click()
    pg.wait_for_selector('.plist li button')
    pg.fill('.search input', 'janki')
    pg.wait_for_timeout(200)
    pg.locator('.plist li button').first.click()
    pg.wait_for_function("document.querySelector('.rb') && document.querySelector('.rb').innerText.includes('जानकीपुरम')")
    print('after answer:', pg.locator('.rb').first.inner_text().replace('\n', ' | '))
    pg.get_by_role('button', name='हाँ, सही है').click()
    pg.wait_for_selector('.ticket')
    print('question path filed:', pg.locator('.ticket').inner_text())

    # 4b. (v0.5) a decision question: the kind of road decides the office; the answer is read back with why it was asked
    start_typed(pg, ROADQ)
    pg.get_by_role('button', name='आगे बढ़ें').click()
    pg.wait_for_selector('.qcard')
    pg.wait_for_timeout(300)
    print('road question:', pg.locator('.qcard').inner_text().replace('\n', ' | '))
    pg.screenshot(path=f'{OUT}/c09b_road_question.png', full_page=True)
    pg.locator('.qcard').get_by_role('button', name=re.compile('गली')).click()
    pg.wait_for_selector('.told')
    pg.wait_for_timeout(300)
    print('told:', pg.locator('.told').inner_text().replace('\n', ' | '))
    pg.screenshot(path=f'{OUT}/c09c_road_answered.png', full_page=True)
    pg.get_by_role('button', name='हाँ, सही है').click()
    pg.wait_for_selector('.ticket')
    print('road filed:', pg.locator('.ticket').inner_text())

    # 5. another channel: suggested, filed only when the citizen insists
    start_typed(pg, COURT)
    pg.get_by_role('button', name='आगे बढ़ें').click()
    pg.wait_for_selector('.redirect')
    print('redirect:', pg.locator('.redirect').inner_text().replace('\n', ' | '))
    pg.screenshot(path=f'{OUT}/c10_redirect.png', full_page=True)
    pg.get_by_role('button', name='फिर भी दर्ज करें').click()
    pg.wait_for_selector('.ticket')
    print('redirect filed anyway:', pg.locator('.ticket').inner_text())

    if HAS_AI:
        print('AI key present: skipping the no-key voice and photo fallback checks')
    else:
        # 6. voice with the browser's fake microphone; no AI key here, so the honest fallback must show
        pg.goto(BASE)
        pg.wait_for_selector('.speak')
        pg.locator('.speak').click()
        pg.wait_for_selector('.wave')
        pg.wait_for_timeout(2500)
        print('recording timer:', pg.locator('.rec-meta').inner_text())
        pg.screenshot(path=f'{OUT}/c11_voice.png')
        pg.locator('button.stop').click()
        pg.wait_for_selector('.dark-error')
        print('voice without AI:', pg.locator('.dark-error p').inner_text())
        pg.screenshot(path=f'{OUT}/c12_voice_nokey.png')

        # 7. photo of a letter; same honest fallback
        pg.goto(BASE)
        pg.wait_for_selector('.speak')
        pg.get_by_role('button', name=re.compile('फ़ोटो से')).click()
        pg.wait_for_selector('.photo-tip')
        pg.locator('label.btn.outline.file input').set_input_files(str(HERE / 'letter.png'))
        pg.wait_for_selector('img.letter')
        pg.get_by_role('button', name='पढ़वाएँ').click()
        pg.wait_for_selector('.alert')
        print('photo without AI:', pg.locator('.alert').inner_text().replace('\n', ' | '))
        pg.screenshot(path=f'{OUT}/c13_photo_nokey.png')

    # 8. the officer resolves the issue; the citizen says it is not fixed; the issue reopens for everyone
    issue_id = api(f'/api/track/{ticket}?k={code}')['items'][0]['issue_id']
    api(f'/api/issues/{issue_id}/update', {'text': 'Pump repaired, supply restored', 'status': 'resolved'}, officer=True)
    pg.goto(f'{BASE}#/t/{ticket}?k={code}')
    pg.wait_for_selector('.ask')
    pg.screenshot(path=f'{OUT}/c14_fixed_question.png', full_page=True)
    pg.get_by_role('button', name='नहीं, अभी भी है').click()
    pg.fill('.ask textarea', 'Abhi bhi paani nahi aa raha, mera number 9876543210')
    pg.get_by_role('button', name='बताएँ').click()
    pg.wait_for_selector('text=मुद्दा फिर से खोल दिया गया है')
    pg.wait_for_timeout(300)
    print('after feedback:', [x.replace('\n', ' / ') for x in pg.locator('.timeline li').all_inner_texts()][-2:])
    pg.screenshot(path=f'{OUT}/c15_reopened.png', full_page=True)

    # 9. English, tracking by ticket number, and the home list with live statuses
    pg.goto(BASE)
    pg.wait_for_selector('.speak')
    pg.get_by_role('button', name='English', exact=True).click()
    print('english title:', pg.locator('.h1').inner_text())
    pg.wait_for_timeout(600)
    pg.screenshot(path=f'{OUT}/c16_home_en.png', full_page=True)
    print('my complaints:', [x.replace('\n', ' / ') for x in pg.locator('.mine .row-link').all_inner_texts()])
    pg.get_by_role('button', name='हिंदी', exact=True).click()
    pg.goto(f'{BASE}#/track')
    pg.fill('.field >> nth=0 >> input', ticket)
    pg.fill('.field >> nth=1 >> input', code)
    pg.get_by_role('button', name='स्थिति देखें').click()
    pg.wait_for_selector('.timeline li')
    print('lookup ok:', pg.locator('.head').inner_text().replace('\n', ' | '))
    pg.goto(f'{BASE}#/t/{ticket}?k=WRONG1')
    pg.wait_for_selector('.alert')
    print('wrong code:', pg.locator('.alert').inner_text())

    # 10. the officer console shows the reopened issue and the masked comment
    desk = b.new_page(viewport={'width': 1440, 'height': 900})
    desk.on('console', lambda m: m.type in ('error',) and errors.append(f'console-page {m.type}: {m.text}'))
    desk.goto(f'{API}/console/#/issues/{issue_id}')
    desk.wait_for_selector('#login-user')          # (v0.5) officer accounts: log in; the link opens after the login
    desk.fill('#login-user', 'nodal')
    desk.fill('#login-pass', 'arzi-demo')
    desk.get_by_role('button', name='Log in').click()
    desk.wait_for_selector('.chart')
    desk.wait_for_timeout(600)
    print('console chips:', desk.locator('.row.wrap.gap6').first.inner_text().replace('\n', ' | '))
    print('console feedback:', desk.locator('.rail .card', has_text='Citizen feedback after resolving').first.inner_text().replace('\n', ' | '))
    desk.screenshot(path=f'{OUT}/c17_console_reopened.png', full_page=True)

    # 11. the fire must be an issue the officer can open from the queue banner (bug of 7 Dec)
    desk.goto(f'{API}/console/#/')
    desk.wait_for_selector('.alarm')
    if desk.locator('.alarm', has_text='not yet linked').count():
        errors.append('an emergency is not linked to an issue')
    fire = desk.locator('.alarm', has_text='Emergency: Fire')
    if not fire.count():
        errors.append('the fire is missing from the queue banners')
    else:
        fire.first.get_by_role('link', name='Open').click()
        desk.wait_for_selector('.alarm >> text=confirm it and act')
        desk.wait_for_timeout(400)
        print('fire issue:', desk.locator('h1').first.inner_text(), '|', desk.locator('.alarm').first.inner_text().replace('\n', ' '))
        desk.screenshot(path=f'{OUT}/c18_console_fire.png', full_page=True)
        # 12. (v0.5) only a person clears an emergency, with a reason; it goes to review, still P1
        desk.get_by_role('button', name='Not an emergency…').click()
        desk.fill('textarea[aria-label="Reason for clearing the emergency"]', 'Called the citizen back: it was a small garbage fire, already out')
        desk.get_by_role('button', name='Clear the emergency').click()
        desk.wait_for_selector('.note >> text=Was an emergency; an officer cleared it.')
        desk.wait_for_timeout(400)
        print('cleared:', desk.locator('.note', has_text='Was an emergency').first.inner_text().replace('\n', ' '))
        desk.screenshot(path=f'{OUT}/c19_console_cleared.png', full_page=True)
    b.close()

print('console errors', errors)
sys.exit(1 if errors else 0)
