"""Privacy fixes (v0.5, built at the hackathon on 8 Dec 2026).

Found while reviewing v0.4.2: voice transcripts and photo text were cached on disk BEFORE masking, and every masked
identifier (Aadhaar and PAN included) was sealed in the vault although nothing ever read it. Now only a phone
number is kept, sealed, and it is deleted a set number of days after the problem is resolved."""
import json
from datetime import timedelta
from types import SimpleNamespace

from arzi.pii import verhoeff_check_digit
from arzi.service import ArziService
from arzi.store import AuditLog, VaultEntry, now

AADHAAR = '23456789012' + verhoeff_check_digit('23456789012')
AADHAAR_SPACED = f'{AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]}'
PHONE, CONTACT, PAN, EMAIL = '9876543210', '9123456780', 'ABCDE1234F', 'ramesh.k@example.com'
VOICE = f'Gomti Nagar mein chaar din se paani nahi aa raha, mera number {PHONE} hai'
PHOTO = f'सेवा में, विनय खंड में नाली बंद है। आधार {AADHAAR_SPACED}, पैन {PAN}, ईमेल {EMAIL}'


class _Completions:
    def parse(self, **kw):
        raise RuntimeError('no AI in this test')     # extraction falls back to the keyword rules

    def create(self, model, messages, **kw):          # the photo reader
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=PHOTO))], usage=None)


def stub_client():
    return SimpleNamespace(chat=SimpleNamespace(completions=_Completions()),
                           audio=SimpleNamespace(transcriptions=SimpleNamespace(create=lambda **kw: SimpleNamespace(text=VOICE))))


def _raw_values():
    return [PHONE, CONTACT, AADHAAR, AADHAAR_SPACED, PAN, EMAIL, f'{CONTACT[:5]} {CONTACT[5:]}']


def test_nothing_raw_reaches_disk(tmp_settings, tmp_path):
    svc = ArziService(tmp_settings, llm_client=stub_client())
    voice = svc.transcribe(b'fake-audio', 'note.webm')
    photo = svc.read_image(b'fake-image', 'image/png')
    d = svc.create_draft(f'{voice}\n{photo}')
    svc.confirm_draft(d['draft_id'], phone=CONTACT)
    assert '[PHONE_1]' in d['text_masked'] and '[AADHAAR_1]' in d['text_masked']
    files = [f for f in tmp_path.rglob('*') if f.is_file()]
    assert any(f.suffix == '.db' for f in files)
    for f in files:
        data = f.read_bytes()
        for raw in _raw_values():
            assert raw.encode() not in data, f'{raw} found in {f.name}'


def test_only_phone_numbers_are_sealed(service):
    d = service.create_draft(PHOTO + f' Mobile {PHONE}')
    with service.Session() as db:
        kinds = sorted(v.type for v in db.query(VaultEntry).all())
    assert kinds == ['PHONE']
    assert {p['type'] for p in d['pii']} >= {'AADHAAR', 'PAN', 'EMAIL', 'PHONE'}   # still masked in the text


def test_old_raw_transcripts_and_identifiers_are_deleted_at_start(tmp_settings):
    svc = ArziService(tmp_settings)
    cache = tmp_settings.cache_dir / 'llm'
    (cache / 'old_asr.json').write_text(json.dumps({'text': VOICE, 'model': 'whisper-1'}), encoding='utf-8')
    (cache / 'extraction.json').write_text(json.dumps({'case_type': 'grievance', 'issues': []}), encoding='utf-8')
    with svc.Session() as db:
        db.add(VaultEntry(complaint_id=1, token='[AADHAAR_1]', type='AADHAAR', value_enc='x'))
        db.commit()
    svc2 = ArziService(tmp_settings)
    assert svc2.engine.llm.purged == 1
    assert not (cache / 'old_asr.json').exists() and (cache / 'extraction.json').exists()
    with svc2.Session() as db:
        assert db.query(VaultEntry).filter(VaultEntry.type == 'AADHAAR').count() == 0
        entry = db.query(AuditLog).filter(AuditLog.action == 'vault_minimised').one()
        assert entry.details == {'deleted': 1, 'types': ['AADHAAR']}


def test_phone_is_deleted_after_the_retention_period(service):
    d = service.create_draft('Gomti Nagar mein chaar din se paani nahi aa raha')
    ack = service.confirm_draft(d['draft_id'], phone=CONTACT)
    issue_id = ack['items'][0]['issue_id']
    open_d = service.create_draft('Aliganj mein street light kharab hai')
    service.confirm_draft(open_d['draft_id'], phone='9000000001')                 # stays open
    service.post_update(issue_id, 'Officer A', 'Supply restored', 'resolved')
    t = now()
    assert service.purge_expired_contacts(t + timedelta(days=5)) == 0             # too soon
    assert service.purge_expired_contacts(t + timedelta(days=31)) == 1            # 30 days after resolved
    with service.Session() as db:
        assert db.query(VaultEntry).count() == 1                                  # the open complaint keeps its number
        entry = db.query(AuditLog).filter(AuditLog.action == 'contact_deleted').one()
        assert entry.object_id == ack['ticket_no'] and entry.details['reason'] == 'retention'
    assert service.health()['privacy']['contact_retention_days'] == 30
