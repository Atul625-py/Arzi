from arzi.pii import mask, verhoeff_check_digit, verhoeff_valid
from arzi.text import compile_phrase, detect_language, find_phrase, fold_token, tokenize


def test_folding_makes_spelling_variants_equal():
    assert fold_token('paani') == fold_token('pani')
    assert fold_token('बुज़ुर्ग') == fold_token('बुजुर्ग')
    assert fold_token('खण्ड') == fold_token('खंड')
    assert fold_token('nahin') == fold_token('nahi')


def test_token_matching_does_not_match_inside_words():
    # 'आग' (fire) must not fire on 'आगे' (ahead)
    assert find_phrase(tokenize('कृपया आगे की कार्यवाही करें'), compile_phrase('आग')) is None
    assert find_phrase(tokenize('घर में आग लगी है'), compile_phrase('आग')) is not None


def test_prefix_and_gaps():
    toks = tokenize('Sadak par bijli ka taar gira hua hai')
    assert find_phrase(toks, compile_phrase('taar gir*')) is not None
    assert find_phrase(tokenize('paani nahi aa raha'), compile_phrase('nahi aa*')) is not None


def test_language_detection():
    assert detect_language('गोमती नगर में पानी नहीं आ रहा है') == 'hi'
    assert detect_language('Gomti Nagar mein paani nahi aa raha hai') == 'hi-Latn'
    assert detect_language('No water in our lane since Monday') == 'en'


def test_verhoeff():
    body = '23456789012'
    num = body + verhoeff_check_digit(body)
    assert verhoeff_valid(num)
    assert not verhoeff_valid(body + str((int(verhoeff_check_digit(body)) + 1) % 10))


def test_masking_aadhaar_phone_email_name():
    body = '23456789012'
    aad = body + verhoeff_check_digit(body)
    text = f'आधार {aad[:4]} {aad[4:8]} {aad[8:]}, मो. ९८७६५ ४३२१०, email ram@example.com, मीटर 123456789012. प्रार्थी: रामकिशोर पुत्र हरि'
    r = mask(text)
    assert '[AADHAAR_1]' in r.text and '[PHONE_1]' in r.text and '[EMAIL_1]' in r.text and '[NAME_1]' in r.text
    assert '123456789012' in r.text          # not a valid Aadhaar: a meter number stays visible
    assert 'रामकिशोर' not in r.text and '९८७६५' not in r.text
    assert {i['type'] for i in r.items} == {'AADHAAR', 'PHONE', 'EMAIL', 'NAME'}
    assert all('value' not in p for p in r.public_items())


def test_phone_formats():
    r = mask('Call +91-98765-43210 or 07905123456 or 9876543210')
    assert r.text.count('[PHONE_') == 3
