# Copied as-is from loginsilent1/buddy (assistant/nepali_date.py) — data credits below.
"""Bikram Sambat (Nepali) date conversion — offline, no internet, no library.

Nepali months are 29-32 days and the length is *not* a formula, so every converter
uses a table. This one embeds the month-length table for **BS 2000-2090
(AD 1943-04-14 .. 2034-04-13)**.

Data: `toolwix/nepali-calendar-dataset` (CC-BY-4.0), which is generated from the
month lengths of the open-source `nepali-date-converter 3.4.0` (MIT).
Anchor: BS 2000-01-01 = AD 1943-04-14.

Years after BS 2090 are projections — the real calendar is published yearly, so this
module refuses to guess outside its range instead of being confidently wrong.
"""
import datetime

MONTHS_EN = ["Baisakh", "Jestha", "Ashadh", "Shrawan", "Bhadra", "Ashwin",
             "Kartik", "Mangsir", "Poush", "Magh", "Falgun", "Chaitra"]
MONTHS_NE = ["बैशाख", "जेठ", "असार", "श्रावण", "भाद्र", "आश्विन",
             "कार्तिक", "मंसिर", "पौष", "माघ", "फाल्गुन", "चैत्र"]
MONTHS_ROMAN = ["baisakh", "jestha", "ashadh", "shrawan", "bhadra", "ashwin",
                "kartik", "mangsir", "poush", "magh", "falgun", "chaitra"]
WEEKDAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
               "Saturday", "Sunday"]
WEEKDAYS_NE = ["सोमबार", "मंगलबार", "बुधबार", "बिहीबार", "शुक्रबार",
               "शनिबार", "आइतबार"]
WEEKDAYS_ROMAN = ["sombaar", "mangalbaar", "budhabaar", "bihibaar", "shukrabaar",
                  "shanibaar", "aitabaar"]

ANCHOR_AD = datetime.date(1943, 4, 14)      # BS 2000-01-01
ANCHOR_BS = (2000, 1, 1)

# BS year -> 12 month lengths (Baisakh .. Chaitra)
_MONTH_DAYS = {
    2000: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2001: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2002: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2003: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2004: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2005: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2006: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2007: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2008: [31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 29, 31],
    2009: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2010: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2011: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2012: [31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 30, 30],
    2013: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2014: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2015: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2016: [31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 30, 30],
    2017: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2018: [31, 32, 31, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2019: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2020: [31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30],
    2021: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2022: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30],
    2023: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2024: [31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30],
    2025: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2026: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2027: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2028: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2029: [31, 31, 32, 31, 32, 30, 30, 29, 30, 29, 30, 30],
    2030: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2031: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2032: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2033: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2034: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2035: [30, 32, 31, 32, 31, 31, 29, 30, 30, 29, 29, 31],
    2036: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2037: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2038: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2039: [31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 30, 30],
    2040: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2041: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2042: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2043: [31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 30, 30],
    2044: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2045: [31, 32, 31, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2046: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2047: [31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30],
    2048: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2049: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30],
    2050: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2051: [31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30],
    2052: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2053: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30],
    2054: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2055: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2056: [31, 31, 32, 31, 32, 30, 30, 29, 30, 29, 30, 30],
    2057: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2058: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2059: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2060: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2061: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2062: [30, 32, 31, 32, 31, 31, 29, 30, 29, 30, 29, 31],
    2063: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2064: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2065: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2066: [31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 29, 31],
    2067: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2068: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2069: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2070: [31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 30, 30],
    2071: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2072: [31, 32, 31, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2073: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2074: [31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30],
    2075: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2076: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30],
    2077: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2078: [31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30],
    2079: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2080: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30],
    2081: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2082: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2083: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2084: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2085: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2086: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2087: [31, 31, 32, 31, 31, 31, 30, 30, 29, 30, 30, 30],
    2088: [30, 31, 32, 32, 30, 31, 30, 30, 29, 30, 30, 30],
    2089: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 30, 30],
    2090: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 30, 30],
}

MIN_YEAR = min(_MONTH_DAYS)
MAX_YEAR = max(_MONTH_DAYS)


class OutOfRange(ValueError):
    """The date is outside BS 2000-2090 (we refuse to guess)."""


def month_days(year, month):
    """Length of one BS month (29-32)."""
    if year not in _MONTH_DAYS:
        raise OutOfRange(f"BS {year} is outside {MIN_YEAR}-{MAX_YEAR}")
    if not 1 <= month <= 12:
        raise ValueError(f"month must be 1-12, not {month}")
    return _MONTH_DAYS[year][month - 1]


def year_days(year):
    return sum(_MONTH_DAYS.get(year) or []) or 0


def ad_to_bs(ad_date):
    """Gregorian date -> (bs_year, bs_month, bs_day)."""
    if isinstance(ad_date, datetime.datetime):
        ad_date = ad_date.date()
    delta = (ad_date - ANCHOR_AD).days
    if delta < 0:
        raise OutOfRange(f"{ad_date} is before BS {MIN_YEAR}-01-01")
    year, month, day = ANCHOR_BS
    while True:
        if year not in _MONTH_DAYS:
            raise OutOfRange(f"{ad_date} is after BS {MAX_YEAR}-12-{_MONTH_DAYS[MAX_YEAR][11]}")
        in_month = _MONTH_DAYS[year][month - 1]
        if delta < in_month - day + 1:
            return year, month, day + delta
        delta -= in_month - day + 1
        day = 1
        month += 1
        if month > 12:
            month = 1
            year += 1


def bs_to_ad(year, month=None, day=None):
    """BS date -> datetime.date."""
    if isinstance(year, (tuple, list)):
        year, month, day = year
    if year not in _MONTH_DAYS:
        raise OutOfRange(f"BS {year} is outside {MIN_YEAR}-{MAX_YEAR}")
    month = int(month or 1)
    day = int(day or 1)
    if not 1 <= month <= 12:
        raise ValueError(f"month must be 1-12, not {month}")
    if not 1 <= day <= _MONTH_DAYS[year][month - 1]:
        raise ValueError(f"{MONTHS_EN[month - 1]} {year} has "
                         f"{_MONTH_DAYS[year][month - 1]} days, not {day}")
    total = sum(sum(_MONTH_DAYS[y]) for y in range(MIN_YEAR, year))
    total += sum(_MONTH_DAYS[year][:month - 1])
    return ANCHOR_AD + datetime.timedelta(days=total + day - 1)


def today_bs(d=None):
    return ad_to_bs(d or datetime.date.today())


def _np_digits(text):
    return "".join(chr(ord(c) + 0x0966 - 0x30) if "0" <= c <= "9" else c for c in str(text))


def format_bs(bs, lang="en", digits="ascii"):
    """(2082, 9, 11) -> '2082 Poush 11' / '२०८२ पौष ११'."""
    year, month, day = bs
    if lang == "ne":
        text = f"{_np_digits(year) if digits == 'ne' else year} " \
               f"{MONTHS_NE[month - 1]} " \
               f"{_np_digits(day) if digits == 'ne' else day}"
    else:
        text = f"{year} {MONTHS_EN[month - 1]} {day}"
    return text


def weekday(ad_date, lang="en"):
    idx = ad_date.weekday()
    return (WEEKDAYS_NE if lang == "ne" else WEEKDAYS_EN)[idx]


def describe(d=None, lang="en"):
    """Human line: 'Aaja 2082 Poush 11, Shanibaar' / 'Today is 2082 Poush 11'."""
    d = d or datetime.date.today()
    y, m, day = ad_to_bs(d)
    if lang == "ne":
        return f"Aaja {_np_digits(y)} {MONTHS_NE[m - 1]} {_np_digits(day)} gate, " \
               f"{WEEKDAYS_NE[d.weekday()]}."
    return f"Today is {y} {MONTHS_EN[m - 1]} {day} ({WEEKDAYS_EN[d.weekday()]}), " \
           f"{d.strftime('%d %B %Y')} AD."


def parse_bs(text):
    """'2082-09-11', '2082/9/11', '2082 poush 11' -> (y, m, d). Raises ValueError."""
    import re
    t = (text or "").lower().strip()
    m = re.search(r"(\d{4})\s*[-/ ]\s*(\d{1,2})\s*[-/ ]\s*(\d{1,2})", t)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    m = re.search(r"(\d{4})\s+([a-z]+)\s+(\d{1,2})", t)
    if m:
        year, name, day = int(m.group(1)), m.group(2), int(m.group(3))
        name = name.rstrip(".")
        for i, (en, ne, ro) in enumerate(zip(MONTHS_EN, MONTHS_NE, MONTHS_ROMAN), 1):
            if name in (en.lower(), ne, ro) or name.startswith(ro[:4]):
                return year, i, day
    raise ValueError(f"cannot read a Nepali date in {text!r}")


def days_until(ad_date, start=None):
    start = start or datetime.date.today()
    return (ad_date - start).days


def fiscal_year(d=None):
    """Nepal's fiscal year runs Shrawan 1 .. Ashadh end (2082/83 style)."""
    y, m, _day = ad_to_bs(d or datetime.date.today())
    if m >= 4:
        return y, y + 1
    return y - 1, y


def render_status(d=None):
    d = d or datetime.date.today()
    y, m, day = ad_to_bs(d)
    fy = fiscal_year(d)
    return (f"{y} {MONTHS_EN[m - 1]} {day} · {WEEKDAYS_EN[d.weekday()]} · "
            f"{d.strftime('%Y-%m-%d')} AD · FY {fy[0]}/{str(fy[1])[2:]}")
