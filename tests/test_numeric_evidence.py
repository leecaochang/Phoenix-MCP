"""Source percentage evidence cannot infer values or authorize an action."""
from unittest.mock import patch

import pytest

from custom_components.phoenix_mcp.const import MAX_SEARCH_QUERY_LEN
from custom_components.phoenix_mcp.routing.command_routing import routing_language
from custom_components.phoenix_mcp.routing.numeric_evidence import (
    compare_percentage, has_percentage_unit, has_spelled_number, read_explicit_percentage, read_explicit_scalar,
)


@pytest.mark.parametrize('language,text', [('en', 'two'), ('de', 'zwei'), ('es', 'dos'),
    ('fr', 'deux'), ('it', 'due'), ('nl', 'twee'), ('pl', 'dwa'), ('ru', 'два'), ('zh-CN', '二')])
def test_clarification_cardinals_reuse_ha_number_spellings(language, text):
    from custom_components.phoenix_mcp.routing.numeric_evidence import read_choice_number
    assert read_choice_number(text, language, 5) == 2


@pytest.mark.parametrize('language,text,spelled', [
    ('en', 'set it to forty', True), ('fr', 'Mets la lampe à quarante', True), ('zh-CN', '把灯调到五十', True),
    ('pt', 'Coloque a lâmpada em cinquenta', True), ('tr', 'Lambayı elli yap', True),
    ('en', 'turn on a lamp', False), ('en', 'turn on one lamp', False), ('de', 'Schalte eine Lampe ein', False),
    ('fr', 'Allume une lampe', False), ('es', 'Enciende una luz', False), ('sv', 'Tänd en lampa', False),
    ('nl', 'Zet een lamp aan', False), ('zh-CN', '打开一下灯', False), ('en', 'set it to 40', False),
    ('xx', 'set it to forty', False),
])
def test_a_spelled_number_other_than_one_is_found_in_its_language(language, text, spelled):
    from custom_components.phoenix_mcp.routing.numeric_evidence import has_spelled_number
    assert has_spelled_number(text, language) is spelled


@pytest.mark.parametrize('text', ['two and three', '-2', '0', '6', 'second', '2.5', 'pick 2', '٢'])
def test_clarification_requires_a_whole_bounded_cardinal(text):
    from custom_components.phoenix_mcp.routing.numeric_evidence import read_choice_number
    assert read_choice_number(text, 'en', 5) is None


@pytest.mark.parametrize('value', range(101))
def test_exact_ascii_percentage_range(value):
    assert read_explicit_percentage(f'Please adjust the device to {value}%.', 'en') == value


@pytest.mark.parametrize('spelling,value', [
    ('zero', 0), ('one', 1), ('eleven', 11), ('twenty', 20), ('thirty-seven', 37),
    ('THIRTY SEVEN', 37), ('forty-two', 42), ('fifty five', 55), ('ninety-nine', 99), ('one hundred', 100),
])
@pytest.mark.parametrize('unit', ['percent', 'per cent', '%'])
def test_ha_number_spellings_and_explicit_units(spelling, value, unit):
    assert read_explicit_percentage(f'I would like the device at {spelling} {unit} now.', 'en') == value


@pytest.mark.parametrize('number', [
    '-37', '- 37', '+37', '+ 37', '\u221237', '.37', '37.5', '37,5', '3/7', '37/100', '37-55',
    '1e2', '137', '101', '037', 'thirty-seven point five', 'negative thirty seven',
    'minus thirty-seven', 'one hundred thirty-seven', 'one hundred and thirty seven',
    'one thousand thirty seven', 'two hundred', 'thirty seven and a half', 'half', 'a quarter',
    'thirty-seven-', 'thirty--seven', '37-0', 'thirty 7', '３７', '³⁷',
])
def test_no_suffix_extraction_rounding_sign_removal_or_conversion(number):
    assert read_explicit_percentage(f'Set the device to {number} percent.', 'en') is None


@pytest.mark.parametrize('sentence', [
    'Set the device to 37 percent instead of 73 percent.',
    'Set the device to 73 percent instead of 37 percent.',
    'Set the device to 37 percent, not 73.',
    'Set the device to thirty-seven percent, not seventy-three.',
    'Set the device to 37 or 55 percent.',
    'Set the device to 37 percent and another device to 55 percent.',
    'Set device 2 to 37 percent.',
    'Set Bedroom One lamp to 37 percent.',
    'At 8:30, set the device to 37 percent.',
    'Set light.office_2 to 37 percent.',
    'Set the device to 37 decibels.',
    'Set the device to 37.',
    'Set the device to half.',
    'Set the device to 37 percentages.',
    'Set the device to 37 percentish.',
])
def test_multiple_numbers_and_unsupported_notation_stay_unverified(sentence):
    assert read_explicit_percentage(sentence, 'en') is None


@pytest.mark.parametrize('sentence', [
    'Do not set the device to 37 percent.',
    'Tomorrow set the device to 37 percent.',
    'Translate "set the device to 37 percent".',
    'Increase the device by 37 percent.',
    'Can the device support 37 percent?',
])
def test_value_evidence_is_explicitly_not_command_or_target_validation(sentence):
    assert read_explicit_percentage(sentence, 'en') == 37


@pytest.mark.parametrize('language', ['zh', 'zh-Hans', 'es', 'en-US', '', None])
def test_no_unevaluated_language_assumption(language):
    assert read_explicit_percentage('Set the device to 37 percent.', language) is None


def test_input_budget_and_missing_number_dependency_fail_closed():
    assert read_explicit_percentage('x' * MAX_SEARCH_QUERY_LEN + '37%', 'en') is None
    with patch('custom_components.phoenix_mcp.routing.numeric_evidence._number_words', side_effect=ImportError):
        assert read_explicit_percentage('Set the device to 37 percent.', 'en') is None


def test_diagnostic_distinguishes_disagreement_from_missing_evidence():
    assert compare_percentage(37, 37) == {'status': 'match', 'source_value': 37}
    assert compare_percentage(37, 5) == {'status': 'mismatch', 'source_value': 37}
    assert compare_percentage(None, 37) == {'status': 'unverified'}


@pytest.mark.parametrize('language', ['es', 'zh-CN'])
@pytest.mark.parametrize('value', range(101))
def test_new_languages_verify_digits_and_ha_spelled_values(language, value):
    from unicode_rbnf import RbnfEngine
    engine = RbnfEngine.for_language('es' if language == 'es' else 'zh')
    spelling = engine.format_number(value).text_by_ruleset[
        'spellout-numbering' if language == 'es' else 'spellout-cardinal']
    for number in (str(value), spelling):
        sentence = f'Pon el brillo al {number} por ciento.' if language == 'es' else f'把亮度设为百分之{number}。'
        assert read_explicit_percentage(sentence, language) == value


@pytest.mark.parametrize('language,sentence,value', [
    ('es', 'Quiero la lámpara al treinta y siete por ciento ahora.', 37),
    ('es', 'Pon el brillo al diecise\u0301is por ciento.', 16),
    ('es', 'Pon el brillo al 37%.', 37),
    ('zh-CN', '请设为三十七%。', 37),
    ('zh-CN', '请设为百分之37。', 37),
    ('zh-CN', '请设为百分之三十七.', 37),
    ('zh-CN', '请设为37％。', 37),
    ('es', 'No pongas la lámpara al 37 por ciento.', 37),
    ('zh-CN', '不要把亮度设为百分之三十七。', 37),
])
def test_multilingual_value_evidence_does_not_decide_intent(language, sentence, value):
    from custom_components.phoenix_mcp.routing.numeric_evidence import has_percentage_unit
    assert has_percentage_unit(sentence)
    assert read_explicit_percentage(sentence, language) == value


@pytest.mark.parametrize('number', ['-37', '+37', '37,5', '37.5', '37/100', '137', '037',
    'menos treinta y siete', 'treinta y siete y medio', 'ciento treinta y siete', 'mil treinta y siete',
    'treinta-siete', 'treinta 7', '３７'])
def test_spanish_rejects_signs_fractions_mixed_and_suffix_numbers(number):
    assert read_explicit_percentage(f'Pon el brillo al {number} por ciento.', 'es') is None


@pytest.mark.parametrize('number', ['负三十七', '正三十七', '-37', '+37', '37.5', '37,5',
    '三十七点五', '三十七多', '三十七成', '一百三十七', '千三十七', '三十七分之一', '三十7',
    '三十七或五十五', '３７', '037', '半', '三十七万'])
def test_chinese_rejects_signs_fractions_mixed_and_suffix_numbers(number):
    assert read_explicit_percentage(f'把亮度设为百分之{number}。', 'zh-CN') is None


@pytest.mark.parametrize('language,sentence', [
    ('es', 'Pon lámpara 2 al 37 por ciento.'),
    ('es', 'Pon el brillo al 37 por ciento, no 73.'),
    ('es', 'Pon el brillo al 37 por ciento y medio.'),
    ('es', 'Pon el brillo al 37 o 55 por ciento.'),
    ('zh-CN', '把二号灯设为百分之三十七。'),
    ('zh-CN', '把亮度设为百分之三十七而不是七十三。'),
    ('zh-CN', '把亮度设为百分之三十七或百分之五十五。'),
    ('zh-CN', '把亮度设为37%多一点。'),
    ('zh-CN', '八点把亮度设为百分之三十七。'),
    ('zh-CN', '把亮度设为负百分之三十七。'),
])
def test_other_numeric_evidence_is_never_discarded_in_new_languages(language, sentence):
    assert read_explicit_percentage(sentence, language) is None


@pytest.mark.parametrize('sentence,language,expected', [
    ('set value to -2.5 dB', 'en', -2.5), ('set value to 21.5', 'en', 21.5),
    ('Wert auf 21,5 setzen', 'de', 21.5), ('设置为37', 'zh-CN', 37),
    ('set it to 1,000', 'en', None), ('set it to 1.000', 'de', None),
    ('turn on lamp2', 'en', None), ('set helper2 to 37', 'en', None),
    ('set time to 12:30', 'en', None), ('set date to 2026-10-01', 'en', None),
    ('set value to 1e3', 'en', None), ('set value to 1/2', 'en', None),
    ('set value to 2 or 3', 'en', None), ('set value to １２', 'en', None),
])
def test_scalar_evidence_preserves_values_and_rejects_dates_and_ambiguity(sentence, language, expected):
    from custom_components.phoenix_mcp.routing.numeric_evidence import read_explicit_scalar
    assert read_explicit_scalar(sentence, language) == expected


@pytest.mark.parametrize('sentence,unit,expected', [
    ('set temperature to 21.5 °F', '°C', False), ('set temperature to 21.5 °C', '°C', True),
    ('set it to 21.5 percent', '°C', True),  # Words still require the model's semantic review.
    ('set it to 21.5%', '°C', False), ('set it to 3500K', 'K', True),
    ('set it to 3500 kelvin', '°C', False), ('set it to 55 percent', '%', True),
    ('设为21.5℃', '°C', True), ('设为21.5℉', '°C', False),
])
def test_explicit_unit_markers_never_convert_values(sentence, unit, expected):
    from custom_components.phoenix_mcp.routing.numeric_evidence import explicit_unit_matches
    assert explicit_unit_matches(sentence, unit) is expected


@pytest.mark.parametrize('language,sentence', [
    ('de', 'Stelle die Lampe auf siebenunddreißig Prozent.'),
    ('fr', 'Mets la lampe à trente-sept pour cent.'),
    ('it', 'Imposta la lampada al trentasette per cento.'),
    ('ja', '明るさを三十七パーセントにして。'),
    ('ko', '밝기를 삼십칠 퍼센트로 설정해 줘.'),
    ('nl', 'Zet de lamp op zevenendertig procent.'),
    ('pl', 'Ustaw lampę na trzydzieści siedem procent.'),
    ('ru', 'Установи яркость на тридцать семь процентов.'),
    ('zh-TW', '請設為百分之三十七。'),
    ('sv', 'Ställ lampan på trettiosju procent.'),
    ('da', 'Sæt lampen til syvogtredive procent.'),
    ('nb', 'Sett lampen til trettisju prosent.'),
    ('fi', 'Aseta lamppu kolmekymmentäseitsemän prosenttia.'),
])
def test_remaining_ui_languages_read_native_number_words(language, sentence):
    assert read_explicit_percentage(sentence, language) == 37


@pytest.mark.parametrize('language,number,unit', [
    ('de', 'minus siebenunddreißig', 'Prozent'), ('de', 'hundert siebenunddreißig', 'Prozent'),
    ('fr', 'moins trente-sept', 'pour cent'), ('fr', 'trente-sept et demi', 'pour cent'),
    ('it', 'meno trentasette', 'per cento'), ('nl', 'min zevenendertig', 'procent'),
    ('pl', 'minus trzydzieści siedem', 'procent'), ('ru', 'минус тридцать семь', 'процентов'),
    ('ja', '三十七点五', 'パーセント'), ('ko', '마이너스 삼십칠', '퍼센트'),
    ('sv', 'minus trettiosju', 'procent'), ('sv', 'trettiosju och en halv', 'procent'),
    ('da', 'minus syvogtredive', 'procent'), ('da', 'syvogtredive og en halv', 'procent'),
    ('nb', 'minus trettisju', 'prosent'), ('nb', 'trettisju og en halv', 'prosent'),
    ('fi', 'miinus kolmekymmentäseitsemän', 'prosenttia'),
    ('fi', 'kolmekymmentäseitsemän ja puoli', 'prosenttia'),
])
def test_added_language_signs_and_fractions_never_become_positive_integers(language, number, unit):
    assert read_explicit_percentage(f'{number} {unit}', language) is None


@pytest.mark.parametrize('sentence', [
    # Assist's own Finnish grammar marks the percent noun with each of these
    # cases, depending on the setting verb. Without the unit the value has no
    # evidence and an otherwise ordinary command is refused.
    'Aseta lamppu 37 prosenttiin.',
    'Aseta lamppu 37 prosentiksi.',
    'Aseta lamppu 37 prosentille.',
    'Aseta lamppu kolmekymmentäseitsemän prosentiksi.',
    'Aseta lamppu kolmekymmentäseitsemän prosentille.',
])
def test_finnish_percent_cases_used_by_assist_are_recognized(sentence):
    assert read_explicit_percentage(sentence, 'fi') == 37


@pytest.mark.parametrize('language,sentence,expected', [
    # RBNF spells 101 as "one hundred and one" and Danish/Norwegian as
    # "et hundrede og en", so the conjunction is a number word to the reader.
    # On its own it is not a competing number, and treating it as one would
    # refuse an ordinary single-value Danish or Norwegian command.
    ('da', 'Sæt lampen på 50 procent og sluk den.', 50),
    ('nb', 'Sett lampen på 50 prosent og slå den av.', 50),
    ('sv', 'Ställ lampan på 50 procent och stäng av den.', 50),
    ('fi', 'Aseta valo 50 prosenttia ja sulje verho.', 50),
    ('en', 'set it to 37 percent and turn it off', 37),
    # A real competing number, sign or fraction after the conjunction still refuses.
    ('da', 'Sæt lampen på 50 procent og 60 procent.', None),
    ('nb', 'Senk til 37 prosent klokka 22.', None),
    ('da', 'syvogtredive og en halv procent', None),
])
def test_conjunction_is_not_a_competing_number(language, sentence, expected):
    assert read_explicit_percentage(sentence, language) == expected


@pytest.mark.parametrize('sentence,percentage,scalar', [
    # "et" joins parts of a spelled French number and of an ordinary sentence.
    ('règle la lampe du salon et de la cuisine à 50 %', 50, 50),
    ('mets la lampe à cinquante et un pour cent et ferme le volet', 51, None),
    ('mets la lampe à 20 et 50 %', None, None),
    ('mets la lampe à vingt et cinquante pour cent', None, None),
])
def test_french_conjunction_is_not_a_competing_number(sentence, percentage, scalar):
    assert read_explicit_percentage(sentence, 'fr') == percentage
    assert read_explicit_scalar(sentence, 'fr') == scalar


@pytest.mark.parametrize('language,sentence,expected', [
    ('da', 'sæt lampen til 50 procents', 50),
    ('zh-TW', '亮度調到 50 趴', 50), ('zh-TW', '亮度調到五十趴', 50),
    # The spoken sign follows the number, is Taiwanese only, and two signs are no evidence.
    ('zh-TW', '趴 50', None), ('zh-CN', '亮度调到 50 趴', None), ('zh-TW', '百分之50趴', None),
])
def test_percent_forms_home_assistant_s_sentences_accept(language, sentence, expected):
    assert read_explicit_percentage(sentence, language) == expected


@pytest.mark.parametrize('tag', ['no', 'no-NO', 'no_NO', 'nb', 'nb-NO'])
def test_norwegian_tags_route_as_bokmal(tag):
    assert routing_language(tag, preview=True) == 'nb'
    assert routing_language(tag, enabled=['nb']) == 'nb'
    assert routing_language(tag, enabled=['en']) is None


def test_nynorsk_is_not_routed_as_bokmal():
    assert routing_language('nn', preview=True) is None


def test_all_assist_languages_can_read_literal_percent_symbols():
    from custom_components.phoenix_mcp.routing.routing_tables import COMMAND_ROUTING_LANGUAGES
    for language in set(COMMAND_ROUTING_LANGUAGES.values()):
        assert read_explicit_percentage('37%', language) == 37, language
        assert read_explicit_percentage('137%', language) is None, language
        assert read_explicit_percentage('-37%', language) is None, language
        assert read_explicit_percentage('37% 55%', language) is None, language


def test_phoenix_ui_languages_require_routing_and_number_evidence_support():
    import re
    from pathlib import Path
    from custom_components.phoenix_mcp.routing.command_routing import routing_language
    from custom_components.phoenix_mcp.routing.routing_tables import (
        DECISION_PERCENTAGE_EVIDENCE_LANGUAGES, DECISION_PERCENTAGE_LANGUAGE_UNITS,
    )
    from custom_components.phoenix_mcp.routing.numeric_evidence import _number_words
    source = (Path(__file__).parents[1] / 'frontend_src/i18n/index.ts').read_text()
    languages = re.findall(r'\{ code: "([^"]+)", endonym:', source)
    assert languages
    for code in languages:
        language = routing_language(code, preview=True)
        assert language in DECISION_PERCENTAGE_EVIDENCE_LANGUAGES, code
        assert language in DECISION_PERCENTAGE_LANGUAGE_UNITS, code
        values, _ = _number_words(language)
        assert any(value == 37 and not spelling.isdigit()
                   for spelling, value in values.items()), code


@pytest.mark.parametrize('language,sentence', [
    ('en', 'set it to minus 37 percent'), ('en', 'set it to 37 percent and a half'),
    ('en', 'set it to 37 or fifty percent'), ('es', 'ponlo al menos 37 por ciento'),
    ('de', 'auf minus 37 Prozent'), ('ru', 'минус 37 процентов'),
    ('fr', 'moins 37 pour cent'), ('it', 'meno 37 per cento'),
    ('nl', 'min 37 procent'), ('pl', 'minus 37 procent'),
    ('zh-CN', '负百分之37'), ('zh-TW', '負百分之37'),
    ('ja', 'マイナス37パーセント'), ('ko', '마이너스 37 퍼센트'),
    ('en', 'set it to - 37%'),
])
def test_scalar_fallback_never_discards_refused_spelled_numeric_evidence(language, sentence):
    from custom_components.phoenix_mcp.routing.numeric_evidence import read_explicit_scalar
    assert read_explicit_scalar(sentence, language) is None


@pytest.mark.parametrize("minus", ["‐", "‒", "–", "—", "―", "﹣", "－", "⁻"])
@pytest.mark.parametrize("spaced", [False, True])
def test_a_minus_look_alike_is_no_evidence_rather_than_a_positive_number(minus, spaced):
    """Dropping the sign would turn -18 into 18; reading it would be a guess."""
    sign = f"{minus} " if spaced else minus
    assert read_explicit_scalar(f"set the freezer offset to {sign}18", "en") is None
    assert read_explicit_percentage(f"set the light to {sign}50 percent", "en") is None


def test_the_two_minus_signs_still_read_as_negative():
    assert read_explicit_scalar("set the freezer offset to -18", "en") == -18
    assert read_explicit_scalar("set the freezer offset to −18", "en") == -18


@pytest.mark.parametrize('language,sentence,value', [
    ('ja', '照明を50%にして', 50), ('ja', '明るさを50パーセントにして', 50), ('ja', '照明を五十パーセントにして', 50),
    ('ja', '照明を５０％にして', 50), ('ja', 'リビングの照明を５０パーセントでつけて。', 50),
    ('ko', '밝기를 50%로 해 줘', 50), ('ko', '밝기를 50퍼센트로 해 줘', 50), ('ko', '밝기를 오십퍼센트로 해 줘', 50),
    ('ko', '거실 조명을 오십프로로 켜 줘.', 50), ('ko', '밝기를 50프로까지 올려 줘', 50),
    # A sign, a fraction, a second number or a number over 100 stays unread.
    ('ja', '照明を-50%にして', None), ('ja', '照明を－５０％にして', None), ('ja', '照明を５０．５％にして', None),
    ('ja', '照明を50%か60%にして', None), ('ja', '照明２を５０％にして', None), ('ja', '照明を150%にして', None),
    ('ko', '밝기를 마이너스 오십퍼센트로', None), ('ko', '밝기를 50.5퍼센트로', None), ('ko', '조명2를 50퍼센트로', None),
    ('ko', '밝기를 백오십퍼센트로', None),
])
def test_japanese_and_korean_percentages_are_read_as_they_are_written(language, sentence, value):
    assert read_explicit_percentage(sentence, language) == value


@pytest.mark.parametrize('language,sentence,seen', [
    ('ko', '거실 조명을 오십퍼센트로 켜 줘.', True), ('ko', '거실 조명을 오십으로 켜 줘.', True),
    ('ko', '거실 조명을 백오십퍼센트로 켜 줘.', True), ('ja', 'リビングの照明を５０パーセントでつけて。', True),
    ('ja', 'リビングの照明を５０でつけて。', True), ('zh-CN', '把客厅灯开到５０。', True),
    ('zh-CN', '把客厅灯开到一百。', True), ('en', 'turn on the lamp at one hundred', True),
    ('ar', 'اضبط الضوء على ٥٠', True),
    # Words that only start or end like a number or a unit.
    ('ko', '프로젝터 켜 줘.', False), ('ko', '거실 조명을 켜 줘.', False), ('ko', '백색 조명 켜 줘.', False),
    ('ja', 'リビングの照明をつけて。', False), ('zh-CN', '打开客厅的百叶窗。', False), ('zh-TW', '打開客廳的百葉窗。', False),
])
def test_a_spoken_level_is_seen_even_where_it_cannot_be_read(language, sentence, seen):
    """What the joint request asks before a plain on or off answer may stand."""
    assert seen is (read_explicit_percentage(sentence, language) is not None or read_explicit_scalar(sentence, language) is not None
                    or has_percentage_unit(sentence) or has_spelled_number(sentence, language))


@pytest.mark.parametrize('language,sentence,value', [
    ('en', 'set the lamp to a hundred percent', 100), ('en', 'set the lamp to two hundred percent', None),
    ('en', 'set a lamp to 50 percent', 50),
    ('de', 'Stell die Lampe auf hundert Prozent', 100), ('de', 'Stell die Lampe auf zweihundert Prozent', None),
    ('de-CH', 'Stell die Lampe auf dreissig Prozent', 30),
    ('es', 'Pon la lámpara al veintitres por ciento', 23), ('es', 'Pon la lámpara al menos veintitres por ciento', None),
    ('fr', 'Mets la lampe à quatre-vingt pour cent', 80), ('fr', 'Mets la lampe à moins quatre-vingt pour cent', None),
    ('it', 'Metti la lampada al trentatre per cento', 33), ('it', 'Metti la lampada al trentatre virgola due per cento', None),
    ('nl', 'Zet de lamp op drieentwintig procent', 23), ('nl', 'Zet de lamp op min drieentwintig procent', None),
    ('sv', 'Ställ lampan på hundra procent', 100), ('sv', 'Ställ lampan på ett hundra procent', 100),
    ('sv', 'Ställ lampan på två hundra procent', None),
    ('da', 'Sæt lampen til et hundrede procent', 100), ('da', 'Sæt lampen til to hundrede procent', None),
    ('nb', 'Sett lampen til ett hundre prosent', 100), ('nb', 'Sett lampen til tjuesyv prosent', 27),
    ('nb', 'Sett lampen til tredve prosent', 30), ('nb', 'Sett lampen til minus syv prosent', None),
    # Neither the Norwegian article nor the counted-one word may read as a second number.
    ('nb', 'Sett et lys til 50 prosent', 50), ('nb', 'Sett en lampe til 50 prosent', 50),
    ('ja', '照明をゼロパーセントにして', 0), ('ko', '밝기를 삼십 오 퍼센트로 해 줘', 35), ('ko', '밝기를 삼십 오 점 오 퍼센트로 해 줘', None),
    ('zh-CN', '把亮度调到百分之百', 100), ('zh-CN', '把亮度调到百分之二百', None),
    ('zh-CN', '把百叶窗开到50%', 50), ('zh-TW', '把百葉窗開到五十趴', 50), ('zh-CN', '把百叶窗开到百分之百五', None),
])
def test_everyday_number_words_are_read_and_still_refused_beside_another_number(language, sentence, value):
    assert read_explicit_percentage(sentence, language) == value


@pytest.mark.parametrize('language,answer,value', [
    ('nl', 'één', 1), ('nb', 'en', 1), ('nb', 'et', 1), ('ja', '2番', 2), ('ja', '２', 2), ('ja', '二番目', 2), ('ja', '2つ目', 2),
    ('ko', '2번', 2), ('ko', '두 번째', 2), ('ko', '첫 번째', 1), ('zh-CN', '2号', 2), ('zh-CN', '第二个', 2), ('zh-TW', '2號', 2),
    # A counter inside a command or a number past the list selects nothing.
    ('ja', '2番の照明', None), ('ko', '2번 조명', None), ('zh-CN', '二号灯', None), ('nb', 'en lampe', None), ('ja', '7番', None),
    ('zh-CN', '第', None), ('ko', '번', None),
])
def test_a_numbered_choice_may_be_given_with_its_everyday_counter(language, answer, value):
    from custom_components.phoenix_mcp.routing.numeric_evidence import read_choice_number
    assert read_choice_number(answer, language, 5) == value


def test_everyday_spellings_never_change_the_value_of_another_spelling():
    """A variant joins a spelling to its own value only, and brings no article into the number words."""
    from custom_components.phoenix_mcp.routing.numeric_evidence import _number_words
    from custom_components.phoenix_mcp.routing.routing_tables import DECISION_NUMBER_WORD_VARIANTS
    for language in DECISION_NUMBER_WORD_VARIANTS:
        values, words = _number_words(language)
        with patch.dict('custom_components.phoenix_mcp.routing.numeric_evidence.__dict__', {'DECISION_NUMBER_WORD_VARIANTS': {}}):
            plain, plain_words = _number_words.__wrapped__(language)
        assert plain == {spelling: values[spelling] for spelling in plain} and len(values) > len(plain), language
        assert not (words - plain_words) & {'a', 'an', 'et', 'en'}, language
