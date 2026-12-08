"""The reference files are hand-edited, so check the rules they promise in their own comments."""
import re
from pathlib import Path

import yaml

DATA = Path(__file__).resolve().parents[1] / 'data'


def _load(name):
    return yaml.safe_load((DATA / name).read_text(encoding='utf-8'))


def test_every_verified_office_names_its_source():
    offices = _load('offices.yaml')
    for oid, o in offices.items():
        assert o['name_en'] and o['name_hi'] and o['short_en'], oid
        if o.get('verified'):
            assert o.get('source') and len(o['source']) > 20, f'{oid} is verified but has no source'
        if o.get('helpline') is not None:
            assert isinstance(o['helpline'], str) and re.fullmatch(r'\d{3,12}', o['helpline']), oid
            assert o['helpline'] in (o.get('source') or ''), f'{oid}: say where the helpline number comes from'


def test_routing_rows_only_name_known_offices():
    offices = _load('offices.yaml')
    routing = _load('routing.yaml')
    assert routing['fallback_office'] in offices
    for row in routing['rows']:
        for oid in row['offices']:
            assert oid in offices, f'routing row {row} names unknown office {oid}'
        assert row.get('why'), row


LGD_HEADER = ('village_name,village_code,local_body_name,local_body_type,local_body_code,block_name,block_code,'
              'sub_district_name,sub_district_code,district_name,district_code,state_name,state_code\n')


def test_lgd_import_adds_only_unambiguous_new_villages(tmp_path):
    """A made-up LGD file (names are invented): known names, shared names and short names are skipped."""
    from arzi.lgd import import_lgd
    from arzi.places import Gazetteer, DATA_DIR
    src = tmp_path / 'villages.csv'
    src.write_text(LGD_HEADER + '\n'.join([
        'Testpurwa Kalan,900001,Testpurwa,Gram Panchayat,1,Mohanlalganj,11,Mohanlalganj,21,Lucknow,162,Uttar Pradesh,9',
        'RASULPUR,900002,Rasulpur,Gram Panchayat,2,Mohanlalganj,11,Mohanlalganj,21,Lucknow,162,Uttar Pradesh,9',
        'Dohrapur,900003,Dohrapur,Gram Panchayat,3,Kakori,12,Lucknow,22,Lucknow,162,Uttar Pradesh,9',
        'Dohrapur,900004,Dohrapur,Gram Panchayat,4,Mal,13,Malihabad,23,Lucknow,162,Uttar Pradesh,9',
        'Pura,900005,Pura,Gram Panchayat,5,Mal,13,Malihabad,23,Lucknow,162,Uttar Pradesh,9',
        'Sarojani Gaon Khurd,900006,X,Gram Panchayat,6,Sarojani Nagar,14,Lucknow,22,Lucknow,162,Uttar Pradesh,9',
        'Elsewherepur,900007,Y,Gram Panchayat,7,Bachhrawan,15,Bachhrawan,24,Rae Bareli,163,Uttar Pradesh,9',
    ]) + '\n', encoding='utf-8')
    out = tmp_path / 'gazetteer_lgd.csv'
    rep = import_lgd(src, 'Lucknow', out)
    assert rep['district_rows'] == 6 and rep['imported'] == 2
    assert rep['skipped_known'] == ['RASULPUR'] and rep['skipped_duplicate'] == ['Dohrapur'] and rep['skipped_short'] == ['Pura']

    gaz = Gazetteer(DATA_DIR / 'gazetteer_lucknow.csv', extra=out)
    p = gaz.places['lgd_900001']
    assert p.parent == 'blk_mohanlalganj' and p.lat is None and p.lgd_code == '900001'
    assert gaz.places['lgd_900006'].parent == 'blk_sarojini_nagar'         # 'Sarojani Nagar' ~ 'Sarojaninagar'
    m, _ = gaz.resolve('Testpurwa Kalan gaon me handpump kharab hai')
    assert m.name == 'Testpurwa Kalan, Mohanlalganj' and m.area_type == 'rural' and m.name_hi.startswith('Testpurwa')
    m, _ = gaz.resolve('Vinay Khand me paani nahi aa raha')                  # the hand-made places still win
    assert m.name == 'Vinay Khand, Gomti Nagar'


def test_lgd_import_names_missing_columns(tmp_path):
    import pytest
    from arzi.lgd import import_lgd
    src = tmp_path / 'bad.csv'
    src.write_text('name,code\nA,1\n', encoding='utf-8')
    with pytest.raises(ValueError, match='village_name'):
        import_lgd(src, 'Lucknow', tmp_path / 'out.csv')


def test_lgd_import_reads_the_excel_file_from_lgdirectory(tmp_path):
    """(v0.6) The .xlsx that lgdirectory.gov.in gives: a title row above the header, codes written as numbers, and the
    Village Category and Status columns (only inhabited Rural villages are imported). Imported villages match only
    exactly, and a name Arzi reads as a problem word is skipped. Names are invented."""
    import openpyxl
    from arzi.lgd import import_lgd
    from arzi.places import Gazetteer, DATA_DIR
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(['All Villages of Uttar Pradesh (State Code: 9) State'])
    ws.append(['S.No.', 'District Code', 'District Name (In English)', 'Sub-District Code', 'Sub-District Name (In English)',
               'Village Code', 'Village Version', 'Village Name (In English)', 'Village Name (In Local)',
               'Village Category', 'Village Status'])
    ws.append([1, 162, 'Lucknow', 820, 'Bakshi Ka Talab', 900101.0, 1, 'Testganj Khurd', 'टेस्टगंज खुर्द', 'Rural', 'Inhabitant'])
    ws.append([2, 162, 'Lucknow', 820, 'Bakshi Ka Talab', 900102.0, 1, 'Townpur Kalan', None, 'Urban', 'Inhabitant'])
    ws.append([3, 162, 'Lucknow', 821, 'Malihabad', 900103.0, 1, 'Emptypur Khas', None, 'Rural', 'Un-Inhabitant'])
    ws.append([4, 162, 'Lucknow', 821, 'Malihabad', 900104.0, 1, 'Gaddha', None, 'Rural', 'Inhabitant'])
    ws.append([5, 163, 'Rae Bareli', 830, 'Bachhrawan', 900105.0, 1, 'Elsewheregarh', None, 'Rural', 'Inhabitant'])
    src = tmp_path / 'Villageof_Specific_State.xlsx'
    wb.save(src)
    out = tmp_path / 'gazetteer_lgd.csv'
    rep = import_lgd(src, 'Lucknow', out)
    assert rep['district_rows'] == 4 and rep['imported'] == 1 and rep['with_hindi'] == 1
    assert rep['skipped_urban'] == ['Townpur Kalan'] and rep['skipped_uninhabited'] == ['Emptypur Khas']
    assert rep['skipped_word'] == ['Gaddha']
    gaz = Gazetteer(DATA_DIR / 'gazetteer_lucknow.csv', extra=out)
    assert gaz.places['lgd_900101'].lgd_code == '900101'                  # not "900101.0"
    m, _ = gaz.resolve('टेस्टगंज खुर्द गाँव में हैंडपंप खराब है')
    assert m.name.startswith('Testganj Khurd') and m.area_type == 'rural'
    m, _ = gaz.resolve('Testgang Khurd gaon mein handpump kharab hai')    # imported villages match only exactly
    assert not (m.name or '').startswith('Testganj')
