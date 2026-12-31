# Copied from loginsilent1/buddy (assistant/language.py) — EN/NE detection helpers.
"""Detect whether the user spoke English or Nepali (Devanagari or romanized)."""
import re

# Common romanized-Nepali command words (Nepali typed/spoken with English letters)
NE_ROMAN = {
    "malai", "garnu", "gara", "gardeu", "gar", "khol", "kholnu", "kholdinu", "banda",
    "badau", "badha", "ghatau", "ghata", "kati", "baje", "bihana", "beluka", "rati",
    "pachhi", "pachi", "aaja", "aaja", "bholi", "samaya", "miti", "yaad", "yad",
    "dilau", "dilaunu", "khoja", "khoj", "dekha", "dekhau", "sunau", "chha", "chhaina",
    "chaina", "hoina", "phus", "safa", "saaf", "mero", "meri", "timro", "hajur",
    "namaste", "dhanyabad", "shubha", "prabhat", "suprabhat", "sanchai", "garam",
    "laideu", "launu", "padh", "padhnun", "paani", "khane", "khana", "bhayo",
    "ahile", "hile", "ek", "dui", "tin", "char", "panch", "das", "bihana",
    "dopahar", "sajha", "belauki", "feri", "arko", "sabai", "bandagarnu", "chalau",
    "chalu", "garidinu", "milau", "milena", "bhannu", "bhana", "suninchaina",
    # --- pronouns / question words people actually type in romanized Nepali
    "tapai", "tapaiko", "tapaai", "tapai", "timi", "timilai", "hami", "hamei",
    "huncha", "hunchha", "chhu", "chu", "chau", "chan", "hunuhuncha", "hunu",
    "ke", "k", "ho", "hola", "hun", "garnus", "garchhu", "garchu", "garne",
    "bhaneko", "bhane", "kasto", "kastoo", "kaha", "kahaa", "kahile", "kina",
    "kasari", "naam", "nam", "sathi", "dai", "bhai", "didi", "kaam", "kura",
    "sakchhu", "sakcha", "parcha", "parne", "thik", "theek", "matra", "pani",
    "tara", "ani", "aba", "ajhai", "dherai", "thorai", "sunnus", "hernus",
    "bhannuhos", "namaskar", "ghar", "bato", "khushi", "dukha", "ramro",
    "bujhе", "bujhe", "bujhna", "sikne", "padhne", "khana", "pani", "sutne",
    "mero naam", "hajurlai", "hajur", "malai pani", "k cha", "k xa", "xa",
    "chha?", "hoina?", "lai", "bata", "sanga", "bhitra", "bahira", "mathi",
    "tala", "agadi", "pachhadi", "aile", "ahile", "bholi", "hijo", "astii",
}


def has_devanagari(text: str) -> bool:
    return any("ऀ" <= ch <= "ॿ" for ch in text)


def roman_nepali_hits(text: str) -> int:
    """How many romanized-Nepali words appear in this text."""
    tokens = re.findall(r"[a-zA-Z]+", (text or "").lower())
    return sum(1 for t in tokens if t in NE_ROMAN)


def looks_nepali(text: str) -> bool:
    """True for Devanagari or clearly romanized Nepali."""
    return has_devanagari(text) or roman_nepali_hits(text) > 0


def detect(text: str) -> str:
    """Return 'ne' or 'en'."""
    if has_devanagari(text):
        return "ne"
    tokens = re.findall(r"[a-zA-Z]+", text.lower())
    if any(t in NE_ROMAN for t in tokens):
        return "ne"
    return "en"


def same_language(a: str, b: str) -> bool:
    """Do two strings look like the same language? (used to catch mixed replies)"""
    return detect(a) == detect(b)


def pick(lang: str, en: str, ne: str) -> str:
    """Pick the reply string in the user's language (romanized Nepali for voice)."""
    return ne if lang == "ne" else en
