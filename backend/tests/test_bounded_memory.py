"""Bounded learning memory (v0.5, built at the hackathon on the night of 8-9 Dec 2026).

The mentor asked what happens to the stored examples "if we keep adding": they would grow without limit. Now a
near-copy of a learned example is not stored twice, a near-copy with a different answer replaces the old one (the
latest person's decision wins), and each problem sub-type keeps at most ARZI_LEARN_CAP learned examples. Retired
examples stay in the database with active = False, so no decision a person made is deleted."""
from types import SimpleNamespace

from sqlalchemy import select

from arzi.store import Example


def item(text):
    return SimpleNamespace(knn_text=text, complaint=None, area_type='urban', id=None)


def learn(service, text, category='water_supply', sub='outage', office='jalkal_lko'):
    with service.Session() as db:
        result = service._learn(db, item(text), category, sub, office, 'Asha', 'review')
        db.commit()
    return result


def active_learned(service, sub='outage'):
    with service.Session() as db:
        return db.scalars(select(Example.text).where(Example.active, Example.source == 'review',
                                                     Example.subcategory == sub)).all()


def test_a_near_copy_with_the_same_answer_is_not_stored_twice(service):
    before = len(service.engine.memory.items)
    assert learn(service, 'Gomti Nagar mein teen din se paani nahi aa raha') == 'added'
    assert learn(service, 'Gomti Nagar mein teen din se paani nahi aa raha') == 'refreshed'
    assert len(service.engine.memory.items) == before + 1
    assert len(active_learned(service)) == 1


def test_a_near_copy_with_a_different_answer_replaces_the_old_one(service):
    text = 'Aliganj ki sadak par bade gaddhe hain'
    assert learn(service, text, 'roads', 'potholes', 'nn_lko_engineering') == 'added'
    assert learn(service, text, 'roads', 'potholes', 'pwd_lko') == 'replaced'
    with service.Session() as db:
        rows = db.scalars(select(Example).where(Example.text == text)).all()
    assert sorted((r.office_id, r.active) for r in rows) == [('nn_lko_engineering', False), ('pwd_lko', True)]
    in_memory = [e['office_id'] for e in service.engine.memory.items if e['text'] == text]
    assert in_memory == ['pwd_lko']                                     # the retired one no longer votes


def test_each_sub_type_keeps_at_most_the_cap_and_the_oldest_go_first(service):
    service.s.learn_cap = 3
    texts = ['Indira Nagar sector 14 mein nal sukha pada hai', 'Hazratganj ke paas pipeline phat gayi, supply band',
             'Chinhat mein subah se ek boond paani nahi', 'Jankipuram ki tanki do din se khaali hai',
             'Alambagh mein raat ko bhi paani ki supply nahi aayi']
    for t in texts:
        assert learn(service, t) == 'added'
    kept = active_learned(service)
    assert sorted(kept) == sorted(texts[2:])                            # the two oldest were retired
    learned_in_memory = [e for e in service.engine.memory.items if e.get('source') == 'review']
    assert len(learned_in_memory) == 3
    with service.Session() as db:                                       # nothing is deleted
        assert len(db.scalars(select(Example).where(Example.source == 'review')).all()) == 5
    # another sub-type has its own cap
    assert learn(service, 'Mahanagar mein bijli ka bill galat aaya hai', 'electricity', 'billing', 'mvvnl_lko') == 'added'
    assert len(active_learned(service)) == 3


def test_health_reports_the_memory_size(service):
    mem = service.health()['memory']
    assert mem['examples'] == len(service.engine.memory.items) and mem['cap_per_subtype'] == 200
    assert mem['vectors_mb'] >= 0 and mem['duplicate_similarity'] == 0.95
