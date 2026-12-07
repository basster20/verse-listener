"""Direct reference extraction and normalization for VSL retrieval.

The parser accepts the reference forms operators type or speak and returns a
structured book/chapter/verse range:

* ``(?i)\\b(<book>)\\s+(\\d+)(?::(\\d+)|\\s+(\\d+))?\\b`` for direct references;
  groups 1..4 are book, chapter, verse-after-colon and verse-after-space, and
  groups 3/4 are alternatives, so at most one participates in a match;
* ``(?i)(\\d+)\\s+verse\\s+(\\d+)`` for spoken verse forms;
* voice-command prefixes, colon-word and verse-word forms, ranges, and the
  joined ``book3`` repair.

The reference layer accepts a leading ``+`` on a number, rejects ``-`` and
overflow, and deliberately checks no chapter or verse maximum; the corpus layer
applies the canonical bounds later. Book resolution uses the same alias tables
as the other retrieval paths, including phrase rewrites, number-word expansion,
and Spanish/French chapter and verse terminology. The 200-verse range cap is
enforced here.
"""

from __future__ import annotations

import json
import re
import threading
import unicodedata
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from . import book_names, spoken_variants
from .corpus import ASSET_DIR, Corpus, corpus
#: Phrase rewrites are owned by :mod:`vsl.retrieval.book_replacements`
#: (``book_names`` cites the same tuple in its provenance audit). Imported, not
#: duplicated; kept importable from here because this module applies them.
from .book_replacements import BOOK_REPLACEMENTS

#: Maximum verses accepted in one spoken range.
MAX_RANGE = 200

#: Boundary between the VSL scorer's two arms: its edit-distance arm tops out at
#: ``0.3`` while its prefix/word/containment arms start at ``0.5``. The band
#: names let tests and the fidelity report state which arm produced a match.
#: Declared Nigerian variants (:mod:`vsl.retrieval.spoken_variants`) outrank
#: both arms, but never the catalogued alias table.
FUZZY_CERTAIN = 0.5

#: Conjunctions that can join either the parts of one reference ("John 3 and
#: verse 16") or a second reference ("John 3:16 and Romans 8:28").
_CONJUNCTION = r"(?:and|then|also|plus)"

# ---------------------------------------------------------------- terminology

#: Voice-command prefixes accepted by the reference parser.
VOICE_COMMANDS = {
    "en": ["open", "show", "display", "go to", "turn to", "read", "find"],
    "es": ["abre", "abran", "muestra", "mostrar", "ve a", "lee", "buscar"],
    "fr": ["ouvre", "ouvrez", "affiche", "va à", "tourne à", "lis", "chercher"],
}

#: Chapter words accepted by the reference parser.
CHAPTER_WORDS = {
    "en": ["chapter", "chapters", "chap"],
    "es": ["capítulo", "capitulo", "cap"],
    "fr": ["chapitre", "chap"],
}

#: Verse words accepted by the reference parser.
VERSE_WORDS = {
    # ``vs``/``v`` are the spoken abbreviations operators actually type and
    # ``versus`` is how Nemotron transcribes them; all are consumed only when
    # followed by a number (see ``verse_form`` below). The longer spellings
    # come first so the alternation prefers them.
    "en": ["verse", "verses", "versus", "vs", "v", "line", "lines"],
    "es": ["versículo", "versiculo", "versículos", "versiculos", "vers"],
    "fr": ["verset", "versets", "vers"],
}

#: Colon words used by the reference parser.
COLON_WORDS = {
    "en": ["colon"],
    "es": ["versículo", "versiculo"],
    "fr": ["verset"],
}

#: Number words used by the reference parser.
NUMBER_WORDS = {
    "en": {
        "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
        "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11",
        "twelve": "12", "thirteen": "13", "fourteen": "14", "fifteen": "15",
        "sixteen": "16", "seventeen": "17", "eighteen": "18", "nineteen": "19",
        "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50", "sixty": "60",
        "seventy": "70", "eighty": "80", "ninety": "90",
        "first": "1", "second": "2", "third": "3", "fourth": "4", "fifth": "5",
        "sixth": "6", "seventh": "7", "eighth": "8", "ninth": "9", "tenth": "10",
        "eleventh": "11", "twelfth": "12", "thirteenth": "13", "fourteenth": "14",
        "fifteenth": "15", "sixteenth": "16", "seventeenth": "17", "eighteenth": "18",
        "nineteenth": "19", "twentieth": "20", "thirtieth": "30", "fortieth": "40",
        "fiftieth": "50", "sixtieth": "60", "seventieth": "70", "eightieth": "80",
        "ninetieth": "90", "hundredth": "100", "thousandth": "1000",
    },
    "es": {
        "cero": "0", "uno": "1", "un": "1", "primero": "1", "primer": "1", "dos": "2",
        "segundo": "2", "tres": "3", "tercero": "3", "cuatro": "4", "cuarto": "4",
        "cinco": "5", "quinto": "5", "seis": "6", "sexto": "6", "siete": "7",
        "séptimo": "7", "septimo": "7", "ocho": "8", "octavo": "8", "nueve": "9",
        "noveno": "9", "diez": "10", "once": "11", "doce": "12", "trece": "13",
        "catorce": "14", "quince": "15", "dieciséis": "16", "dieciseis": "16",
        "diecisiete": "17", "dieciocho": "18", "diecinueve": "19", "veinte": "20",
        "treinta": "30", "cuarenta": "40", "cincuenta": "50", "sesenta": "60",
        "setenta": "70", "ochenta": "80", "noventa": "90",
    },
    "fr": {
        "zéro": "0", "zero": "0", "un": "1", "une": "1", "premier": "1",
        "première": "1", "premiere": "1", "deux": "2", "deuxième": "2",
        "deuxieme": "2", "second": "2", "seconde": "2", "trois": "3",
        "troisième": "3", "troisieme": "3", "quatre": "4", "quatrième": "4",
        "quatrieme": "4", "cinq": "5", "cinquième": "5", "cinquieme": "5", "six": "6",
        "sixième": "6", "sixieme": "6", "sept": "7", "septième": "7", "septieme": "7",
        "huit": "8", "huitième": "8", "huitieme": "8", "neuf": "9", "neuvième": "9",
        "neuvieme": "9", "dix": "10", "onze": "11", "douze": "12", "treize": "13",
        "quatorze": "14", "quinze": "15", "seize": "16", "dix_sept": "17",
        "dix_huit": "18", "dix_neuf": "19", "vingt": "20", "trente": "30",
        "quarante": "40", "cinquante": "50", "soixante": "60", "soixante_dix": "70",
        "quatre_vingt": "80", "quatre_vingt_dix": "90",
    },
}

#: Phrase aliases used by the reference parser.
PHRASE_ALIASES = {
    "beatitudes": "Matthew 5:3-12",
    "the beatitudes": "Matthew 5:3-12",
    "ten commandments": "Exodus 20:1-17",
    "the ten commandments": "Exodus 20:1-17",
    "lord's prayer": "Matthew 6:9-13",
    "the lords prayer": "Matthew 6:9-13",
    "great commission": "Matthew 28:18-20",
    "golden rule": "Matthew 7:12",
    "fruit of the spirit": "Galatians 5:22-23",
    "love chapter": "1 Corinthians 13",
    "armor of god": "Ephesians 6:10-18",
    "shema": "Deuteronomy 6:4-5",
    "psalm of the shepherd": "Psalm 23",
    "the lord is my shepherd": "Psalm 23",
}

# ``BOOK_REPLACEMENTS`` (VSL catalogue phrase rewrites) is imported
# above from :mod:`vsl.retrieval.book_replacements`, the authoritative copy.

#: Spanish/French book names -> the English name the alias table uses.
#: [INFERRED — extension] not present in the catalogued tables.
LOCALISED_BOOKS = {
    "es": {
        "Génesis": "Genesis", "Éxodo": "Exodus", "Levítico": "Leviticus",
        "Números": "Numbers", "Deuteronomio": "Deuteronomy", "Josué": "Joshua",
        "Jueces": "Judges", "Rut": "Ruth", "1 Samuel": "1 Samuel",
        "2 Samuel": "2 Samuel", "1 Reyes": "1 Kings", "2 Reyes": "2 Kings",
        "1 Crónicas": "1 Chronicles", "2 Crónicas": "2 Chronicles", "Esdras": "Ezra",
        "Nehemías": "Nehemiah", "Ester": "Esther", "Job": "Job", "Salmos": "Psalm",
        "Proverbios": "Proverbs", "Eclesiastés": "Ecclesiastes",
        "Cantares": "Song of Solomon", "Isaías": "Isaiah", "Jeremías": "Jeremiah",
        "Lamentaciones": "Lamentations", "Ezequiel": "Ezekiel", "Daniel": "Daniel",
        "Oseas": "Hosea", "Joel": "Joel", "Amós": "Amos", "Obadías": "Obadiah",
        "Jonás": "Jonah", "Miqueas": "Micah", "Nahúm": "Nahum", "Habacuc": "Habakkuk",
        "Sofonías": "Zephaniah", "Hageo": "Haggai", "Zacarías": "Zechariah",
        "Malaquías": "Malachi", "Mateo": "Matthew", "Marcos": "Mark", "Lucas": "Luke",
        "Juan": "John", "Hechos": "Acts", "Romanos": "Romans",
        "1 Corintios": "1 Corinthians", "2 Corintios": "2 Corinthians",
        "Gálatas": "Galatians", "Efesios": "Ephesians", "Filipenses": "Philippians",
        "Colosenses": "Colossians", "1 Tesalonicenses": "1 Thessalonians",
        "2 Tesalonicenses": "2 Thessalonians", "1 Timoteo": "1 Timothy",
        "2 Timoteo": "2 Timothy", "Tito": "Titus", "Filemón": "Philemon",
        "Hebreos": "Hebrews", "Santiago": "James", "1 Pedro": "1 Peter",
        "2 Pedro": "2 Peter", "1 Juan": "1 John", "2 Juan": "2 John",
        "3 Juan": "3 John", "Judas": "Jude", "Apocalipsis": "Revelation",
    },
    "fr": {
        "Genèse": "Genesis", "Exode": "Exodus", "Lévitique": "Leviticus",
        "Nombres": "Numbers", "Deutéronome": "Deuteronomy", "Josué": "Joshua",
        "Juges": "Judges", "Ruth": "Ruth", "1 Samuel": "1 Samuel",
        "2 Samuel": "2 Samuel", "1 Rois": "1 Kings", "2 Rois": "2 Kings",
        "1 Chroniques": "1 Chronicles", "2 Chroniques": "2 Chronicles",
        "Esdras": "Ezra", "Néhémie": "Nehemiah", "Esther": "Esther", "Job": "Job",
        "Psaumes": "Psalm", "Proverbes": "Proverbs", "Ecclésiaste": "Ecclesiastes",
        "Cantique des cantiques": "Song of Solomon", "Ésaïe": "Isaiah",
        "Jérémie": "Jeremiah", "Lamentations": "Lamentations", "Ézéchiel": "Ezekiel",
        "Daniel": "Daniel", "Osée": "Hosea", "Joël": "Joel", "Amos": "Amos",
        "Abdias": "Obadiah", "Jonas": "Jonah", "Michée": "Micah", "Nahum": "Nahum",
        "Habacuc": "Habakkuk", "Sophonie": "Zephaniah", "Aggée": "Haggai",
        "Zacharie": "Zechariah", "Malachie": "Malachi", "Matthieu": "Matthew",
        "Marc": "Mark", "Luc": "Luke", "Jean": "John", "Actes": "Acts",
        "Romains": "Romans", "1 Corinthiens": "1 Corinthians",
        "2 Corinthiens": "2 Corinthians", "Galates": "Galatians",
        "Éphésiens": "Ephesians", "Philippiens": "Philippians",
        "Colossiens": "Colossians", "1 Thessaloniciens": "1 Thessalonians",
        "2 Thessaloniciens": "2 Thessalonians", "1 Timothée": "1 Timothy",
        "2 Timothée": "2 Timothy", "Tite": "Titus", "Philémon": "Philemon",
        "Hébreux": "Hebrews", "Jacques": "James", "1 Pierre": "1 Peter",
        "2 Pierre": "2 Peter", "1 Jean": "1 John", "2 Jean": "2 John",
        "3 Jean": "3 John", "Jude": "Jude", "Apocalypse": "Revelation",
    },
}

#: Re-export the single book-equivalence table owned by ``book_names`` so a
#: parsed reference is usable against the bundled corpus.
BOOK_EQUIVALENTS = book_names.SEMANTIC_TO_CORPUS

# ------------------------------------------------------------------- patterns

_patterns: dict[str, re.Pattern[str]] = {}
_patterns_lock = threading.Lock()


def _pattern(name: str) -> re.Pattern[str]:
    """Compile one of the seven patterns on first use, then reuse it.

    The parser compiles each pattern once; the cache makes that behaviour
    explicit and keeps module import free of regex work.
    """

    hit = _patterns.get(name)
    if hit is not None:
        return hit
    with _patterns_lock:
        if name in _patterns:
            return _patterns[name]
        text = _PATTERN_TEXT[name]
        compiled = re.compile(text, re.IGNORECASE | re.UNICODE)
        _patterns[name] = compiled
        return compiled


#: The seven lazily compiled reference patterns.
_PATTERN_TEXT = {
    # 1. A book name followed by a chapter and an optional verse.
    "direct_reference":
        r"\b(?P<book>[^\W\d_][\w'\u2019]*(?:\s+[^\W\d_][\w'\u2019]*)*)"
        r"\s+(?P<chapter>\d+)(?::(?P<verse_colon>\d+)|\s+(?P<verse_space>\d+))?\b",
    # 2. A chapter followed by an explicit verse marker.
    "normaliser_verse": r"(?P<chapter>\d+)\s+verse\s+(?P<verse>\d+)",
    # 3. A leading voice command.
    "voice_prefix": r"^(?:" + "|".join(
        word.replace(" ", r"\s+") for word in VOICE_COMMANDS["en"]) + r")\s+",
    # 4. joined reference repair: "john3", "1john4:8", "psalm23". It must not
    #    touch an ordinal prefix ("1st john"), so a split needs three letters
    #    before the digits, or a lone 1-3 book number before three letters.
    "joined": r"(?<=[^\W\d_]{3})(?=\d{1,3}\b)|(?<=\b[1-3])(?=[^\W\d_]{3})",
    # 5. Range form, with the 200-verse cap applied by the caller.
    "range":
        r"^((?:\d+(?:st|nd|rd|th)?\s+)?(?:[123](?=[^\W\d_])|[^\W\d_]|['\u2019]|\s)+?)\s+(\d+)"
        r"(?::(\d+)|(?:\s+(\d+)))[\-\u2013,]\s*(\d+)$",
    # 6. Plain form. The book class is letters-only; a leading book number
    #    (ordinal or not) is separate and stays part of the book text so
    #    "1st john" reaches the catalogue alias table intact.
    #    A book number may also be *attached* to its abbreviation ("1sa 1:1",
    #    "3john 1:1") — the catalogued alias table carries those compact forms.
    "plain": r"^((?:\d+(?:st|nd|rd|th)?\s+)?(?:[123](?=[^\W\d_])|[^\W\d_]|['\u2019]|\s)+?)"
             r"(?:\s+(\d+))?(?::(\d+)|(?:\s+(\d+)))?$",
    # 7. Multi-word number keys ("dix_sept" -> "dix sept").
    "multiword_number": r"\b(?:dix[ _]sept|dix[ _]huit|dix[ _]neuf|"
                        r"soixante[ _]dix|quatre[ _]vingt(?:[ _]dix)?)\b",
}


def pattern_names() -> tuple[str, ...]:
    """The seven names, for the regression suite and the document."""

    return tuple(_PATTERN_TEXT)


def pattern(name: str) -> re.Pattern[str]:
    """One of the seven catalogued patterns, compiled lazily on first use."""

    if name not in _PATTERN_TEXT:
        raise KeyError(name)
    return _pattern(name)


# ---------------------------------------------------------------- normalising

_ALIAS_LOCK = threading.Lock()
_alias_tables: dict[str, object] | None = None


def _tables() -> dict:
    """The VSL book tables, loaded once."""

    global _alias_tables
    if _alias_tables is not None:
        return _alias_tables
    with _ALIAS_LOCK:
        if _alias_tables is not None:
            return _alias_tables
        path = Path(ASSET_DIR) / "book_aliases.json"
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
        aliases = {normalise_key(key): value for key, value in payload["aliases"].items()}
        localised: set[str] = set()
        for language in ("es", "fr"):
            for name, english in LOCALISED_BOOKS[language].items():
                key = normalise_key(name)
                aliases.setdefault(key, english)
                localised.add(key)
        _alias_tables = {
            "aliases": aliases,
            "books": list(payload["books"]),
            "bonus": dict(payload["bonus"]),
            "localised": localised,
        }
        return _alias_tables


def normalise_key(text: str) -> str:
    """Query normalisation: strip accents, lower-case, collapse spaces."""

    folded = unicodedata.normalize("NFD", str(text or ""))
    folded = "".join(char for char in folded if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", folded.lower()).strip()


@lru_cache(maxsize=256)
def _english_book(normalised: str) -> str | None:
    return _tables()["aliases"].get(normalised)


def _similarity(asked: str, book: str) -> float:
    """Book-name similarity score."""

    asked_key, book_key = normalise_key(asked), normalise_key(book)
    if asked_key == book_key:
        return 1.0
    score = 0.0
    if book_key.startswith(asked_key):
        score = 0.9 + len(asked_key) * 0.01
    elif any(word.startswith(asked_key) for word in book_key.split(" ")):
        score = 0.7 + len(asked_key) * 0.01
    elif asked_key in book_key:
        score = 0.5 + len(asked_key) * 0.01
    else:
        distance = _edit_distance(asked_key, book_key)
        if distance <= 2 and len(asked_key) >= 3 and asked_key[:1] == book_key[:1]:
            score = 0.3 * (1 - distance / max(len(asked_key), len(book_key)))
    if score > 0:
        return score + float(_tables()["bonus"].get(book, 0.0))
    return 0.0


def _edit_distance(left: str, right: str) -> int:
    """A plain Levenshtein matrix."""

    if left == right:
        return 0
    previous = list(range(len(right) + 1))
    for i, lchar in enumerate(left, start=1):
        current = [i]
        for j, rchar in enumerate(right, start=1):
            current.append(min(previous[j] + 1, current[j - 1] + 1,
                               previous[j - 1] + (lchar != rchar)))
        previous = current
    return previous[-1]


def book_candidates(asked: str, limit: int = 5) -> list[tuple[str, float]]:
    """Resolve an exact alias, else score fuzzy candidates."""

    if not str(asked or "").strip():
        return []
    exact = _english_book(normalise_key(asked))
    if exact:
        return [(exact, 1.0)]
    head = re.split(r"\s+\d", str(asked).strip())[0].strip()
    if not head:
        return []
    scored = [(book, _similarity(head, book)) for book in _tables()["books"]]
    scored = [item for item in scored if item[1] > 0]
    scored.sort(key=lambda item: -item[1])
    return scored[:limit]


def _corpus_book(english: str, translation: str) -> str | None:
    """Map the catalogue's English spelling onto the corpus' own spelling."""

    book = BOOK_EQUIVALENTS.get(english, english)
    try:
        available = corpus(translation).books
    except LookupError:
        return book
    if book in available:
        return book
    wanted = normalise_key(book)
    for candidate in available:
        if normalise_key(candidate) == wanted:
            return candidate
    for candidate in available:
        if normalise_key(candidate).rstrip("s") == wanted.rstrip("s"):
            return candidate
    # Spelling and word order differ between editions ("Song of Solomon" vs
    # "Solomon's Song"); compare the significant words as a set.
    wanted_words = _name_words(wanted)
    for candidate in available:
        if _name_words(normalise_key(candidate)) == wanted_words:
            return candidate
    return None


def _name_words(name: str) -> frozenset[str]:
    cleaned = name.replace("'", " ").replace("\u2019", " ").replace(".", " ")
    return frozenset(word for word in cleaned.split() if len(word) > 2)


# ------------------------------------------------------------------ expansion

_TENS = {value for value in ("20", "30", "40", "50", "60", "70", "80", "90")}
_UNITS = {str(number) for number in range(1, 10)}
_DIGITS = {str(number) for number in range(0, 10)}
_TEN_TO_FIFTY = {str(number) for number in range(10, 51)}


def expand_number_words(text: str, language: str = "en",
                        groups: list[dict] | None = None) -> str:
    """Expand number words, tens+unit, digit runs.

    The three unusual rules are the catalogued ones: a tens word followed by a
    unit sums them ("twenty three" -> 23); after a non-numeric word a run of
    three or more single digits collapses into one number ("1 2 3" -> 123);
    and "one" followed by 10..50 becomes 1xx ("one twenty three" -> 123).

    A collapsed digit run stops at three digits because no canonical book has a
    three-digit chapter: "one one nine one" is chapter 119 followed by verse 1,
    not a four-digit chapter. The remainder is re-read as the next number group.
    ``groups``, when supplied, receives the interpreted value and the exact
    tokens that produced it, so the caller can explain the parse.
    """

    def note(tokens: list[str], value: str, kind: str) -> None:
        if groups is not None:
            groups.append({"tokens": list(tokens), "value": value, "kind": kind})

    words = NUMBER_WORDS.get(language) or NUMBER_WORDS["en"]

    def number(token: str) -> str | None:
        return token if token.isdigit() else words.get(token.lower())

    text = _pattern("multiword_number").sub(lambda m: m.group(0).replace("_", " "), text)
    for key in sorted(words, key=len, reverse=True):
        if "_" not in key:
            continue
        words.setdefault(key.replace("_", " "), words[key])

    tokens = text.split()
    out: list[str] = []
    index = 0
    saw_word = False
    collapsed = False
    while index < len(tokens):
        raw = tokens[index]
        value = number(raw)
        if value is None:
            out.append(raw)
            saw_word = True
            index += 1
            continue
        following = number(tokens[index + 1]) if index + 1 < len(tokens) else None
        if value in _TENS and following in _UNITS:
            total = str(int(value) + int(following))
            out.append(total)
            note([raw, tokens[index + 1]], total, "cardinal")
            index += 2
            continue
        if saw_word and not collapsed and value in _DIGITS:
            run_tokens = [raw]
            run_values = [value]
            cursor = index + 1
            while cursor < len(tokens):
                candidate = tokens[cursor]
                candidate_value = number(candidate)
                if candidate_value not in _DIGITS:
                    break
                run_tokens.append(candidate)
                run_values.append(candidate_value)
                cursor += 1
            if len(run_values) >= 3:
                take = min(3, len(run_values))
                joined = "".join(run_values[:take])
                out.append(joined)
                note(run_tokens[:take], joined,
                     "numeric_digits" if any(token.isdigit()
                                             for token in run_tokens[:take])
                     else "spoken_digits")
                index += take
                collapsed = True
                continue
        if saw_word and not collapsed and value == "1" and following in _TEN_TO_FIFTY:
            # "one twenty three" is 123, not 120:3: a unit after the tens word
            # belongs to the same spoken chapter. Only tens words combine with
            # a following unit; "one ten three" keeps 110 then 3.
            total = 100 + int(following)
            consumed = 2
            if following in _TENS and index + 2 < len(tokens):
                unit = number(tokens[index + 2])
                if unit in _UNITS:
                    total += int(unit)
                    consumed = 3
            total_text = str(total)
            out.append(total_text)
            note(tokens[index:index + consumed], total_text, "spoken_digits")
            index += consumed
            collapsed = True
            continue
        out.append(value)
        note([raw], value, "numeric" if raw.isdigit() else "number_word")
        index += 1
        saw_word = False
    return " ".join(out)


def number_groups(text: str, language: str = "en") -> list[dict]:
    """The number groups one utterance produced, with their token boundaries.

    Runs the same expansion the parser uses (there is no second number parser),
    and returns each interpreted value beside the exact tokens that produced it.
    """

    groups: list[dict] = []
    value = re.sub(r"^[\s.,!?;:]+|[\s.,!?;:]+$", "", str(text or "").lower())
    expand_number_words(value, language, groups)
    return groups


def normalise_reference_text(text: str, language: str = "en") -> str:
    """The reference normalisation order, then joined repair."""

    value = re.sub(r"^[\s.,!?;:]+|[\s.,!?;:]+$", "",
                   str(text or "").lower())
    # Speech recognisers often insert a comma between the chapter and the
    # verse introducer ("John chapter 3, verse 16"). A comma between two
    # numbers is the catalogued range separator; every other comma is merely
    # punctuation inside the reference and must not terminate it. Doing this
    # before the patterns run prevents the comma from yielding a chapter-only
    # match and silently presenting verse 1.
    value = re.sub(r"(?<=\d)\s*,\s*(?=\d)", "-", value)
    value = value.replace(",", " ")
    words = VOICE_COMMANDS.get(language) or VOICE_COMMANDS["en"]
    prefix = r"^(?:" + "|".join(re.escape(word).replace(r"\ ", r"\s+") for word in words) + r")\s+"
    value = re.sub(prefix, "", value)
    for pattern_text, replacement in BOOK_REPLACEMENTS:
        value = re.sub(pattern_text, replacement, value, flags=re.IGNORECASE)
    value = expand_number_words(value, language)
    # "the first book of Samuel" becomes "the 1 book of Samuel" during number
    # expansion; the leading article would otherwise be read as the whole book
    # text and make the numeric ordinal unreachable.
    value = re.sub(r"^the\s+(?=\d)", "", value)

    colon = COLON_WORDS.get(language) or COLON_WORDS["en"]
    verse = VERSE_WORDS.get(language) or VERSE_WORDS["en"]
    chapter = CHAPTER_WORDS.get(language) or CHAPTER_WORDS["en"]
    # "Genesis chapter one, chapter twelve verse three": the speaker corrected
    # the chapter. Keep the last one; "chapter one" + "twelve" is not 1:12.
    chapter_word = "(?:" + "|".join(re.escape(word) for word in chapter) + ")"
    value = re.sub(r"\b" + chapter_word + r"\s+\d+\s+(?=" + chapter_word + r"\s+\d)",
                   "", value, flags=re.IGNORECASE)
    colon_form =r"\s+(?:" + "|".join(re.escape(word) for word in colon) + r")\s+(\d+)"
    # Spoken plural ranges: "verses 28 and 29", "verses 28 to 29". The
    # The range form already understands "28-29"; this only
    # translates the spoken conjunction into that same separator. It requires
    # the verse introducer, so an ordinary "chapter 8 and 9" is untouched.
    spoken_range = (r"\b(?:" + "|".join(re.escape(word) for word in verse)
                    + r")\s+(\d+)\s*(?:and|to|through|until)\s*(\d+)\b")
    value = re.sub(spoken_range, r" verses \1-\2", value, flags=re.IGNORECASE)
    # A conjunction may link the chapter and its verse marker: "John 3 and
    # verse 16". It is not a second reference in that position. The guard in
    # `_extract` still rejects a conjunction that follows a complete match.
    verse_form = (r"(?:\s+" + _CONJUNCTION + r")?\s+(?:"
                  + "|".join(re.escape(word) for word in verse)
                  + r")\s+(\d+(?:\s*-\s*\d+)?)")
    value = re.sub(colon_form, r":\1", value, flags=re.IGNORECASE)
    value = re.sub(verse_form, r":\1", value, flags=re.IGNORECASE)
    # A colon must not retain a space inside a range ("3:28 - 29").
    value = re.sub(r":(?=\d)\s*", ":", value)
    value = re.sub(r"(?<=\d)\s*-\s*(?=\d)", "-", value)
    for word in sorted(chapter, key=len, reverse=True):
        value = re.sub(r"\b" + re.escape(word) + r"\b\s*", " ", value, flags=re.IGNORECASE)
    # Every verse marker is consumed only when a number follows it
    # (``verse_form`` above). Leaving an unmatched marker in place makes the
    # parse fail, so "John 3 line" cannot become chapter-only John 3 and
    # ordinary prose about a "line" can never become a reference.
    # Punctuation variants of the same reference: "1. samuel", "1.samuel",
    # "ps. 23", "john 3.16". Only a book number, a book abbreviation or a
    # verse separator loses its full stop; nothing else in the query is touched.
    value = re.sub(r"^([123])\.(?=\s|[a-z]|$)", r"\1 ", value)
    value = re.sub(r"(?<=[a-z])\.(?=\s|\d)", "", value)
    value = re.sub(r"(?<=\d)\.(?=\d)", ":", value)
    # Reference separators tolerate whitespace: "John 3 : 16". Restrict this
    # to digit-colon-digit so ordinary prose punctuation is untouched.
    value = re.sub(r"(?<=\d)\s*:\s*(?=\d)", ":", value)
    value = re.sub(r"\s*:\s*", ":", value)
    value = re.sub(r"\s+", " ", value).strip()
    # "john3" -> "john 3"; "1john4:8" -> "1 john 4:8"; "psalm23" -> "psalm 23".
    value = _pattern("joined").sub(" ", value)
    return re.sub(r"\s+", " ", value).strip()


# --------------------------------------------------------------------- result


@dataclass(frozen=True)
class Reference:
    """A parsed reference. Chapter-only references are legal (a chapter cue).

    ``book`` is the **corpus** book name, i.e. the canonical identity used for
    lookup. The words the speaker used are kept separately in
    ``raw_input``/``raw_book``/``recognised_alias``: an alias is never rewritten
    out of the record, only resolved alongside it.
    """

    book: str
    chapter: int
    verse: int | None
    end_verse: int | None
    raw_book: str
    raw_input: str
    normalised: str
    score: float
    #: Canonical identity (same value as ``book``; named for the retrieval contract).
    canonical_book_id: str = ""
    canonical_book_name: str = ""
    #: The alias that actually matched, e.g. ``psalm`` for ``Psalms``.
    recognised_alias: str = ""
    alias_category: str = ""
    alias_provenance: str = ""

    @property
    def label(self) -> str:
        if self.verse is None:
            return f"{self.book} {self.chapter}"
        span = f"-{self.end_verse}" if self.end_verse and self.end_verse != self.verse else ""
        return f"{self.book} {self.chapter}:{self.verse}{span}"


def _suffix_variants(book_text: str, limit: int = 12) -> list[str]:
    """The matched book text and its word suffixes, longest first.

    The catalogued pattern's book class is opaque and may run backwards over
    preceding words ("turn with me to romans 8 28"), so the resolver tries the
    whole match before dropping leading words. [CATALOGUED shape, INFERRED order]

    The bound is deliberately larger than a short command prefix: a complete
    reference may sit in the middle of a normal sentence ("the pastor asked us
    to consider Song of Solomon chapter 4 verse 5 today"). Every suffix is
    still resolved through the same alias table, and a chapter/verse is still
    required, so dropping prose cannot turn a bare book mention into a
    reference.
    """

    words = str(book_text or "").split()
    if not words:
        return []
    variants = [" ".join(words)]
    for start in range(1, min(limit, len(words))):
        variants.append(" ".join(words[start:]))
    return variants


def _catalogue_replacement(raw: str, book: str) -> str | None:
    """The catalogue phrase the query used, if it used one.

    ``canticles``, ``apocalypse`` and ``the gospel of john`` are rewritten to a
    canonical name before parsing. The words the speaker used are still in the
    query, so the reference records them as the recognised alias.
    """

    text = str(raw or "")
    for pattern_text, replacement in BOOK_REPLACEMENTS:
        match = re.search(pattern_text, text, flags=re.IGNORECASE)
        if match and book_names.corpus_name(replacement) == book:
            return match.group(0)
    return None


#: Reference outcomes. They are deliberately distinct: an invalid form is not
#: an ordinary sentence, and an ambiguous form is not an unsupported book.
REFERENCE_VALID = "valid"
REFERENCE_ORDINARY = "ordinary"
REFERENCE_INVALID = "invalid"
REFERENCE_UNSUPPORTED = "unsupported"
REFERENCE_AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class ReferenceAttempt:
    """Why a query did or did not produce a reference.

    ``parse_reference`` keeps its historical ``Reference | None`` contract;
    this richer result is what dispatch uses to stop an invalid or ambiguous
    reference from falling through to an unrelated engine.
    """

    status: str
    reason: str = ""
    reference: Reference | None = None


#: Words that name one individual digit when spoken on their own.
_SPOKEN_UNITS: tuple[str, ...] = ("zero", "one", "two", "three", "four",
                                  "five", "six", "seven", "eight", "nine")
_VERSE_MARKER = re.compile(r"\b(?:verse|verses|versus|vs|v|line|lines)\b",
                           re.IGNORECASE)
#: A conjoined number after a matched reference is a second reference request,
#: not a suffix of the first. Only the unmatched suffix is searched, so a cue
#: that appears before the one valid reference cannot reject it.
_CONJOINED_REFERENCE_TAIL = re.compile(
    rf"\b{_CONJUNCTION}\b[^.!?;]{{0,60}}\d",
    re.IGNORECASE,
)


def _spoken_unit_pair(raw: str, language: str = "en") -> tuple[int, int] | None:
    """The last two words of an utterance when both are individual digits."""

    words = re.findall(r"[a-z]+", str(raw or "").lower())
    if len(words) < 2:
        return None
    first, second = words[-2], words[-1]
    if first not in _SPOKEN_UNITS or second not in _SPOKEN_UNITS:
        return None
    table = NUMBER_WORDS.get(language) or NUMBER_WORDS["en"]
    return int(table[first]), int(table[second])


def _reconcile_spoken_chapter_pair(book: str, chapter: int, verse: int | None,
                                   raw: str, translation: str) -> tuple[int, int | None]:
    """Read two spoken digits as a two-digit chapter when the book has it.

    "Psalm two two" is a digit-by-digit chapter (Psalms 22), not verse 2 of
    Psalm 2. The corpus decides: when the concatenated chapter exists in this
    book it wins; otherwise the ordinary chapter/verse reading is kept ("John
    six six" is John 6:6, because John has no chapter 66). A pair beginning
    with "one" stays a compact 1:N reference ("John one one" is 1:1) unless it
    names a round chapter such as 10 ("Psalm one zero"). An explicit
    chapter/verse/line marker always disables this reading.
    """

    pair = _spoken_unit_pair(raw)
    if pair is None:
        return chapter, verse
    if _VERSE_MARKER.search(str(raw or "")):
        return chapter, verse
    first, second = pair
    if chapter != first or verse != second:
        return chapter, verse
    if first == 1 and second != 0:
        return chapter, verse
    joined = first * 10 + second
    try:
        chapters = corpus(translation).chapters(book)
    except LookupError:
        return chapter, verse
    if joined in chapters:
        return joined, None
    return chapter, verse


def _from_match_attempt(book_text: str, chapter: int, verse: int | None,
                        end_verse: int | None, raw: str, normalised: str,
                        translation: str) -> ReferenceAttempt:
    # A numbered prefix that names no edition of the book it precedes ("4 john",
    # "1 acts") is not a reference. Checked against the alias inventory only, so
    # a chapter followed by an ordinary word ("romans 8 and 9") is untouched.
    invalid = book_names.invalid_number(raw) or book_names.invalid_number(normalised)
    if invalid:
        return ReferenceAttempt(REFERENCE_INVALID,
                                f"invalid numbered book {invalid!r}")

    variants = _suffix_variants(book_text)

    # 0. Samuel/Samuel is the one place where an ASR ambiguity needs a
    #    deterministic classifier instead of the alias table: an ordinal before
    #    the name selects that edition, and a bare name gets the agreed Psalms
    #    fallback inside this already-validated reference frame. Psalm/Psalms
    #    never reaches the classifier, so an explicit Psalm stays Psalms.
    ordinal: tuple[str, str, str] | None = None
    for variant in variants:
        hit = book_names.samuel_psalms(variant)
        if hit is None:
            continue
        if not hit[0]:
            # A preceding word disqualifies the fallback; a shorter suffix
            # ("samuel" from "third samuel") must not be retried.
            break
        ordinal = (variant, hit[0], hit[1])
        break

    # 1. Alias resolution first: an exact or listed alternative name decides the
    #    book without consulting the fuzzy scorer. A name that is ambiguous
    #    between books stays unresolved instead of silently picking one.
    resolution = None
    recognised = ""
    if ordinal is not None:
        recognised, english, _reason = ordinal
        resolution = book_names.resolve(english)
    else:
        for variant in variants:
            resolution = book_names.resolve(variant)
            if resolution is not None:
                recognised = variant
                break
    if resolution is not None and resolution.ambiguous:
        return ReferenceAttempt(REFERENCE_AMBIGUOUS,
                                f"ambiguous book {recognised!r}")

    if resolution is not None:
        english = resolution.canonical_id
        score = 1.0
        category, provenance = resolution.category, resolution.provenance
        if ordinal is not None:
            category, provenance = "spoken_variant", "adaptation:samuel-psalms-order"
        book = _corpus_book(english, translation)
        # The localised tables are an inferred VSL extension. An exact hit is
        # still an exact alias match, but it must not be labelled catalogued.
        if normalise_key(recognised) in _tables()["localised"]:
            category, provenance = "inferred", "localised-extension"
    else:
        # 2. VSL adaptation: declared, verified Nigerian spoken/transcribed
        #    forms. These outrank the catalogued *heuristic* scorer below — a
        #    declared mapping is stronger than a prefix or edit-distance guess —
        #    but never the catalogued alias table above, which is authoritative.
        adaptation = None
        spoken = ""
        for variant in variants:
            adaptation = spoken_variants.resolve(variant)
            if adaptation is not None:
                spoken = variant
                break

        # 3. Catalogued fuzzy scorer (``wP``/``Ri``), unchanged, on the same
        #    suffix candidates. A tie at the top is ambiguity, not a match.
        candidates: list[tuple[str, float]] = []
        for variant in variants:
            rejection = book_names.rejection_reason(variant)
            if rejection:
                return ReferenceAttempt(REFERENCE_UNSUPPORTED,
                                        f"unsupported book {variant!r}: {rejection}")
            candidates = book_candidates(variant)
            if candidates:
                book_text = variant
                break

        if adaptation is not None:
            english, score = adaptation.book, adaptation.score
            book = _corpus_book(english, translation)
            category, provenance = adaptation.category, adaptation.provenance
            recognised = spoken
        elif candidates:
            if len(candidates) > 1 and abs(candidates[1][1] - candidates[0][1]) < 1e-9:
                return ReferenceAttempt(
                    REFERENCE_AMBIGUOUS,
                    f"ambiguous book {book_text.strip()!r}: "
                    f"{candidates[0][0]} and {candidates[1][0]} tie",
                )
            english, score = candidates[0]
            book = _corpus_book(english, translation)
            category, provenance = "inferred", "catalog:fuzzy"
            recognised = book_text.strip()
            if normalise_key(recognised) in _tables()["localised"]:
                category, provenance = "inferred", "localised-extension"
        else:
            ambiguous = next((spoken_variants.NOT_ADAPTED[variant]
                              for variant in variants
                              if variant in spoken_variants.NOT_ADAPTED), None)
            if ambiguous:
                return ReferenceAttempt(REFERENCE_AMBIGUOUS,
                                        f"ambiguous book {book_text.strip()!r}: {ambiguous}")
            return ReferenceAttempt(REFERENCE_ORDINARY, "not a reference")
    if book is None:
        return ReferenceAttempt(REFERENCE_UNSUPPORTED,
                                f"book {english!r} is not in the corpus")
    chapter, verse = _reconcile_spoken_chapter_pair(
        book, int(chapter), None if verse is None else int(verse), raw, translation)
    replacement = _catalogue_replacement(raw, book)
    if replacement:
        recognised = replacement
        category, provenance = "traditional", "catalog:phrase"
    if end_verse is not None and verse is not None:
        if end_verse > verse:
            span = end_verse - verse + 1
            if span > MAX_RANGE:  # catalogued `Zm` cap
                end_verse = verse + MAX_RANGE - 1
        elif end_verse < verse:
            end_verse = None
    elif end_verse is not None:
        end_verse = None
    reference = Reference(
        book=book, chapter=int(chapter), verse=None if verse is None else int(verse),
        end_verse=end_verse, raw_book=book_text.strip(), raw_input=raw,
        normalised=normalised, score=round(min(1.0, float(score)), 4),
        canonical_book_id=book, canonical_book_name=book,
        recognised_alias=recognised, alias_category=category,
        alias_provenance=provenance)
    return ReferenceAttempt(REFERENCE_VALID, "", reference)


def _from_match(book_text: str, chapter: int, verse: int | None,
                end_verse: int | None, raw: str, normalised: str,
                translation: str) -> Reference | None:
    """Backward-compatible reference-only view of ``_from_match_attempt``."""

    return _from_match_attempt(book_text, chapter, verse, end_verse, raw,
                               normalised, translation).reference


def _extract(text: str, language: str) -> tuple[str, int, int | None, int | None,
                                               str, str] | None:
    """The matched reference fields before book resolution.

    The result depends only on the text and language, so identical queries
    reuse the bounded parse instead of tokenising and matching again.  Corpus
    validation still runs on every call and is never cached here.
    """

    return _extract_cached(str(text or ""), str(language))


@lru_cache(maxsize=256)
def _extract_cached(text: str, language: str) -> tuple[str, int, int | None, int | None,
                                                     str, str] | None:
    """Pure parse body; the public wrapper bounds and keys the cache."""

    raw = str(text or "").strip()
    if not raw:
        return None
    alias = PHRASE_ALIASES.get(normalise_key(raw))
    if alias:
        raw = alias
    normalised = normalise_reference_text(raw, language)
    # A verse introducer without a following number is an incomplete request,
    # not a chapter cue. The normaliser consumes "verse 16" and "line 16"; a
    # leftover marker ("John 3 line") must not degrade to chapter-only John 3.
    if re.search(r"\b(?:verse|verses|versus|vs|v|line|lines)\b(?!\s*\d)",
                 normalised, re.IGNORECASE):
        return None
    match = _pattern("range").match(normalised)
    if match:
        book, chapter, colon_verse, space_verse, end = match.groups()
        verse = colon_verse or space_verse
        return (book, int(chapter), int(verse) if verse else None, int(end),
                str(text), normalised)

    match = _pattern("plain").match(normalised)
    if match and match.group(1) and match.group(2):
        book, chapter, colon_verse, space_verse = match.groups()
        verse = colon_verse or space_verse
        return (book, int(chapter), int(verse) if verse else None, None,
                str(text), normalised)

    matches = list(_pattern("direct_reference").finditer(normalised))
    if matches:
        match = matches[0]
        book_text = match.group("book")
        chapter = int(match.group("chapter"))
        verse = match.group("verse_colon") or match.group("verse_space")
        tail = normalised[match.end():]
        # Ordinal book numbers are normalised to digits before this search
        # ("First Corinthians" -> "1 Corinthians"). The direct pattern's book
        # class is letters-only, so it sees "our text today is" + chapter 1 and
        # leaves "corinthians 13:4" behind. When a chapter-only match is
        # immediately followed by a book word and a number, the leading number
        # actually belongs to that book: rebuild the numbered book and use the
        # following complete match. A real first reference such as
        # "Genesis 1 and Exodus 2" is not adjacent ("and" separates it), so it
        # still reaches the conjoined-reference guard below.
        split = re.match(r"^\s+(?P<word>[^\W\d_][\w'\u2019]*)\s+\d",
                         tail, re.UNICODE)
        if (split is not None and verse is None and len(matches) > 1):
            following = matches[1]
            prefix = normalised[:following.start()]
            number = re.search(r"(?<!\w)([1-3])\s*$", prefix)
            book_text = (f"{number.group(1)} {following.group('book')}"
                         if number else following.group("book"))
            chapter = int(following.group("chapter"))
            verse = (following.group("verse_colon")
                     or following.group("verse_space"))
            match = following
            tail = normalised[match.end():]
        # A search may stop before the end of the query. One leftover number
        # there is an incomplete spoken verse sequence ("Psalm 112 verse one
        # one" leaves "...:1 1"); it must not be silently dropped and presented
        # as verse 1. A conjoined number is a second reference request, not a
        # suffix; trailing words without either remain ordinary prose. The
        # guard runs only here because the anchored patterns above consume the
        # whole query and cannot truncate a second reference.
        if (re.fullmatch(r"[\s.,!?;:]*\d+[\s.,!?;:]*", tail)
                or _CONJOINED_REFERENCE_TAIL.search(tail)):
            return None
        return (book_text, chapter,
                int(verse) if verse else None, None, str(text), normalised)

    return None


def _validate_parsed_reference(reference: Reference, translation: str) -> ReferenceAttempt:
    """Validate chapter and explicit verse against the authoritative corpus.

    The catalogued regex layer deliberately checks no maxima. The corpus layer
    is therefore where an explicit verse must be proven to exist; it may not
    clamp to a neighbour or default to verse 1. A chapter-only reference is
    still legal and means that chapter's first presentable verse.
    """

    store = corpus(translation)
    chapters = store.chapters(reference.book)
    if reference.chapter not in chapters:
        return ReferenceAttempt(
            REFERENCE_INVALID,
            f"chapter {reference.chapter} is not in {reference.book}",
            reference,
        )
    records = store.verses_in(reference.book, reference.chapter)
    if not records:
        return ReferenceAttempt(
            REFERENCE_INVALID,
            f"chapter {reference.chapter} is not in {reference.book}",
            reference,
        )
    if reference.verse is None:
        return ReferenceAttempt(REFERENCE_VALID, "", reference)

    last = max(record.verse for record in records)
    if not 1 <= reference.verse <= last:
        return ReferenceAttempt(
            REFERENCE_INVALID,
            f"verse {reference.verse} is not in {reference.book} {reference.chapter} "
            f"(last verse is {last})",
            reference,
        )
    if reference.end_verse is not None and not (
            reference.verse <= reference.end_verse <= last):
        return ReferenceAttempt(
            REFERENCE_INVALID,
            f"verse range {reference.verse}-{reference.end_verse} is not in "
            f"{reference.book} {reference.chapter} (last verse is {last})",
            reference,
        )
    return ReferenceAttempt(REFERENCE_VALID, "", reference)


def _names_a_book(book_text: str) -> bool:
    """True when a word suffix of a matched book text is a deliberate book name.

    An alias, a declared spoken variant, a Samuel/Psalms ordinal, a declared
    not-adapted ambiguity or an unsupported-book rejection all count: their
    verdict must stand. What is left is prose that at most the fuzzy scorer
    can stretch to a book ("us" ties Exodus and Leviticus).
    """

    for variant in _suffix_variants(book_text):
        if (book_names.resolve(variant) is not None
                or spoken_variants.resolve(variant) is not None
                or book_names.samuel_psalms(variant) is not None
                or variant in spoken_variants.NOT_ADAPTED
                or book_names.rejection_reason(variant)):
            return True
    return False


def _later_complete_reference(extracted: tuple, attempt: ReferenceAttempt,
                              translation: str, language: str) -> ReferenceAttempt | None:
    """A complete, named reference after a chapter-only cue that names no book.

    Number words become digits before matching, so prose ahead of a reference
    can look like "<words> <number>": "let's first of all go to the book of
    Deuteronomy chapter seven verse nine" is matched as "let's 1" first, and
    the sentence used to be dismissed as ordinary, so a following bare "verse
    nine" navigated inside whatever chapter was already live.

    Only a chapter-only first match whose "book" is prose (no alias, spoken
    variant or declared ambiguity; at most a fuzzy guess) gives way, and only
    to a complete chapter-and-verse reference later in the same utterance whose
    book is named outright. A real book mention keeps its own verdict, so an
    ambiguous, unsupported or invalid explicit reference is never replaced,
    and a conjoined second reference is still rejected by ``_extract``.
    """

    book_text, _chapter, verse, end_verse, raw, normalised = extracted
    if verse is not None or end_verse is not None:
        return None
    if attempt.status in (REFERENCE_INVALID, REFERENCE_UNSUPPORTED):
        return None
    if attempt.status == REFERENCE_VALID and (
            attempt.reference is None
            or attempt.reference.alias_provenance != "catalog:fuzzy"):
        return None
    if _names_a_book(book_text):
        return None
    first = _pattern("direct_reference").search(normalised)
    rest = normalised[first.end():].strip() if first is not None else ""
    if not rest:
        return None
    later = classify_reference(rest, translation, language)
    reference = later.reference
    if (later.status != REFERENCE_VALID or reference is None or reference.verse is None
            or reference.alias_provenance == "catalog:fuzzy"):
        return None
    # Evidence keeps what was actually said, not the trimmed remainder.
    return replace(later, reference=replace(reference, raw_input=raw))


def classify_reference(text: str, translation: str = "kjv",
                       language: str = "en") -> ReferenceAttempt:
    """Classify a query without collapsing rejection and ambiguity to ``None``.

    This is the dispatch seam: ordinary text may use the other retrieval paths,
    but an invalid, unsupported or ambiguous explicit reference may not.
    """

    raw = str(text or "").strip()
    if not raw:
        return ReferenceAttempt(REFERENCE_ORDINARY, "empty query")
    extracted = _extract(text, language)
    if extracted is not None:
        attempt = _from_match_attempt(*extracted, translation)
        if attempt.status == REFERENCE_VALID and attempt.reference is not None:
            attempt = _validate_parsed_reference(attempt.reference, translation)
        later = _later_complete_reference(extracted, attempt, translation, language)
        return later if later is not None else attempt

    normalised = normalise_reference_text(raw, language)
    invalid = book_names.invalid_number(normalised)
    if invalid:
        return ReferenceAttempt(REFERENCE_INVALID,
                                f"invalid numbered book {invalid!r}")
    rejection = book_names.rejection_reason(normalised)
    if rejection:
        return ReferenceAttempt(REFERENCE_UNSUPPORTED,
                                f"unsupported book: {rejection}")
    for variant in normalised.split():
        if variant in spoken_variants.NOT_ADAPTED:
            return ReferenceAttempt(
                REFERENCE_AMBIGUOUS,
                f"ambiguous book {variant!r}: {spoken_variants.NOT_ADAPTED[variant]}",
            )
    return ReferenceAttempt(REFERENCE_ORDINARY, "not a reference")


def parse_reference(text: str, translation: str = "kjv", language: str = "en") -> Reference | None:
    """Parse one query the way the catalogued extractor does.

    Returns ``None`` when no book resolves. Chapter and verse maxima are not
    validated here — the catalogued layer does not validate them either; the
    corpus mapping in :mod:`vsl.retrieval.mapping` decides what is displayable.
    """

    extracted = _extract(text, language)
    if extracted is None:
        return None
    attempt = _from_match_attempt(*extracted, translation)
    later = _later_complete_reference(extracted, attempt, translation, language)
    return (later or attempt).reference


def resolve_reference(text: str, translation: str = "kjv",
                      language: str = "en") -> dict | None:
    """Parse and attach corpus text, rejecting any explicit verse that is absent.

    The corpus is the authority: a chapter-only reference resolves to its first
    verse, but an explicit verse is either returned exactly or rejected. It is
    never clamped, substituted or silently relabelled.
    """

    attempt = classify_reference(text, translation, language)
    if attempt.status != REFERENCE_VALID or attempt.reference is None:
        return None
    reference = attempt.reference
    store: Corpus = corpus(translation)
    if reference.verse is None:
        records = store.verses_in(reference.book, reference.chapter)
        record = records[0] if records else None
    else:
        record = store.verse(reference.book, reference.chapter, reference.verse)
    if record is None:
        return None
    end_verse = None
    if reference.end_verse and reference.verse:
        end_verse = reference.end_verse
    body = store.passage(record.book, record.chapter, record.verse, end_verse)
    label = f"{record.book} {record.chapter}" if reference.verse is None else None
    actual_end = end_verse if end_verse and end_verse != record.verse else None
    return {
        "book": record.book,
        "chapter": record.chapter,
        "verse": record.verse,
        "endVerse": actual_end,
        "reference": label or (f"{record.book} {record.chapter}:{record.verse}"
                               + (f"-{actual_end}" if actual_end else "")),
        "text": body or record.text,
        "row": record.row,
        "confidence": reference.score,
        "score": reference.score,
        "rawBook": reference.raw_book,
        # Evidence, never a rewrite: what was said, what it resolved through,
        # and the canonical identity the verse was looked up by.
        "rawQuery": reference.raw_input,
        "canonicalBook": reference.canonical_book_id,
        "canonicalBookName": reference.canonical_book_name,
        "recognisedAlias": reference.recognised_alias,
        "aliasCategory": reference.alias_category,
        "aliasProvenance": reference.alias_provenance,
    }
