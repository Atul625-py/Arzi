"""Quick relief for citizens (v0.6, built at the hackathon on the night of 8-9 Dec 2026).

While a citizen waits, Arzi shows only what is already theirs or public: the latest officer update on the issue their
complaint joined, the same problem fixed nearby in the last 30 days with the officer's closing note (masked again),
the office's helpline, and how long similar issues took. Never another citizen's complaint, nothing for a person's
own case (a pension, a ration card), and nothing in place of filing: the complaint is filed first."""
import json

from arzi.service import ArziService


def file(svc, text):
    d = svc.create_draft(text, synthetic=True)
    return svc.confirm_draft(d['draft_id'])


def test_fixed_nearby_shows_officer_notes_never_other_citizens_words(tmp_settings):
    tmp_settings.demo_history = True
    svc = ArziService(tmp_settings)
    svc.seed_demo()
    ack = file(svc, 'Gomti Nagar mein chaar din se paani nahi aa raha hai. Kai gharon mein supply band hai.')
    relief = ack['items'][0]['relief']
    near = relief['fixed_nearby']
    assert near and all(n['km'] <= 3 and n['label'] == 'Water outage' and n['note'] for n in near)
    blob = json.dumps(relief, ensure_ascii=False)
    for words in ('subah se paani nahi aaya', 'चार दिन से पानी', 'do din se paani'):   # history citizens' own words
        assert words not in blob
    assert relief['helpline']['number'] == '1533' and relief['eta']['typical_hours']
    track = svc.track(ack['ticket_no'], ack['track_key'])
    assert track['items'][0]['relief']['fixed_nearby'] == near


def test_the_latest_officer_update_is_shown_and_masked(service):
    text = 'Gomti Nagar mein chaar din se paani nahi aa raha hai. Kai gharon mein supply band hai.'
    first = file(service, text)
    service.post_update(first['items'][0]['issue_id'], 'Asha', 'Tanker sent; call the JE on 9876543210', 'in_progress')
    second = file(service, text)
    assert second['items'][0]['issue_id'] == first['items'][0]['issue_id']
    upd = second['items'][0]['relief']['latest_update']
    assert upd['status'] == 'in_progress' and '9876543210' not in upd['text'] and '[PHONE' in upd['text']


def test_nothing_from_a_persons_own_case_and_nothing_for_an_emergency(service):
    other = file(service, 'मेरी वृद्धावस्था पेंशन चार महीने से नहीं मिली, आलमबाग')
    service.post_update(other['items'][0]['issue_id'], 'Asha', 'Pension released for Ram Lal', 'resolved')
    mine = file(service, 'मेरी वृद्धावस्था पेंशन तीन महीने से नहीं मिली, आलमबाग')
    assert mine['items'][0]['relief']['fixed_nearby'] == []          # another person's case is never shown
    d = service.create_draft('Charbagh ke paas sadak par bijli ka taar gira hua hai', synthetic=True)
    ticket = d.get('ticket_no') or service.confirm_draft(d['draft_id'])['ticket_no']
    items = service.track(ticket, service.track_key(ticket))['items']
    assert any(i['status'] == 'emergency' for i in items)
    assert all(i['relief'] is None for i in items if i['status'] == 'emergency')   # 112 first, nothing else
