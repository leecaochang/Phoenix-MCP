"""Compare model percentages with bounded source text, without interpreting commands."""
from __future__ import annotations

from functools import lru_cache
import re
import unicodedata

from ..const import MAX_SEARCH_QUERY_LEN
from .routing_tables import (
    DECISION_PERCENTAGE_EVIDENCE_LANGUAGES, DECISION_PERCENTAGE_EVIDENCE_MODIFIERS,
    DECISION_PERCENTAGE_EVIDENCE_CONNECTORS, DECISION_PERCENTAGE_UNITS,
    DECISION_PERCENTAGE_LANGUAGE_UNITS, DECISION_PERCENTAGE_HYPHEN_LANGUAGES,
    DECISION_NUMBER_LANGUAGE_ALIASES, DECISION_NUMBER_WORD_VARIANTS,
    DECISION_CHOICE_COUNTERS, DECISION_CHOICE_ONE_WORDS,
)
from ..entity_commands import finite_number

_TOKENS = re.compile(r"\w+|[^\w\s]", re.UNICODE)
# Characters people and input methods type as a minus sign besides "-" and U+2212 (dashes,
# small, full-width, superscript and subscript minus). Read as a sign they would need a
# guess, and dropped they would turn -18 into 18, so a number they touch is no evidence.
_MINUS_LOOKALIKES = frozenset("\u2010\u2011\u2012\u2013\u2014\u2015\u2043\u207b\u208b\ufe58\ufe63\uff0d")


# Japanese and Korean write particles and unit words against the number: "明るさを50パーセントにして",
# "밝기를 오십퍼센트로". 프로 also starts other words (프로젝터), so glued it needs a number before it.
_KANA_HANGUL = "\u3040-\u30ff\uac00-\ud7a3"
_KOREAN_NUMERALS = "영공일이삼사오육칠팔구십백"
_GLUED_NUMBER_WORDS = (
    (re.compile("パーセント|퍼센트|ゼロ(?=パーセント|[%％にで])"), r" \g<0> "),
    (re.compile(rf"(?<=[\s\d{_KOREAN_NUMERALS}])프로(?=(?:로|까지|정도|쯤|만|에)?(?!\w))"), " 프로 "),
    (re.compile(rf"(?<!\w)[{_KOREAN_NUMERALS}]*[십백][{_KOREAN_NUMERALS}]*(?=(?:으로|로|까지|정도|쯤|에)(?!\w))"), r"\g<0> "),
    (re.compile(rf"(?<=\d)(?=[{_KANA_HANGUL}])|(?<=[{_KANA_HANGUL}])(?=\d)"), " "),
)
_FULL_WIDTH_DIGITS = {0xff10 + digit: str(digit) for digit in range(10)}


def _tokens(sentence: str) -> list[str]:
    """Separate Han characters and glued Japanese and Korean numbers, keeping signs and non-ASCII digits."""
    text = unicodedata.normalize('NFC', sentence)
    for pattern, replacement in _GLUED_NUMBER_WORDS:
        text = pattern.sub(replacement, text)
    # Han has no word separators. Keep Latin words intact for HA number spellings.
    spaced = "".join(f" {char} " if '\u3400' <= char <= '\u9fff' else char for char in text)
    return [match.group().lower() for match in _TOKENS.finditer(spaced)]


def _digit_text(sentence: str, language: str) -> str:
    """The sentence with the digits a Japanese keyboard types, and without the 100 in the Chinese word for blinds."""
    if language == 'ja':
        return sentence.translate(_FULL_WIDTH_DIGITS)
    return re.sub('百(?=[叶葉])', '', sentence) if language.startswith('zh') else sentence


def _units(tokens: list[str], language: str | None = None) -> list[tuple[int, int]]:
    phrases = (DECISION_PERCENTAGE_LANGUAGE_UNITS.get(language, ()) if language else
               tuple(phrase for phrases in DECISION_PERCENTAGE_LANGUAGE_UNITS.values() for phrase in phrases))
    units = set(DECISION_PERCENTAGE_UNITS if language is None else (("%",), ("％",)))
    units.update(tuple(_tokens(phrase)) for phrase in phrases)
    return [(index, index + len(unit)) for index in range(len(tokens))
            for unit in units if tuple(tokens[index:index + len(unit)]) == unit]


def has_percentage_unit(sentence: str) -> bool:
    """Detect percentage notation without treating it as an action or valid value."""
    return bool(_units(_tokens(sentence)))


@lru_cache(maxsize=64)
def _number_words(language: str) -> tuple[dict[str, int], frozenset[str]]:
    """Use the number spelling dependency already used by HA's Hassil recognizer."""
    # Local: ships with an optional component, not with this integration.
    from unicode_rbnf import RbnfEngine

    values = {str(value): value for value in range(101)}
    try:
        engine = RbnfEngine.for_language(DECISION_NUMBER_LANGUAGE_ALIASES.get(language, language))
    except ValueError:
        # Some installed Assist languages lack RBNF rules; literal digits remain usable.
        return values, frozenset()

    def spellings(value: int | float) -> list[str]:
        try:
            formatted = engine.format_number(value).text_by_ruleset
        except (ValueError, ArithmeticError, IndexError):
            return []
        return [text for key, text in formatted.items()
                if (key == 'spellout-numbering' or key.startswith('spellout-cardinal'))
                and not any(kind in key for kind in ('financial', 'calendar', 'ordinal', 'year'))]

    for value in range(101):
        for spelling in spellings(value):
            normalized = " ".join(_tokens(spelling.replace('-', ' ')))
            if normalized in values and values[normalized] != value:
                raise ValueError("Conflicting number spellings")
            values[normalized] = value
    for pattern, replacement in DECISION_NUMBER_WORD_VARIANTS.get(language, ()):
        for spelling, value in list(values.items()):
            values.setdefault(re.sub(pattern, replacement, spelling), value)
    words = {word for spelling in values for word in spelling.split() if word.isalpha()}
    # Generated negative, decimal and magnitude words block suffix extraction.
    for probe in (-1, -37, 0.5, 37.5, 101, 137, 200, 1000, 1000000):
        for spelling in spellings(probe):
            words.update(word for word in _tokens(spelling.replace('-', ' ')) if word.isalpha())
    return values, frozenset(words)


def read_explicit_percentage(sentence: str, language: str) -> int | None:
    """Read one whole percentage; ambiguity or unsupported notation has no evidence.

    It never decides command, negation or owning device, and never authorizes execution. Run in the
    recognition executor: loading number spelling rules can perform I/O.
    """
    if (language not in DECISION_PERCENTAGE_EVIDENCE_LANGUAGES or not isinstance(sentence, str)
            or not sentence or len(sentence) > MAX_SEARCH_QUERY_LEN):
        return None
    try:
        values, words = _number_words(language)
    except (ImportError, LookupError, ValueError):
        return None
    tokens = _tokens(_digit_text(sentence, language))
    units = _units(tokens, language)
    if len(units) != 1:
        return None
    unit_start, unit_end = units[0]
    unit = tuple(tokens[unit_start:unit_end])
    prefix = unit == ('百', '分', '之')
    if prefix and language not in ('zh-CN', 'zh-TW', 'zh-HK'):
        return None
    connectors = DECISION_PERCENTAGE_EVIDENCE_CONNECTORS.get(language, frozenset())
    # A connector joins the parts of a spelled number ("one hundred and one",
    # Danish "et hundrede og en"), so RBNF lists it among the number words. On
    # its own it is never a competing number, and Danish/Norwegian "og" is too
    # common to refuse an ordinary single command such as "sæt lampen på 50
    # procent og sluk den"; the number words it joined are still checked.
    numeric_words = (words | DECISION_PERCENTAGE_EVIDENCE_MODIFIERS.get(language, frozenset())) - connectors
    separators = connectors | {'-', '+', '.', '/', '\u2212'} | _MINUS_LOOKALIKES
    if language != 'en':
        separators = separators | {','}

    def number_part(token: str) -> bool:
        return token in numeric_words | separators or any(char.isnumeric() for char in token)

    if prefix:
        start = end = unit_end
        while end < len(tokens) and number_part(tokens[end]):
            end += 1
        # A sentence-ending ASCII period is punctuation, unlike a decimal point.
        if end == len(tokens) and tokens[end - 1:end] == ['.']:
            end -= 1
    else:
        start = end = unit_start
        while start and number_part(tokens[start - 1]):
            start -= 1
    number = tokens[start:end]
    if not number:
        return None
    # Hyphens are English spelling separators only, never signs or ranges.
    for index, token in enumerate(number):
        if token == '-' and (language not in DECISION_PERCENTAGE_HYPHEN_LANGUAGES or index == 0 or index == len(number) - 1
                             or number[index - 1] not in words or number[index + 1] not in words):
            return None
    value = values.get(' '.join(token for token in number if token != '-'))
    if value is None:
        return None
    # Do not guess whether another number is a competing setting, time or device name.
    if any(token in numeric_words or any(char.isnumeric() for char in token)
           for index, token in enumerate(tokens)
           if not start <= index < end and not unit_start <= index < unit_end):
        return None
    return value


@lru_cache(maxsize=64)
def _spelled_cardinals(language: str) -> frozenset[str]:
    """One-word spellings of 0 to 100 except one, which is also an article or particle ("a", "ein")."""
    values, _ = _number_words(language)
    return frozenset(spelling for spelling, value in values.items()
                     if value != 1 and " " not in spelling and not spelling.isdigit())


def has_spelled_number(sentence: str, language: str) -> bool:
    """Whether the sentence holds a number other than one as a whole word, or in digits no reader takes.

    Run in the recognition executor: loading number spelling rules can perform I/O.
    """
    if not isinstance(sentence, str) or not sentence or len(sentence) > MAX_SEARCH_QUERY_LEN:
        return False
    sentence = _digit_text(sentence, language)
    if any(char.isdecimal() and not char.isascii() for char in sentence):
        return True
    try:
        spelled = _spelled_cardinals(language)
    except (ImportError, LookupError, ValueError):
        return False
    return any(token in spelled for token in _tokens(sentence))


def read_choice_number(sentence: str, language: str, maximum: int) -> int | None:
    """Read a whole cardinal response, never extract a number from other words."""
    if not isinstance(sentence, str) or not 0 < len(sentence) <= 64:
        return None
    try:
        values, _ = _number_words(language)
    except (ImportError, LookupError, ValueError):
        return None
    text = _digit_text(sentence, language).strip()
    if text.casefold() in DECISION_CHOICE_ONE_WORDS.get(language, ()):
        return 1
    counted = re.fullmatch(DECISION_CHOICE_COUNTERS.get(language, "(.+)"), text)
    value = values.get(' '.join(_tokens(counted[1] if counted else text)))
    return value if value is not None and 1 <= value <= maximum else None


def compare_percentage(source_value: int | float | None, proposed_value: int) -> dict:
    """Expose a fixed diagnostic without retaining source text or granting authority."""
    if source_value is None:
        return {"status": "unverified"}
    return {"status": "match" if source_value == proposed_value else "mismatch", "source_value": source_value}


def read_explicit_scalar(sentence: str, language: str) -> int | float | None:
    """Extract one literal scalar, never interpret a command, date, time or unit.

    Spelled percentages retain their independent reader. Other spelled numbers
    can still use strict Assist matching; uncertain notation falls back.
    """

    if not isinstance(sentence, str) or not sentence or len(sentence) > MAX_SEARCH_QUERY_LEN:
        return None
    sentence = _digit_text(sentence, language)
    # Preserve signs and non-ASCII digits; reject grouped, scientific and clock/date forms.
    matches = list(re.finditer(r"[+\-\u2212]?[0-9]+(?:[.,][0-9]+)?", sentence))
    if len(matches) != 1:
        return None
    match = matches[0]
    rest = sentence[:match.start()] + " " + sentence[match.end():]
    if any(char.isnumeric() for char in rest):
        return None
    # Scalar fallback must not undo a percentage refusal by dropping a spelled sign,
    # fraction, magnitude or competing number from the surrounding request.
    try:
        _, words = _number_words(language)
    except (ImportError, LookupError, ValueError):
        return None
    tokens = _tokens(rest)
    unit_tokens = {index for start, end in _units(tokens, language) for index in range(start, end)}
    # The language's connector joins parts of a spelled number, so it is a
    # number word to RBNF but not a competing number by itself.
    forbidden = ((words | DECISION_PERCENTAGE_EVIDENCE_MODIFIERS.get(language, frozenset()))
                 - DECISION_PERCENTAGE_EVIDENCE_CONNECTORS.get(language, frozenset())) | {'+', '-', '\u2212', '/'} | _MINUS_LOOKALIKES
    if any(token in forbidden for index, token in enumerate(tokens) if index not in unit_tokens):
        return None
    before, after = sentence[:match.start()], sentence[match.end():]
    if before[-1:].isascii() and before[-1:].isalpha():
        return None
    if (before[-1:] in ("/", ":", ".", ",", "-", "+", "_")
            or after[:1] in ("/", ":", ",", "_", "-", "+")
            or (after[:1] == "." and len(after) > 1)
            or re.match(r"[eE][+\-]?[0-9]", after)):
        return None
    literal = match.group().replace("\u2212", "-")
    try:
        if "." in literal or "," in literal:
            decimal = "," if "," in literal else "."
            # Three trailing digits may be a thousands group. Do not guess from language.
            if len(literal.split(decimal)[1]) == 3:
                return None
            literal = literal.replace(decimal, ".")
        value = float(literal) if "." in literal else int(literal)
    except (ValueError, LookupError):
        return None
    return value if finite_number(value) else None


def explicit_unit_matches(sentence: str, unit: str | None) -> bool:
    """Reject contradictory standard unit markers independently of classification.

    Absence of a marker is not unit evidence; the decision still has to verify
    native units and all other words in the complete request.
    """
    markers = re.findall(r"°\s*[CF]|℃|℉|%|％|\b(?:celsius|fahrenheit|kelvin)\b|(?<=[0-9])\s*K\b",
                         sentence, re.IGNORECASE)
    known = {"°c": "°C", "℃": "°C", "celsius": "°C", "°f": "°F", "℉": "°F",
             "fahrenheit": "°F", "kelvin": "K", "k": "K", "%": "%", "％": "%"}
    return all(known["".join(marker.split()).lower()] == unit for marker in markers)
