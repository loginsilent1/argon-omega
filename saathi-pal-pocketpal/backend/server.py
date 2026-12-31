#!/usr/bin/env python3
"""Saathi Pal (PocketPal-style edition) — a 100% offline local-AI chat for phones and PCs.

Edition layout: this file is the BACKEND (a copy of the repo-root app.py).
The FRONTEND lives in ../frontend/ (index.html + styles.css + app.js) and is
served at /static/; the built-in HTML_PAGE in this file remains as a fallback
when the frontend folder is missing.

Design targets (see README.md):
  * runs on a 1 GB RAM phone (Termux/Android) and on any PC, same code;
  * the Python server itself uses only the standard library (~20 MB RAM) —
    model weights live in the llama.cpp engine — in-process (PocketPal-style,
    via llama-cpp-python) when available, else a memory-mapped llama-server;
  * greetings, pure math, simple facts and premise corrections are answered
    instantly WITHOUT booting llama-server (the old app cold-booted a 4B
    model just to say hello — TTFT ~51 s);
  * false-premise questions ("nepal is richest country … yes") are corrected
    deterministically instead of being agreed with by a 0.5B model;
  * no model downloads are cached into a long-term "reflex" database, so a
    wrong model answer can never be replayed forever.

Run:  python3 app.py        (http://127.0.0.1:8080 — LAN access on 0.0.0.0)
Env:  ARGON_PORT, ARGON_HOST, ARGON_MODEL, ARGON_LLAMA_BIN,
      ARGON_MODELS_DIR, ARGON_CTX (default 1024), ARGON_TOKEN (optional)
"""

from __future__ import annotations

import ast
import atexit
import datetime
import base64
import gc
import gzip
import io
import json
import operator
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from models_catalog import MODELS, detect_ram_mb, fits_ram, get_model, recommend, win_phys_ram_mb

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.join(os.path.dirname(BASE_DIR), "frontend")
MODELS_DIR = os.environ.get("ARGON_MODELS_DIR") or os.path.join(BASE_DIR, "models")
HOST = os.environ.get("ARGON_HOST", "0.0.0.0")
try:
    PORT = int(os.environ.get("ARGON_PORT", "8080"))
except ValueError:
    PORT = 8080
CTX_SIZE = os.environ.get("ARGON_CTX", "1024")

# Runtime settings edited from the Settings page (PocketPal-style cards).
# ctx/mlock/mmap/repack apply to the next llama-server launch.
SETTINGS = {
    "ctx": int(CTX_SIZE) if str(CTX_SIZE).isdigit() else 1024,
    "mlock": False,
    "mmap": True,
    "repack": False,
    "serve_api": False,
    "allow_network": False,
    "api_key": "",
    "gen": {},        # global generation defaults (filled below)
}

# --- Generation settings (PocketPal-style, per-pal overrides + global) ---
# GEN_DEFAULTS mirrors the behaviour before Pals existed (temp 0.3,
# max_tokens 256) so "No Pal" chats are unchanged. GEN_SYSTEM_DEFAULTS are
# PocketPal's factory values, used by "Reset to System Defaults".
GEN_DEFAULTS = {
    "n_predict": 256, "include_thinking": True, "temperature": 0.3,
    "top_k": 40, "top_p": 0.95, "min_p": 0.05,
    "xtc_threshold": 0.1, "xtc_probability": 0.0, "typical_p": 1.0,
    "penalty_last_n": 64, "penalty_repeat": 1.0, "penalty_freq": 0.0,
    "penalty_present": 0.0, "mirostat": 0, "seed": -1, "jinja": False,
}
GEN_SYSTEM_DEFAULTS = dict(GEN_DEFAULTS, n_predict=0, temperature=0.7, jinja=True)
SETTINGS["gen"] = dict(GEN_DEFAULTS)

_GEN_INT = {"n_predict": (0, 8192), "top_k": (0, 200), "penalty_last_n": (0, 512),
            "mirostat": (0, 2), "seed": (-1, 2147483647)}
_GEN_FLOAT = {"temperature": (0.0, 2.0), "top_p": (0.0, 1.0), "min_p": (0.0, 1.0),
              "xtc_threshold": (0.0, 1.0), "xtc_probability": (0.0, 1.0),
              "typical_p": (0.0, 1.0), "penalty_repeat": (0.0, 2.0),
              "penalty_freq": (-2.0, 2.0), "penalty_present": (-2.0, 2.0)}
_GEN_BOOL = ("include_thinking", "jinja")


def _clean_gen(base: dict, patch) -> dict:
    """Merge `patch` over `base`, keeping only known keys, clamped."""
    out = dict(base)
    if not isinstance(patch, dict):
        return out
    for key, (lo, hi) in _GEN_INT.items():
        if key in patch:
            try:
                out[key] = max(lo, min(hi, int(patch[key])))
            except (TypeError, ValueError):
                pass
    for key, (lo, hi) in _GEN_FLOAT.items():
        if key in patch:
            try:
                out[key] = max(lo, min(hi, float(patch[key])))
            except (TypeError, ValueError):
                pass
    for key in _GEN_BOOL:
        if key in patch:
            out[key] = bool(patch[key])
    return out


TALENT_DEFAULTS = {"html_preview": False, "math": True, "datetime": True,
                   "web_search": True, "read_page": True}
PAL_COLORS = ("grey", "mono", "sky", "blue", "green", "pink", "orange", "wine")


def _settings_view() -> dict:
    """Public settings for the UI/status (never leaks the API key itself)."""
    return {
        "ctx": SETTINGS["ctx"],
        "mlock": SETTINGS["mlock"],
        "mmap": SETTINGS["mmap"],
        "repack": SETTINGS["repack"],
        "serve_api": SETTINGS["serve_api"],
        "allow_network": SETTINGS["allow_network"],
        "has_api_key": bool(SETTINGS["api_key"]),
        "gen": dict(SETTINGS["gen"]),
    }


def _reload_llama() -> None:
    """Stop the running llama-server so the next message relaunches it
    with the current model + settings."""
    global _loaded_file
    with _llama_lock:
        _stop_llama_locked()
        _loaded_file = None
TOKEN = os.environ.get("ARGON_TOKEN", "")
LLAMA_URL = "http://127.0.0.1:8081/v1/chat/completions"
LLAMA_HEALTH = "http://127.0.0.1:8081/health"
_llama_port: int | None = None    # actual port of the spawned llama-server
_engine_last_error: str | None = None  # last engine failure (surfaced in UI/status)
_server_err_tail: list[str] = []  # last stderr lines of the spawned llama-server
BOOT_TIME = time.time()

SYSTEM_PROMPT = (
    "You are Saathi Pal, a friendly offline AI companion on a small phone. "
    "Answer directly and concisely in plain language. "
    "Verify the premise before agreeing: if the user's statement is false, "
    "say so politely and correct it. Never agree with a claim just because "
    "the user asserted it (for example a trailing 'yes'). If you are not "
    "sure, say so instead of guessing."
)

# ---------------------------------------------------------------- instant --
_SMALLTALK = {
    "hi": "Hello! How can I help you today?",
    "hello": "Hello! I'm ready—what would you like to build or ask?",
    "hey": "Hey! How can I assist you?",
    "hello there": "Hello! I'm ready—what would you like to build or ask?",
    "hi there": "Hello! How can I help you today?",
    "hey there": "Hey! How can I assist you?",
    "good morning": "Good morning! How can I help you today?",
    "good afternoon": "Good afternoon! How can I help you today?",
    "good evening": "Good evening! How can I help you today?",
    "good night": "Good night! I'm here whenever you need me.",
    "how are you": "I'm up and running locally — ready when you are. How can I help?",
    "who are you": "I am Saathi Pal, your 100% offline AI companion running on this device.",
    "what is your name": "I am Saathi Pal, your 100% offline AI companion running on this device.",
    "what can you do": "I can chat offline, do math instantly, answer country and Nepal facts, unit conversions and Nepali dates from a built-in offline knowledge base, and — once you download a model — answer general questions and write code. Everything stays on this device.",
    "help": "Ask any question, or try math like 17*24+9. Tap Models to download the phone-sized AI model (about 400 MB).",
    "thanks": "You're welcome! Let me know if you need anything else.",
    "thank you": "You're welcome! Happy to help.",
    "thanks a lot": "You're welcome! Let me know if you need anything else.",
    "bye": "Goodbye! I'm here whenever you need me.",
    "goodbye": "Goodbye! I'm here whenever you need me.",
}

_FACTS = {
    "capital of nepal": "The capital of Nepal is Kathmandu.",
    "capital of india": "The capital of India is New Delhi.",
    "capital of france": "The capital of France is Paris.",
    "capital of japan": "The capital of Japan is Tokyo.",
    "capital of china": "The capital of China is Beijing.",
    "capital of australia": "The capital of Australia is Canberra.",
    "capital of canada": "The capital of Canada is Ottawa.",
    "capital of germany": "The capital of Germany is Berlin.",
    "capital of the usa": "The capital of the USA is Washington, D.C.",
    "capital of the united states": "The capital of the United States is Washington, D.C.",
    "capital of the uk": "The capital of the UK is London.",
    "capital of england": "The capital of England is London.",
    "largest planet": "Jupiter is the largest planet in our solar system.",
    "smallest planet": "Mercury is the smallest planet in our solar system.",
    "largest ocean": "The Pacific Ocean is the largest ocean on Earth.",
    "boiling point of water": "Water boils at 100 °C (212 °F) at sea-level pressure.",
    "freezing point of water": "Water freezes at 0 °C (32 °F) at sea-level pressure.",
    "speed of light": "Light travels at 299,792,458 m/s in a vacuum (about 300,000 km/s).",
    "number of continents": "There are seven continents.",
    "how many days in a year": "A year has 365 days (366 in a leap year).",
    "days in a year": "A year has 365 days (366 in a leap year).",
    "largest country": "By land area, the largest country is Russia.",
}

_RICHEST_FACT = (
    "By nominal GDP, the largest economy is the United States. Per person "
    "(GDP per capita), small high-income states such as Luxembourg, "
    "Singapore and Qatar rank highest — so 'richest country' depends on "
    "whether you mean total economy or income per person."
)
_POOREST_FACT = (
    "By GDP per capita, the lowest-ranked countries are places such as "
    "South Sudan, Burundi and the Central African Republic (the exact "
    "order depends on the year and measure used)."
)


def _norm_key(prompt: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", (prompt or "").lower())).strip()


def _premise_correction_reply(prompt: str) -> str | None:
    """Correct leading richest/poorest-country assertions deterministically.

    Small models are sycophantic with these ("Nepal is richest, yes" ->
    "True.", and the opposite premise -> "Yes."). This runs before any model.
    """
    text = re.sub(r"\s+", " ", (prompt or "").strip().lower())
    sup = r"(richest|richesht|wealthiest|poorest|poorrest)"
    m = re.search(r"\b([a-z][a-z ]*?)\s+is\s+(?:the\s+)?" + sup + r"\b", text)
    if m:
        subject, superlative = m.group(1).strip(), m.group(2)
    else:
        m = re.search(r"\b(?:is|are)\s+([a-z][a-z ]*?)\s+(?:the\s+)?" + sup + r"\b", text)
        if not m:
            return None
        subject, superlative = m.group(1).strip(), m.group(2)
    filler = re.compile(r"^(?:please\s+)?(?:is|are|do|does|did|was|were|tell me|say|confirm|so|hey|yes|no|well|remember that|remember)[\s,]*")
    while True:
        stripped = filler.sub("", subject).strip()
        if stripped == subject:
            break
        subject = stripped
    kind = "richest" if superlative in ("richest", "richesht", "wealthiest") else "poorest"
    fact = _RICHEST_FACT if kind == "richest" else _POOREST_FACT
    if subject in ("what", "who", "which", "how", "where", "when") or not subject:
        return f"It depends on the measure. {fact}"
    display = subject.upper() if subject in ("usa", "uk", "uae") else subject.title()
    nepal_note = " Nepal is a lower-middle-income country, so it is near neither extreme." if "nepal" in subject else ""
    if kind == "richest":
        if subject in ("united states", "usa", "america", "united states of america"):
            return f"Yes — by nominal GDP. {fact}"
        return f"No — {display} is not the richest country in the world. {fact}{nepal_note}"
    if subject in ("south sudan", "burundi", "central african republic"):
        return f"Yes — it is among the lowest by GDP per capita. {fact}"
    return f"No — {display} is not the poorest country in the world. {fact}{nepal_note}"


_SAFE_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
    ast.USub: operator.neg, ast.UAdd: operator.pos,
}


def _eval_math_node(node):
    if isinstance(node, ast.Expression):
        return _eval_math_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
        left, right = _eval_math_node(node.left), _eval_math_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("exponent too large")
        return _SAFE_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
        return _SAFE_OPS[type(node.op)](_eval_math_node(node.operand))
    raise ValueError("unsupported expression")


def _fmt_num(value) -> str:
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return f"{value:.10g}"


def solve_math(prompt: str) -> str | None:
    text = (prompt or "").strip()
    m = re.search(r"(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)", text, re.I)
    if m:
        return _fmt_num(float(m.group(1)) / 100 * float(m.group(2)))
    clean = re.sub(r"^(what\s+is|calculate|solve|evaluate)\s+", "", text, flags=re.I).strip()
    clean = clean.rstrip("?= ").strip()
    if not clean or len(clean) > 200 or not re.fullmatch(r"[\d\s+\-*/%().^]+", clean):
        return None
    clean = clean.replace("^", "**").replace("×", "*").replace("÷", "/")
    try:
        return _fmt_num(_eval_math_node(ast.parse(clean, mode="eval")))
    except Exception:
        return None


# ------------------------------------------------- offline knowledge base --
# Facts copied from loginsilent1/buddy (its kbdata/*.json.gz packs and
# nepali_date.py): ~36k facts about countries, Nepal's provinces/districts,
# cities, units (incl. Nepali ropani/aana/dharni), Nepali phrases, formulas
# and constants — ~525 KB on disk, loaded lazily, answered without a model.
KB_DIR = os.path.join(BASE_DIR, "kbdata")
try:
    import nepali_date as _nepali_date
except Exception:  # pragma: no cover - ships with the repo, stays optional
    _nepali_date = None
try:
    import buddy_commands as _buddy_commands
except Exception:  # pragma: no cover - ships with the repo, stays optional
    _buddy_commands = None

_KB_CACHE: dict[str, object] = {}
_KB_MISSING: set[str] = set()
_CITY_INDEX: dict[str, tuple[str, str, list]] | None = None
_ISO_NAMES: dict[str, str] | None = None


def _kb_pack(name: str):
    """Load a kbdata/*.json.gz pack lazily; None when absent/unreadable."""
    if name in _KB_CACHE:
        return _KB_CACHE[name]
    if name in _KB_MISSING:
        return None
    try:
        with gzip.open(os.path.join(KB_DIR, name + ".json.gz"),
                       "rt", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        _KB_MISSING.add(name)
        return None
    _KB_CACHE[name] = data
    return data


def _kb_facts_count() -> int:
    try:
        with open(os.path.join(KB_DIR, "index.json"), encoding="utf-8") as fh:
            return int(json.load(fh).get("facts") or 0)
    except Exception:
        return 0


def _kb_flat(s: str) -> str:
    """Lowercased, accent-stripped text for forgiving name matching."""
    return "".join(c for c in unicodedata.normalize("NFKD", s or "")
                   if not unicodedata.combining(c)).lower()


def _kb_int(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


_COUNTRY_ALIASES = {
    "america": "united states", "usa": "united states", "us": "united states",
    "united states of america": "united states",
    "uk": "united kingdom", "britain": "united kingdom",
    "england": "united kingdom", "uae": "united arab emirates",
    "holland": "netherlands",
}


def _kb_country(name: str):
    """(display name, record) for a country name, else None."""
    world = _kb_pack("world")
    if not world:
        return None
    key = _kb_flat(re.sub(r"^the\s+", "", (name or "").strip()))
    key = _COUNTRY_ALIASES.get(key, key)
    for cand, rec in world.items():
        if _kb_flat(cand) == key:
            return cand, rec
    return None


def _kb_country_name(cc: str) -> str:
    global _ISO_NAMES
    if _ISO_NAMES is None:
        _ISO_NAMES = {}
        for cand, rec in (_kb_pack("world") or {}).items():
            iso = str(rec.get("iso") or "").upper()
            if iso:
                _ISO_NAMES[iso] = cand
    return _ISO_NAMES.get((cc or "").upper(), cc or "")


def _kb_city(name: str):
    """(country code, region, [city, population, lat, lon]) or None."""
    global _CITY_INDEX
    if _CITY_INDEX is None:
        pack = _kb_pack("cities")
        if not pack:
            return None
        idx: dict[str, tuple[str, str, list]] = {}
        for region_key, entries in pack.items():
            cc, _, region = region_key.partition("|")
            for entry in entries or []:
                idx.setdefault(_kb_flat(str(entry[0])), (cc, region, entry))
        _CITY_INDEX = idx
    return _CITY_INDEX.get(_kb_flat((name or "").strip()))


def _kb_date(t: str) -> str | None:
    """Nepali (BS) date questions — today, AD<->BS conversion, fiscal year."""
    nd = _nepali_date
    if nd is None:
        return None
    today = datetime.date.today()
    nepali_hint = bool(re.search(r"(nepali|nepalee|bikram|\bbs\b|miti)", t))
    date_word = bool(re.search(r"\b(date|miti|today|aaja|new year)\b", t))
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m and re.search(r"(english|gregorian|\bad\b)", t):
        bs = nd.parse_bs(m.group(0))
        ad = nd.bs_to_ad(*bs)
        return f"{nd.format_bs(bs)} BS is {ad.strftime('%d %B %Y')} AD."
    if m and nepali_hint:
        ad = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return f"{ad.strftime('%d %B %Y')} AD is {nd.format_bs(nd.ad_to_bs(ad))} BS."
    if "fiscal year" in t and (nepali_hint or "nepal" in t):
        fy = nd.fiscal_year(today)
        return (f"Nepal's current fiscal year is {fy[0]}/{str(fy[1])[2:]} BS "
                f"(runs Shrawan to Ashadh).")
    if re.search(r"days until.*new year", t) and nepali_hint:
        y, _, _ = nd.today_bs(today)
        nxt = nd.bs_to_ad(y + 1, 1, 1)
        return (f"Nepali New Year ({y + 1} BS) is in {nd.days_until(nxt, today)} days "
                f"— {nxt.strftime('%d %B %Y')} AD.")
    if nepali_hint and date_word:
        bs = nd.format_bs(nd.today_bs(today))
        return f"Today's Nepali date is {bs} BS ({today.strftime('%d %B %Y')} AD)."
    if re.search(r"what (is )?(the )?(day|date)|today'?s date|date today|day is it", t):
        return (nd.describe(today)
                + f" In Nepali: {nd.format_bs(nd.today_bs(today))} BS.")
    return None


_UNIT_ALIASES = {
    "kilometer": "km", "kilometers": "km", "kilometre": "km", "kilometres": "km",
    "meter": "m", "meters": "m", "metre": "m", "metres": "m",
    "centimeter": "cm", "centimeters": "cm", "centimetre": "cm", "centimetres": "cm",
    "millimeter": "mm", "millimeters": "mm", "millimetre": "mm", "millimetres": "mm",
    "kilogram": "kg", "kilograms": "kg", "gram": "g", "grams": "g",
    "inch": "in", "inches": "in", "feet": "ft", "foot": "ft",
    "second": "s", "seconds": "s", "sec": "s", "secs": "s",
    "fahrenheit": "f", "celsius": "c", "kelvin": "k",
}


def _kb_unit_key(u: str) -> str:
    u = re.sub(r"^(degrees?|°)\s*", "", (u or "").strip()).strip("°").strip()
    return _UNIT_ALIASES.get(u, u)


def _unit_label(key: str, raw: str) -> str:
    return f"°{key.upper()}" if key in ("c", "f") else raw


def _kb_convert(t: str) -> str | None:
    """'convert 72 fahrenheit to celsius', '5 km to miles', '1 ropani to sqm'."""
    m = re.match(r"^(?:convert\s+)?(-?\d+(?:\.\d+)?)\s*([a-z°/ ]+?)\s+"
                 r"(?:to|in)\s+([a-z°/ ]+?)\s*$", t.rstrip("?"))
    if not m:
        return None
    n = float(m.group(1))
    a_raw, b_raw = m.group(2).strip(), m.group(3).strip()
    a, b = _kb_unit_key(a_raw), _kb_unit_key(b_raw)
    if a == b:
        return None
    temp = {"c", "f", "k"}
    if a in temp or b in temp:
        if a not in temp or b not in temp:
            return None

        def _to_c(v, u):
            return v if u == "c" else (v - 32) * 5 / 9 if u == "f" else v - 273.15

        def _from_c(v, u):
            return v if u == "c" else v * 9 / 5 + 32 if u == "f" else v + 273.15

        val = round(_from_c(_to_c(n, a), b), 2)
        return (f"{_fmt_num(n)} {_unit_label(a, a_raw)} is {_fmt_num(val)} "
                f"{_unit_label(b, b_raw)}.")
    for table in (_kb_pack("units") or {}).values():
        if isinstance(table, dict) and a in table and b in table:
            val = float(f"{n * float(table[a]) / float(table[b]):.6g}")
            return f"{_fmt_num(n)} {a_raw} is {_fmt_num(val)} {b_raw}."
    return None


def _kb_phrase(t: str) -> str | None:
    """English <-> Nepali phrasebook questions."""
    phrases = _kb_pack("phrases")
    if not phrases:
        return None
    en_to_ne = phrases.get("en_to_ne") or {}
    m = re.search(r"how do (?:i|you) say (.+?)(?:\s+in nepali)?\s*$", t.rstrip("?"))
    if m:
        hit = en_to_ne.get(m.group(1).strip().lower())
        if hit:
            return f"“{m.group(1).strip()}” in Nepali is {hit}."
        return None
    m = re.match(r"^(.+?)\s+in nepali\s*$", t)
    if m:
        hit = en_to_ne.get(m.group(1).strip().lower())
        if hit:
            return f"“{m.group(1).strip()}” in Nepali is {hit}."
    m = re.search(r"what does (.+?) mean\s*$", t.rstrip("?"))
    if m:
        probe = m.group(1).strip().lower()
        for ne, en in (phrases.get("ne_to_en") or {}).items():
            if ne.lower().startswith(probe) or f"({probe})" in ne.lower():
                return f"{ne} means “{en}”."
    return None


def _kb_math_fact(t: str) -> str | None:
    """Formulas and named constants from the math pack."""
    math = _kb_pack("math")
    if not math:
        return None
    formulas = math.get("formulas") or {}
    m = re.search(r"(?:formula|equation)\s+(?:for|of)\s+(.+?)\s*$", t.rstrip("?"))
    if m:
        topic = re.sub(r"^the\s+", "", m.group(1).strip().lower())
        hit = formulas.get(topic)
        if hit:
            return f"The formula for {topic} is {hit}."
        return None
    constants = math.get("constants") or {}
    aliases = {
        "pi": "pi", "golden ratio": "golden ratio", "avogadro": "avogadro",
        "gravity": "gravity (m/s²)", "speed of light": "speed of light (m/s)",
        "light year": "light year (km)", "earth radius": "earth radius (km)",
    }
    m = re.match(r"^(?:what is|what's|value of|give me)\s+(?:the\s+)?"
                 r"(?:value of\s+)?(.+?)(?:\s+value)?\s*$", t.rstrip("?"))
    if m:
        topic = m.group(1).strip().lower()
        key = aliases.get(topic)
        if key and key in constants:
            label = "π (pi)" if key == "pi" else topic
            return f"The value of {label} is {_fmt_num(float(constants[key]))}."
    return None


def _kb_nepal(t: str) -> str | None:
    """Nepal provinces/districts/headquarters questions."""
    pack = _kb_pack("nepal")
    if not pack:
        return None
    provinces = pack.get("provinces") or {}

    def prov_key(name: str):
        key = _kb_flat(re.sub(r"\s+province$", "", (name or "").strip()))
        for p in provinces:
            if _kb_flat(p) == key:
                return p
        return None

    m = re.search(r"how many provinces(?:\s+(?:in|does))\s+([a-z ]+?)\s*$", t)
    if "how many provinces" in t and (not m or "nepal" in m.group(1)):
        names = ", ".join(f"{p} (HQ: {provinces[p].get('headquarters', '?')})"
                          for p in provinces)
        return f"Nepal has {len(provinces)} provinces: {names}."
    if "how many districts" in t and "nepal" in t:
        n = (pack.get("counts") or {}).get("districts", 77)
        return f"Nepal has {n} districts."
    m = re.search(r"how many districts (?:in|are in|does)\s+([a-z ]+?)\s*$", t)
    if m:
        p = prov_key(m.group(1))
        if p:
            ds = provinces[p].get("districts") or []
            return f"{p} Province has {len(ds)} districts."
    m = re.search(r"(?:districts? (?:in|of)|list (?:the )?districts (?:in|of))\s+"
                  r"([a-z ]+?)\s*$", t)
    if m:
        p = prov_key(m.group(1))
        if p:
            ds = provinces[p].get("districts") or []
            return f"{p} Province has {len(ds)} districts: {', '.join(ds)}."
    m = re.search(r"(?:which province is|what province is|in which province is|"
                  r"province of)\s+(.+?)(?:\s+in)?\s*$", t)
    if m:
        name = re.sub(r"\s+district$", "", m.group(1).strip())
        for d, p in (pack.get("districts") or {}).items():
            if _kb_flat(d) == _kb_flat(name):
                return f"{d} District is in {p} Province."
        city = _kb_city(name)
        if city:
            _, region, entry = city
            return f"{entry[0]} is in {region}."
        return None
    m = re.search(r"(?:headquarters|hq|capital)\s+of\s+(.+?)(?:\s+province)?\s*$", t)
    if m:
        p = prov_key(m.group(1))
        if p:
            return (f"The headquarters of {p} Province is "
                    f"{provinces[p].get('headquarters', '?')}.")
    return None


def _kb_country_answer(t: str) -> str | None:
    """Capital/currency/population/area/code/language/border/where/about."""
    s = t.rstrip("?").strip()

    def subj(group1: str) -> str:
        return re.sub(r"\s+(please|tell me)$", "", group1.strip()).rstrip(" ?")

    m = re.search(r"capital(?:\s+city)?\s+(?:of|in)\s+(.+)$", s)
    if m:
        hit = _kb_country(subj(m.group(1)))
        if hit:
            return f"The capital of {hit[0]} is {hit[1].get('capital', '?')}."
        return None
    m = re.search(r"currenc(?:y|ies)\s+(?:of|in)\s+(.+)$", s)
    if m:
        hit = _kb_country(subj(m.group(1)))
        if hit:
            return f"The currency of {hit[0]} is {hit[1].get('currency', '?')}."
        return None
    m = re.search(r"(?:what\s+)?languages?\s+(?:do they speak in|spoken in|of|in)\s+(.+)$", s)
    if m:
        hit = _kb_country(subj(m.group(1)))
        if hit:
            return f"The main language(s) of {hit[0]}: {hit[1].get('languages', '?')}."
        return None
    m = (re.search(r"population\s+(?:of|in)\s+(.+)$", s)
         or re.search(r"how many people\s+(?:live\s+)?(?:in\s+|are in\s+)?(.+)$", s))
    if m:
        hit = _kb_country(subj(m.group(1)))
        if hit and _kb_int(hit[1].get("population")):
            return (f"The population of {hit[0]} is about "
                    f"{_kb_int(hit[1].get('population')):,}.")
        city = _kb_city(subj(m.group(1)))
        if city:
            return (f"The population of {city[2][0]} is about "
                    f"{_kb_int(city[2][1]):,}.")
        return None
    m = (re.search(r"(?:area|size)\s+(?:of\s+)?(.+?)(?:\s+in\s+(?:sq|square)\s*\w+)?$", s)
         or re.search(r"how big is\s+(.+)$", s))
    if m:
        hit = _kb_country(subj(m.group(1)))
        if hit and _kb_int(hit[1].get("area_km2")):
            return (f"The area of {hit[0]} is "
                    f"{_kb_int(hit[1].get('area_km2')):,} km².")
        return None
    m = re.search(r"(?:calling|phone|dialling|dialing)\s+code\s+(?:of|for|in)\s+(.+)$", s)
    if m:
        hit = _kb_country(subj(m.group(1)))
        if hit:
            return f"The calling code of {hit[0]} is {hit[1].get('calling_code', '?')}."
        return None
    m = re.search(r"(?:which|what|how many)\s+countries\s+"
                  r"(?:border|surround|are next to)\s+(.+)$", s)
    if m:
        hit = _kb_country(subj(m.group(1)))
        if hit:
            n = _kb_int(hit[1].get("borders"))
            if n == 0:
                return f"{hit[0]} has no land neighbours — it is an island country."
            return f"{hit[0]} shares land borders with {n} countries."
        return None
    m = re.search(r"where (?:is|are)\s+(.+?)(?:\s+located)?$", s)
    if m:
        name = subj(m.group(1))
        city = _kb_city(name)
        if city:
            cc, region, entry = city
            return (f"{entry[0]} is in {region}, {_kb_country_name(cc)} "
                    f"(population about {_kb_int(entry[1]):,}; "
                    f"coordinates {entry[2]}, {entry[3]}).")
        hit = _kb_country(name)
        if hit:
            rec = hit[1]
            return (f"{hit[0]} is in {rec.get('subregion', '')}, {rec.get('region', '')}. "
                    f"Its capital is {rec.get('capital', '?')}.")
        return None
    m = re.search(r"(?:tell me about|what is|what's|info about|about)\s+(.+)$", s)
    if m:
        hit = _kb_country(subj(m.group(1)))
        if hit:
            rec = hit[1]
            line = (f"{hit[0]} — capital {rec.get('capital', '?')}, population about "
                    f"{_kb_int(rec.get('population')):,}, currency "
                    f"{rec.get('currency', '?')}, languages {rec.get('languages', '?')}.")
            if rec.get("landlocked"):
                line += " It is a landlocked country."
            return line
    return None


def _kb_reply(prompt: str, allow_datetime: bool = True,
              allow_math: bool = True) -> str | None:
    """Buddy knowledge-base answers, or None to fall through to the model."""
    t = re.sub(r"\s+", " ", (prompt or "").strip().lower())
    if not t:
        return None
    fns = []
    if allow_datetime:
        fns.append(_kb_date)
    fns += [_kb_convert, _kb_phrase]
    if allow_math:
        fns.append(_kb_math_fact)
    fns += [_kb_nepal, _kb_country_answer]
    try:
        for fn in fns:
            hit = fn(t)
            if hit:
                return hit
    except Exception:
        return None
    return None


_READ_PAGE_RE = re.compile(r"(?:read|open|summarise|summarize|fetch|get)\s+"
                           r"(https?://[^\s<>\"']+)", re.I)


def _read_url_text(url: str) -> str:
    """Fetch a public web page and return its visible text (truncated)."""
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Saathi Pal; offline-first chat)"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = resp.read(300_000)
    text = raw.decode("utf-8", errors="replace")
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:6000]


def _try_read_page(prompt: str) -> tuple[str, str] | None:
    """"read https://…" — fetch the page on-device and quote its text."""
    m = _READ_PAGE_RE.search(prompt or "")
    if not m:
        return None
    url = m.group(1).rstrip(").,")
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    import ipaddress
    blocked = host in ("localhost",) or host.endswith((".local", ".lan", ".home"))
    if not blocked:
        try:
            ip = ipaddress.ip_address(host)
            blocked = ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
        except ValueError:
            blocked = False
    if blocked:
        return ("⚠ I can only read public web pages — local/private addresses "
                "are blocked.", "Read web page")
    try:
        text = _read_url_text(url)
    except Exception as exc:
        return (f"⚠ Could not read that page ({exc}). Check the link and your "
                "connection, then try again.", "Read web page")
    if not text:
        return ("⚠ That page had no readable text.", "Read web page")
    return (f"🌐 {url}\n\n{text}", "Read web page")


def _try_buddy_command(prompt: str) -> str | None:
    """Buddy-style web commands (open/search/dice/joke/...), if matched."""
    if _buddy_commands is None:
        return None
    try:
        return _buddy_commands.try_command(prompt)
    except Exception:
        return None


def instant_reply(prompt: str, talents: dict | None = None) -> tuple[str, str] | None:
    """(reply, source) for prompts that need no GGUF at all, else None.

    `talents` (active pal) can switch off the math / date-time / web-search /
    read-page instant features; premise checks and smalltalk always run."""
    clean = (prompt or "").strip()
    if not clean:
        return None
    t = talents or TALENT_DEFAULTS
    premise = _premise_correction_reply(clean)
    if premise is not None:
        return premise, "Premise check"
    if t.get("read_page", True):
        page = _try_read_page(clean)
        if page is not None:
            return page
    if t.get("math", True):
        math_res = solve_math(clean)
        if math_res is not None:
            return math_res, "Instant math"
    key = _norm_key(clean)
    if key in _SMALLTALK:
        return _SMALLTALK[key], "Instant reply"
    if t.get("web_search", True):
        cmd = _try_buddy_command(clean)
        if cmd is not None:
            return cmd, "Buddy command"
    kb = _kb_reply(clean, allow_datetime=bool(t.get("datetime", True)),
                   allow_math=bool(t.get("math", True)))
    if kb is not None:
        return kb, "Offline knowledge base"
    low = clean.lower()
    for needle, answer in _FACTS.items():
        if needle in low:
            return answer, "Offline fact table"
    return None


def _clean_reply(text: str) -> str:
    """Strip leading decorative garnish (a lone '✦') some models emit."""
    s = (text or "").strip()
    while s and s[0] in "✦✨⭐":
        s = s[1:].lstrip()
    return s.strip()


# ------------------------------------------------------------- llama.cpp --
_llama_proc: subprocess.Popen | None = None
_loaded_file: str | None = None       # basename currently served by :8081
_loaded_mmproj: str | None = None      # mmproj currently served (vision)
_selected_file: str | None = None     # user-chosen basename (None = auto)
_llama_lock = threading.Lock()
_local_llama = None            # llama_cpp.Llama instance (in-process engine)
_local_llama_key = None        # (basename, ctx, mmap) it was loaded with
_local_llama_lock = threading.Lock()
_local_gen_lock = threading.Lock()   # serialize in-process generation
HISTORY: list[dict[str, str]] = []    # legacy no-chat-id context, kept tiny for phone RAM
HISTORY_LOCK = threading.Lock()
HISTORY_DB = os.environ.get("ARGON_HISTORY_DB") or os.path.join(BASE_DIR, "chat_history.db")


# ----------------------------------------------------------- chat history --
# Persistent conversations in a local SQLite file (stdlib, on-device only).
# The DB is created lazily on first use and is git-ignored (*.db).

def _history_conn() -> sqlite3.Connection:
    parent = os.path.dirname(os.path.abspath(HISTORY_DB))
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(HISTORY_DB, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS chats ("
        "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
        "  title TEXT,"
        "  pinned INTEGER NOT NULL DEFAULT 0,"
        '  "read" INTEGER NOT NULL DEFAULT 1,'
        "  created_at REAL NOT NULL,"
        "  updated_at REAL NOT NULL);"
        "CREATE TABLE IF NOT EXISTS messages ("
        "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
        "  chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,"
        "  role TEXT NOT NULL,"
        "  content TEXT NOT NULL,"
        "  source TEXT,"
        "  reported INTEGER NOT NULL DEFAULT 0,"
        "  stats TEXT,"
        "  created_at REAL NOT NULL);"
        "CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id, id);"
        "CREATE TABLE IF NOT EXISTS personal_profile ("
        "  id INTEGER PRIMARY KEY CHECK(id=1), name TEXT, about TEXT,"
        "  updated_at REAL NOT NULL);"
        "CREATE TABLE IF NOT EXISTS personal_memories ("
        "  id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL,"
        "  created_at REAL NOT NULL);"
        "CREATE TABLE IF NOT EXISTS pals ("
        "  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,"
        "  system_prompt TEXT DEFAULT '', greeting TEXT DEFAULT '',"
        "  prompts TEXT DEFAULT '[]', color TEXT DEFAULT 'grey',"
        "  talents TEXT DEFAULT '{}', gen TEXT,"
        "  created_at REAL NOT NULL, updated_at REAL NOT NULL);"
        "CREATE TABLE IF NOT EXISTS pal_docs ("
        "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
        "  pal_id INTEGER NOT NULL REFERENCES pals(id) ON DELETE CASCADE,"
        "  name TEXT DEFAULT '', chunks TEXT NOT NULL DEFAULT '[]',"
        "  chars INTEGER NOT NULL DEFAULT 0,"
        "  created_at REAL NOT NULL);"
        "CREATE INDEX IF NOT EXISTS idx_pal_docs_pal ON pal_docs(pal_id, id);"
    )
    # seed one example pal on first run (PocketPal-style "Pip")
    if conn.execute("SELECT COUNT(*) FROM pals").fetchone()[0] == 0:
        now = time.time()
        conn.execute(
            "INSERT INTO pals (name, system_prompt, greeting, prompts, color,"
            " talents, gen, created_at, updated_at) VALUES (?, ?, '', '[]',"
            " 'blue', '{}', NULL, ?, ?)",
            ("Pip",
             "You are Pip, a concise assistant living on the user's phone."
             " Keep replies short and practical.",
             now, now))
    # migrate pre-pin/read databases in place
    cols = {r[1] for r in conn.execute("PRAGMA table_info(chats)").fetchall()}
    if "pinned" not in cols:
        conn.execute("ALTER TABLE chats ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
    if "read" not in cols:
        conn.execute('ALTER TABLE chats ADD COLUMN "read" INTEGER NOT NULL DEFAULT 1')
    msg_cols = {r[1] for r in conn.execute("PRAGMA table_info(messages)").fetchall()}
    if "reported" not in msg_cols:
        conn.execute("ALTER TABLE messages ADD COLUMN reported INTEGER NOT NULL DEFAULT 0")
    if "stats" not in msg_cols:
        conn.execute("ALTER TABLE messages ADD COLUMN stats TEXT")
    conn.commit()
    return conn


def _coerce_chat_id(value) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        cid = int(value)
    except (TypeError, ValueError):
        return None
    return cid if cid > 0 else None


# ------------------------------------------------------------------- pals --
# Named personas (PocketPal-style): system prompt, greeting, suggested
# prompts, colour, talents (which instant features apply) and optional
# per-pal generation settings (gen NULL = inherit the global defaults).

def _pal_view(row) -> dict:
    def _j(raw, fallback):
        try:
            v = json.loads(raw) if raw else fallback
        except Exception:
            return fallback
        return v if isinstance(v, type(fallback)) else fallback
    talents = dict(TALENT_DEFAULTS)
    talents.update({k: bool(v) for k, v in _j(row["talents"], {}).items()
                    if k in TALENT_DEFAULTS})
    gen_raw = row["gen"]
    gen = None
    if gen_raw:
        try:
            g = json.loads(gen_raw)
            if isinstance(g, dict):
                gen = _clean_gen(GEN_DEFAULTS, g)
        except Exception:
            gen = None
    return {
        "id": row["id"], "name": row["name"],
        "system_prompt": row["system_prompt"] or "",
        "greeting": row["greeting"] or "",
        "prompts": [str(p)[:200] for p in _j(row["prompts"], [])][:8],
        "color": row["color"] if row["color"] in PAL_COLORS else "grey",
        "talents": talents, "gen": gen,
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }


def list_pals() -> list[dict]:
    conn = _history_conn()
    try:
        return [_pal_view(r) for r in
                conn.execute("SELECT * FROM pals ORDER BY id").fetchall()]
    finally:
        conn.close()


def get_pal(pal_id) -> dict | None:
    pid = _coerce_chat_id(pal_id)
    if pid is None:
        return None
    conn = _history_conn()
    try:
        row = conn.execute("SELECT * FROM pals WHERE id=?", (pid,)).fetchone()
        return _pal_view(row) if row else None
    finally:
        conn.close()


def _clean_pal_fields(data, base: dict | None = None) -> dict:
    """Sanitize pal fields from JSON; `base` supplies defaults on update."""
    base = base or {}
    name = str(data.get("name", base.get("name", "")) or "").strip()[:60]
    system = str(data.get("system_prompt", base.get("system_prompt", "")) or "")[:4000]
    greeting = str(data.get("greeting", base.get("greeting", "")) or "")[:500]
    prompts = data.get("prompts", base.get("prompts", []))
    if not isinstance(prompts, list):
        prompts = []
    prompts = [str(p).strip()[:200] for p in prompts if str(p).strip()][:8]
    color = data.get("color", base.get("color", "grey"))
    if color not in PAL_COLORS:
        color = "grey"
    talents = dict(TALENT_DEFAULTS)
    talents.update(base.get("talents") or {})
    raw_t = data.get("talents")
    if isinstance(raw_t, dict):
        for k in TALENT_DEFAULTS:
            if k in raw_t:
                talents[k] = bool(raw_t[k])
    if "gen" in data:
        gen = None if data.get("gen") is None else _clean_gen(GEN_DEFAULTS, data.get("gen"))
    else:
        gen = base.get("gen")
    return {"name": name, "system_prompt": system, "greeting": greeting,
            "prompts": prompts, "color": color, "talents": talents, "gen": gen}


def create_pal(data) -> dict:
    f = _clean_pal_fields(data if isinstance(data, dict) else {})
    if not f["name"]:
        raise ValueError("pal needs a name")
    now = time.time()
    conn = _history_conn()
    try:
        cur = conn.execute(
            "INSERT INTO pals (name, system_prompt, greeting, prompts, color,"
            " talents, gen, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (f["name"], f["system_prompt"], f["greeting"], json.dumps(f["prompts"]),
             f["color"], json.dumps(f["talents"]),
             json.dumps(f["gen"]) if f["gen"] is not None else None, now, now))
        conn.commit()
        pid = int(cur.lastrowid)
    finally:
        conn.close()
    return get_pal(pid)


def update_pal(pal_id, data) -> dict | None:
    current = get_pal(pal_id)
    if current is None:
        return None
    f = _clean_pal_fields(data if isinstance(data, dict) else {}, base=current)
    if not f["name"]:
        raise ValueError("pal needs a name")
    conn = _history_conn()
    try:
        conn.execute(
            "UPDATE pals SET name=?, system_prompt=?, greeting=?, prompts=?,"
            " color=?, talents=?, gen=?, updated_at=? WHERE id=?",
            (f["name"], f["system_prompt"], f["greeting"], json.dumps(f["prompts"]),
             f["color"], json.dumps(f["talents"]),
             json.dumps(f["gen"]) if f["gen"] is not None else None,
             time.time(), current["id"]))
        conn.commit()
    finally:
        conn.close()
    return get_pal(current["id"])


def delete_pal(pal_id) -> bool:
    pid = _coerce_chat_id(pal_id)
    if pid is None:
        return False
    conn = _history_conn()
    try:
        cur = conn.execute("DELETE FROM pals WHERE id=?", (pid,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()



# ------------------------------------------------------------- pal knowledge --
# PocketPal-style "Pal Knowledge": documents attached to a pal (PDF, Word,
# txt, markdown). Text is extracted and chunked into the local DB; at chat
# time the chunks most relevant to the prompt join the pal's system context.

_PAL_DOC_MAX_CHARS = 1_000_000      # extracted text cap per document
_PAL_DOC_MAX_TOTAL = 2_000_000      # total chunk chars stored per pal
_PAL_DOC_MAX_COUNT = 30
_PAL_DOC_CHUNK = 1200
_KNOWLEDGE_STOP = {
    "the", "and", "for", "what", "when", "where", "which", "with", "this",
    "that", "from", "have", "does", "about", "would", "there", "their",
    "them", "then", "than", "into", "your", "you", "are", "was", "were",
    "been", "being", "tell", "please", "explain", "describe",
}


def _pdf_unescape(s: bytes) -> str:
    out = bytearray()
    i = 0
    while i < len(s):
        c = s[i]
        if c == 0x5C and i + 1 < len(s):  # backslash escapes
            n = s[i + 1]
            mapping = {ord("n"): 10, ord("r"): 13, ord("t"): 9,
                       ord("b"): 8, ord("f"): 12}
            if n in mapping:
                out.append(mapping[n]); i += 2; continue
            if 0x30 <= n <= 0x37:  # up to 3 octal digits
                j = i + 1; val = 0; cnt = 0
                while j < len(s) and cnt < 3 and 0x30 <= s[j] <= 0x37:
                    val = val * 8 + (s[j] - 0x30); j += 1; cnt += 1
                out.append(val & 0xFF); i = j; continue
            out.append(n); i += 2; continue
        out.append(c); i += 1
    return bytes(out).decode("latin-1", "replace")


def _extract_pdf_text(raw: bytes) -> str:
    """Minimal stdlib PDF text extraction: decompress FlateDecode streams
    and pull (..) Tj / [..] TJ strings. Handles typical exported PDFs;
    scanned/image-only PDFs yield little or nothing (caller explains)."""
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError("PDF is too large (max about 8 MB).")
    texts = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", raw, re.S):
        data = m.group(1)
        try:
            data = zlib.decompress(data)
        except Exception:
            pass  # uncompressed stream: use as-is
        if b"Tj" not in data and b"TJ" not in data:
            continue
        page_texts = []
        for sm in re.finditer(rb"\((?:\\.|[^()\\])*\)\s*(?:Tj|'|\")", data, re.S):
            inner = sm.group(0)
            page_texts.append(_pdf_unescape(inner[inner.find(b"(") + 1: inner.rfind(b")")]))
        for am in re.finditer(rb"\[((?:\\.|[^[\]\\])*)\]\s*TJ", data, re.S):
            parts = [_pdf_unescape(p[1:-1]) for p in
                     re.findall(rb"\((?:\\.|[^()\\])*\)", am.group(1), re.S)]
            if parts:
                page_texts.append("".join(parts))
        if page_texts:
            texts.append(" ".join(page_texts))
        if len(texts) > 300:
            break
    return "\n\n".join(texts).strip()


def _extract_docx_text(raw: bytes) -> str:
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
        xml = zf.read("word/document.xml").decode("utf-8", "replace")
    except Exception as exc:
        raise ValueError(f"could not read that Word document ({exc}).") from exc
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<[^>]+>", "", xml)

    def _ent(m):
        g = m.group(1)
        try:
            if g.startswith(("#x", "#X")):
                return chr(int(g[2:], 16))
            if g.startswith("#"):
                return chr(int(g[1:], 10))
        except (ValueError, OverflowError):
            return ""
        return {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'"}.get(g, "")

    return re.sub(r"&(#?[A-Za-z0-9]+);", _ent, xml).strip()


def _extract_doc_text(name: str, raw: bytes) -> str:
    """Text from an uploaded document (pdf/docx/txt/md), user-facing errors."""
    lower = (name or "").lower()
    if lower.endswith(".pdf"):
        text = _extract_pdf_text(raw)
        if not text:
            raise ValueError("No readable text found in that PDF (it may be "
                             "scanned images). Try a text-based PDF, or a "
                             ".docx/.txt file instead.")
        return text
    if lower.endswith(".docx"):
        text = _extract_docx_text(raw)
        if not text:
            raise ValueError("No readable text found in that document.")
        return text
    if lower.endswith((".txt", ".md", ".markdown", ".text")) or b"\x00" not in raw[:4096]:
        for enc in ("utf-8-sig", "utf-16", "latin-1"):
            try:
                return raw.decode(enc)
            except (UnicodeDecodeError, UnicodeError):
                continue
        return raw.decode("latin-1", "replace")
    raise ValueError("Only PDF, Word (.docx), .txt and .md files are supported.")


def _chunk_text(text: str, size: int = _PAL_DOC_CHUNK) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]
    chunks: list[str] = []
    cur = ""
    for para in paras:
        while len(para) > size:  # hard-split overlong paragraphs, small overlap
            if cur:
                chunks.append(cur); cur = ""
            chunks.append(para[:size])
            para = para[size - 150:]
        if cur and len(cur) + len(para) + 2 > size:
            chunks.append(cur); cur = para
        else:
            cur = (cur + "\n\n" + para) if cur else para
    if cur:
        chunks.append(cur)
    return [c for c in chunks if c.strip()]


def add_pal_doc(pal_id, name: str, text: str) -> dict:
    pid = _coerce_chat_id(pal_id)
    if pid is None or get_pal(pid) is None:
        raise ValueError("pal not found")
    text = (text or "").strip()
    if len(text) > _PAL_DOC_MAX_CHARS:
        text = text[:_PAL_DOC_MAX_CHARS]
    if not text:
        raise ValueError("no readable text in that file")
    chunks = _chunk_text(text)
    if not chunks:
        raise ValueError("no readable text in that file")
    total_chars = sum(len(c) for c in chunks)
    conn = _history_conn()
    try:
        n = conn.execute("SELECT COUNT(*) FROM pal_docs WHERE pal_id=?", (pid,)).fetchone()[0]
        used = conn.execute("SELECT COALESCE(SUM(chars),0) FROM pal_docs WHERE pal_id=?",
                            (pid,)).fetchone()[0]
        if n >= _PAL_DOC_MAX_COUNT:
            raise ValueError(f"this pal already has {_PAL_DOC_MAX_COUNT} files — delete one first")
        if used + total_chars > _PAL_DOC_MAX_TOTAL:
            raise ValueError("this pal's knowledge store is full (about 2 MB of "
                             "text) — delete a file first")
        cur = conn.execute(
            "INSERT INTO pal_docs (pal_id, name, chunks, chars, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (pid, str(name or "document")[:120], json.dumps(chunks), total_chars, time.time()))
        conn.commit()
        doc_id = int(cur.lastrowid)
    finally:
        conn.close()
    return {"id": doc_id, "pal_id": pid, "name": str(name or "document")[:120],
            "chars": total_chars, "chunks": len(chunks)}


def list_pal_docs(pal_id) -> list[dict]:
    pid = _coerce_chat_id(pal_id)
    if pid is None:
        return []
    conn = _history_conn()
    try:
        rows = conn.execute(
            "SELECT id, pal_id, name, chunks, chars, created_at FROM pal_docs"
            " WHERE pal_id=? ORDER BY id", (pid,)).fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        try:
            nch = len(json.loads(r["chunks"] or "[]"))
        except Exception:
            nch = 0
        out.append({"id": r["id"], "pal_id": r["pal_id"], "name": r["name"] or "",
                    "chars": r["chars"] or 0, "chunks": nch,
                    "created_at": r["created_at"]})
    return out


def delete_pal_doc(pal_id, doc_id) -> bool:
    pid, did = _coerce_chat_id(pal_id), _coerce_chat_id(doc_id)
    if pid is None or did is None:
        return False
    conn = _history_conn()
    try:
        cur = conn.execute("DELETE FROM pal_docs WHERE pal_id=? AND id=?", (pid, did))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def _pal_docs_count() -> int:
    try:
        conn = _history_conn()
        try:
            return int(conn.execute("SELECT COUNT(*) FROM pal_docs").fetchone()[0])
        finally:
            conn.close()
    except Exception:
        return 0


def _pal_knowledge_context(pal, prompt: str) -> str:
    """Best-matching knowledge chunks for this prompt (empty if none hit)."""
    if not pal or not (prompt or "").strip():
        return ""
    pid = _coerce_chat_id(pal.get("id"))
    if pid is None:
        return ""
    qtokens = {t for t in re.findall(r"[a-z0-9']{3,}", prompt.lower())
               if t not in _KNOWLEDGE_STOP}
    if not qtokens:
        return ""
    conn = _history_conn()
    try:
        rows = conn.execute("SELECT name, chunks FROM pal_docs WHERE pal_id=?",
                            (pid,)).fetchall()
    finally:
        conn.close()
    scored = []
    for r in rows:
        try:
            chunks = json.loads(r["chunks"] or "[]")
        except Exception:
            continue
        for ch in chunks:
            if not isinstance(ch, str):
                continue
            low = ch.lower()
            score = sum(1 for t in qtokens if t in low)
            if score:
                scored.append((score, ch))
    if not scored:
        return ""
    scored.sort(key=lambda x: -x[0])
    picked, total = [], 0
    for _score, ch in scored[:3]:
        if total + len(ch) > 3000 and picked:
            break
        picked.append(ch); total += len(ch)
    body = "\n---\n".join(picked)
    return ("\n\nKnowledge files attached to this pal — the most relevant"
            " excerpts found for this question:\n" + body +
            "\nUse these excerpts when they answer the question. If they "
            "don't cover it, rely on your own knowledge; don't mention the "
            "excerpts unless asked.")


def _resolve_pal(pal_id) -> dict | None:
    return get_pal(pal_id)


def resolve_talents(pal: dict | None) -> dict:
    out = dict(TALENT_DEFAULTS)
    if pal:
        out.update(pal.get("talents") or {})
    return out


def resolve_gen(pal: dict | None) -> dict:
    """Defaults ← global SETTINGS.gen ← pal.gen (jinja always global)."""
    out = _clean_gen(GEN_DEFAULTS, SETTINGS["gen"])
    if pal and pal.get("gen"):
        out = _clean_gen(out, pal["gen"])
    out["jinja"] = bool(SETTINGS["gen"].get("jinja"))
    return out


def create_chat(title: str | None = None) -> int:
    now = time.time()
    conn = _history_conn()
    try:
        cur = conn.execute(
            "INSERT INTO chats (title, created_at, updated_at) VALUES (?, ?, ?)",
            (title, now, now))
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_chats(limit: int = 50) -> list[dict]:
    conn = _history_conn()
    try:
        rows = conn.execute(
            "SELECT c.id, c.title, c.pinned, c.\"read\", c.created_at, c.updated_at,"
            " (SELECT COUNT(*) FROM messages m WHERE m.chat_id = c.id) AS count"
            " FROM chats c ORDER BY c.pinned DESC, c.updated_at DESC LIMIT ?",
            (limit,)).fetchall()
        return [{"id": r["id"], "title": r["title"] or "New chat",
                 "pinned": bool(r["pinned"]), "read": bool(r["read"]),
                 "created_at": r["created_at"], "updated_at": r["updated_at"],
                 "count": r["count"]} for r in rows]
    finally:
        conn.close()


def _history_count() -> int:
    return _history_stats()["chats"]


def _history_stats() -> dict:
    try:
        conn = _history_conn()
        try:
            chats = int(conn.execute("SELECT COUNT(*) FROM chats").fetchone()[0])
            messages = int(conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0])
            memories = int(conn.execute(
                "SELECT COUNT(*) FROM personal_memories").fetchone()[0])
            return {"chats": chats, "messages": messages, "memories": memories}
        finally:
            conn.close()
    except Exception:
        return {"chats": 0, "messages": 0, "memories": 0}


def get_chat(chat_id: int) -> dict | None:
    conn = _history_conn()
    try:
        row = conn.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
        if row is None:
            return None
        msgs = conn.execute(
            "SELECT id, role, content, source, reported, stats, created_at FROM messages"
            " WHERE chat_id = ? ORDER BY id ASC", (chat_id,)).fetchall()
        return {"id": row["id"], "title": row["title"] or "New chat",
                "pinned": bool(row["pinned"]), "read": bool(row["read"]),
                "created_at": row["created_at"], "updated_at": row["updated_at"],
                "messages": [{"id": m["id"], "role": m["role"], "content": m["content"],
                              "source": m["source"], "reported": m["reported"] or 0,
                              "stats": _loads_stats(m["stats"]),
                              "created_at": m["created_at"]}
                             for m in msgs]}
    finally:
        conn.close()


def delete_chat(chat_id: int) -> bool:
    conn = _history_conn()
    try:
        conn.execute("DELETE FROM messages WHERE chat_id = ?", (chat_id,))
        cur = conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def _chat_summary(conn: sqlite3.Connection, chat_id: int) -> dict | None:
    row = conn.execute(
        "SELECT c.id, c.title, c.pinned, c.\"read\", c.created_at, c.updated_at,"
        " (SELECT COUNT(*) FROM messages m WHERE m.chat_id = c.id) AS count"
        " FROM chats c WHERE c.id = ?", (chat_id,)).fetchone()
    if row is None:
        return None
    return {"id": row["id"], "title": row["title"] or "New chat",
            "pinned": bool(row["pinned"]), "read": bool(row["read"]),
            "created_at": row["created_at"], "updated_at": row["updated_at"],
            "count": row["count"]}


def update_chat_meta(chat_id: int, pinned=None, read=None, title=None) -> dict | None:
    """Pin / read-unread / rename a chat; returns its fresh summary or None."""
    conn = _history_conn()
    try:
        sets: list[str] = []
        params: list = []
        if pinned is not None:
            sets.append("pinned = ?")
            params.append(1 if pinned else 0)
        if read is not None:
            sets.append('"read" = ?')
            params.append(1 if read else 0)
        if title is not None:
            clean_title = re.sub(r"\s+", " ", str(title)).strip()[:80]
            if clean_title:
                sets.append("title = ?")
                params.append(clean_title)
        if sets:
            params.append(chat_id)
            conn.execute(f"UPDATE chats SET {', '.join(sets)} WHERE id = ?", params)
            conn.commit()
        return _chat_summary(conn, chat_id)
    finally:
        conn.close()


def branch_chat(chat_id: int, message_id: int | None) -> dict | None:
    """New chat copied up to a message: including it for assistant replies,
    excluding it for user messages (so the input can be edited & resent)."""
    if message_id is None:
        return None
    conn = _history_conn()
    try:
        row = conn.execute("SELECT id, title FROM chats WHERE id = ?",
                           (chat_id,)).fetchone()
        if row is None:
            return None
        target = conn.execute(
            "SELECT id, role FROM messages WHERE id = ? AND chat_id = ?",
            (message_id, chat_id)).fetchone()
        if target is None:
            return None
        op = "<" if target["role"] == "user" else "<="
        msgs = conn.execute(
            f"SELECT role, content, source, stats, created_at FROM messages"
            f" WHERE chat_id = ? AND id {op} ? ORDER BY id ASC",
            (chat_id, message_id)).fetchall()
        base = (row["title"] or "").strip()
        new_title = (base[:56].rstrip() + " ⎇") if base else None
        now = time.time()
        cur = conn.execute(
            "INSERT INTO chats (title, created_at, updated_at) VALUES (?, ?, ?)",
            (new_title, now, now))
        new_id = int(cur.lastrowid)
        conn.executemany(
            "INSERT INTO messages (chat_id, role, content, source, stats, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [(new_id, m["role"], m["content"], m["source"], m["stats"], m["created_at"])
             for m in msgs])
        conn.commit()
        return {"id": new_id, "title": new_title or "Branched chat",
                "copied": len(msgs), "chat": get_chat(new_id)}
    finally:
        conn.close()



def duplicate_chat(chat_id: int) -> dict | None:
    """Copy a whole chat (PocketPal "Duplicate chat history")."""
    conn = _history_conn()
    try:
        row = conn.execute("SELECT title FROM chats WHERE id = ?",
                           (chat_id,)).fetchone()
        if row is None:
            return None
        msgs = conn.execute(
            "SELECT role, content, source, reported, stats, created_at"
            " FROM messages WHERE chat_id = ? ORDER BY id ASC",
            (chat_id,)).fetchall()
        base = (row["title"] or "").strip()
        new_title = (base[:56].rstrip() + " ⎇") if base else None
        now = time.time()
        cur = conn.execute(
            "INSERT INTO chats (title, created_at, updated_at) VALUES (?, ?, ?)",
            (new_title, now, now))
        new_id = int(cur.lastrowid)
        conn.executemany(
            "INSERT INTO messages (chat_id, role, content, source, reported,"
            " stats, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(new_id, m["role"], m["content"], m["source"], m["reported"],
              m["stats"], m["created_at"]) for m in msgs])
        conn.commit()
    finally:
        conn.close()
    return get_chat(new_id)


def import_chats(data) -> tuple[int, list[int]]:
    """Import chats from an export file ({chats:[...]} or one chat object)."""
    chats = data.get("chats") if isinstance(data, dict) else None
    if chats is None and isinstance(data, dict) and data.get("messages"):
        chats = [data]
    if not isinstance(chats, list) or not chats:
        raise ValueError("no chats to import")
    ids: list[int] = []
    now = time.time()
    conn = _history_conn()
    try:
        for ch in chats[:50]:
            if not isinstance(ch, dict):
                continue
            title = str(ch.get("title") or "Imported chat")[:120] or "Imported chat"
            cur = conn.execute(
                "INSERT INTO chats (title, created_at, updated_at) VALUES (?, ?, ?)",
                (title, now, now))
            new_id = int(cur.lastrowid)
            rows = []
            msgs = ch.get("messages") if isinstance(ch.get("messages"), list) else []
            for m in msgs[:1000]:
                if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
                    continue
                content = str(m.get("content") or "")[:200000]
                if not content:
                    continue
                stats = m.get("stats")
                ts = m.get("created_at")
                rows.append((new_id, m["role"], content,
                             str(m.get("source") or "")[:120] or None,
                             1 if m.get("reported") else 0,
                             json.dumps(stats) if isinstance(stats, dict) else None,
                             float(ts) if isinstance(ts, (int, float)) else now))
            conn.executemany(
                "INSERT INTO messages (chat_id, role, content, source, reported,"
                " stats, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
            ids.append(new_id)
        conn.commit()
    finally:
        conn.close()
    if not ids:
        raise ValueError("no valid chats to import")
    return len(ids), ids

def delete_message(chat_id: int, message_id: int) -> bool:
    conn = _history_conn()
    try:
        cur = conn.execute("DELETE FROM messages WHERE id = ? AND chat_id = ?",
                           (message_id, chat_id))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def add_reply(chat_id: int, ai: str, source: str | None = None,
              restore_id: int | None = None, stats: dict | None = None) -> None:
    """Append only an assistant reply (redo / edit-resend: prompt exists).
    restore_id re-inserts at the deleted reply's id, so redoing a mid-chat
    reply keeps its place instead of jumping to the end."""
    now = time.time()
    st = json.dumps(stats) if stats else None
    conn = _history_conn()
    try:
        if restore_id is not None:
            conn.execute(
                "INSERT INTO messages (id, chat_id, role, content, source, stats, created_at)"
                " VALUES (?, ?, 'assistant', ?, ?, ?, ?)",
                (restore_id, chat_id, ai, source, st, now))
        else:
            conn.execute(
                "INSERT INTO messages (chat_id, role, content, source, stats, created_at)"
                " VALUES (?, 'assistant', ?, ?, ?, ?)", (chat_id, ai, source, st, now))
        conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))
        conn.commit()
    finally:
        conn.close()


def report_message(chat_id: int, message_id: int) -> bool:
    """Flag an assistant reply as reported by the user (on-device only)."""
    conn = _history_conn()
    try:
        cur = conn.execute(
            "UPDATE messages SET reported = 1"
            " WHERE id = ? AND chat_id = ? AND role = 'assistant'",
            (message_id, chat_id))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def edit_message(chat_id: int, message_id: int, content: str) -> bool:
    """Rewrite a user prompt and drop everything after it (edit-and-resend)."""
    text = (content or "").strip()
    if not text:
        return False
    conn = _history_conn()
    try:
        cur = conn.execute(
            "UPDATE messages SET content = ?"
            " WHERE id = ? AND chat_id = ? AND role = 'user'",
            (text[:4000], message_id, chat_id))
        if cur.rowcount == 0:
            return False
        conn.execute("DELETE FROM messages WHERE chat_id = ? AND id > ?",
                     (chat_id, message_id))
        conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?",
                     (time.time(), chat_id))
        conn.commit()
        return True
    finally:
        conn.close()


def add_turn(chat_id: int, user: str, ai: str, source: str | None = None,
             stats: dict | None = None) -> None:
    now = time.time()
    st = json.dumps(stats) if stats else None
    conn = _history_conn()
    try:
        conn.execute(
            "INSERT INTO messages (chat_id, role, content, source, created_at)"
            " VALUES (?, 'user', ?, NULL, ?)", (chat_id, user, now))
        conn.execute(
            "INSERT INTO messages (chat_id, role, content, source, stats, created_at)"
            " VALUES (?, 'assistant', ?, ?, ?, ?)", (chat_id, ai, source, st, now))
        title = re.sub(r"\s+", " ", (user or "")).strip()
        if len(title) > 42:
            title = title[:42].rstrip() + "…"
        conn.execute(
            "UPDATE chats SET updated_at = ?, title = COALESCE(title, ?) WHERE id = ?",
            (now, title or None, chat_id))
        conn.commit()
    finally:
        conn.close()


def chat_turns(chat_id: int, pairs: int = 4) -> list[dict[str, str]]:
    """Last ``pairs`` user/assistant exchanges of a chat, for model context."""
    conn = _history_conn()
    try:
        rows = conn.execute(
            "SELECT role, content FROM messages WHERE chat_id = ?"
            " ORDER BY id DESC LIMIT ?", (chat_id, pairs * 2)).fetchall()
    finally:
        conn.close()
    rows = list(reversed(rows))
    turns: list[dict[str, str]] = []
    i = 0
    while i + 1 < len(rows):
        if rows[i]["role"] == "user" and rows[i + 1]["role"] == "assistant":
            turns.append({"user": rows[i]["content"], "ai": rows[i + 1]["content"]})
            i += 2
        else:
            i += 1
    return turns[-pairs:]


def clear_all_chats() -> int:
    conn = _history_conn()
    try:
        n = int(conn.execute("SELECT COUNT(*) FROM chats").fetchone()[0])
        conn.execute("DELETE FROM messages")
        conn.execute("DELETE FROM chats")
        conn.commit()
        return n
    finally:
        conn.close()


# ---------------------------------------------------- personal intelligence --
# On-device profile + remembered facts. The chat can save/recall them in
# plain words ("remember that ...", "my name is ...", "what do you
# remember?") and they are injected into the model prompt as context.

def get_personal() -> dict:
    conn = _history_conn()
    try:
        row = conn.execute(
            "SELECT name, about FROM personal_profile WHERE id = 1").fetchone()
        mems = conn.execute(
            "SELECT id, text, created_at FROM personal_memories"
            " ORDER BY id ASC").fetchall()
        return {
            "name": (row["name"] if row else None),
            "about": (row["about"] if row else None),
            "memories": [{"id": m["id"], "text": m["text"],
                          "created_at": m["created_at"]} for m in mems],
        }
    finally:
        conn.close()


def set_profile(name: str | None = None, about: str | None = None,
                keep_name: bool = False, keep_about: bool = False) -> dict:
    current = get_personal()
    final_name = current["name"] if keep_name else (name or None)
    final_about = current["about"] if keep_about else (about or None)
    conn = _history_conn()
    try:
        conn.execute(
            "INSERT INTO personal_profile (id, name, about, updated_at) VALUES (1, ?, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET name=excluded.name, about=excluded.about,"
            " updated_at=excluded.updated_at",
            (final_name, final_about, time.time()))
        conn.commit()
    finally:
        conn.close()
    return get_personal()


def add_memory(text: str) -> dict:
    clean = re.sub(r"\s+", " ", (text or "")).strip()[:300]
    if not clean:
        raise ValueError("empty memory")
    conn = _history_conn()
    try:
        cur = conn.execute(
            "INSERT INTO personal_memories (text, created_at) VALUES (?, ?)",
            (clean, time.time()))
        conn.commit()
        return {"id": int(cur.lastrowid), "text": clean}
    finally:
        conn.close()


def delete_memory(memory_id: int) -> bool:
    conn = _history_conn()
    try:
        cur = conn.execute(
            "DELETE FROM personal_memories WHERE id = ?", (memory_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def forget_matching(fragment: str) -> int:
    conn = _history_conn()
    try:
        cur = conn.execute(
            "DELETE FROM personal_memories WHERE lower(text) LIKE ?",
            (f"%{fragment.strip().lower()}%",))
        conn.commit()
        return int(cur.rowcount)
    finally:
        conn.close()


def clear_personal() -> None:
    conn = _history_conn()
    try:
        conn.execute("DELETE FROM personal_memories")
        conn.execute("DELETE FROM personal_profile")
        conn.commit()
    finally:
        conn.close()


def personal_context_text(limit: int = 800) -> str:
    """Compact text injected into the model system prompt ('' when empty)."""
    try:
        data = get_personal()
    except Exception:
        return ""
    lines = []
    if data.get("name"):
        lines.append(f"User's name: {data['name']}")
    if data.get("about"):
        lines.append(f"About the user: {data['about']}")
    for mem in data["memories"][:20]:
        lines.append(f"- {mem['text']}")
    return "\n".join(lines)[:limit]


def _try_personal_command(clean: str) -> tuple[str, str] | None:
    """Personal-intelligence chat commands. Returns (reply, source) or None.
    Runs before the model (and before generic instant replies) so saved
    facts are available immediately, on any device, with no model."""
    text = (clean or "").strip()
    low = text.lower()
    key = _norm_key(text)

    m = re.match(r"(?:please\s+)?remember\s+(?:that\s+)?(.+)$", text, re.I | re.S)
    if m:
        fact = m.group(1).strip().rstrip(".")
        try:
            add_memory(fact)
        except Exception:
            return "I couldn't save that (memory storage unavailable).", "Personal memory"
        return f"Saved to your personal memory: {fact}", "Personal memory"

    m = re.match(r"my name is\s+(.+)$", text, re.I)
    if m:
        name = m.group(1).strip().strip(".!")[:60]
        if name:
            set_profile(name=name, keep_about=True)
            return f"Nice to meet you, {name}! I've saved your name.", "Personal memory"

    if key in ("what is my name", "whats my name", "who am i"):
        data = get_personal()
        if data.get("name"):
            return f"Your name is {data['name']}.", "Personal memory"
        return "You haven't told me your name yet — say: my name is …", "Personal memory"

    if re.search(r"\b(what|anything)\b.*\b(remember|know about me|memory)\b", low) \
            or key in ("what do you remember", "what do you know about me"):
        data = get_personal()
        parts = []
        if data.get("name"):
            parts.append(f"Your name is {data['name']}.")
        if data.get("about"):
            parts.append(f"About you: {data['about']}")
        if data["memories"]:
            parts.append("I remember:")
            parts.extend(f"- {mem['text']}" for mem in data["memories"][-20:])
        if not parts:
            return ("I don't know anything about you yet. Say "
                    "\"remember that …\" or \"my name is …\" and I'll save it here, "
                    "on this device only."), "Personal memory"
        return "\n".join(parts), "Personal memory"

    m = re.match(r"forget\s+(?:that\s+)?(.+)$", text, re.I | re.S)
    if m and m.group(1).strip().lower() not in ("everything", "all", "everything about me"):
        frag = m.group(1).strip().rstrip(".")
        n = forget_matching(frag)
        return (f"Forgot {n} memor{'y' if n == 1 else 'ies'} matching \"{frag}\"."
                if n else f"Nothing saved matches \"{frag}\"."), "Personal memory"

    if key in ("forget everything", "forget all", "forget everything about me"):
        clear_personal()
        return "Done — I've forgotten your profile and all saved memories.", "Personal memory"

    greetings = {
        "hi": "Hello", "hello": "Hello", "hey": "Hey",
        "hello there": "Hello", "hi there": "Hello", "hey there": "Hey",
        "good morning": "Good morning", "good afternoon": "Good afternoon",
        "good evening": "Good evening",
    }
    if key in greetings:
        name = get_personal().get("name")
        if name:
            return (f"{greetings[key]}, {name}! I'm ready—what would you like to do?",
                    "Personal memory")
    return None


_download_state = {"running": False, "file": None, "done": 0, "total": 0, "error": None}
_download_lock = threading.Lock()
_engine_install_state = {"running": False, "ok": None, "error": None, "tail": ""}
_engine_install_lock = threading.Lock()
_llama_lib_prepped = False
_llama_lib_error: str | None = None
_llama_lib_last_try = 0.0
_llama_lib_last_key = None
_llama_cpp_import_error_text: str | None = None


def _engine_pref() -> str:
    return (os.environ.get("ARGON_ENGINE") or "auto").strip().lower()


def _find_libllama_dirs() -> list[str]:
    """Directories containing a libllama shared library, best first.

    Engine v2: checks the llama_cpp package layout, sys.path roots
    that look like Chaquopy bundles (or every root on Android), and
    the app files-dir tree under BOTH spellings ('chaquo' assets and
    the extracted 'chaquopy' dir). Matches libllama.so, libllama.so.*
    and hashed libllama-<hash>.so names. Walk budget is shared so a
    huge system tree cannot starve the real extraction dirs."""
    found: list[str] = []
    seen: set[str] = set()
    state = {"n": 0}

    def _hit_dir(d: str) -> bool:
        if d in seen or not os.path.isdir(d):
            return False
        try:
            names = os.listdir(d)
        except OSError:
            return False
        for n in names:
            if n.startswith("libllama") and (n.endswith(".so") or ".so." in n):
                seen.add(d)
                found.append(d)
                return True
        return False

    def _walk(root: str) -> None:
        for dirpath, _dirs, filenames in os.walk(root):
            state["n"] += 1
            if state["n"] > 20000:
                return
            for n in filenames:
                if n.startswith("libllama") and (n.endswith(".so") or ".so." in n):
                    if dirpath not in seen:
                        seen.add(dirpath)
                        found.append(dirpath)
                    return

    def _dir_has_lib(d: str) -> bool:
        try:
            return any(n.startswith("libllama")
                       and (n.endswith(".so") or ".so." in n)
                       for n in os.listdir(d))
        except OSError:
            return False

    def _pocketpal_usable(d: str) -> bool:
        """PocketPal's librnllama must export the core llama.cpp C API
        that llama-cpp-python binds. If it loads but symbols are
        missing, skip it and keep the wheel library. If it cannot be
        loaded here at all (fake/wrong-arch file), don't block."""
        try:
            import ctypes
            names = [n for n in os.listdir(d)
                     if n.startswith("libllama")
                     and (n.endswith(".so") or ".so." in n)]
            if not names:
                return False
            lib = ctypes.CDLL(os.path.join(d, sorted(names)[0]),
                              mode=ctypes.RTLD_GLOBAL)
        except Exception:
            return True
        required = ("llama_backend_init", "llama_model_load_from_file",
                    "llama_model_default_params", "llama_context_default_params",
                    "llama_decode", "llama_batch_init", "llama_free",
                    "llama_model_free")
        return all(hasattr(lib, s) for s in required)

    # 0) PocketPal engine first (bundled copy of PocketPal 1.25.1's
    #    librnllama llama.cpp build — see pocketpal-engine/ENGINE.md).
    #    Disable with ARGON_NO_POCKETPAL_ENGINE=1.
    if not os.environ.get("ARGON_NO_POCKETPAL_ENGINE"):
        for entry in sys.path:
            root = os.path.abspath(entry) if entry else os.getcwd()
            cand = os.path.join(root, "pocketpal")
            if _dir_has_lib(cand) and _pocketpal_usable(cand):
                seen.add(cand)
                found.append(cand)
                return found

    locs = []
    try:
        import importlib.util
        spec = importlib.util.find_spec("llama_cpp")
        if spec is not None and spec.submodule_search_locations:
            locs = list(spec.submodule_search_locations)
    except Exception:
        locs = []
    for loc in locs:
        _hit_dir(os.path.join(loc, "lib"))
        _hit_dir(loc)
    if found:
        return found
    for loc in locs:
        _walk(loc)
        if found:
            return found
    on_android = sys.platform.startswith("android")
    for entry in sys.path:
        root = os.path.abspath(entry) if entry else os.getcwd()
        low = root.lower()
        if not (on_android or "chaquo" in low or "llama" in low):
            continue
        if os.path.isdir(root):
            _walk(root)
        if found:
            return found
    files_root = os.path.dirname(os.path.abspath(HISTORY_DB))
    for root in (os.path.join(files_root, "chaquopy"),
                 os.path.join(files_root, "chaquo"),
                 files_root):
        if os.path.isdir(root):
            _walk(root)
        if found:
            return found
    return found


def _prepare_llama_cpp_lib() -> bool:
    """Make the bundled llama.cpp native library loadable, then let
    llama_cpp import it. Sets LLAMA_CPP_LIB_PATH to the directory
    holding libllama and pre-loads libggml*/libllama with RTLD_GLOBAL
    so symbol resolution works even when the loader's relative-path
    lookup misses in the Chaquopy extraction layout. Unlike v1 this
    does NOT latch a failed search forever: failures are retried
    (throttled to once per 10 s) and the reason is kept in
    _llama_lib_error for the diagnose report."""
    global _llama_lib_prepped, _llama_lib_error, _llama_lib_last_try, _llama_lib_last_key
    env = os.environ.get("LLAMA_CPP_LIB_PATH")
    if env:
        if os.path.isfile(env) or os.path.isfile(os.path.join(env, "libllama.so")):
            _llama_lib_prepped = True
            return True
    if _llama_lib_prepped:
        return bool(env)
    now = time.time()
    key = (os.path.abspath(HISTORY_DB), tuple(sys.path))
    if key == _llama_lib_last_key and now - _llama_lib_last_try < 10:
        return False
    _llama_lib_last_try = now
    _llama_lib_last_key = key
    dirs = _find_libllama_dirs()
    if not dirs:
        _llama_lib_error = ("libllama.so not found under the llama_cpp "
                            "package, Chaquopy sys.path roots, or the "
                            "app files dir")
        return False
    libdir = dirs[0]
    os.environ["LLAMA_CPP_LIB_PATH"] = libdir
    _llama_lib_prepped = True
    _llama_lib_error = None
    try:
        import ctypes
        try:
            names = sorted(os.listdir(libdir))
        except OSError:
            names = []
        ordered = [n for n in names if n.startswith("libggml")
                   and (n.endswith(".so") or ".so." in n)]
        ordered += [n for n in names if n.startswith("libllama")
                    and (n.endswith(".so") or ".so." in n)]
        for n in ordered:
            try:
                ctypes.CDLL(os.path.join(libdir, n), mode=ctypes.RTLD_GLOBAL)
            except Exception:
                pass
    except Exception:
        pass
    return True

def _llama_cpp_importable() -> bool:
    """Raw import check for the llama-cpp-python bindings, ignoring the
    ARGON_ENGINE preference (used to verify a fresh engine install).
    The exact import error is remembered for diagnostics."""
    global _llama_cpp_import_error_text
    _prepare_llama_cpp_lib()
    try:
        __import__("llama_cpp")
        _llama_cpp_import_error_text = None
        return True
    except Exception as exc:
        _llama_cpp_import_error_text = f"{type(exc).__name__}: {exc}"[:300]
        return False


def _has_llama_cpp() -> bool:
    """True when the llama-cpp-python bindings (the same native llama.cpp
    library PocketPal embeds inside its app) are importable and the user
    has not forced the external llama-server binary."""
    if _engine_pref() == "server":
        return False
    return _llama_cpp_importable()


def _engine_kind(has_local=None, has_binary=None) -> str:
    if has_local is None:
        has_local = _has_llama_cpp()
    if has_binary is None:
        has_binary = bool(_find_llama_bin())
    if has_local:
        return "llama.cpp in-process (PocketPal-style)"
    if has_binary:
        return "llama-server"
    return "instant"


def _local_llama_instance(base: str, path: str):
    """Load (once) the GGUF into this process via llama.cpp — the
    PocketPal way: engine and app in one process, no server binary.
    When a vision projector (mmproj) sits next to the model, the
    instance gets a multimodal chat handler so photos work too."""
    global _local_llama, _local_llama_key, _loaded_file
    mmproj = _find_mmproj(path)
    key = (base, int(SETTINGS["ctx"]), bool(SETTINGS["mmap"]))
    if mmproj:
        key = key + (mmproj,)
    with _local_llama_lock:
        if _local_llama is not None and _local_llama_key == key:
            return _local_llama
        _local_llama = None
        _local_llama_key = None
        gc.collect()
        _prepare_llama_cpp_lib()
        from llama_cpp import Llama
        threads = max(1, min(4, os.cpu_count() or 2))
        kwargs = {"model_path": path, "n_ctx": key[1], "n_threads": threads,
                  "use_mmap": key[2], "verbose": False}
        handler = _vision_chat_handler(base, mmproj) if mmproj else None
        if handler is not None:
            kwargs["chat_handler"] = handler
        # Keep only kwargs this llama-cpp-python version accepts
        # (chat_handler/use_mmap differ across releases).
        try:
            import inspect
            params = inspect.signature(Llama.__init__).parameters
            if not any(p.kind == inspect.Parameter.VAR_KEYWORD
                       for p in params.values()):
                kwargs = {k: v for k, v in kwargs.items() if k in params}
        except (TypeError, ValueError):
            pass
        try:
            llm = Llama(**kwargs)
        except Exception:
            if "chat_handler" not in kwargs:
                raise
            kwargs.pop("chat_handler", None)  # retry text-only
            llm = Llama(**kwargs)
        _local_llama = llm
        _local_llama_key = key
        _loaded_file = base
        return llm


def _local_prompt(messages) -> str:
    parts = [f"{m['role']}: {m['content']}" for m in messages]
    parts.append("assistant:")
    return "\n".join(parts)


def _local_create(llm, messages, stream: bool, pal, max_tokens, image_ok: bool = False):
    gen = resolve_gen(pal)
    mt = max_tokens if max_tokens is not None else (gen["n_predict"] if gen["n_predict"] > 0 else 512)
    try:
        mt = max(1, min(8192, int(mt)))
    except (TypeError, ValueError):
        mt = 512
    kwargs = {
        "temperature": gen["temperature"], "top_p": gen["top_p"],
        "top_k": gen["top_k"], "repeat_penalty": gen["penalty_repeat"],
        "max_tokens": mt,
    }
    if gen["seed"] >= 0:
        kwargs["seed"] = gen["seed"]
    try:
        return llm.create_chat_completion(messages=messages, stream=stream, **kwargs)
    except Exception:
        # No chat template / unsupported message shape in this build:
        # fall back to a plain completion prompt (text chats only).
        if image_ok:
            raise  # never flatten a photo message into a plain-text prompt
        return llm.create_completion(prompt=_local_prompt(messages), stream=stream, **kwargs)


def _find_llama_bin() -> str | None:
    env = os.environ.get("ARGON_LLAMA_BIN")
    candidates = [env] if env else []
    exe = "llama-server.exe" if os.name == "nt" else "llama-server"
    home = os.path.expanduser("~")
    # Bundled engine shipped inside the PC zip (PocketPal-style: the app
    # distro carries its own llama-server per platform — no pip install).
    bundled_sub = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    candidates.append(os.path.join(BASE_DIR, "bin", bundled_sub, exe))
    candidates += [
        os.path.join(BASE_DIR, "bin", exe),
        os.path.join(BASE_DIR, "llama", exe),
        os.path.join(BASE_DIR, exe),
        shutil.which("llama-server"),
        shutil.which("llama-server.exe"),
        os.path.join(home, ".local", "bin", exe),
        "/usr/local/bin/" + exe,
        "/opt/homebrew/bin/" + exe,
    ]
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA", "")
        candidates += [
            os.path.join(local, "Microsoft", "WinGet", "Links", exe) if local else "",
            os.path.join(home, "scoop", "shims", exe),
            r"C:\ProgramData\chocolatey\bin\\" + exe,
        ]
    for cand in candidates:
        if cand and os.path.isfile(cand):
            return cand
    return None


def _installed_files() -> list[str]:
    out = []
    try:
        names = sorted(os.listdir(MODELS_DIR))
    except OSError:
        return out
    for name in names:
        path = os.path.join(MODELS_DIR, name)
        if name.lower().endswith(".gguf") and "mmproj" not in name.lower() and os.path.isfile(path) and os.path.getsize(path) > 50_000_000:
            out.append(name)
    return out



def _is_mmproj_name(name: str) -> bool:
    return "mmproj" in (name or "").lower()


def _find_mmproj(model_path: str) -> str | None:
    """Vision projector (.gguf) belonging to ``model_path``, if downloaded.

    Catalog companions first (the entry's ``mmproj`` field), then any
    mmproj file whose name clearly belongs to this model, then — when
    exactly one projector exists on the device — that one."""
    if not model_path:
        return None
    base = os.path.basename(model_path)
    try:
        names = sorted(os.listdir(MODELS_DIR))
    except OSError:
        return None
    lowered = {}
    for n in names:
        if not (n.lower().endswith(".gguf") and _is_mmproj_name(n)):
            continue
        p = os.path.join(MODELS_DIR, n)
        try:
            if os.path.isfile(p) and os.path.getsize(p) > 1_000_000:
                lowered[n.lower()] = n
        except OSError:
            continue
    entry = get_model(base)
    if entry and entry.get("mmproj"):
        hit = lowered.get(entry["mmproj"].lower())
        if hit:
            return os.path.join(MODELS_DIR, hit)
    stem = os.path.splitext(base)[0].lower()
    core = stem.rsplit("-", 1)[0] if "-" in stem else stem
    for low, name in lowered.items():
        cand = low.replace("mmproj", "", 1).strip("-_. ")
        if cand and (cand.startswith(core) or core.startswith(cand[:12])
                     or stem in low or cand in stem):
            return os.path.join(MODELS_DIR, name)
    if len(lowered) == 1:
        return os.path.join(MODELS_DIR, next(iter(lowered.values())))
    return None


def _vision_chat_handler(model_base: str, mmproj_path: str):
    """Best llama-cpp-python multimodal handler for this model family."""
    try:
        import llama_cpp.llama_chat_format as cf
    except Exception:
        return None
    name = (model_base or "").lower()
    mm = os.path.basename(mmproj_path or "").lower()

    def _pick(*names):
        for n in names:
            cls = getattr(cf, n, None)
            if cls is not None:
                return cls
        return None

    cls = None
    if "minicpm" in name or "minicpm" in mm:
        cls = _pick("MiniCPMv26ChatHandler")
    elif "moondream" in name or "moondream" in mm:
        cls = _pick("MoondreamChatHandler")
    elif "gemma-4" in name or "gemma4" in name:
        cls = _pick("Gemma4ChatHandler", "MTMDChatHandler")
    elif "qwen" in name and "vl" in name:
        cls = _pick("Qwen25VLChatHandler", "MTMDChatHandler")
    elif "llava" in name or "llava" in mm:
        cls = _pick("Llava16ChatHandler" if ("1.6" in name or "-16" in name)
                    else "Llava15ChatHandler")
    if cls is None:
        cls = _pick("MTMDChatHandler", "Llava15ChatHandler")
    if cls is None:
        return None
    try:
        return cls(clip_model_path=mmproj_path, verbose=False)
    except TypeError:
        try:
            return cls(clip_model_path=mmproj_path)
        except Exception:
            return None
    except Exception:
        return None


def _clean_image(value) -> str | None:
    """Validate a chat image data URL (junk/oversized -> None)."""
    if not isinstance(value, str) or not value.startswith("data:image/"):
        return None
    head, sep, payload = value.partition(",")
    if not sep or ";base64" not in head or len(payload) > 3_400_000:
        return None
    try:
        base64.b64decode(payload, validate=True)
    except Exception:
        return None
    return value


def _resolve_model_path() -> str | None:
    """Selected model first, then catalog order (phone model first)."""
    installed = _installed_files()
    if not installed:
        return None
    env_model = os.environ.get("ARGON_MODEL")
    ordered: list[str] = []
    if _selected_file:
        ordered.append(os.path.basename(_selected_file))
    if env_model:
        ordered.append(os.path.basename(env_model))
    ordered += [m["file"] for m in MODELS]
    ordered += installed
    lowered = {name.lower(): name for name in installed}
    for want in ordered:
        hit = lowered.get(str(want).lower())
        if hit:
            return os.path.join(MODELS_DIR, hit)
    return None


def _llama_healthy() -> bool:
    try:
        req = urllib.request.Request(LLAMA_HEALTH, method="GET")
        with urllib.request.urlopen(req, timeout=1) as resp:
            return resp.status == 200
    except Exception:
        return False


def _stop_llama_locked() -> None:
    global _llama_proc, _loaded_file, _loaded_mmproj, _local_llama, _local_llama_key
    if _local_llama is not None:
        with _local_llama_lock:
            _local_llama = None
            _local_llama_key = None
        gc.collect()
    if _llama_proc is not None and _llama_proc.poll() is None:
        try:
            _llama_proc.terminate()
            _llama_proc.wait(timeout=5)
        except Exception:
            try:
                _llama_proc.kill()
            except Exception:
                pass
    _llama_proc = None
    _loaded_file = None
    _loaded_mmproj = None


def stop_llama() -> None:
    with _llama_lock:
        _stop_llama_locked()


atexit.register(stop_llama)


def _set_engine_error(msg) -> str | None:
    global _engine_last_error
    _engine_last_error = (str(msg)[:500] if msg else None)
    return _engine_last_error


def _free_port() -> int:
    """An ephemeral free TCP port on 127.0.0.1 (llama-server must not
    fight over the old fixed 8081 with orphans/other apps)."""
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _drain_server_stderr(proc) -> None:
    """Keep the last llama-server stderr lines for diagnostics
    (v1 sent stderr to DEVNULL, so start failures were invisible)."""
    try:
        for line in proc.stderr:
            _server_err_tail.append(line.rstrip())
            del _server_err_tail[:-30]
    except Exception:
        pass


def _server_err_tail_text() -> str:
    lines = [ln for ln in _server_err_tail if ln.strip()]
    return " | ".join(lines[-3:])[:300]


def ensure_llama() -> tuple[bool, str | None, str | None]:
    """Lazily boot llama-server with the resolved model. Returns
    (ok, model_basename, error_message). Sticky: never swaps models unless
    the user selected a different file."""
    global _llama_proc, _loaded_file, _loaded_mmproj, _llama_port, LLAMA_URL, LLAMA_HEALTH
    with _llama_lock:
        path = _resolve_model_path()
        if not path:
            return False, None, (
                "No model downloaded yet. Tap Models above (or run: "
                "python3 download_models.py --phone) to get the ~400 MB phone model."
            )
        base = os.path.basename(path)
        mmproj = _find_mmproj(path)
        if _has_llama_cpp():
            # PocketPal-style: run llama.cpp in-process (same process as
            # the app) instead of spawning a llama-server binary.
            if _llama_proc is not None and _llama_proc.poll() is None:
                _stop_llama_locked()
            try:
                _local_llama_instance(base, path)
                _set_engine_error(None)
                return True, base, None
            except Exception as exc:
                _set_engine_error(f"in-process engine failed to load the model: {type(exc).__name__}: {exc}")
                if not _find_llama_bin():
                    if sys.platform.startswith("android"):
                        return False, base, (
                            f"llama.cpp in-process engine failed to load the model ({exc}). "
                            "The engine is bundled in the app — restart the app, "
                            "or try the smaller phone model."
                        )
                    return False, base, (
                        f"llama.cpp in-process engine failed to load the model ({exc}). "
                        "Try the smaller phone model, or reinstall the engine: "
                        "pip install llama-cpp-python."
                    )
                # fall through to the llama-server binary below
        if _llama_proc is not None and _llama_proc.poll() is None and _loaded_file == base and _loaded_mmproj == mmproj:
            if _llama_healthy():
                return True, base, None
        binary = _find_llama_bin()
        if not binary:
            if _llama_healthy() and _loaded_file == base:
                return True, base, None
            if sys.platform.startswith("android"):
                return False, base, (
                    "Model found, but the bundled AI engine could not be started, "
                    "so the model cannot run yet. Restart the app; if it keeps "
                    "happening, reinstall Saathi Pal. Until then: instant-mode replies."
                )
            return False, base, (
                "Model found, but no AI engine is installed yet, so the model "
                "cannot run. Open Models and tap 'Install AI engine' (one-tap "
                "install of llama-cpp-python), or run: pip install "
                "llama-cpp-python — or drop a llama-server binary into the "
                "bin folder next to app.py. Until then: instant-mode replies."
            )
        _stop_llama_locked()
        threads = str(max(1, min(4, os.cpu_count() or 2)))
        extra = []
        if SETTINGS["mlock"]:
            extra.append("--mlock")
        if not SETTINGS["mmap"]:
            extra.append("--no-mmap")
        if SETTINGS["repack"]:
            extra.append("--repack")
        if SETTINGS["gen"].get("jinja"):
            extra.append("--jinja")
        ctx = str(SETTINGS["ctx"])
        mmproj_args = ["--mmproj", mmproj] if mmproj else []
        attempts = [
            ["--cache-type-k", "q8_0", "--cache-type-v", "q8_0"],
            [],
        ]
        last_err = ""
        for extra_args in attempts:
            _llama_port = _free_port()
            LLAMA_URL = f"http://127.0.0.1:{_llama_port}/v1/chat/completions"
            LLAMA_HEALTH = f"http://127.0.0.1:{_llama_port}/health"
            cmd = [binary, "-m", path, "--host", "127.0.0.1", "--port", str(_llama_port),
                   "--ctx-size", ctx, "-np", "1", "--threads", threads,
                   "--no-warmup"] + mmproj_args + extra_args + extra
            del _server_err_tail[:]
            try:
                _llama_proc = subprocess.Popen(
                    cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                    creationflags=getattr(subprocess, "HIGH_PRIORITY_CLASS", 0) if os.name == "nt" else 0,
                )
            except Exception as exc:
                last_err = f"could not start {os.path.basename(binary)}: {exc}"
                continue
            threading.Thread(target=_drain_server_stderr, args=(_llama_proc,),
                             daemon=True, name="llama-stderr").start()
            started = time.time()
            while time.time() - started < 120:  # slow storage / big model
                if _llama_proc.poll() is not None:
                    break
                if _llama_healthy():
                    _loaded_file = base
                    _loaded_mmproj = mmproj
                    _set_engine_error(None)
                    return True, base, None
                time.sleep(0.5)
            tail = _server_err_tail_text()
            if _llama_proc.poll() is None:
                # Alive but not ready after 120 s: identical retry
                # args cannot help, report the captured server log.
                last_err = "llama-server did not become ready within 120 s. " + tail
                _set_engine_error(f"llama-server failed to start: {last_err}")
                _stop_llama_locked()
                break
            last_err = tail or f"llama-server exited with code {_llama_proc.returncode}"
            _set_engine_error(f"llama-server failed to start: {last_err}")
            _stop_llama_locked()
        return False, base, (
            "AI engine (llama-server) failed to start, so the model cannot run. "
            f"Server said: {last_err or 'no output'} "
            "Try the smaller phone model, or tap Diagnose engine in "
            "Models for the full report."
        )


def _strip_think(text: str) -> str:
    """Remove <think>…</think> reasoning blocks (per-pal gen setting)."""
    s = re.sub(r"(?is)<think>.*?</think>", "", text or "")
    s = re.sub(r"(?is)<think>.*$", "", s)
    return s.strip()


def _messages(prompt: str, chat_id: int | None = None,
              pal: dict | None = None, image=None) -> list[dict]:
    pal_system = (pal.get("system_prompt") or "").strip() if pal else ""
    system = pal_system or SYSTEM_PROMPT
    ctx = personal_context_text()
    if ctx:
        system += ("\n\nPersonal facts about the user (saved privately on this "
                   f"device — use them when relevant):\n{ctx}")
    if pal:
        try:
            _know = _pal_knowledge_context(pal, prompt)
        except Exception:
            _know = ""
        if _know:
            system += _know
    msgs = [{"role": "system", "content": system}]
    if chat_id is not None:
        try:
            turns = chat_turns(chat_id)
        except Exception:
            turns = []
    else:
        with HISTORY_LOCK:
            turns = list(HISTORY[-4:])
    for turn in turns:
        msgs.append({"role": "user", "content": turn["user"][:800]})
        msgs.append({"role": "assistant", "content": turn["ai"][:800]})
    _text = (prompt or "")[:2000]
    if image:
        msgs.append({"role": "user", "content": [
            {"type": "text", "text": _text},
            {"type": "image_url", "image_url": {"url": image}},
        ]})
    else:
        msgs.append({"role": "user", "content": _text})
    return msgs


def _loads_stats(raw) -> dict | None:
    """Parse a stored stats JSON blob; junk/legacy rows yield None."""
    if not raw:
        return None
    try:
        v = json.loads(raw)
    except Exception:
        return None
    return v if isinstance(v, dict) else None


def _now_stats(t0: float) -> dict:
    """Instant-reply stats: total ms so far (TTFT == total, one-shot)."""
    ms = round((time.perf_counter() - t0) * 1000, 2)
    return {"ms": ms, "ttft_ms": ms}


def _persist_turn(chat_id: int | None, user: str, ai: str, source: str | None,
                  skip_user: bool = False, restore_id: int | None = None,
                  stats: dict | None = None) -> None:
    """Save a completed turn to the chat's history. Failure (e.g. full disk)
    must never break the chat itself, so DB errors are swallowed here.
    skip_user: redo/edit-resend — the prompt row already exists."""
    if chat_id is None:
        return
    try:
        if skip_user:
            add_reply(chat_id, ai, source, restore_id=restore_id, stats=stats)
        else:
            add_turn(chat_id, user, ai, source, stats=stats)
    except Exception:
        pass


def _regen_take(chat_id: int | None, regen_mid) -> int | None:
    """Redo step 1: take the old reply out (so generation runs without it
    in context). Returns its id for in-place restore on save, else None
    (no such reply — callers then fall back to a normal turn)."""
    mid = _coerce_chat_id(regen_mid)
    if mid is None or chat_id is None:
        return None
    try:
        return mid if delete_message(chat_id, mid) else None
    except Exception:
        return None


def _remember(user: str, ai: str, chat_id: int | None = None, source: str | None = None,
              skip_user: bool = False, restore_id: int | None = None,
              stats: dict | None = None) -> None:
    if chat_id is not None:
        _persist_turn(chat_id, user, ai, source, skip_user=skip_user,
                      restore_id=restore_id, stats=stats)
        return
    with HISTORY_LOCK:
        HISTORY.append({"user": user, "ai": ai})
        while len(HISTORY) > 4:
            HISTORY.pop(0)


def _payload(prompt: str, stream: bool, chat_id: int | None = None,
             pal: dict | None = None, max_tokens=None, image=None) -> bytes:
    gen = resolve_gen(pal)
    body = {
        "messages": _messages(prompt, chat_id, pal, image),
        "temperature": gen["temperature"],
        "top_k": gen["top_k"],
        "top_p": gen["top_p"],
        "min_p": gen["min_p"],
        "repeat_penalty": gen["penalty_repeat"],
        "repeat_last_n": gen["penalty_last_n"],
        "frequency_penalty": gen["penalty_freq"],
        "presence_penalty": gen["penalty_present"],
        "stream": stream,
    }
    if gen["n_predict"] > 0:
        body["max_tokens"] = gen["n_predict"]
    if gen["seed"] >= 0:
        body["seed"] = gen["seed"]
    if gen["mirostat"] > 0:
        body["mirostat"] = gen["mirostat"]
        body["mirostat_tau"] = 5.0
        body["mirostat_eta"] = 0.1
    if gen["typical_p"] < 1.0:
        body["typical_p"] = gen["typical_p"]
    if gen["xtc_probability"] > 0:
        body["xtc_probability"] = gen["xtc_probability"]
        body["xtc_threshold"] = gen["xtc_threshold"]
    if max_tokens is not None:
        try:
            body["max_tokens"] = max(1, min(8192, int(max_tokens)))
        except (TypeError, ValueError):
            pass
    return json.dumps(body).encode("utf-8")


def ask_model(prompt: str, chat_id: int | None = None,
              pal: dict | None = None, max_tokens=None, image=None) -> str:
    if _local_llama is not None:
        path = _resolve_model_path()
        if path:
            llm = _local_llama_instance(os.path.basename(path), path)
            with _local_gen_lock:
                out = _local_create(llm, _messages(prompt, chat_id, pal, image), False, pal, max_tokens, image_ok=bool(image))
            return _clean_reply(out["choices"][0]["message"]["content"])
    req = urllib.request.Request(LLAMA_URL, data=_payload(prompt, False, chat_id, pal, max_tokens, image),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    return _clean_reply(data["choices"][0]["message"]["content"])


def _stream_chunk_text(chunk) -> str:
    """Text delta from a streaming chunk, chat or completion style.
    Handles dict chunks (choices[].delta.content/text, choices[].text)
    and object-style chunks; never raises."""
    try:
        choices = chunk.get("choices") if isinstance(chunk, dict) else getattr(chunk, "choices", None)
        if not choices:
            return ""
        first = choices[0]
        if isinstance(first, dict):
            delta = first.get("delta") or {}
            if isinstance(delta, dict):
                for key in ("content", "text"):
                    if delta.get(key):
                        return str(delta[key])
            if first.get("text"):
                return str(first["text"])
            msg = first.get("message") or {}
            if isinstance(msg, dict) and msg.get("content"):
                return str(msg["content"])
            return ""
        delta = getattr(first, "delta", None)
        for attr in ("content", "text"):
            val = getattr(delta, attr, None) if delta is not None else None
            if val:
                return str(val)
        val = getattr(first, "text", None)
        return str(val) if val else ""
    except Exception:
        return ""


def stream_model(prompt: str, chat_id: int | None = None, pal: dict | None = None,
                 max_tokens=None, image=None):
    """Yield token strings from the active engine's stream."""
    if _local_llama is not None:
        path = _resolve_model_path()
        if path:
            llm = _local_llama_instance(os.path.basename(path), path)
            with _local_gen_lock:
                out = _local_create(llm, _messages(prompt, chat_id, pal, image), True, pal, max_tokens, image_ok=bool(image))
                for chunk in out:
                    delta = _stream_chunk_text(chunk)
                    if delta:
                        yield delta
            return
    req = urllib.request.Request(LLAMA_URL, data=_payload(prompt, True, chat_id, pal, max_tokens, image),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=300) as resp:
        for raw in resp:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data: "):
                continue
            payload = line[6:]
            if payload == "[DONE]":
                break
            try:
                delta = json.loads(payload)["choices"][0].get("delta", {}).get("content")
            except Exception:
                continue
            if delta:
                yield delta


def answer(prompt: str, chat_id: int | None = None, regen_mid=None,
           pal_id=None, think=None, max_tokens=None, image=None) -> dict:
    chat_id = _coerce_chat_id(chat_id)
    pal = _resolve_pal(pal_id)
    talents = resolve_talents(pal)
    _include_thinking = (resolve_gen(pal)["include_thinking"]
                         if think is None else bool(think))
    t0 = time.perf_counter()
    clean = (prompt or "").strip()
    _raw_image = image
    image = _clean_image(image)
    if _raw_image and not image:
        _bad_msg = ("That image couldn't be read — it may be too large or in an "
                    "unsupported format. Try a smaller JPG or PNG photo.")
        _persist_turn(chat_id, clean or "(photo)", _bad_msg, "vision",
                      stats={"ms": 0.0, "ttft_ms": 0.0})
        return {"reply": _bad_msg, "source": "vision", "chat_id": chat_id,
                "ms": 0.0, "model": None}
    if image and not clean:
        clean = "Describe this image."
    if not clean and not image:
        return {"reply": "Type a message first.", "source": "instant", "ms": 0.0,
                "model": None, "chat_id": chat_id}
    regen_id = _regen_take(chat_id, regen_mid)

    def _st() -> dict:
        return _now_stats(t0)
    # False-premise corrections win over everything (even memory saving).
    # Photos always go to the model — the instant routes can't see them.
    premise = _premise_correction_reply(clean) if not image else None
    if premise is not None:
        _persist_turn(chat_id, clean, premise, "Premise check", skip_user=regen_id is not None, restore_id=regen_id, stats=_st())
        return {"reply": premise, "source": "Premise check", "chat_id": chat_id,
                "ms": round((time.perf_counter() - t0) * 1000, 2), "model": None}
    personal = _try_personal_command(clean) if not image else None
    if personal is not None:
        reply, source = personal
        _persist_turn(chat_id, clean, reply, source, skip_user=regen_id is not None, restore_id=regen_id, stats=_st())
        return {"reply": reply, "source": source, "chat_id": chat_id,
                "ms": round((time.perf_counter() - t0) * 1000, 2), "model": None}
    instant = instant_reply(clean, talents) if not image else None
    if instant is not None:
        reply, source = instant
        _persist_turn(chat_id, clean, reply, source, skip_user=regen_id is not None, restore_id=regen_id, stats=_st())
        return {"reply": reply, "source": source, "chat_id": chat_id,
                "ms": round((time.perf_counter() - t0) * 1000, 2), "model": None}
    ok, model_file, error = ensure_llama()
    if not ok:
        _persist_turn(chat_id, clean, error, "no-model", skip_user=regen_id is not None, restore_id=regen_id, stats=_st())
        return {"reply": error, "source": "no-model", "chat_id": chat_id,
                "ms": round((time.perf_counter() - t0) * 1000, 2), "model": model_file}
    try:
        if image:
            try:
                reply = ask_model(clean, chat_id, pal, max_tokens, image=image)
            except TypeError:
                reply = ask_model(clean, chat_id, pal, max_tokens)
        else:
            reply = ask_model(clean, chat_id, pal, max_tokens)
    except Exception as exc:
        err_reply = f"Model error: {exc}"
        _persist_turn(chat_id, clean, err_reply, "model-error", skip_user=regen_id is not None, restore_id=regen_id, stats=_st())
        return {"reply": err_reply, "source": "model-error", "chat_id": chat_id,
                "ms": round((time.perf_counter() - t0) * 1000, 2), "model": model_file}
    reply = _clean_reply(reply) or "No response received."
    if not _include_thinking:
        reply = _strip_think(reply) or "No response received."
    _remember(clean, reply, chat_id, f"model:{model_file}", skip_user=regen_id is not None, restore_id=regen_id, stats=_st())
    return {"reply": reply, "source": f"model:{model_file}", "chat_id": chat_id,
            "ms": round((time.perf_counter() - t0) * 1000, 2), "model": model_file}


def stream_answer(prompt: str, chat_id: int | None = None, regen_mid=None,
                  pal_id=None, think=None, max_tokens=None, image=None):
    """SSE events: token... then done. Instant replies never touch llama."""
    chat_id = _coerce_chat_id(chat_id)
    pal = _resolve_pal(pal_id)
    talents = resolve_talents(pal)
    _include_thinking = (resolve_gen(pal)["include_thinking"]
                         if think is None else bool(think))
    regen_id = _regen_take(chat_id, regen_mid)
    t0 = time.perf_counter()
    _rich: dict = {}

    def _st() -> dict:
        return _rich or _now_stats(t0)

    clean = (prompt or "").strip()
    _raw_image = image
    image = _clean_image(image)
    if image and not clean:
        clean = "Describe this image."
    # Same order as answer(): premise -> personal -> instant. No model boot.
    # (Photos skip the instant routes entirely and go to the model.)
    if _raw_image and not image:
        _bad_msg = ("That image couldn't be read — it may be too large or in an "
               "unsupported format. Try a smaller JPG or PNG photo.")
        _stats = _st()
        _persist_turn(chat_id, clean or "(photo)", _bad_msg, "vision", skip_user=regen_id is not None, restore_id=regen_id, stats=_stats)
        yield {"type": "token", "token": _bad_msg}
        yield {"type": "done", "reply": _bad_msg, "source": "vision", "model": None,
               "chat_id": chat_id, "ms": round((time.perf_counter() - t0) * 1000, 2), "stats": _stats}
        return
    routed = None
    if clean and not image:
        premise = _premise_correction_reply(clean)
        if premise is not None:
            routed = (premise, "Premise check")
        else:
            routed = _try_personal_command(clean) or instant_reply(clean, talents)
    if routed is not None:
        reply, source = routed
        stats = _st()
        _persist_turn(chat_id, clean, reply, source, skip_user=regen_id is not None, restore_id=regen_id, stats=stats)
        yield {"type": "token", "token": reply}
        yield {"type": "done", "reply": reply, "source": source, "model": None,
               "chat_id": chat_id, "ms": round((time.perf_counter() - t0) * 1000, 2), "stats": stats}
        return
    ok, model_file, error = ensure_llama()
    if not ok:
        stats = _st()
        _persist_turn(chat_id, clean, error, "no-model", skip_user=regen_id is not None, restore_id=regen_id, stats=stats)
        yield {"type": "token", "token": error}
        yield {"type": "done", "reply": error, "source": "no-model", "model": model_file,
               "chat_id": chat_id, "ms": round((time.perf_counter() - t0) * 1000, 2), "stats": stats}
        return
    chunks: list[str] = []
    first_ts = None
    last_ts = None
    try:
        if image:
            try:
                _tokens = stream_model(clean, chat_id, pal, max_tokens, image=image)
            except TypeError:
                _tokens = stream_model(clean, chat_id, pal, max_tokens)
        else:
            _tokens = stream_model(clean, chat_id, pal, max_tokens)
        for token in _tokens:
            now = time.perf_counter()
            if first_ts is None:
                first_ts = now
            last_ts = now
            chunks.append(token)
            yield {"type": "token", "token": token}
    except Exception as exc:
        note = f"\nModel error: {exc}"
        if not chunks:
            yield {"type": "token", "token": note.strip()}
        chunks.append(note)
    reply = _clean_reply("".join(chunks)) or "No response received."
    if not _include_thinking:
        reply = _strip_think(reply) or "No response received."
    _total_ms = round((time.perf_counter() - t0) * 1000, 2)
    _ttft_s = (first_ts - t0) if first_ts else 0.0
    _gen_s = (last_ts - first_ts) if (first_ts and last_ts and last_ts > first_ts) else 0.0
    try:
        _prompt_chars = len(clean)
        for _m in _messages(clean, chat_id, pal):
            _c = _m.get("content", "")
            if isinstance(_c, str):
                _prompt_chars += len(_c)
            elif isinstance(_c, list):
                _prompt_chars += sum(len(p.get("text", "")) for p in _c if isinstance(p, dict))
    except Exception:
        _prompt_chars = len(clean)
    _est_prompt_tok = max(1, _prompt_chars // 4)
    _rich.update({
        "ms": _total_ms,
        "ttft_ms": round((first_ts - t0) * 1000, 2) if first_ts else _total_ms,
        "tokens": len(chunks),
        "gen_ms": (round((last_ts - first_ts) * 1000, 2)
                   if (first_ts and last_ts and last_ts > first_ts) else 0),
        "pp_tok_s": round(_est_prompt_tok / _ttft_s, 2) if _ttft_s > 0 else 0,
        "tg_tok_s": round(len(chunks) / _gen_s, 2) if _gen_s > 0 else 0,
    })
    _remember(clean, reply, chat_id, f"model:{model_file}", skip_user=regen_id is not None, restore_id=regen_id, stats=_st())
    yield {"type": "done", "reply": reply, "source": f"model:{model_file}",
           "chat_id": chat_id,
           "model": model_file, "ms": round((time.perf_counter() - t0) * 1000, 2),
           "stats": _st(), "pp_tok_s": _rich.get("pp_tok_s", 0),
           "tg_tok_s": _rich.get("tg_tok_s", 0), "rss_mb": _rss_mb() or 0}


def _rss_mb() -> float | None:
    try:
        with open("/proc/self/status", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024.0
    except Exception:
        pass
    return None


def _system_ram() -> tuple[float | None, float | None]:
    """Real device RAM: (total_mb, used_mb); either may be None if unknown.

    Linux/Android: /proc/meminfo (used = total - MemAvailable). Windows:
    GlobalMemoryStatusEx via ctypes. macOS: vm_stat estimate. No guessing —
    unknown stays None and the UI shows what it can.
    """
    total = detect_ram_mb()
    used = None
    try:
        vals: dict[str, float] = {}
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) >= 2 and parts[0] in ("MemTotal:", "MemAvailable:"):
                    vals[parts[0]] = int(parts[1]) / 1024.0
        if total is None:
            total = vals.get("MemTotal:")
        if total and vals.get("MemAvailable:") is not None:
            used = max(0.0, total - vals["MemAvailable:"])
    except Exception:
        pass
    if used is None and os.name == "nt":
        win_total, win_avail = win_phys_ram_mb()
        if win_total:
            total = win_total
            if win_avail is not None:
                used = max(0.0, win_total - win_avail)
    if used is None:
        try:  # macOS vm_stat (absent elsewhere -> skipped quietly)
            out = subprocess.run(["vm_stat"], capture_output=True, text=True,
                                 timeout=5).stdout
            page = 4096
            free_pages = inactive = speculative = 0
            for line in out.splitlines():
                if "page size of" in line:
                    page = int(line.split("page size of")[1].split()[0])
                    continue
                key, _, rest = line.partition(":")
                num = rest.strip().rstrip(".")
                if not num.isdigit():
                    continue
                if key.startswith("Pages free"):
                    free_pages = int(num)
                elif key.startswith("Pages inactive"):
                    inactive = int(num)
                elif key.startswith("Pages speculative"):
                    speculative = int(num)
            if total is None:
                mem = subprocess.run(["sysctl", "-n", "hw.memsize"],
                                     capture_output=True, text=True, timeout=5).stdout
                total = int(mem.strip()) / (1024 * 1024)
            if total and (free_pages or inactive or speculative):
                used = total - (free_pages + inactive + speculative) * page / (1024 * 1024)
                used = min(max(used, 0.0), total)
        except Exception:
            pass
    return total, used


def _dir_bytes(path: str) -> int:
    """Total size of all files under a directory (0 when unreadable)."""
    total = 0
    try:
        for root, _dirs, files in os.walk(path):
            for name in files:
                try:
                    total += os.path.getsize(os.path.join(root, name))
                except OSError:
                    pass
    except OSError:
        pass
    return total


def _storage_view() -> dict:
    """Real device storage (ROM/SSD) for the filesystem this app lives on,
    plus this app's own footprint: models, chat DB, knowledge packs."""
    probe = MODELS_DIR if os.path.isdir(MODELS_DIR) else BASE_DIR
    total = used = free = 0
    try:
        du = shutil.disk_usage(probe)
        total, used, free = int(du.total), int(du.used), int(du.free)
    except OSError:
        pass
    try:
        db_bytes = os.path.getsize(HISTORY_DB)
    except OSError:
        db_bytes = 0
    return {
        "path": probe,
        "total_bytes": total,
        "used_bytes": used,
        "free_bytes": free,
        "models_bytes": _dir_bytes(MODELS_DIR),
        "db_bytes": int(db_bytes),
        "kb_bytes": _dir_bytes(KB_DIR),
    }


def _models_view() -> list[dict]:
    ram = detect_ram_mb()
    rec_id = recommend(ram)["id"] if ram else None
    installed = {n.lower(): n for n in _installed_files()}
    out = []
    for m in MODELS:
        entry = dict(m)
        hit = installed.get(m["file"].lower())
        entry["installed"] = bool(hit)
        entry["installed_mb"] = round(os.path.getsize(os.path.join(MODELS_DIR, hit)) / 1e6, 1) if hit else None
        entry["fits"] = fits_ram(m, ram)
        entry["recommended"] = (m["id"] == rec_id)
        entry["vision"] = bool(entry.get("mmproj"))
        entry["mmproj_installed"] = bool(entry.get("mmproj")) and (entry["mmproj"].lower() in installed)
        out.append(entry)
    for name in _installed_files():
        if get_model(name) is None:
            out.append({"id": "custom", "file": name, "name": name, "url": None,
                        "size_mb": round(os.path.getsize(os.path.join(MODELS_DIR, name)) / 1e6, 1),
                        "min_ram_mb": 1024, "tag": "Custom", "note": "Downloaded outside the catalog.",
                        "installed": True,
                        "installed_mb": round(os.path.getsize(os.path.join(MODELS_DIR, name)) / 1e6, 1),
                        "fits": True, "recommended": False, "vision": False, "mmproj_installed": False})
    return out


_llama_version_cache = {"done": False, "value": None}


def _llama_version() -> str | None:
    """First line of `llama-server --version`, cached (None if unavailable)."""
    if _llama_version_cache["done"]:
        return _llama_version_cache["value"]
    binary = _find_llama_bin()
    if not binary:
        if _has_llama_cpp():
            try:
                from importlib.metadata import version as _pkg_version
                value = f"in-process (llama-cpp-python {_pkg_version('llama-cpp-python')})"
            except Exception:
                value = "in-process (llama-cpp-python)"
            _llama_version_cache.update({"done": True, "value": value})
            return value
        return None
    value = None
    try:
        out = subprocess.run([binary, "--version"], capture_output=True,
                             text=True, timeout=3)
        lines = (out.stdout or out.stderr or "").strip().splitlines()
        if lines:
            value = lines[0].strip()[:80] or None
    except Exception:
        value = None
    _llama_version_cache.update({"done": True, "value": value})
    return value


def delete_model_file(file_value) -> bool:
    """Remove a downloaded model file from MODELS_DIR (by basename)."""
    global _selected_file
    name = os.path.basename(str(file_value or ""))
    if not name.lower().endswith(".gguf"):
        return False
    path = os.path.join(MODELS_DIR, name)
    if not os.path.isfile(path):
        return False
    try:
        os.remove(path)
    except OSError:
        return False
    if _loaded_file == name:
        stop_llama()
    if _selected_file == name:
        _selected_file = None
    return True


def engine_diagnose() -> dict:
    """Live engine health report (Models > Diagnose engine): probes
    the in-process bindings, the bundled llama-server binary, and
    the running server, with the exact errors — engine v2."""
    binary = _find_llama_bin()
    version = None
    if binary:
        try:
            out = subprocess.run([binary, "--version"], capture_output=True,
                                 text=True, timeout=3)
            lines = (out.stdout or out.stderr or "").strip().splitlines()
            version = lines[0].strip()[:120] if lines else None
        except Exception as exc:
            version = f"probe failed: {exc}"
    running = bool(_llama_proc is not None and _llama_proc.poll() is None)
    return {
        "ok": _engine_kind() != "instant",
        "engine": _engine_kind(),
        "pref": _engine_pref(),
        "platform": sys.platform,
        "python": sys.version.split()[0],
        "is_android": sys.platform.startswith("android"),
        "inprocess": {
            "importable": _llama_cpp_importable(),
            "import_error": _llama_cpp_import_error_text,
            "lib_env": os.environ.get("LLAMA_CPP_LIB_PATH"),
            "lib_error": _llama_lib_error,
        },
        "binary": {
            "path": binary,
            "version": version,
            "executable": bool(binary and os.access(binary, os.X_OK)),
        },
        "server": {
            "running": running,
            "port": _llama_port,
            "healthy": bool(running and _llama_port and _llama_healthy()),
            "loaded_file": _loaded_file,
            "stderr_tail": list(_server_err_tail)[-8:],
        },
        "last_error": _engine_last_error,
        "models_dir": MODELS_DIR,
        "model_resolved": _resolve_model_path(),
    }


def _engine_reset() -> None:
    """Restart the engine: stop server + in-process model, forget
    the lib-prep latch and cached errors, retry from scratch."""
    global _llama_lib_prepped
    stop_llama()
    _llama_lib_prepped = False
    _set_engine_error(None)
    _llama_version_cache.update({"done": False, "value": None})


def status_view() -> dict:
    ram = detect_ram_mb()
    rec = recommend(ram)
    stats = _history_stats()
    rss = _rss_mb()
    ram_total, ram_used = _system_ram()
    return {
        "ok": True,
        "model_loaded": _loaded_file,
        "selected": _selected_file,
        "settings": _settings_view(),
        "llama_running": bool(_local_llama is not None or (_llama_proc is not None and _llama_proc.poll() is None)),
        "llama_binary": bool(_find_llama_bin()),
        "llama_cpp_local": _has_llama_cpp(),
        "is_android": sys.platform.startswith("android"),
        "engine": _engine_kind(_has_llama_cpp(), bool(_find_llama_bin())),
        "engine_install": dict(_engine_install_state),
        "engine_error": _engine_last_error,
        "llama_port": _llama_port,
        "llama_stderr_tail": _server_err_tail_text() or None,
        "llama_lib_error": _llama_lib_error,
        "llama_cpp_import_error": _llama_cpp_import_error_text,
        "llama_version": _llama_version(),
        "installed": [m["file"] for m in _models_view() if m["installed"]],
        "ram_mb_detected": round(ram, 0) if ram else None,
        "ram_total_mb": round(ram_total, 0) if ram_total else None,
        "ram_used_mb": round(ram_used, 0) if ram_used is not None else None,
        "storage": _storage_view(),
        "recommended_model": rec["id"],
        "server_rss_mb": round(rss, 1) if rss is not None else None,
        "history_chats": stats["chats"],
        "history_messages": stats["messages"],
        "personal_memories": stats["memories"],
        "knowledge_docs": _pal_docs_count(),
        "kb_facts": _kb_facts_count(),
        "uptime_s": int(time.time() - BOOT_TIME),
    }



# ---------------------------------------------------------- Hugging Face --
# PocketPal-style model browser: search any GGUF repo on HF and download
# straight into MODELS_DIR (proxied server-side; the optional HF token,
# if set, is sent only to huggingface.co).

_HF_API = "https://huggingface.co/api/models"


def _hf_clean_repo(repo) -> str | None:
    """Validate an `owner/name` HF repo id (path-injection safe)."""
    repo = str(repo or "").strip().strip("/")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        return None
    if ".." in repo:
        return None
    return repo


def _hf_entry(repo, filename, size_mb=None, mmproj=None) -> dict | None:
    """Download entry for one HF file, or None when anything is off-spec.

    ``mmproj`` (optional) is a companion projector filename in the same
    repo, fetched alongside the model like the catalog VL entries."""
    repo = _hf_clean_repo(repo)
    fname = os.path.basename(str(filename or ""))
    if not repo or not fname.lower().endswith(".gguf") or fname in (".", ".."):
        return None
    base = "https://huggingface.co/{}/resolve/main/".format(repo)
    entry = {
        "id": "hf",
        "file": fname,
        "name": fname,
        "url": base + urllib.parse.quote(fname),
        "size_mb": size_mb if isinstance(size_mb, (int, float)) and size_mb > 0 else 0,
        "min_ram_mb": 1024, "tag": "Hugging Face", "note": "",
    }
    mm = os.path.basename(str(mmproj or ""))
    if mm and mm.lower().endswith(".gguf"):
        entry["mmproj"] = mm
        entry["mmproj_url"] = base + urllib.parse.quote(mm)
    return entry


def _hf_get_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "saathi-pal/1.0",
                                                 "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def hf_search(query: str) -> dict:
    q = str(query or "").strip()[:120]
    params = urllib.parse.urlencode({
        "search": q, "filter": "gguf", "sort": "downloads",
        "direction": "-1", "limit": 24,
    })
    try:
        data = _hf_get_json(_HF_API + "?" + params)
    except Exception as exc:
        return {"error": f"Hugging Face search failed: {exc}"}
    out = []
    for m in data if isinstance(data, list) else []:
        if not isinstance(m, dict) or not m.get("id"):
            continue
        out.append({
            "id": m["id"],
            "downloads": m.get("downloads") or 0,
            "likes": m.get("likes") or 0,
            "pipeline_tag": m.get("pipeline_tag") or "",
            "gated": m.get("gated") or False,
        })
    return {"models": out}


def hf_files(repo: str) -> dict:
    repo = _hf_clean_repo(repo)
    if not repo:
        return {"error": "invalid repo id (expected owner/name)"}
    try:
        data = _hf_get_json(_HF_API + "/" + repo + "?blobs=true")
    except Exception as exc:
        return {"error": f"could not load {repo}: {exc}"}
    files = []
    siblings = (data or {}).get("siblings", []) if isinstance(data, dict) else []
    for sib in siblings:
        fname = sib.get("rfilename") or ""
        if not fname.lower().endswith(".gguf") or "/" in fname:
            continue
        size = sib.get("size")
        files.append({
            "file": fname,
            "size_mb": round(size / 1e6, 1) if isinstance(size, (int, float)) and size > 0 else None,
            "mmproj": _is_mmproj_name(fname),
        })
    files.sort(key=lambda f: (f["mmproj"], f["size_mb"] or 0))
    return {"repo": repo, "files": files[:60]}


def _start_download(file_value: str, token: str = "", repo=None, size_mb=None, mmproj=None) -> dict:
    if repo:
        entry = _hf_entry(repo, file_value, size_mb, mmproj)
        if entry is None:
            return {"error": "invalid Hugging Face file"}
    else:
        entry = get_model(file_value)
        if entry is None:
            return {"error": f"unknown model: {file_value}"}
    with _download_lock:
        if _download_state["running"]:
            return {"error": "a download is already running", "state": dict(_download_state)}
        total0 = (entry.get("size_mb") or 0) * 1_000_000
        if entry.get("mmproj_size_mb"):
            total0 += entry["mmproj_size_mb"] * 1_000_000
        _download_state.update({"running": True, "file": entry["file"], "done": 0,
                                "total": total0, "error": None})

    def _work():
        from download_models import download_model
        try:
            def _prog(done, total):
                with _download_lock:
                    _download_state["done"] = done
                    if total:
                        _download_state["total"] = total
            hdrs = {"Authorization": f"Bearer {token}"} if token else None
            download_model(entry, MODELS_DIR, progress=_prog, headers=hdrs)
            global _selected_file
            _selected_file = entry["file"]
            stop_llama()
        except Exception as exc:
            with _download_lock:
                _download_state["error"] = str(exc)
        finally:
            with _download_lock:
                _download_state["running"] = False

    threading.Thread(target=_work, daemon=True).start()
    return {"started": entry["file"], "size_mb": entry.get("size_mb") or 0}


def _pip_install_engine() -> tuple[int, str]:
    """pip-install the in-process llama.cpp engine (llama-cpp-python) into
    this Python environment. Returns (exit_code, output_tail). Kept as a
    separate function so tests can stub the slow/network part."""
    if sys.platform.startswith("android"):
        # Chaquopy has no pip; the engine ships inside the APK instead.
        return 1, ("pip is not available inside the Android app - the "
                   "llama.cpp engine is bundled into the APK; update the "
                   "APK to refresh it.")
    cmd = [sys.executable, "-m", "pip", "install",
           "--disable-pip-version-check", "llama-cpp-python"]
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True)
        return proc.returncode, (proc.stdout or "")[-1500:]
    except Exception as exc:  # e.g. pip itself is missing
        return 1, f"could not run pip: {exc}"


def _engine_install_worker() -> None:
    try:
        rc, tail = _pip_install_engine()
        with _engine_install_lock:
            _engine_install_state["tail"] = tail
        if rc == 0 and _llama_cpp_importable():
            with _engine_install_lock:
                _engine_install_state["ok"] = True
                _engine_install_state["error"] = None
        elif rc == 0:
            with _engine_install_lock:
                _engine_install_state["ok"] = False
                _engine_install_state["error"] = (
                    "pip finished, but llama_cpp still cannot be imported by this "
                    "Python. Try in a terminal: pip install llama-cpp-python — "
                    "or place a llama-server binary in the bin folder.")
        else:
            with _engine_install_lock:
                _engine_install_state["ok"] = False
                _engine_install_state["error"] = (
                    f"pip install failed (exit {rc}). It needs network access, "
                    "and on some systems a C++ compiler/CMake. Alternative: "
                    "download a llama-server binary and put it in the bin "
                    "folder next to app.py (see README.md).")
    except Exception as exc:
        with _engine_install_lock:
            _engine_install_state["ok"] = False
            _engine_install_state["error"] = str(exc)
    finally:
        with _engine_install_lock:
            _engine_install_state["running"] = False


def _start_engine_install() -> dict:
    """Start a background pip install of llama-cpp-python — the one-tap fix
    for 'model found, but no AI engine is installed yet'."""
    with _engine_install_lock:
        if _engine_install_state["running"]:
            return {"error": "engine install already running",
                    "state": dict(_engine_install_state)}
        _engine_install_state.update({"running": True, "ok": None,
                                      "error": None, "tail": ""})
    threading.Thread(target=_engine_install_worker, daemon=True).start()
    return {"started": True}


# ------------------------------------------------------------------- HTTP --
HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Saathi Pal — offline AI chat</title>
<link rel="icon" type="image/png" href="/assets/buddy-logo-48.png">
<style>
  *{box-sizing:border-box} html{font-size:16px}
  body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:#141414;color:#eee;height:100dvh;display:flex}
  button{font:inherit;cursor:pointer;border:0;border-radius:.6rem;background:#10a37f;color:#fff;min-height:44px;padding:.55rem .9rem}
  button.ghost{background:#2a2a2a;color:#ddd}
  button.icon-btn{min-width:44px;padding:.4rem .6rem;font-size:1.05rem}
  /* ------- sidebar ------- */
  #sidebar{width:288px;min-width:288px;background:#000000;border-right:1px solid #262626;display:flex;flex-direction:column;height:100dvh;z-index:40;transition:margin-left .25s ease}
  .side-top{display:flex;align-items:center;gap:.5rem;padding:.7rem .8rem .3rem}
  .brand{font-weight:700;font-size:1.05rem} .brand span{color:#10a37f}
  .brand-logo{width:22px;height:22px;border-radius:6px;vertical-align:-4px;margin-right:2px}
  #drawerClose{display:none;margin-left:auto}
  .new-chat{margin:.55rem .8rem .4rem;min-height:48px;font-weight:600}
  /* sidebar "All chats" section: New chat on top, inline search under it */
  .chats-section{display:flex;flex-direction:column;flex:1;min-height:0}
  .chats-label{padding:.8rem .95rem .3rem}
  #newChatBtn{display:flex;align-items:center;justify-content:center;gap:.5rem;margin:.2rem .8rem .55rem;min-height:48px;font-weight:600}
  #newChatBtn .svg-ico{vertical-align:0}
  .side-search{display:flex;align-items:center;gap:.5rem;margin:0 .8rem .3rem;background:#161616;border:1px solid #2c2c2c;border-radius:.8rem;padding:.55rem .65rem;color:#8a8a8a}
  .side-search:focus-within{border-color:#33503f;color:#9fe8c8}
  .side-search .svg-ico{width:18px;height:18px}
  .side-search input{flex:1;background:none;border:none;color:#eee;font-size:.95rem;outline:none;min-width:0;font-family:inherit;padding:0;min-height:0}
  .side-search input::-webkit-search-cancel-button{display:none}
  #searchClearBtn{background:none;border:none;color:#999;min-height:0;padding:.15rem .2rem;cursor:pointer;display:none;align-items:center}
  #searchClearBtn.show{display:inline-flex}
  #searchClearBtn .svg-ico{width:16px;height:16px}
  .search-hint-line{color:#777;font-size:.75rem;padding:.1rem 1rem .25rem}
  .search-hint-line:empty{display:none}
  .side-label{padding:.95rem .55rem .35rem;font-size:.68rem;font-weight:600;letter-spacing:.1em;color:#7d7d7d;text-transform:uppercase}
  .side-list{flex:1;overflow-y:auto;padding:0 .5rem .6rem;min-height:0;scrollbar-width:thin;scrollbar-color:#000 transparent}
  .side-list::-webkit-scrollbar{width:6px}
  .side-list::-webkit-scrollbar-track{background:transparent}
  .side-list::-webkit-scrollbar-thumb{background:#000;border:1px solid #2c2c2c;border-radius:99px}
  .side-list::-webkit-scrollbar-thumb:hover{background:#2c2c2c}
  #chatBox::-webkit-scrollbar,.page::-webkit-scrollbar{width:8px}
  #chatBox::-webkit-scrollbar-track,.page::-webkit-scrollbar-track{background:transparent}
  #chatBox::-webkit-scrollbar-thumb,.page::-webkit-scrollbar-thumb{background:#000;border-radius:99px}
  .side-empty{color:#888;font-size:.85rem;padding:.5rem .3rem;line-height:1.4}
  .chat-row{display:flex;align-items:center;gap:.45rem;background:transparent;border:1px solid transparent;border-radius:.55rem;padding:.38rem .5rem;margin:.06rem 0}
  .chat-row:hover{background:#1a1a1a}
  .chat-row.active{background:#262626;border-color:transparent}
  .chat-row .open{flex:1;background:none;color:#ececec;text-align:left;padding:.1rem .15rem;min-height:0;border-radius:0;overflow:hidden;font-size:.88rem;min-width:0}
  .chat-row .open b{display:block;font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .chat-ico{flex:none;font-size:.75rem;color:#8f8f8f;width:1rem;text-align:center}
  .del-btn{background:#3a2727;color:#fca5a5;min-height:42px;padding:.3rem .6rem}
  .side-bottom{border-top:1px solid #2c2c2c;padding:.7rem .8rem calc(.7rem + env(safe-area-inset-bottom))}
  .usage{background:#1f1f1f;border:1px solid #333;border-radius:.8rem;padding:.6rem .7rem;margin-bottom:.65rem}
  .usage-head{display:flex;justify-content:space-between;align-items:center;gap:.5rem;width:100%;background:none;border:none;color:#9fe8c8;font-size:.78rem;font-weight:700;padding:0;min-height:0;cursor:pointer;text-align:left}
  .usage-head .chev{transition:transform .2s ease;color:#9fe8c8}
  .usage-head.open .chev{transform:rotate(180deg)}
  .usage-body{margin-top:.4rem}
  .usage .row{display:flex;justify-content:space-between;gap:.6rem;font-size:.8rem;color:#aaa;padding:.12rem 0}
  .usage .row b{color:#eee;font-weight:600;text-align:right;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:60%}
  .ram-bar{height:8px;background:#333;border-radius:99px;margin-top:.45rem;overflow:hidden}
  #ramBarFill{height:100%;width:0;background:#10a37f;border-radius:99px;transition:width .4s}
  #storageFill{height:100%;width:0;background:#3b82f6;border-radius:99px;transition:width .4s}
  .msg a{color:#7dd3fc}
  #micBtn{background:#1d1d1d;border:1px solid #1d1d1d;color:#eee;border-radius:.7rem;min-width:44px;font-size:1.05rem;cursor:pointer}
  #micBtn:hover{background:#2c2c2c}
  #micBtn:not(.listening){filter:grayscale(1)}   /* typing-box icons: plain monochrome */
  .msg-actions{display:flex;gap:.15rem;margin-top:.3rem;flex-wrap:wrap;align-items:center}
  .msg-actions button{background:transparent;border:none;color:#6e6e6e;border-radius:.5rem;padding:.18rem .38rem;font-size:.85rem;line-height:1.2;cursor:pointer}
  .msg-actions button:hover{background:rgba(255,255,255,.12);color:#fff}
  .edit-box{width:100%;background:#161616;border:1px solid #444;border-radius:.6rem;color:#eee;padding:.5rem .6rem;font:inherit;resize:vertical}
  .chat-menu{position:fixed;z-index:80;background:#1f1f1f;border:1px solid #3a3a3a;border-radius:.7rem;padding:.3rem;min-width:196px;box-shadow:0 12px 32px rgba(0,0,0,.55)}
  .chat-menu.hidden{display:none}
  .chat-menu button{display:block;width:100%;text-align:left;background:none;border:none;color:#eee;padding:.52rem .6rem;border-radius:.45rem;font-size:.9rem;cursor:pointer}
  .chat-menu button:hover{background:#2c2c2c}
  .chat-menu button.danger{color:#fca5a5}
  .msg-menu{position:fixed;z-index:90;background:#1f1f1f;border:1px solid #3a3a3a;border-radius:.7rem;padding:.3rem;min-width:220px;box-shadow:0 12px 32px rgba(0,0,0,.55)}
  .msg-menu button{display:flex;align-items:center;gap:.5rem;width:100%;text-align:left;background:none;border:none;color:#eee;padding:.52rem .6rem;border-radius:.45rem;font-size:.9rem;cursor:pointer}
  .msg-menu button:hover{background:#2c2c2c}
  .msg-menu button.danger{color:#fca5a5}
  .msg-menu .chev{margin-left:auto;color:#888}
  .regen-sub{margin:.15rem 0 .3rem 1.4rem;border-left:2px solid #333;padding-left:.4rem}
  .regen-sub.hidden{display:none}
  .regen-sub button{font-size:.84rem;color:#ccc}
  .msg-actions .rep-flag{color:#e0a800;font-size:.8rem;padding:.18rem .38rem}
  .msg-stats{font-size:.72rem;color:#777;padding:0 .3rem;white-space:nowrap;align-self:center}
  .chat-row.unread .open b{font-weight:800}
  .unread-dot{flex:none;display:inline-block;width:8px;height:8px;border-radius:50%;background:#3b82f6;margin:0 .15rem}
  .menu-btn{opacity:0;transition:opacity .15s}
  .chat-row:hover .menu-btn,.chat-row:focus-within .menu-btn{opacity:1}
  @media (hover:none){ .menu-btn{opacity:.55} }
  .menu-btn{background:none;border:none;color:#aaa;font-size:1.1rem;line-height:1;padding:.2rem .4rem;cursor:pointer;border-radius:.4rem}
  .menu-btn:hover{color:#fff;background:#2c2c2c}
  .rename-input{flex:1;background:#111;color:#eee;border:1px solid #10a37f;border-radius:.4rem;padding:.3rem .45rem;font-size:.92rem;min-width:0}
  #micBtn.listening{background:#b91c1c;color:#fff;animation:micpulse 1s infinite}
  #photoPreview{display:flex;align-items:center;gap:.5rem;padding:.4rem .2rem 0}
  #photoPreview.hidden{display:none}
  #photoPreview img{width:44px;height:44px;object-fit:cover;border-radius:.5rem;border:1px solid #3a3a3a}
  .msg-photo{max-width:min(260px,85%);border-radius:.6rem;display:block;margin-bottom:.35rem}
  .hf-row{display:flex;align-items:center;gap:.5rem;padding:.55rem .1rem;border-bottom:1px solid #262626}
  .hf-row .hf-id{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .hf-row .hf-file{font-size:.82rem;word-break:break-all}
  .doc-row{display:flex;align-items:center;gap:.5rem;padding:.45rem .1rem;border-bottom:1px solid #262626}
  @keyframes micpulse{50%{opacity:.55}}
  .toast{position:fixed;left:50%;bottom:86px;transform:translateX(-50%);background:#111827;border:1px solid #10a37f;color:#eee;padding:.5rem .9rem;border-radius:.6rem;z-index:90;font-size:.88rem;opacity:0;pointer-events:none;transition:opacity .25s;max-width:90vw;text-align:center}
  .toast.show{opacity:1}
  #sbToggle{display:none}
  @media (min-width:820px){ body.sb-collapsed #sidebar{margin-left:-288px} #sbToggle{display:inline-flex} }
  .side-nav{display:flex;flex-direction:column;gap:.35rem}
  .nav-btn{display:flex;align-items:center;background:transparent;color:#ddd;text-align:left;min-height:48px;border:1px solid transparent;border-radius:.6rem;padding:.55rem .9rem;text-decoration:none;font:inherit}
  .nav-btn.active{background:#263029;color:#9fe8c8;border-color:#33503f}
  #scrim{display:none}
  /* ------- main / views ------- */
  #main{flex:1;display:flex;flex-direction:column;min-width:0;height:100dvh}
  #topbar{display:flex;align-items:center;gap:.5rem;padding:.6rem .8rem;background:#1d1d1d;border-bottom:1px solid #2c2c2c}
  #drawerBtn{display:none}
  .pill{margin-left:auto;font-size:.78rem;background:#263029;color:#9fe8c8;border-radius:999px;padding:.35rem .65rem;max-width:60%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  #modelPill{cursor:pointer;border:1px solid #33503f;font-family:inherit}
  #modelPill:hover{background:#2e4238}
  .view{flex:1;min-height:0;display:flex;flex-direction:column}
  .hidden{display:none!important}
  #chatBox{flex:1;overflow-y:auto;padding:.9rem .8rem 1.2rem;display:flex;flex-direction:column;gap:.7rem;max-width:760px;width:100%;margin:0 auto;scrollbar-width:thin;scrollbar-color:#000 transparent}
  .msg{max-width:88%;padding:.65rem .8rem;border-radius:1rem;line-height:1.45;white-space:pre-wrap;word-break:break-word}
  .msg.user{align-self:flex-end;background:transparent;color:#eee;border-bottom-right-radius:.25rem}
  .msg.ai{align-self:flex-start;background:transparent;color:#eee;border-bottom-left-radius:.25rem}
  .meta{font-size:.72rem;color:#888;margin-top:.3rem}
  .welcome{text-align:center;color:#bbb;margin:auto 0;padding:1rem}
  .welcome .orb{font-size:2.6rem;color:#10a37f}
  .chips{display:flex;gap:.45rem;flex-wrap:wrap;justify-content:center;margin-top:1rem}
  .chip{background:#262626;color:#ddd;border:1px solid #3a3a3a;min-height:40px}
  #composer{display:flex;flex-direction:column;gap:.35rem;padding:.55rem .8rem calc(.55rem + env(safe-area-inset-bottom));background:#1d1d1d;border-top:1px solid #2c2c2c}
  #promptInput{flex:1;font-size:16px;line-height:1.4;background:#262626;color:#eee;border:1px solid #3a3a3a;border-radius:.7rem;padding:.65rem .8rem;min-height:48px;max-height:120px;resize:none;font-family:inherit}
  #sendBtn{min-width:52px;font-size:1.15rem;background:#1d1d1d;color:#eee;border:1px solid #1d1d1d}
  #sendBtn.stop{background:#2e2e2e}
  .page{overflow-y:auto;padding:1rem;max-width:760px;width:100%;margin:0 auto;scrollbar-width:thin;scrollbar-color:#000 transparent}
  .page h2{margin:.2rem 0 .4rem;font-size:1.3rem}
  .muted{color:#999;line-height:1.5;font-size:.92rem}
  .card{background:#202020;border:1px solid #333;border-radius:.9rem;padding:.9rem;margin:.8rem 0}
  .card h3{margin:.1rem 0 .6rem;font-size:1rem}
  .set-row{display:flex;justify-content:space-between;align-items:flex-start;gap:1rem;padding:.7rem 0;border-bottom:1px solid #2c2c2c}
  .set-row:last-child{border-bottom:none}
  .set-label{font-size:.98rem;color:#eee}
  .set-sub{font-size:.8rem;color:#999;margin-top:.15rem;line-height:1.45}
  .set-row-col{padding:.7rem 0;border-bottom:1px solid #2c2c2c}
  .set-input{width:100%;background:#161616;border:1px solid #3a3a3a;border-radius:.6rem;color:#eee;padding:.55rem .7rem;font-size:1rem;margin-top:.45rem;box-sizing:border-box}
  .set-input:disabled{opacity:.6}
  .adv-toggle{display:flex;justify-content:space-between;align-items:center;width:100%;background:none;border:none;color:#7dd3fc;font-size:.95rem;padding:.8rem 0 0;min-height:0;cursor:pointer;text-align:left}
  .adv-toggle .chev{transition:transform .2s ease;color:#888}
  .adv-toggle.open .chev{transform:rotate(180deg)}
  .sw{position:relative;display:inline-block;width:46px;height:27px;flex:none;margin-top:.1rem}
  .sw input{position:absolute;opacity:0;width:0;height:0}
  .sw .track{position:absolute;inset:0;background:#3a3a3a;border-radius:99px;transition:.2s;cursor:pointer}
  .sw .track::after{content:"";position:absolute;top:3px;left:3px;width:21px;height:21px;border-radius:50%;background:#ddd;transition:.2s}
  .sw input:checked + .track{background:#10a37f}
  .sw input:checked + .track::after{transform:translateX(19px);background:#fff}
  .sw input:disabled + .track{opacity:.45;cursor:default}
  .bench-card{border:1px solid #333;border-radius:.9rem;padding:.9rem;margin:.8rem 0;background:#1c1c1c}
  .bench-head{display:flex;justify-content:space-between;align-items:center}
  .bench-grid{display:grid;grid-template-columns:1fr 1fr;gap:.7rem;background:#141414;border-radius:.7rem;padding:.8rem;margin-top:.7rem}
  .bench-num{font-size:1.25rem;font-weight:700;color:#eee}
  /* pals + generation sheets (PocketPal-style, dark) */
  #palBar{display:flex;align-items:center;gap:.5rem;padding:.35rem .8rem 0}
  #palBtn{background:#1d1d1d;border:1px solid #333;color:#ccc;border-radius:999px;padding:.3rem .7rem;font-size:.8rem;cursor:pointer}
  .pal-dot{display:inline-block;width:12px;height:12px;border-radius:50%;border:1px solid #555;vertical-align:-1px;margin-right:.35rem}
  .pal-dot-grey{background:linear-gradient(135deg,#3a3a3a 50%,#cfcfcf 50%)}
  .pal-dot-mono{background:linear-gradient(135deg,#111 50%,#eee 50%)}
  .pal-dot-sky{background:linear-gradient(135deg,#5aa9e6 50%,#d6eaf8 50%)}
  .pal-dot-blue{background:linear-gradient(135deg,#1f5fd6 50%,#7fb0ff 50%)}
  .pal-dot-green{background:linear-gradient(135deg,#7fc97f 50%,#dff3df 50%)}
  .pal-dot-pink{background:linear-gradient(135deg,#f5a8d0 50%,#ffe3f1 50%)}
  .pal-dot-orange{background:linear-gradient(135deg,#f5a623 50%,#ffe9c4 50%)}
  .pal-dot-wine{background:linear-gradient(135deg,#a4133c 50%,#f8d7e0 50%)}
  .backdrop{position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:60;display:flex;align-items:flex-end;justify-content:center}
  .backdrop.hidden{display:none}
  .sheet{background:#161616;width:100%;max-width:640px;max-height:92vh;overflow-y:auto;border:1px solid #333;border-radius:1rem 1rem 0 0;padding:1rem 1rem 1.4rem}
  .sheet-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:.6rem}
  .sheet-head h3{margin:0;font-size:1.1rem}
  .sheet-sec{color:#9a9a9a;font-size:.85rem;display:flex;align-items:center;gap:.7rem;margin:1.1rem 0 .5rem}
  .sheet-sec::after{content:"";flex:1;border-top:1px solid #2c2c2c}
  .sheet label.lbl{display:block;margin:.7rem 0 .3rem;color:#ddd}
  .ep-prompt-row{display:flex;gap:.4rem;margin:.35rem 0}
  .ep-prompt-row input{flex:1}
  .pal-swatch{width:38px;height:38px;border-radius:50%;border:2px solid #444;cursor:pointer;padding:0}
  .pal-swatch.sel{border-color:#fff;box-shadow:0 0 0 2px #161616,0 0 0 4px #fff}
  .pal-row{display:flex;align-items:center;gap:.6rem;width:100%;text-align:left;background:#1c1c1c;border:1px solid #2c2c2c;border-radius:.8rem;padding:.7rem .8rem;margin:.4rem 0;color:#eee;cursor:pointer}
  .pal-row .grow{flex:1;min-width:0}
  .pal-row .sub{color:#9a9a9a;font-size:.82rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .seg{display:flex;border:1px solid #333;border-radius:999px;overflow:hidden;margin:.4rem 0}
  .seg button{flex:1;background:#1c1c1c;color:#ccc;border:0;padding:.55rem;cursor:pointer;font-size:.95rem}
  .seg button.seg-on{background:#e8e8e8;color:#111;font-weight:600}
  .gen-slider-row{display:flex;gap:.6rem;align-items:center;margin:.3rem 0 .6rem}
  .gen-slider-row input[type=range]{flex:1;accent-color:#eee;min-width:0}
  .gen-num{width:76px;text-align:center}
  .gen-cap{font-size:.78rem;letter-spacing:.06em;color:#bbb;margin-top:.9rem}
  .gen-reset-menu{position:absolute;bottom:4.2rem;left:1rem;background:#222;border:1px solid #444;border-radius:.8rem;padding:.4rem;z-index:5;min-width:230px}
  .gen-reset-menu button{display:block;width:100%;text-align:left;background:none;border:0;color:#eee;padding:.7rem .8rem;border-radius:.5rem;cursor:pointer;font-size:.98rem}
  .gen-reset-menu button:hover{background:#2c2c2c}
  .sheet-foot{display:flex;gap:.8rem;align-items:center;margin-top:1.1rem;position:relative}
  .sheet-foot .grow{flex:1}
  .html-preview{width:100%;height:260px;border:1px solid #333;border-radius:.6rem;background:#fff;margin:.3rem 0}
  .inherit-banner{display:flex;align-items:center;gap:.5rem;width:100%;background:#262626;border:1px solid #333;color:#ddd;border-radius:.7rem;padding:.6rem .8rem;cursor:pointer;margin-bottom:.6rem}
  /* PocketPal parity pass: drawer, header, composer, models, benchmark */
  .side-nav{margin:.3rem 0 .7rem;border-bottom:1px solid #2c2c2c;padding-bottom:.6rem}
  .nav-ico{width:1.7rem;text-align:center;flex:none;font-size:1.05rem}
  .nav-btn{gap:.2rem}
  .nav-sub{display:block;font-size:.78rem;color:#999}
  .nav-ico.plus{color:#60a5fa}
  /* SVG icon set (stroke icons in currentColor) */
  .svg-ico{width:20px;height:20px;flex:none;vertical-align:-4px}
  .nav-ico{width:2rem;height:2rem;display:inline-flex;align-items:center;justify-content:center;border-radius:.6rem;color:#9a9a9a}
  .nav-ico .svg-ico{vertical-align:0}
  .nav-btn.active .nav-ico{background:#1d2b22;color:#9fe8c8}
  .icon-btn .svg-ico{vertical-align:0}
  .composer-ico .svg-ico{vertical-align:0}
  #sendBtn .svg-ico{vertical-align:0;width:19px;height:19px}
  .pal-chev .svg-ico{width:14px;height:14px;vertical-align:0}
  .msg-actions button .svg-ico{width:17px;height:17px;vertical-align:-3px}
  .rep-flag .svg-ico{width:15px;height:15px;vertical-align:-2px}
  .chat-ico .svg-ico{width:15px;height:15px;vertical-align:-3px}
  .chat-menu button .svg-ico,.msg-menu button .svg-ico{width:17px;height:17px;vertical-align:-3px;margin-right:.45rem}
  .mc-ico .svg-ico{width:18px;height:18px;vertical-align:0}
  .mc-img .svg-ico{width:19px;height:19px;color:#9fe8c8;vertical-align:-4px;margin-right:.4rem}
  .usage-head .svg-ico{width:16px;height:16px;vertical-align:-3px;margin-right:.35rem}
  .chev{display:inline-flex;align-items:center;flex:none}
  .chev .svg-ico{width:16px;height:16px;vertical-align:0}
  .adv-toggle .chev .svg-ico,.usage-head .chev .svg-ico{margin-right:0}
  h2 .svg-ico{width:23px;height:23px;color:#9fe8c8;margin-right:.4rem;vertical-align:-5px}
  .set-label .svg-ico{width:18px;height:18px;color:#9fe8c8;margin-right:.4rem;vertical-align:-4px}
  .welcome .orb .svg-ico{width:44px;height:44px;vertical-align:0}
  .btn-stack .svg-ico{vertical-align:-4px;margin-right:.35rem}
  .mf-item .svg-ico{width:17px;height:17px;vertical-align:-3px;margin-right:.4rem}
  .mf-check .svg-ico{width:17px;height:17px;vertical-align:0}
  #thinkBtn .svg-ico{width:16px;height:16px;vertical-align:-3px;margin-right:.3rem}
  .head-titles{min-width:0;display:flex;flex-direction:column}
  #chatTitle{font-weight:700;font-size:1.02rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:52vw}
  .head-sub{margin:0;background:none;border:none;color:#999;padding:0;font-size:.8rem;max-width:52vw;text-align:left}
  #topbar .grow{flex:1}
  .composer-row{display:flex;align-items:center;gap:.45rem}
  .composer-row .grow{flex:1}
  #sendBtn{min-width:44px;height:42px;border-radius:50%;background:#333;color:#eee;border:1px solid #444;font-size:1.1rem;cursor:pointer;padding:0}
  #sendBtn.stop{background:#2e2e2e}
  .composer-ico{background:none;border:none;color:#9a9a9a;font-size:1.2rem;min-width:40px;height:42px;border-radius:50%;cursor:pointer;padding:0}
  #voiceBtn.on{color:#10a37f}
  #palBtn{display:inline-flex;align-items:center;gap:.35rem;background:none;border:none;color:#ddd;font-size:.88rem;cursor:pointer;padding:.3rem .2rem;max-width:38vw;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .pal-chev{display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;border-radius:50%;background:#111;color:#fff;border:1px solid #444;font-size:.8rem;flex:none}
  #thinkBtn{border-radius:999px;padding:.5rem .85rem;border:1px solid #333;background:#1d1d1d;color:#777;cursor:pointer;font-size:.9rem;flex:none}
  #thinkBtn.think-on{background:#e8e8e8;color:#111;border-color:#e8e8e8;font-weight:600}
  .think-box{border:1px solid #333;background:#141414;border-radius:.7rem;padding:.55rem .8rem;margin:.35rem 0;color:#aaa;white-space:pre-wrap}
  .think-box summary{cursor:pointer;color:#888;font-size:.85rem}
  .pal-row.active{background:#263029;border-color:#33503f}
  .pal-edit{background:none;border:none;color:#9a9a9a;font-size:1.05rem;cursor:pointer;padding:.25rem;flex:none}
  .pal-tabs{margin-bottom:.4rem}
  .models-head{display:flex;justify-content:space-between;gap:.6rem;align-items:flex-start}
  .models-filter-menu{background:#232323;border:1px solid #444;border-radius:.9rem;padding:.6rem;margin:.4rem 0}
  .models-filter-menu.hidden{display:none}
  .mf-item{display:flex;align-items:center;gap:.6rem;width:100%;text-align:left;background:none;border:none;color:#eee;padding:.65rem .5rem;font-size:.98rem;cursor:pointer;border-radius:.5rem}
  .mf-item:hover{background:#2c2c2c}
  .mf-item .mf-check{width:1.2rem;flex:none;color:#9fe8c8}
  .mf-item .mf-ico{margin-left:auto;color:#999;flex:none}
  .mf-sep{border-top:1px solid #3a3a3a;margin:.3rem 0}
  .models-sec-head{display:flex;justify-content:space-between;align-items:center;color:#7dd3fc;font-size:1.05rem;margin:1.05rem 0 .2rem;cursor:pointer;background:none;border:none;width:100%;text-align:left;padding:0;font-family:inherit}
  .model-card{border:1px solid #333;border-radius:.9rem;padding:.8rem;margin:.5rem 0;background:#202020}
  .model-card .mc-top{display:flex;align-items:center;gap:.5rem}
  .model-card .mc-name{flex:1;min-width:0;font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .model-card .mc-size{color:#999;font-size:.85rem;white-space:nowrap}
  .mc-loaded-dot{width:10px;height:10px;border-radius:50%;background:#22c55e;flex:none}
  .mc-note{color:#999;font-size:.8rem;margin-top:.3rem}
  .mc-actions{display:flex;align-items:center;gap:.35rem;margin-top:.7rem}
  .mc-primary{flex:1;border-radius:999px;padding:.7rem;font-size:1rem;background:#14532d;color:#bbf7d0;border:1px solid #1f7a45;cursor:pointer}
  .mc-primary:disabled{opacity:.55;cursor:default}
  .mc-ico{background:none;border:none;color:#bbb;font-size:1.15rem;cursor:pointer;padding:.35rem;min-width:40px;min-height:40px}
  .mc-ico.danger{color:#f87171}
  #modelFab{position:fixed;right:1rem;bottom:1.1rem;width:56px;height:56px;border-radius:16px;font-size:1.7rem;background:#2b2b2b;color:#eee;border:1px solid #444;box-shadow:0 8px 22px rgba(0,0,0,.5);z-index:40;cursor:pointer}
  .fab-menu{position:fixed;right:1rem;bottom:5rem;background:#232323;border:1px solid #444;border-radius:.8rem;padding:.3rem;z-index:41;min-width:250px;box-shadow:0 12px 32px rgba(0,0,0,.55)}
  .fab-menu.hidden{display:none}
  .fab-menu button{display:block;width:100%;text-align:left;background:none;border:none;color:#eee;padding:.65rem .7rem;border-radius:.5rem;font-size:.95rem;cursor:pointer}
  .fab-menu button:hover{background:#2c2c2c}
  .bench-note{background:#4a2320;color:#ffb37a;border-radius:.8rem;padding:.85rem .95rem;margin:.8rem 0;line-height:1.5}
  .bench-start{width:100%;border-radius:999px;padding:.85rem;font-size:1.05rem}
  .bench-results-head{display:flex;justify-content:space-between;align-items:center;margin-top:1.1rem}
  .bench-results-head h3{margin:0}
  .bench-sec{margin:.4rem 0}
  .bench-sec .bsec-title{color:#bbb;font-size:.9rem;margin:.55rem 0 .15rem}
  .bench-metrics{background:#141414;border:1px solid #2c2c2c;border-radius:.7rem;padding:.8rem;margin-top:.6rem}
  .legal-links{display:flex;justify-content:center;align-items:center;gap:.5rem;margin-top:.8rem}
  .ui-dialog-backdrop{align-items:center;padding:1rem}
  .ui-dialog{background:#1e1e1e;border:1px solid #444;border-radius:1rem;padding:1.05rem;width:min(92vw,360px);box-shadow:0 18px 48px rgba(0,0,0,.65)}
  .ui-dialog-title{font-weight:700;font-size:1.05rem;color:#eee;margin-bottom:.45rem}
  .ui-dialog-msg{color:#bbb;line-height:1.5;white-space:pre-wrap;word-break:break-word}
  .ui-dialog-btns{display:flex;justify-content:flex-end;gap:.6rem;margin-top:1rem}
  .ui-dialog-btns button{min-width:92px;padding:.65rem 1rem;border-radius:.7rem;font-size:.98rem;cursor:pointer}
  .ui-dialog-btns .danger{background:#b91c1c;color:#fff;border:1px solid #b91c1c}
  .ui-dialog-btns #uiDialogYes{background:#e8e8e8;color:#111;border:1px solid #e8e8e8;font-weight:600}
  .ui-dialog-btns #uiDialogYes.danger{background:#b91c1c;color:#fff;border-color:#b91c1c}
  /* Saathi Pal Plus page */
  .plus-page{max-width:640px}
  .plus-top{display:flex;justify-content:space-between;align-items:center}
  .plus-brand{color:#7dd3fc;font-weight:700;display:flex;gap:.45rem;align-items:center;font-size:1.02rem}
  .plus-spark{color:#38bdf8}
  .plus-title{font-family:Georgia,'Times New Roman',serif;font-size:2.15rem;line-height:1.12;margin:.75rem 0 .45rem;color:#f5f5f5;font-weight:700}
  .plus-sub{color:#aaa;font-size:1.02rem;line-height:1.55;margin:0 0 1rem}
  .plus-hero{width:100%;height:190px;object-fit:cover;object-position:center;border-radius:1rem;border:1px solid #333;margin-bottom:1rem;display:block;background:#111}
  .plus-features{padding:.35rem .95rem}
  .plus-row{display:flex;align-items:center;gap:.85rem;width:100%;background:none;border:none;border-bottom:1px solid #2c2c2c;color:#eee;padding:.9rem 0;cursor:pointer;text-align:left;font:inherit}
  .plus-row:last-child{border-bottom:none}
  .plus-ico{width:46px;height:46px;border-radius:13px;display:inline-flex;align-items:center;justify-content:center;color:#fff;flex:none;box-shadow:inset 0 1px 0 rgba(255,255,255,.25)}
  .plus-ico.voice{background:linear-gradient(135deg,#10a37f,#0ea5a4)}
  .plus-ico.api{background:linear-gradient(135deg,#2563eb,#0ea5e9)}
  .plus-row-text{flex:1;min-width:0}
  .plus-row-name{display:block;font-size:1.06rem}
  .plus-row-sub{display:block;color:#999;font-size:.82rem;margin-top:.18rem;line-height:1.4}
  .plus-ready{color:#34d399;font-weight:600;white-space:nowrap}
  .plus-amounts{display:grid;grid-template-columns:1fr 1fr;gap:.7rem;margin:.8rem 0 1rem}
  .plus-amt{background:#262626;border:2px solid #333;color:#eee;border-radius:.9rem;padding:1.05rem;font-size:1.15rem;cursor:pointer;font-family:inherit}
  .plus-amt.sel{border-color:#e8e8e8;background:#2e2e2e;font-weight:700}
  .plus-cta{width:100%;border-radius:999px;padding:1rem;font-size:1.08rem;background:#2b2b2b;color:#777;border:1px solid #333;cursor:default;font-family:inherit}
  .plus-cta.ready{background:#e8e8e8;color:#111;border-color:#e8e8e8;font-weight:700;cursor:pointer}
  .plus-foot{text-align:center;color:#999;margin-top:1rem;font-size:.92rem}
  .plus-link{background:none;border:none;color:#7dd3fc;cursor:pointer;font:inherit;text-decoration:none;padding:0}
  .plus-link:hover{text-decoration:underline}

  .kv{display:flex;justify-content:space-between;gap:.8rem;padding:.35rem 0;border-bottom:1px solid #2b2b2b;font-size:.9rem}
  .kv:last-child{border-bottom:0}
  .kv span{color:#999} .kv b{text-align:right;overflow:hidden;text-overflow:ellipsis}
  label{display:block;margin:.7rem 0 .35rem;font-size:.9rem;color:#bbb}
  .text-input{width:100%;font-size:16px;font-family:inherit;background:#262626;color:#eee;border:1px solid #3a3a3a;border-radius:.6rem;padding:.6rem .7rem;min-height:46px}
  textarea.text-input{resize:vertical;line-height:1.4}
  .rowline{display:flex;gap:.5rem;align-items:center;flex-wrap:wrap}
  .rowline .grow{flex:1}
  .badge{font-size:.72rem;border-radius:999px;padding:.3rem .6rem;background:#333;color:#ccc}
  .badge.ok{background:#14532d;color:#bbf7d0} .badge.warn{background:#713f12;color:#fde68a}
  .model-row{border:1px solid #333;border-radius:.7rem;padding:.65rem .7rem;margin:.5rem 0;background:#232323}
  .model-row b{display:block} .model-row small{color:#aaa;display:block;margin:.2rem 0 .45rem;line-height:1.4}
  .mem-row{display:flex;gap:.5rem;align-items:flex-start;background:#262626;border:1px solid #333;border-radius:.7rem;padding:.55rem .65rem;margin:.4rem 0}
  .mem-row .t{flex:1;line-height:1.4}
  .mem-row .t small{color:#888;display:block;font-size:.72rem;margin-top:.2rem}
  button.danger{background:#7f1d1d}
  .btn-stack{display:flex;flex-direction:column;gap:.5rem;margin-top:.5rem}
  .tips{margin:.3rem 0;padding-left:1.2rem;color:#bbb;line-height:1.6}
  code{background:#111;border:1px solid #333;border-radius:.35rem;padding:.05rem .35rem;font-size:.85em}
  @media (max-width:819px){
    #sidebar{position:fixed;left:0;top:0;bottom:0;transform:translateX(-105%);transition:transform .22s ease;box-shadow:0 0 40px rgba(0,0,0,.6)}
    #sidebar.open{transform:none}
    #drawerBtn{display:inline-flex}
    #drawerClose{display:inline-flex}
    #scrim{display:none;position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:30}
    #scrim.show{display:block}
  }
  @media (prefers-reduced-motion:reduce){*{transition:none!important}}
</style>
</head>
<body>
<div id="scrim"></div>

<aside id="sidebar">
  <div class="side-top">
    <div class="brand"><img class="brand-logo" src="/assets/buddy-logo-48.png" alt="" width="22" height="22"> Saathi Pal</div>
    <button class="ghost icon-btn" id="drawerClose" type="button" aria-label="Close sidebar"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M18 6 6 18M6 6l12 12"/></svg></button>
  </div>
  <nav class="side-nav" id="drawerNav">
    <a class="nav-btn" href="/chat" data-view="chat"><span class="nav-ico"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8z"/></svg></span><span>Chat</span></a>
    <a class="nav-btn" href="/pals" data-view="pals"><span class="nav-ico"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M9.9 15.5A2 2 0 0 0 8.5 14.1L2.4 12.5a.5.5 0 0 1 0-1L8.5 9.9A2 2 0 0 0 9.9 8.5l1.6-6.1a.5.5 0 0 1 1 0l1.6 6.1a2 2 0 0 0 1.4 1.4l6.1 1.6a.5.5 0 0 1 0 1l-6.1 1.6a2 2 0 0 0-1.4 1.4l-1.6 6.1a.5.5 0 0 1-1 0z"/><path d="M5 3v4M3 5h4"/><path d="M19 17v4M17 19h4"/></svg></span><span>Pals</span></a>
    <a class="nav-btn" href="/models" data-view="models"><span class="nav-ico"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/></svg></span><span>Models</span></a>
    <a class="nav-btn" href="/benchmark" data-view="benchmark"><span class="nav-ico"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m12 14 4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/></svg></span><span>Benchmark</span></a>
    <a class="nav-btn" href="/settings" data-view="settings"><span class="nav-ico"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg></span><span>Settings</span></a>
    <a class="nav-btn" href="/plus" data-view="plus"><span class="nav-ico plus"><svg class="svg-ico" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false"><path d="M12 2l1.9 6.1L20 10l-6.1 1.9L12 18l-1.9-6.1L4 10l6.1-1.9z"/></svg></span><span>Saathi Pal Plus<span class="nav-sub">Hands-free voice, Local API server</span></span></a>
    <a class="nav-btn" href="/info" data-view="info"><span class="nav-ico"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/></svg></span><span>App Info</span></a>
  </nav>
  <div class="chats-section">
    <div class="side-label chats-label">All chats</div>
    <button id="newChatBtn" class="new-chat" type="button"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M12 5v14M5 12h14"/></svg> New chat</button>
    <div class="side-search" id="sideSearch"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>
      <input id="chatSearch" type="search" placeholder="Search chats" aria-label="Search chats" autocomplete="off">
      <button id="searchClearBtn" type="button" title="Clear search" aria-label="Clear search"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M18 6 6 18M6 6l12 12"/></svg></button>
    </div>
    <div id="searchHint" class="search-hint-line"></div>
    <div id="historyList" class="side-list"><div class="side-empty">Loading chats…</div></div>
  </div>
  <div class="side-bottom">
    <div class="usage" id="usageBox">
      <button type="button" class="usage-head" id="usageToggle" aria-expanded="false" aria-controls="usageBody">
        <span><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="M18 17V9M13 17V5M8 17v-3"/></svg>Device info &amp; usage</span><span class="chev"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m6 9 6 6 6-6"/></svg></span>
      </button>
      <div id="usageBody" class="usage-body hidden">
        <div class="row"><span>Server RAM (app)</span><b id="uRss">–</b></div>
        <div class="row"><span>Device RAM</span><b id="uRam">–</b></div>
        <div class="ram-bar"><div id="ramBarFill"></div></div>
        <div class="row"><span>Storage</span><b id="uStorage">–</b></div>
        <div class="ram-bar"><div id="storageFill"></div></div>
        <div class="row"><span>Model</span><b id="uModel">–</b></div>
        <div class="row"><span>Chats</span><b id="uChats">–</b></div>
        <div class="row"><span>Uptime</span><b id="uUptime">–</b></div>
      </div>
    </div>
  </div>
</aside>

<main id="main">
  <header id="topbar">
    <button class="ghost icon-btn" id="drawerBtn" type="button" aria-label="Open sidebar"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M4 6h16M4 12h16M4 18h16"/></svg></button>
    <button class="ghost icon-btn" id="sbToggle" type="button" aria-label="Toggle sidebar" title="Open/close sidebar"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M4 6h16M4 12h16M4 18h16"/></svg></button>
    <div class="head-titles">
      <div id="chatTitle">Saathi Pal</div>
      <button class="pill head-sub" id="modelPill" type="button" title="Choose a model">Choose model</button>
    </div>
    <span class="grow"></span>
    <button class="ghost icon-btn" id="headerNewBtn" type="button" title="New chat" aria-label="New chat"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8z"/><path d="M12 8v6M9 11h6"/></svg></button>
    <button class="ghost icon-btn" id="chatHeadMenuBtn" type="button" title="Chat options" aria-label="Chat options"><svg class="svg-ico" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false"><circle cx="12" cy="5" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="12" cy="19" r="1.8"/></svg></button>
  </header>

  <section class="view" id="view-chat">
    <main id="chatBox">
      <div class="welcome" id="welcome">
        <div class="orb"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M9.9 15.5A2 2 0 0 0 8.5 14.1L2.4 12.5a.5.5 0 0 1 0-1L8.5 9.9A2 2 0 0 0 9.9 8.5l1.6-6.1a.5.5 0 0 1 1 0l1.6 6.1a2 2 0 0 0 1.4 1.4l6.1 1.6a.5.5 0 0 1 0 1l-6.1 1.6a2 2 0 0 0-1.4 1.4l-1.6 6.1a.5.5 0 0 1-1 0z"/><path d="M5 3v4M3 5h4"/><path d="M19 17v4M17 19h4"/></svg></div>
        <h2>Offline AI chat</h2>
        <p>Fast answers on this device — no internet. Greetings, math and simple facts reply instantly; download the small phone model in <b><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 2v2M15 2v2M9 20v2M15 20v2M2 9h2M2 15h2M20 9h2M20 15h2"/></svg> Models</b> (sidebar) for full chat.</p>
        <div class="chips" data-suggest="pool">
          <button class="chip" type="button" data-q="Hello">Hello</button>
          <button class="chip" type="button" data-q="What is 17*24+9?">What is 17*24+9?</button>
          <button class="chip" type="button" data-q="What is the capital of Nepal?">Capital of Nepal?</button>
          <button class="chip" type="button" data-q="Explain photosynthesis in two lines">Explain photosynthesis</button>
          <button class="chip" type="button" data-q="remember that I am learning Python">remember that I am learning Python</button>
        </div>
      </div>
    </main>
    <form id="composer">
      <textarea id="promptInput" rows="1" placeholder="Type your message here" autocomplete="off"></textarea>
      <div id="photoPreview" class="hidden"><img id="photoThumb" alt=""><span id="photoName" class="muted"></span><button id="photoClear" type="button" class="ghost icon-btn" title="Remove photo" aria-label="Remove photo"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M18 6 6 18M6 6l12 12"/></svg></button></div>
      <div class="composer-row">
        <button id="attachBtn" type="button" class="composer-ico" title="Choose model"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M12 5v14M5 12h14"/></svg></button>
        <button id="palBtn" type="button" title="Choose a pal (persona)"><span class="pal-chev"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m6 9 6 6 6-6"/></svg></span>Pal: None</button>
        <button id="thinkBtn" type="button" class="think-on" title="Include AI thinking in context"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M9.9 15.5A2 2 0 0 0 8.5 14.1L2.4 12.5a.5.5 0 0 1 0-1L8.5 9.9A2 2 0 0 0 9.9 8.5l1.6-6.1a.5.5 0 0 1 1 0l1.6 6.1a2 2 0 0 0 1.4 1.4l6.1 1.6a.5.5 0 0 1 0 1l-6.1 1.6a2 2 0 0 0-1.4 1.4l-1.6 6.1a.5.5 0 0 1-1 0z"/><path d="M5 3v4M3 5h4"/><path d="M19 17v4M17 19h4"/></svg>Think</button>
        <span class="grow"></span>
        <button id="photoBtn" type="button" class="composer-ico" title="Attach a photo (vision models)"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.1-3.1a2 2 0 0 0-2.8 0L6 21"/></svg></button>
        <button id="micBtn" type="button" class="mic-btn composer-ico" title="Voice input"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><path d="M12 19v3"/></svg></button>
        <button id="voiceBtn" type="button" class="composer-ico" title="Hands-free voice conversation"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M2 13a2 2 0 0 0 2-2V7a2 2 0 0 1 4 0v13a2 2 0 0 0 4 0V4a2 2 0 0 1 4 0v13a2 2 0 0 0 4 0v-4a2 2 0 0 1 2-2"/></svg></button>
        <button id="sendBtn" type="submit" title="Send"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m5 12 7-7 7 7"/><path d="M12 19V5"/></svg></button>
      </div>
    </form>
    <input type="file" id="importFileInput" accept="application/json,.json" style="display:none">
    <input type="file" id="photoInput" accept="image/*" style="display:none">
  </section>

  <section class="view hidden" id="view-personal">
    <div class="page">
      <h2><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>Personal Intelligence</h2>
      <p class="muted">What Saathi Pal knows about you — saved <b>only on this device</b> in the local database, never uploaded. The chat uses it (greetings with your name, answers like “what do you remember?”, and as context for the model). Delete anything, any time.</p>
      <div class="card">
        <h3>Your profile</h3>
        <label for="pName">Your name</label>
        <input class="text-input" id="pName" type="text" placeholder="e.g. Suman" autocomplete="off">
        <label for="pAbout">About you</label>
        <textarea class="text-input" id="pAbout" rows="3" placeholder="e.g. I live in Pokhara. I prefer short answers. I am learning Python."></textarea>
        <div class="btn-stack"><button id="pSave" type="button">Save profile</button></div>
      </div>
      <div class="card">
        <h3>Remembered facts</h3>
        <label for="pMemText">Teach Saathi Pal something</label>
        <div class="rowline">
          <input class="text-input grow" id="pMemText" type="text" placeholder="e.g. My birthday is in June" autocomplete="off">
          <button id="pMemAdd" type="button"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M12 5v14M5 12h14"/></svg> Add</button>
        </div>
        <div id="pMemList" style="margin-top:.6rem"></div>
        <div class="btn-stack"><button id="pForgetAll" class="danger ghost" type="button">Forget everything about me</button></div>
      </div>
      <div class="card">
        <h3>In chat you can also say</h3>
        <ul class="tips">
          <li><code>my name is …</code> / <code>what is my name?</code></li>
          <li><code>remember that I …</code></li>
          <li><code>what do you remember?</code></li>
          <li><code>forget that …</code> / <code>forget everything</code></li>
        </ul>
      </div>
    </div>
  </section>

  <section class="view hidden" id="view-models">
    <div class="page">
      <h2><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 2v2M15 2v2M9 20v2M15 20v2M2 9h2M2 15h2M20 9h2M20 15h2"/></svg>Models</h2>
      <div class="models-head">
        <p class="muted" id="modelsHint" style="margin-top:0">Download a small GGUF model. The phone model (~400 MB) runs on 1 GB RAM devices.</p>
        <button id="modelsFilterBtn" type="button" class="ghost icon-btn" title="Filters" aria-label="Filters"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3"/><path d="M2 14h4M10 8h4M18 16h4"/></svg></button>
      </div>
      <div class="models-filter-menu hidden" id="modelsFilterMenu">
        <div class="muted" style="padding:.3rem .5rem">Filters</div>
        <button type="button" class="mf-item" data-filter="hf"><span class="mf-check"></span><span>Hugging Face Models</span><span class="mf-ico"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="10"/><path d="M2 12h20"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg></span></button>
        <button type="button" class="mf-item" data-filter="downloaded"><span class="mf-check"></span><span>Downloaded Models</span><span class="mf-ico"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/></svg></span></button>
        <div class="muted" style="padding:.5rem .5rem .3rem">View</div>
        <button type="button" class="mf-item" data-filter="group"><span class="mf-check"></span><span>Group by Model Type</span><span class="mf-ico"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/></svg></span></button>
        <div class="mf-sep"></div>
        <button type="button" class="mf-item" id="modelsResetBtn"><span class="mf-check"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M3 12a9 9 0 0 1 9-9 9.7 9.7 0 0 1 6.7 2.7L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.7 9.7 0 0 1-6.7-2.7L3 16"/><path d="M8 16H3v5"/></svg></span><span>Reset Models List</span></button>
      </div>
      <div class="card hidden" id="engineCard">
        <h3>AI engine</h3>
        <p class="muted" id="engineCardText">A model is downloaded, but no llama.cpp engine is installed yet — so the model can't run and chats fall back to instant mode. Install the engine (one tap):</p>
        <button id="engineInstallBtn" type="button">Install AI engine</button>
        <button id="engineDiagnoseBtn" type="button" class="ghost">Diagnose engine</button>
        <p class="muted hidden" id="engineInstallStatus" style="white-space:pre-wrap"></p>
      </div>
      <div id="modelsSections"><div class="side-empty">Loading models…</div></div>
      <p class="muted" id="uploadStatus"></p>
      <input type="file" id="modelFileInput" accept=".gguf" style="display:none">
      <button id="uploadModelBtn" type="button" class="hidden"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5"/><path d="M12 3v12"/></svg> Upload a model (.gguf)</button>
    </div>
    <button id="modelFab" type="button" aria-label="Find more models" title="Find more models"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M12 5v14M5 12h14"/></svg></button>
    <div class="fab-menu hidden" id="modelFabMenu">
      <button type="button" data-fab="upload"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5"/><path d="M12 3v12"/></svg> Upload a .gguf model</button>
      <button type="button" data-fab="hf"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="10"/><path d="M2 12h20"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg> Browse Hugging Face</button>
      <button type="button" data-fab="recommended"><svg class="svg-ico" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false"><path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01z"/></svg> Download recommended model</button>
    </div>
  </section>

  <section class="view hidden" id="view-pals">
    <div class="page">
      <h2><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>Pals</h2>
      <p class="muted">A pal is a persona: its own personality, greeting, suggested prompts, talents and generation settings. Pick one in chat (the <b>Pal:</b> button above the message box) or below — “No Pal” is plain Saathi Pal.</p>
      <div id="palsPageList"><div class="side-empty">Loading pals…</div></div>
      <div class="btn-stack"><button id="palsNewPageBtn" type="button"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M12 5v14M5 12h14"/></svg> New Pal</button></div>
    </div>
  </section>
<section class="view hidden" id="view-plus">
    <div class="page plus-page">
      <div class="plus-top">
        <div class="plus-brand"><svg class="plus-spark" viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true"><path d="M12 2l1.9 6.1L20 10l-6.1 1.9L12 18l-1.9-6.1L4 10l6.1-1.9z"/></svg><img src="/assets/buddy-logo-48.png" alt="" width="22" height="22"> Saathi Pal Plus</div>
        <button type="button" class="ghost icon-btn" id="plusClose" aria-label="Close"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M18 6 6 18M6 6l12 12"/></svg></button>
      </div>
      <h1 class="plus-title">Push local AI further.</h1>
      <p class="plus-sub">Plus keeps Saathi Pal free and open source. The extra features are our thanks.</p>
      <img class="plus-hero" src="/assets/plus-hero.jpg" alt="Saathi Pal chat on a phone, fully offline" width="640" height="260">
      <div class="card plus-features">
        <button type="button" class="plus-row" id="plusRowVoice" title="Open Settings">
          <span class="plus-ico voice"><svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor" aria-hidden="true"><path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm5.91-3c-.49 0-.9.36-.98.85C16.52 14.2 14.47 16 12 16s-4.52-1.8-4.93-4.15c-.08-.49-.49-.85-.98-.85-.61 0-1.09.54-1 1.14.49 3 2.89 5.35 5.91 5.78V20c0 .55.45 1 1 1s1-.45 1-1v-2.08c3.02-.43 5.42-2.78 5.91-5.78.1-.6-.38-1.14-1-1.14z"/></svg></span>
          <span class="plus-row-text"><span class="plus-row-name">Hands-free voice</span><span class="plus-row-sub" id="plusHandsSub">…</span></span>
          <span class="plus-ready">✓ Ready</span>
        </button>
        <button type="button" class="plus-row" id="plusRowApi" title="Open Settings">
          <span class="plus-ico api"><svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor" aria-hidden="true"><rect x="3" y="4" width="18" height="6.5" rx="2"/><rect x="3" y="13.5" width="18" height="6.5" rx="2"/><circle cx="7.2" cy="7.2" r="1.4" fill="#bfdbfe"/><circle cx="7.2" cy="16.7" r="1.4" fill="#bfdbfe"/></svg></span>
          <span class="plus-row-text"><span class="plus-row-name">Local API server</span><span class="plus-row-sub" id="plusApiSub">…</span></span>
          <span class="plus-ready">✓ Ready</span>
        </button>
      </div>
      <p class="muted">Speed depends on your phone and model.</p>
      <p style="color:#ddd">Plus is optional. Chatting stays free.</p>
      <p class="muted" style="color:#bbb">Pay what feels right. Every amount unlocks the same features.</p>
      <div class="plus-amounts" id="plusAmounts">
        <button type="button" class="plus-amt" data-amt="£4.19">£4.19</button>
        <button type="button" class="plus-amt" data-amt="£8.49">£8.49</button>
        <button type="button" class="plus-amt" data-amt="£20.99">£20.99</button>
        <button type="button" class="plus-amt" data-amt="£42.49">£42.49</button>
      </div>
      <button id="plusCta" type="button" class="plus-cta" disabled>Choose an amount</button>
      <div class="plus-foot">
        <span>Support the project</span> ·
        <button type="button" class="plus-link" id="plusRestore">Restore</button> ·
        <a class="plus-link" href="https://github.com/loginsilent1/argon-omega" target="_blank" rel="noopener">Open source ↗</a>
      </div>
    </div>
  </section>
<section class="view hidden" id="view-info">
    <div class="page">
      <h2><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/></svg>App Info</h2>
      <div class="card">
        <div style="font-size:1.6rem;font-weight:700">Saathi Pal</div>
        <p class="muted">An app that brings language models directly to your phone. Runs 100% offline on llama.cpp (llama-server) plus your browser — no cloud, no account.</p>
        <div class="btn-stack"><button id="infoVer" type="button" class="ghost">v1.0.0 (lite) <svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/></svg></button></div>
        <p class="muted" id="infoLlama">llama.cpp — checking llama-server…</p>
        <div class="kv"><span>Model engine</span><b id="infoEngine">–</b></div>
        <div class="kv"><span>Loaded model</span><b id="infoModel">–</b></div>
        <div class="kv"><span>Knowledge packs</span><b id="infoKb">–</b></div>
      </div>
      <div class="card">
        <h3>Support the Project</h3>
        <p class="muted" style="margin-top:0">If you enjoy using Saathi Pal, please consider supporting the project by:</p>
        <div class="btn-stack"><a class="nav-btn" style="justify-content:center" href="https://github.com/loginsilent1/argon-omega" target="_blank" rel="noopener"><svg class="svg-ico" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false"><path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01z"/></svg>Star on GitHub</a></div>
        <p class="muted" style="text-align:center">or by</p>
        <div class="btn-stack"><a class="nav-btn" style="justify-content:center" href="https://github.com/loginsilent1/argon-omega/issues" target="_blank" rel="noopener"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m9 18 6-6-6-6"/></svg>Sharing your thoughts</a></div>
      </div>
      <div class="card">
        <h3>Tour</h3>
        <p class="muted" style="margin-top:0">Replay the welcome screen to see what Saathi Pal offers.</p>
        <div class="btn-stack"><button id="infoTour" type="button" class="ghost"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m9 18 6-6-6-6"/></svg> Show intro again</button></div>
      </div>
      <div class="card">
        <h3>Open-source notices</h3>
        <p class="muted" style="margin-top:0">Built on open-source work: <a href="https://github.com/ggml-org/llama.cpp" target="_blank" rel="noopener">llama.cpp</a> (MIT); model weights under their own licenses (Apache-2.0 / Gemma Terms / Liquid license — see each model's Hugging Face card). Everything runs locally on your device; no data leaves it.</p>
        <div class="legal-links">
          <button type="button" class="ghost" id="infoPrivacy">Privacy Policy</button><span class="muted">·</span>
          <button type="button" class="ghost" id="infoTerms">Terms of Service</button>
        </div>
        <div style="text-align:center;margin-top:.5rem"><button type="button" class="ghost" id="infoNotices">Open-source notices</button></div>
      </div>
    </div>
  </section>
  <section class="view hidden" id="view-benchmark">
    <div class="page">
      <h2><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m12 14 4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/></svg>Benchmark</h2>
      <div class="card">
        <button type="button" class="adv-toggle" id="benchDevToggle" aria-expanded="false" style="padding-top:0;color:#eee;font-size:1rem">Device Information <span class="chev"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m6 9 6 6 6-6"/></svg></span></button>
        <div class="muted" id="bDevSummary">Loading device info…</div>
        <div id="benchDevBody" class="hidden">
          <div class="kv"><span>CPU cores</span><b id="bCores">–</b></div>
          <div class="kv"><span>Device RAM</span><b id="bRam">–</b></div>
          <div class="kv"><span>Storage</span><b id="bStorage">–</b></div>
          <div class="kv"><span>Browser / OS</span><b id="bBrowser">–</b></div>
        </div>
      </div>
      <select id="bModel" class="set-input"></select>
      <button type="button" class="adv-toggle" id="bAdvancedToggle" aria-expanded="false" style="justify-content:center;margin-top:.4rem"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3"/><path d="M2 14h4M10 8h4M18 16h4"/></svg> Advanced Settings <span class="chev"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m6 9 6 6 6-6"/></svg></span></button>
      <div id="bAdvanced" class="card hidden">
        <label class="lbl" for="bPP">Prompt processing tokens (PP)</label>
        <input class="set-input" id="bPP" type="number" min="64" max="2048" step="64" value="512">
        <label class="lbl" for="bTG">Token generation (TG)</label>
        <input class="set-input" id="bTG" type="number" min="16" max="512" step="16" value="128">
        <label class="lbl" for="bRep">Repetitions (Rep)</label>
        <input class="set-input" id="bRep" type="number" min="1" max="5" step="1" value="3">
        <p class="muted">The prompt is sized to about PP tokens; each run generates up to TG tokens. PL (parallel sequences) is 1 on this server.</p>
      </div>
      <div class="bench-note">Note: Test could run for up to 2–5 minutes for larger models and cannot be interrupted once started.</div>
      <button id="bStart" type="button" class="bench-start">▶ Start Test</button>
      <div id="bStatus" class="muted" style="margin-top:.5rem"></div>
      <div class="bench-results-head">
        <h3>Test Results</h3>
        <button id="bClear" type="button" class="ghost"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><path d="M10 11v6M14 11v6"/></svg> Clear All</button>
      </div>
      <div id="bResults"><div class="side-empty">No results yet.</div></div>
    </div>
  </section>
<section class="view hidden" id="view-settings">
    <div class="page">
      <h2><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>Settings</h2>
      <div class="card">
        <h3>Model Initialization Settings</h3>
        <div class="set-row">
          <div><div class="set-label">Device Selection</div><div class="set-sub" id="sDeviceSel">CPU only — no hardware accelerators detected</div></div>
        </div>
        <div class="set-row-col">
          <div class="set-label">Context Size</div>
          <input id="sCtx" class="set-input" type="number" min="256" max="16384" step="256" value="1024">
          <div class="set-sub">Model reload needed for changes to take effect.</div>
        </div>
        <button type="button" class="adv-toggle" id="advToggle" aria-expanded="false">Advanced Settings <span class="chev"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m6 9 6 6 6-6"/></svg></span></button>
        <div id="advBody" class="hidden">
          <div class="kv"><span>Active / loaded model</span><b id="sModel">–</b></div>
          <div class="kv"><span>llama-server binary</span><b id="sLlama">–</b></div>
          <div class="kv"><span>AI engine</span><b id="sEngine">–</b></div>
          <div class="kv"><span>Recommended model</span><b id="sRec">–</b></div>
          <div class="btn-stack"><button id="sReloadModel" type="button" class="ghost"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M3 12a9 9 0 0 1 9-9 9.7 9.7 0 0 1 6.7 2.7L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.7 9.7 0 0 1-6.7-2.7L3 16"/><path d="M8 16H3v5"/></svg> Reload model now</button></div>
        </div>
      </div>
      <div class="card">
        <h3>Memory Settings</h3>
        <div class="set-row">
          <div><div class="set-label">Use Memory Lock</div><div class="set-sub">Force the system to keep the model in RAM rather than swapping or compressing it (llama <code>--mlock</code>).</div></div>
          <label class="sw"><input type="checkbox" id="sMlock"><span class="track"></span></label>
        </div>
        <div class="set-row">
          <div><div class="set-label">Memory Mapping</div><div class="set-sub">Use memory-mapped files for faster model loading (off = <code>--no-mmap</code>).</div></div>
          <label class="sw"><input type="checkbox" id="sMmap" checked><span class="track"></span></label>
        </div>
        <div class="set-row">
          <div><div class="set-label">Enable Weight Repacking</div><div class="set-sub">Faster prompt processing with minimal memory overhead when memory mapping is disabled. Token generation is unaffected (<code>--repack</code>).</div></div>
          <label class="sw"><input type="checkbox" id="sRepack"><span class="track"></span></label>
        </div>
      </div>
      <div class="card">
        <h3>Model Loading Settings</h3>
        <div class="set-row">
          <div><div class="set-label">Auto Offload/Load</div><div class="set-sub">Offload the model when the app goes to the background; it reloads on your next message.</div></div>
          <label class="sw"><input type="checkbox" id="sOffload"><span class="track"></span></label>
        </div>
        <div class="set-row">
          <div><div class="set-label">Auto-Navigate to Chat</div><div class="set-sub">Jump to the chat screen when a model download starts.</div></div>
          <label class="sw"><input type="checkbox" id="sAutoNav"><span class="track"></span></label>
        </div>
      </div>
      <div class="card">
        <h3>App Settings</h3>
        <div class="set-row">
          <div><div class="set-label"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="10"/><path d="M2 12h20"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>Language</div><div class="set-sub">Interface &amp; voice base language.</div></div>
          <select id="sLang" class="set-input" style="width:auto;margin-top:0">
            <option value="en">English (EN)</option>
            <option value="ne">नेपाली (NE)</option>
          </select>
        </div>
        <div class="set-row">
          <div><div class="set-label"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>Dark Mode</div><div class="set-sub">Saathi Pal lite always uses the dark theme.</div></div>
          <label class="sw"><input type="checkbox" id="sDarkMode" checked disabled><span class="track"></span></label>
        </div>
        <div class="set-row">
          <div><div class="set-label"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M11 5 6 9H2v6h4l5 4z"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/></svg>Text-to-speech</div><div class="set-sub">Read assistant replies aloud automatically.</div></div>
          <label class="sw"><input type="checkbox" id="sAutoSpeak"><span class="track"></span></label>
        </div>
        <div class="set-row">
          <div><div class="set-label"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><path d="M12 19v3"/></svg>Voice input</div><div class="set-sub">Tap the mic in chat to dictate; speech is transcribed on your device by the browser.</div></div>
          <label class="sw"><input type="checkbox" id="sVoiceIn" checked><span class="track"></span></label>
        </div>
        <div class="set-row">
          <div><div class="set-label">Spoken language</div><div class="set-sub" id="sSpokenSub">Auto-detect</div></div>
          <select id="sSpokenLang" class="set-input" style="width:auto;margin-top:0">
            <option value="auto">Auto-detect</option>
            <option value="en-US">English (US)</option>
            <option value="ne-NP">नेपाली (NP)</option>
          </select>
        </div>
        <div class="set-row">
          <div><div class="set-label"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M2 13a2 2 0 0 0 2-2V7a2 2 0 0 1 4 0v13a2 2 0 0 0 4 0V4a2 2 0 0 1 4 0v13a2 2 0 0 0 4 0v-4a2 2 0 0 1 2-2"/></svg>Hands-free voice</div><div class="set-sub">Talk with the model in chat and hear its replies: after a reply is read aloud, the mic opens for your next message.</div></div>
          <label class="sw"><input type="checkbox" id="sHandsFree"><span class="track"></span></label>
        </div>
      </div>
      <div class="card">
        <h3>Speech recognition</h3>
        <p class="muted" style="margin-top:0">Used by voice input and hands-free voice. Saathi Pal uses your browser's built-in engine — no separate model downloads.</p>
        <div class="kv"><span>Engine</span><b id="sSrEngine">Browser speech recognition</b></div>
      </div>
      <div class="card">
        <h3>Internet Search</h3>
        <p class="muted" style="margin-top:0">In chat, commands like <code>search …</code>, <code>maps …</code>, <code>wikipedia …</code> and <code>play …</code> open results in your browser — no API key needed, nothing leaves Saathi Pal.</p>
      </div>
      <div class="card">
        <h3>API Settings</h3>
        <div class="set-row-col">
          <div class="set-label">Hugging Face Token</div>
          <input id="hfToken" class="set-input" type="password" placeholder="hf_…" autocomplete="off">
          <div class="set-sub">Set a token to access gated models from Hugging Face. Stored only on this device.</div>
        </div>
        <div class="set-row">
          <div><div class="set-label">Use HF Token</div><div class="set-sub">Send the token when downloading models. Disable if token is causing authentication issues.</div></div>
          <label class="sw"><input type="checkbox" id="sUseHf"><span class="track"></span></label>
        </div>
      </div>
      <div class="card">
        <h3>Local API server</h3>
        <div class="set-row">
          <div><div class="set-label"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/><path d="M6 6h.01M6 18h.01"/></svg>Serve the loaded model</div><div class="set-sub">Lets other apps use the loaded model through an OpenAI-compatible API (<code>/v1/chat/completions</code>, <code>/v1/models</code>). Requests wait their turn with your chats.</div></div>
          <label class="sw"><input type="checkbox" id="sServeApi"><span class="track"></span></label>
        </div>
        <div class="set-row-col">
          <div class="set-label">Port</div>
          <input id="sApiPort" class="set-input" type="text" value="8080" readonly>
          <div class="set-sub">Set at launch with <code>ARGON_PORT</code>.</div>
        </div>
        <div class="set-row">
          <div><div class="set-label">Allow other devices on the network</div><div class="set-sub">Off = only this device (loopback) can call the API.</div></div>
          <label class="sw"><input type="checkbox" id="sAllowNet"><span class="track"></span></label>
        </div>
        <div class="set-row-col">
          <div class="set-label">API key</div>
          <input id="apiKey" class="set-input" type="password" placeholder="No key set" autocomplete="off">
          <div class="set-sub" id="sApiKeyState">No key: any app that can reach the server can use it, except browser pages.</div>
        </div>
        <div class="kv"><span>This server</span><b id="sOrigin">–</b></div>
        <div class="kv"><span>Access token</span><b id="sToken">–</b></div>
      </div>
      <div class="card">
        <h3>Export Options</h3>
        <div class="set-row">
          <div><div class="set-label"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/></svg>Export chats</div><div class="set-sub">Download all chats and messages as one JSON backup file.</div></div>
          <button id="sExportChats" type="button" class="ghost">Export</button>
        </div>
      </div>
      <div class="card">
        <h3>Device &amp; usage</h3>
        <div class="kv"><span>Server RAM (this app)</span><b id="sRss">–</b></div>
        <div class="kv"><span>Device RAM (real)</span><b id="sRam">–</b></div>
        <div class="kv"><span>Device storage</span><b id="sStorage">–</b></div>
        <div class="kv"><span>App files on storage</span><b id="sAppSize">–</b></div>
        <div class="kv"><span>Chat history</span><b id="sChats">–</b></div>
        <div class="kv"><span>Personal memories</span><b id="sMem">–</b></div>
        <div class="kv"><span>Uptime</span><b id="sUptime">–</b></div>
      </div>
      <div class="card">
        <h3>Model</h3>
        <p class="muted" style="margin-top:0">Download or switch the AI model in its own section.</p>
        <div class="btn-stack"><button id="sGoModels" type="button"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 2v2M15 2v2M9 20v2M15 20v2M2 9h2M2 15h2M20 9h2M20 15h2"/></svg> Open Models</button></div>
      </div>
      <div class="card" id="settingsPersonal">
        <h3><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>Personal Intelligence</h3>
        <p class="muted" style="margin-top:0">What Saathi Pal knows about you — saved <b>only on this device</b> in the local database, never uploaded. The chat uses it (greetings with your name, answers like “what do you remember?”, and as context for the model). Delete anything, any time. The same section also has its own page.</p>
        <label for="sPName">Your name</label>
        <input class="text-input" id="sPName" type="text" placeholder="e.g. Suman" autocomplete="off">
        <label for="sPAbout">About you</label>
        <textarea class="text-input" id="sPAbout" rows="3" placeholder="e.g. I live in Pokhara. I prefer short answers. I am learning Python."></textarea>
        <div class="btn-stack"><button id="sPSave" type="button">Save profile</button></div>
        <label for="sPMemText">Teach Saathi Pal something</label>
        <div class="rowline">
          <input class="text-input grow" id="sPMemText" type="text" placeholder="e.g. My birthday is in June" autocomplete="off">
          <button id="sPMemAdd" type="button"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M12 5v14M5 12h14"/></svg> Add</button>
        </div>
        <div id="sPMemList" style="margin-top:.6rem"></div>
        <div class="btn-stack"><button id="sPForgetAll" class="danger ghost" type="button">Forget everything about me</button></div>
        <p class="muted" style="margin-bottom:0">In chat you can also say <code>my name is …</code>, <code>remember that I …</code>, <code>what do you remember?</code> or <code>forget everything</code>.</p>
      </div>
      <div class="card">
        <h3>Pals, App Info &amp; Benchmark</h3>
        <div class="btn-stack">
          <button id="sGoPals" type="button" class="ghost"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg> Pals</button>
          <button id="sGoGen" type="button" class="ghost"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3"/><path d="M2 14h4M10 8h4M18 16h4"/></svg> Generation Settings (global)</button>
          <button id="sGoInfo" type="button" class="ghost"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/></svg> App Info</button>
          <button id="sGoBenchmark" type="button" class="ghost"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m12 14 4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/></svg> Benchmark</button>
        </div>
      </div>
      <div class="card">
        <h3>Data controls</h3>
        <div class="btn-stack">
          <button id="sClearChats" class="danger ghost" type="button">Delete all chat history</button>
          <button id="sForgetPersonal" class="danger ghost" type="button">Forget all personal data</button>
        </div>
      </div>
    </div>
  </section>
</main>
<div class="backdrop hidden" id="hfSheet">
  <div class="sheet">
    <div class="sheet-head"><h3>Browse Hugging Face</h3><button type="button" class="ghost" id="hfClose" aria-label="Close"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M18 6 6 18M6 6l12 12"/></svg></button></div>
    <p class="muted">Search any GGUF model on Hugging Face and download it straight into Saathi Pal — the PocketPal way. When a vision (VL) repo has an mmproj projector next to the model, it downloads automatically too, so photo chat just works.</p>
    <label class="lbl" for="hfQuery">Search models</label>
    <div class="rowline"><input class="text-input grow" id="hfQuery" type="text" placeholder="e.g. qwen3 gguf" autocomplete="off"><button id="hfSearchBtn" type="button">Search</button></div>
    <div id="hfResults" style="margin-top:.6rem"></div>
    <div id="hfFilesWrap" class="hidden" style="margin-top:.8rem">
      <div class="sheet-sec" id="hfFilesTitle">Files</div>
      <div id="hfFiles"></div>
    </div>
  </div>
</div>

<div class="backdrop hidden" id="palsSheet">
  <div class="sheet">
    <div class="sheet-head"><h3>Pals</h3><button type="button" class="ghost" id="palsSheetClose" aria-label="Close"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M18 6 6 18M6 6l12 12"/></svg></button></div>
    <div class="seg pal-tabs"><button type="button" id="pickerTabPals" class="seg-on">Pals</button><button type="button" id="pickerTabModels">Models</button></div>
    <div id="pickerModelsList" class="hidden"></div>
    <div id="palsSheetList"></div>
  </div>
</div>

<div class="backdrop hidden" id="editPalSheet">
  <div class="sheet">
    <div class="sheet-head"><h3 id="epTitle">Edit Pal</h3><button type="button" class="ghost" id="epClose" aria-label="Close"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M18 6 6 18M6 6l12 12"/></svg></button></div>
    <label class="lbl" for="epName">Name</label>
    <input class="text-input" id="epName" type="text" placeholder="e.g. Pip" autocomplete="off">
    <label class="lbl" for="epSystem">Personality (system prompt)</label>
    <textarea class="text-input" id="epSystem" rows="4" placeholder="How should this pal behave and reply?"></textarea>
    <div class="sheet-sec">Greeting</div>
    <label class="lbl" for="epGreeting">Greeting message</label>
    <textarea class="text-input" id="epGreeting" rows="2" placeholder="What should this pal say on an empty chat?"></textarea>
    <div class="sheet-sec">Suggested prompts</div>
    <div id="epPrompts"></div>
    <div class="btn-stack"><button id="epAddPrompt" type="button" class="ghost"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M12 5v14M5 12h14"/></svg> Add prompt</button></div>
    <div class="sheet-sec">Color</div>
    <div id="epColors" style="display:flex;gap:.6rem;flex-wrap:wrap"></div>
    <div class="sheet-sec">Talents</div>
    <div class="set-row"><span><span class="set-label">HTML preview</span><span class="set-sub">Render HTML documents inline in chat</span></span><label class="sw"><input type="checkbox" id="epTalHtml"><span class="track"></span></label></div>
    <div class="set-row"><span><span class="set-label">Math expressions</span><span class="set-sub">Evaluate mathematical expressions</span></span><label class="sw"><input type="checkbox" id="epTalMath" checked><span class="track"></span></label></div>
    <div class="set-row"><span><span class="set-label">Date &amp; time</span><span class="set-sub">Get the current date and time</span></span><label class="sw"><input type="checkbox" id="epTalDate" checked><span class="track"></span></label></div>
    <div class="set-row"><span><span class="set-label">Web search</span><span class="set-sub">Answer with a live web search (browser opens the results)</span></span><label class="sw"><input type="checkbox" id="epTalWeb" checked><span class="track"></span></label></div>
    <div class="set-row"><span><span class="set-label">Read web page</span><span class="set-sub">Read the full content of a web page (fetched on this device)</span></span><label class="sw"><input type="checkbox" id="epTalRead" checked><span class="track"></span></label></div>
    <div class="sheet-sec">Knowledge files</div>
    <div class="muted">Documents this pal can read — PDF, Word (.docx), .txt, .md. When you chat, the excerpts most relevant to your question are added to its context. Everything stays on this device.</div>
    <div id="epDocs"></div>
    <div class="btn-stack"><button id="epDocAdd" type="button" class="ghost">Attach document…</button></div>
    <input type="file" id="epDocInput" accept=".pdf,.docx,.txt,.md" style="display:none">
    <div class="sheet-sec">Generation Settings</div>
    <div class="btn-stack"><button id="epGenBtn" type="button" class="ghost" style="justify-content:center">Configure Generation Settings</button></div>
    <div class="muted" id="epGenHint" style="margin-top:.3rem;text-align:center"></div>
    <div class="sheet-foot">
      <button id="epDelete" type="button" class="danger ghost hidden"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><path d="M10 11v6M14 11v6"/></svg> Delete Pal</button>
      <span class="grow"></span>
      <button id="epCancel" type="button" class="ghost">Cancel</button>
      <button id="epSave" type="button">Save</button>
    </div>
  </div>
</div>

<div class="backdrop hidden" id="genSheet">
  <div class="sheet">
    <div class="sheet-head"><h3 id="genTitle">Generation Settings</h3><button type="button" class="ghost" id="genClose" aria-label="Close"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M18 6 6 18M6 6l12 12"/></svg></button></div>
    <button type="button" class="inherit-banner hidden" id="genBanner"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg> <span id="genBannerText">Inherited settings</span></button>
    <div class="gen-cap">N PREDICT</div>
    <div class="muted">Maximum number of tokens to generate. Set to Unlimited for no limit, or Custom to specify a value.</div>
    <div class="seg" id="genNpSeg"><button type="button" id="genNpUnlim">Unlimited</button><button type="button" id="genNpCustom">Custom</button></div>
    <div id="genNpNumWrap" class="hidden"><input class="text-input" id="genNpNum" type="number" min="1" max="8192" step="1" aria-label="Custom token limit"></div>
    <div class="set-row" style="margin-top:.6rem"><span><span class="set-label" style="font-size:.82rem;letter-spacing:.06em">INCLUDE THINKING IN CONTEXT</span><span class="set-sub">Include AI thinking/reasoning parts in the context sent to the model. Disabling this can save context space. It might impact performance.</span></span><label class="sw"><input type="checkbox" id="genThink"><span class="track"></span></label></div>
    <div id="genFields"></div>
    <label class="lbl">Mirostat</label>
    <div class="muted">Enable advanced control over response creativity. Set to 1 or 2 (smoother) for smart, real-time adjustments to randomness and coherence.</div>
    <div class="seg" id="genMiroSeg"><button type="button" data-v="0">Off</button><button type="button" data-v="1">v1</button><button type="button" data-v="2">v2</button></div>
    <div class="gen-cap">SEED</div>
    <div class="muted">Set the random number generator seed. Useful for reproducible results</div>
    <input class="text-input" id="genSeed" type="number" step="1" aria-label="Seed">
    <div class="set-row" style="margin-top:.8rem"><span><span class="set-label" style="font-size:.82rem;letter-spacing:.06em">JINJA (GLOBAL)</span><span class="set-sub">Enable Jinja templating for chat formatting (global — applies at next model load). When enabled, uses Jinja-based chat template processing for better compatibility with modern models.</span></span><label class="sw"><input type="checkbox" id="genJinja"><span class="track"></span></label></div>
    <div class="sheet-foot">
      <button id="genResetBtn" type="button" class="ghost">Reset <svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m6 9 6 6 6-6"/></svg></button>
      <div class="gen-reset-menu hidden" id="genResetMenu">
        <button type="button" data-act="global">Reset to Global Defaults</button>
        <button type="button" data-act="system">Reset to System Defaults</button>
        <button type="button" data-act="clear" id="genResetClear">Clear Pal Settings</button>
      </div>
      <span class="grow"></span>
      <button id="genSave" type="button">Save</button>
    </div>
  </div>
</div>

<div class="backdrop hidden" id="legalSheet">
  <div class="sheet">
    <div class="sheet-head"><h3 id="legalTitle">Privacy Policy</h3><button type="button" class="ghost" id="legalClose" aria-label="Close"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M18 6 6 18M6 6l12 12"/></svg></button></div>
    <div id="legalBody" class="muted" style="white-space:pre-wrap;line-height:1.6"></div>
  </div>
</div>

<div class="backdrop hidden" id="modelInfoSheet">
  <div class="sheet">
    <div class="sheet-head"><h3 id="miTitle">Model</h3><button type="button" class="ghost" id="miClose" aria-label="Close"><svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M18 6 6 18M6 6l12 12"/></svg></button></div>
    <div id="miBody"></div>
    <div class="sheet-foot"><span class="grow"></span><button id="miAction" type="button">Use model</button></div>
  </div>
</div>

<div class="backdrop hidden ui-dialog-backdrop" id="uiDialog">
  <div class="ui-dialog" role="alertdialog" aria-modal="true" aria-labelledby="uiDialogTitle">
    <div class="ui-dialog-title" id="uiDialogTitle">Delete</div>
    <div class="ui-dialog-msg" id="uiDialogMsg"></div>
    <input id="uiDialogInput" class="text-input hidden" type="text" autocomplete="off">
    <div class="ui-dialog-btns">
      <button id="uiDialogNo" type="button" class="ghost">No</button>
      <button id="uiDialogYes" type="button">Yes</button>
    </div>
  </div>
</div>

<div id="chatMenu" class="chat-menu hidden"></div>
<div id="toast" class="toast"></div>
<script>
const $ = id => document.getElementById(id);
/* ---------------- SVG icon set (stroke icons, currentColor) ---------------- */
const svgIcon = paths => '<svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + paths + '</svg>';
const svgIconFill = paths => '<svg class="svg-ico" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false">' + paths + '</svg>';
const ICONS = {
  chat: svgIcon('<path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8z"/>'),
  chatPlus: svgIcon('<path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8z"/><path d="M12 8v6M9 11h6"/>'),
  sparkles: svgIcon('<path d="M9.9 15.5A2 2 0 0 0 8.5 14.1L2.4 12.5a.5.5 0 0 1 0-1L8.5 9.9A2 2 0 0 0 9.9 8.5l1.6-6.1a.5.5 0 0 1 1 0l1.6 6.1a2 2 0 0 0 1.4 1.4l6.1 1.6a.5.5 0 0 1 0 1l-6.1 1.6a2 2 0 0 0-1.4 1.4l-1.6 6.1a.5.5 0 0 1-1 0z"/><path d="M5 3v4M3 5h4"/><path d="M19 17v4M17 19h4"/>'),
  box: svgIcon('<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>'),
  gear: svgIcon('<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>'),
  info: svgIcon('<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>'),
  x: svgIcon('<path d="M18 6 6 18M6 6l12 12"/>'),
  plus: svgIcon('<path d="M12 5v14M5 12h14"/>'),
  mic: svgIcon('<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><path d="M12 19v3"/>'),
  audio: svgIcon('<path d="M2 13a2 2 0 0 0 2-2V7a2 2 0 0 1 4 0v13a2 2 0 0 0 4 0V4a2 2 0 0 1 4 0v13a2 2 0 0 0 4 0v-4a2 2 0 0 1 2-2"/>'),
  volume: svgIcon('<path d="M11 5 6 9H2v6h4l5 4z"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>'),
  send: svgIcon('<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>'),
  arrowUp: svgIcon('<path d="m5 12 7-7 7 7"/><path d="M12 19V5"/>'),
  chevD: svgIcon('<path d="m6 9 6 6 6-6"/>'),
  chevR: svgIcon('<path d="m9 18 6-6-6-6"/>'),
  chevL: svgIcon('<path d="m15 18-6-6 6-6"/>'),
  trash: svgIcon('<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><path d="M10 11v6M14 11v6"/>'),
  pin: svgIcon('<path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V6h1a2 2 0 0 0 0-4H8a2 2 0 0 0 0 4h1z"/>'),
  pencil: svgIcon('<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/>'),
  copy: svgIcon('<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>'),
  eye: svgIcon('<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>'),
  mail: svgIcon('<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-8.97 5.7a2 2 0 0 1-2.06 0L2 7"/>'),
  flag: svgIcon('<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><path d="M4 22v-7"/>'),
  refresh: svgIcon('<path d="M3 12a9 9 0 0 1 9-9 9.7 9.7 0 0 1 6.7 2.7L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.7 9.7 0 0 1-6.7-2.7L3 16"/><path d="M8 16H3v5"/>'),
  branch: svgIcon('<path d="M6 3v12"/><circle cx="18" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M18 9a9 9 0 0 1-9 9"/>'),
  download: svgIcon('<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>'),
  upload: svgIcon('<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5"/><path d="M12 3v12"/>'),
  moreH: svgIconFill('<circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/>'),
  moreV: svgIconFill('<circle cx="12" cy="5" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="12" cy="19" r="1.8"/>'),
  stop: svgIconFill('<rect x="6" y="6" width="12" height="12" rx="2"/>'),
  star: svgIconFill('<path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01z"/>'),
};

const box = $('chatBox'), form = $('composer'), input = $('promptInput'), sendBtn = $('sendBtn');
let controller = null, sending = false;
const WELCOME_HTML = box.innerHTML;   // captured so "new chat" can reset without a reload
let renderedChatId = null;            // chat whose messages are currently in the DOM
let currentChatId = null, chatsCache = [];
try { const saved = localStorage.getItem('argon_lite_chat'); if (saved) currentChatId = parseInt(saved, 10) || null; } catch (_) {}

function fmtUptime(s) {
  s = s || 0;
  if (s < 60) return s + 's';
  if (s < 3600) return Math.floor(s / 60) + 'm';
  return Math.floor(s / 3600) + 'h ' + Math.floor((s % 3600) / 60) + 'm';
}
function fmtTime(ts) {
  try { return new Date(ts * 1000).toLocaleString([], {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'}); }
  catch (_) { return ''; }
}
function fmtMB(v) { return v == null ? '–' : Math.round(v) + ' MB'; }
function fmtBytes(v) {
  if (v == null) return '–';
  const u = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0, n = v;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return (i === 0 ? Math.round(n) : n.toFixed(1)) + ' ' + u[i];
}
function fmtRam(s) {
  const t = s.ram_total_mb ?? s.ram_mb_detected, u = s.ram_used_mb;
  if (t == null) return '–';
  if (u == null) return fmtMB(t) + ' total';
  return fmtBytes(u * 1048576) + ' / ' + fmtBytes(t * 1048576) + ' (' + Math.round(u / t * 100) + '%)';
}

/* Device info & usage: vertical expand-down section (choice remembered) */
(function initUsageToggle() {
  const btn = $('usageToggle'), body = $('usageBody');
  if (!btn || !body) return;
  const setOpen = open => {
    body.classList.toggle('hidden', !open);
    btn.classList.toggle('open', open);
    btn.setAttribute('aria-expanded', String(open));
    try { localStorage.setItem('saathi_usage_open', open ? '1' : '0'); } catch (_) {}
  };
  let initial = false;
  try { initial = localStorage.getItem('saathi_usage_open') === '1'; } catch (_) {}
  setOpen(initial);
  btn.onclick = () => setOpen(body.classList.contains('hidden'));
})();
async function refreshStatus() {
  let s = null;
  try { s = await (await fetch('/api/status')).json(); } catch (_) {}
  if (!s) { $('modelPill').textContent = '⚠ server offline'; return; }
  const modelName = s.model_loaded || (s.installed && s.installed[0]) || null;
  const shownFile = s.model_loaded || modelName;
  const shownName = shownFile ? (modelNameByFile[shownFile] || shownFile) : null;
  $('modelPill').textContent = s.model_loaded ? shownName
    : (shownName ? shownName + ' · tap to choose' : 'Choose model');
  const ramTotal = s.ram_total_mb ?? s.ram_mb_detected, ramUsed = s.ram_used_mb;
  const stg = s.storage || {};
  $('uRss').textContent = fmtMB(s.server_rss_mb);
  $('uRam').textContent = fmtRam(s);
  $('uStorage').textContent = stg.total_bytes ? fmtBytes(stg.used_bytes) + ' / ' + fmtBytes(stg.total_bytes) : '–';
  $('uModel').textContent = modelName || 'none (instant)';
  $('uChats').textContent = (s.history_chats || 0) + ' chats';
  $('uUptime').textContent = fmtUptime(s.uptime_s);
  $('ramBarFill').style.width = (ramTotal && ramUsed != null ? Math.min(100, ramUsed / ramTotal * 100) : 0) + '%';
  $('storageFill').style.width = (stg.total_bytes ? Math.min(100, stg.used_bytes / stg.total_bytes * 100) : 0) + '%';
  const set = (id, v) => { const el = $(id); if (el) el.textContent = v; };
  set('sRss', fmtMB(s.server_rss_mb));
  set('sRam', fmtRam(s));
  set('sStorage', stg.total_bytes ? fmtBytes(stg.used_bytes) + ' used · ' + fmtBytes(stg.free_bytes) + ' free / ' + fmtBytes(stg.total_bytes) : '–');
  set('sAppSize', 'Models ' + fmtBytes(stg.models_bytes || 0) + ' · chats DB ' + fmtBytes(stg.db_bytes || 0) + ' · knowledge ' + fmtBytes(stg.kb_bytes || 0));
  const sPathEl = $('sStorage'); if (sPathEl && stg.path) sPathEl.title = stg.path;
  set('sModel', s.model_loaded || modelName || 'none downloaded');
  set('sRec', s.recommended_model || '–');
  set('sLlama', s.llama_binary ? 'found' : (s.llama_cpp_local ? 'not needed (in-process engine)' : 'not found'));
  set('sEngine', s.engine || '—');
  paintEngineCard(s);
  set('infoModel', s.model_loaded || s.selected || 'none (instant replies)');
  set('infoEngine', s.engine === 'instant' ? 'instant mode — no engine found (install via Models > Install AI engine)' : (s.engine || 'llama-server') + ' ✓');
  set('infoKb', s.kb_facts ? (s.kb_facts.toLocaleString() + ' facts') : '–');
  set('infoLlama', s.llama_version ? 'llama.cpp ' + s.llama_version
      : (s.llama_binary || s.llama_cpp_local ? 'llama.cpp (engine found)' : 'llama.cpp — engine not found'));
  set('sChats', (s.history_chats || 0) + ' chats · ' + (s.history_messages || 0) + ' messages');
  set('sMem', (s.personal_memories || 0) + ' memories');
  set('sUptime', fmtUptime(s.uptime_s));
  set('sOrigin', location.origin);
}

/* -------- AI engine installer (model found but engine missing) -------- */
let enginePollTimer = null;
function paintEngineCard(s) {
  const card = $('engineCard'); if (!card || !s) return;
  const inst = s.engine_install || {};
  const hasEngine = !!(s.llama_binary || s.llama_cpp_local) || !!s.is_android;  // APK bundles the engine — never prompt to install it
  const broken = !!s.engine_error;
  const needCard = broken || inst.running || (!hasEngine && !!(((s.installed && s.installed.length) || inst.error)));
  card.classList.toggle('hidden', !needCard);
  const btn = $('engineInstallBtn'), st = $('engineInstallStatus');
  if (!needCard) {
    if (enginePollTimer) { clearInterval(enginePollTimer); enginePollTimer = null; }
    return;
  }
  if (inst.running) {
    btn.disabled = true;
    btn.dataset.act = 'install';
    btn.textContent = 'Installing AI engine…';
    st.classList.remove('hidden');
    st.textContent = 'Installing llama-cpp-python — the first install downloads and builds the engine, which can take a few minutes. Keep this page open.';
    if (!enginePollTimer) enginePollTimer = setInterval(() => { refreshStatus(); }, 3000);
  } else {
    btn.disabled = false;
    if (enginePollTimer) { clearInterval(enginePollTimer); enginePollTimer = null; }
    st.classList.remove('hidden');
    if (broken) {
      btn.dataset.act = 'restart';
      btn.textContent = 'Restart engine';
      st.textContent = 'Engine problem: ' + s.engine_error + (s.llama_stderr_tail ? ' Server log: ' + s.llama_stderr_tail : '') + ' Tap Diagnose engine for the full report.';
    } else if (!hasEngine) {
      btn.dataset.act = 'install';
      btn.textContent = 'Install AI engine';
      if (inst.ok) {
        card.classList.add('hidden');
        toast('AI engine installed — your model can run now');
      } else if (inst.error) {
        st.textContent = 'Install failed: ' + inst.error;
      } else {
        st.textContent = 'No AI engine found — install it to run downloaded models.';
      }
    } else {
      st.textContent = 'Checking engine…';
    }
  }
}

{
  const b = $('engineInstallBtn');
  if (b) b.onclick = async () => {
    b.disabled = true; b.textContent = 'Working…';
    const url = b.dataset.act === 'restart' ? '/api/engine/restart' : '/api/engine/install';
    try { await (await fetch(url, {method: 'POST'})).json(); } catch (_) {}
    refreshStatus();
  };
  const d = $('engineDiagnoseBtn');
  if (d) d.onclick = async () => {
    const st = $('engineInstallStatus'); if (!st) return;
    st.classList.remove('hidden'); st.textContent = 'Diagnosing engine…';
    try {
      const r = await (await fetch('/api/engine/diagnose')).json();
      const lines = [
        'engine: ' + (r.engine || '?'),
        r.binary && r.binary.path ? 'binary: ' + r.binary.path + (r.binary.version ? ' — ' + r.binary.version : '') : 'binary: not found',
        'in-process (llama-cpp-python) importable: ' + r.inprocess.importable,
        r.inprocess.import_error ? 'import error: ' + r.inprocess.import_error : null,
        r.inprocess.lib_error ? 'lib error: ' + r.inprocess.lib_error : null,
        r.inprocess.lib_env ? 'LLAMA_CPP_LIB_PATH: ' + r.inprocess.lib_env : null,
        r.server && r.server.running ? 'llama-server: running on port ' + r.server.port + ', healthy=' + r.server.healthy : 'llama-server: not running',
        r.last_error ? 'last error: ' + r.last_error : null,
        r.server && r.server.stderr_tail && r.server.stderr_tail.length ? 'server log: ' + r.server.stderr_tail.join(' | ') : null,
        'model resolved: ' + (r.model_resolved || 'none'),
      ].filter(Boolean);
      st.textContent = lines.join('\n');
    } catch (_) { st.textContent = 'diagnose failed — could not reach the local server.'; }
  };
}

/* ---------------- views & sidebar drawer ---------------- */
const VIEW_TITLES = {
  chat: 'Saathi Pal — offline AI chat',
  personal: 'Personal Intelligence — Saathi Pal',
  models: 'Models — Saathi Pal',
  settings: 'Settings — Saathi Pal',
  info: 'App Info — Saathi Pal',
  benchmark: 'Benchmark — Saathi Pal',
  pals: 'Pals — Saathi Pal',
  plus: 'Saathi Pal Plus',
};
function showView(name) {
  // One URL per section (/, /personal, /models, /settings): the server
  // serves this page for each path and we reveal the matching section.
  // Sidebar links are plain <a href> navigations, exactly like a website.
  document.querySelectorAll('.view').forEach(v => v.classList.toggle('hidden', v.id !== 'view-' + name));
  const parentView = name === 'personal' ? 'settings' : name;
  document.querySelectorAll('.nav-btn').forEach(b => b.classList.toggle('active', b.dataset.view === parentView));
  document.title = VIEW_TITLES[name] || VIEW_TITLES.chat;
  closeDrawer();
  if (name === 'models') loadModels();
  if (name === 'personal') loadPersonal();
  if (name === 'settings') { refreshStatus(); loadPersonal(); }
  if (name === 'benchmark') loadBenchmark();
  if (name === 'info') refreshStatus();
  if (name === 'pals') loadPals();
  if (name === 'plus') refreshPlus();
  if (name === 'chat') box.scrollTop = box.scrollHeight;
}
function openDrawer() { $('sidebar').classList.add('open'); $('scrim').classList.add('show'); }
function closeDrawer() { $('sidebar').classList.remove('open'); $('scrim').classList.remove('show'); }
$('drawerBtn').onclick = openDrawer;

/* ---------------- top pill: choose/switch model ---------------- */
const modelPillBtn = $('modelPill');
if (modelPillBtn) modelPillBtn.onclick = () => navigateTo('/models');

/* ---------------- model upload (.gguf) ---------------- */
const uploadModelBtn = $('uploadModelBtn'), modelFileInput = $('modelFileInput'), uploadStatusEl = $('uploadStatus');
if (uploadModelBtn && modelFileInput) {
  uploadModelBtn.onclick = () => modelFileInput.click();
  modelFileInput.onchange = () => {
    const f = modelFileInput.files && modelFileInput.files[0];
    modelFileInput.value = '';
    if (!f) return;
    if (!/\.gguf$/i.test(f.name)) { uploadStatusEl.textContent = 'Please choose a .gguf model file.'; return; }
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/model/upload');
    xhr.setRequestHeader('X-File-Name', encodeURIComponent(f.name));
    xhr.upload.onprogress = ev => {
      uploadModelBtn.innerHTML = ev.lengthComputable
        ? ICONS.upload + ' Uploading… ' + Math.round(ev.loaded / ev.total * 100) + '%'
        : ICONS.upload + ' Uploading…';
    };
    const done = () => { uploadModelBtn.innerHTML = ICONS.upload + ' Upload a model (.gguf)'; };
    xhr.onload = () => {
      done();
      let msg = 'Upload failed (HTTP ' + xhr.status + ')';
      try {
        const r = JSON.parse(xhr.responseText);
        if (r.file) msg = '✓ Uploaded ' + r.file + ' — tap “Use this model” below.';
        else if (r.error) msg = r.error;
      } catch (_) {}
      uploadStatusEl.textContent = msg;
      loadModels(); refreshStatus();
    };
    xhr.onerror = () => { done(); uploadStatusEl.textContent = 'Upload failed — network error.'; };
    uploadModelBtn.innerHTML = ICONS.upload + ' Uploading… 0%';
    xhr.send(f);
  };
}

/* ---------------- sidebar open/close slider (desktop) ---------------- */
const sbToggle = $('sbToggle');
if (sbToggle) sbToggle.onclick = () => {
  const collapsed = document.body.classList.toggle('sb-collapsed');
  try { localStorage.setItem('saathi_sb_collapsed', collapsed ? '1' : '0'); } catch (_) {}
};
try {
  if (localStorage.getItem('saathi_sb_collapsed') === '1') document.body.classList.add('sb-collapsed');
} catch (_) {}

/* ---------------- voice input (browser speech recognition) ----------------
   Uses the browser's built-in voice models — zero download, phone-friendly.
   (Buddy's PC stack used Vosk/Whisper + Piper voice models downloaded
   separately; in this phone web app the browser engine gives the same
   feature without the 40 MB+ model files. Buddy's stdlib voice.py and
   language.py are in the repo for future server-side WAV handling.) */
let recog = null, micListening = false;
const micBtn = $('micBtn');
/* Native Android speech (APK): the WebView has no SpeechRecognition, so
   the Kotlin bridge (window.SaathiVoice) runs the system recognizer for
   listening and the system TTS for speaking, calling back into
   __saathiSpeechFinal / __saathiSpeakEnd. On PC browsers the Web Speech
   API below is used instead. PocketPal-style hands-free voice mode:
   speak -> auto-send -> hear the reply -> listen again. */
function nativeVoice() { return window.SaathiVoice || null; }
window.__saathiSpeechFinal = text => {
  micListening = false;
  if (micBtn) micBtn.classList.remove('listening');
  const spoken = String(text || '').trim();
  if (!spoken) return;
  input.value = ((input.dataset.base || '') + ' ' + spoken).trim();
  input.dispatchEvent(new Event('input'));
  paintSendBtn();
  if (handsFreeOn()) { toast('Heard you — sending'); form.requestSubmit(); }
};
window.__saathiSpeechError = msg => {
  micListening = false;
  if (micBtn) micBtn.classList.remove('listening');
  toast('Voice input: ' + (msg || 'not available'));
};
window.__saathiSpeakEnd = () => {
  speaking = false;
  const cb = window.__saathiSpeakDone;
  window.__saathiSpeakDone = null;
  if (cb) { try { cb(); } catch (_) {} }
};
if (micBtn) micBtn.onclick = () => {
  const nv = nativeVoice();
  if (nv) {
    if (micListening) {
      try { nv.stopRecognition(); } catch (_) {}
      micListening = false; micBtn.classList.remove('listening');
      return;
    }
    input.dataset.base = input.value.trim();
    micListening = true; micBtn.classList.add('listening');
    try { nv.startRecognition(spokenLang()); }
    catch (_) {
      micListening = false; micBtn.classList.remove('listening');
      toast('Could not start microphone');
    }
    return;
  }
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { toast('Voice input needs Chrome or Edge — or the Android app'); return; }
  if (micListening) { try { recog.stop(); } catch (_) {} return; }
  recog = new SR();
  recog.lang = spokenLang();
  recog.interimResults = true;
  recog.continuous = false;
  recog.onstart = () => { micListening = true; micBtn.classList.add('listening'); };
  recog.onend = () => { micListening = false; micBtn.classList.remove('listening'); };
  recog.onerror = ev => toast('Voice input error: ' + (ev.error || 'unknown'));
  recog.onresult = ev => {
    let interim = '', final = '';
    for (const r of ev.results) {
      if (r.isFinal) final += r[0].transcript; else interim += r[0].transcript;
    }
    const spoken = (final || interim).trim();
    if (spoken) {
      input.value = ((input.dataset.base || '') + ' ' + spoken).trim();
      input.dispatchEvent(new Event('input'));
      paintSendBtn();
    }
    if (final && handsFreeOn()) form.requestSubmit();
  };
  input.dataset.base = input.value.trim();
  try { recog.start(); } catch (_) { toast('Could not start microphone'); }
};

/* ---------------- auto-speak replies (Settings) ---------------- */
const autoSpeakBox = $('sAutoSpeak');
if (autoSpeakBox) {
  try { autoSpeakBox.checked = localStorage.getItem('saathi_autospeak') === '1'; } catch (_) {}
  autoSpeakBox.onchange = () => {
    try { localStorage.setItem('saathi_autospeak', autoSpeakBox.checked ? '1' : '0'); } catch (_) {}
    if (!autoSpeakBox.checked && 'speechSynthesis' in window) { speechSynthesis.cancel(); speaking = false; }
  };
}
function autoSpeakOn() { return !!(autoSpeakBox && autoSpeakBox.checked); }
$('drawerClose').onclick = closeDrawer;
$('scrim').onclick = closeDrawer;
/* In-place navigation: the URL changes (pushState, real paths like
   /personal) and the section swaps — the page and the sidebar history
   are NOT reloaded/refetched. Direct loads & refreshes still work
   because the server serves the app for every section URL, and
   back/forward are handled via popstate below. */
function routeFromPath(path) {
  if (path === '/personal') return {view: 'personal', chatId: null};
  if (path === '/models') return {view: 'models', chatId: null};
  if (path === '/settings') return {view: 'settings', chatId: null};
  if (path === '/info') return {view: 'info', chatId: null};
  if (path === '/benchmark') return {view: 'benchmark', chatId: null};
  if (path === '/pals') return {view: 'pals', chatId: null};
  if (path === '/plus') return {view: 'plus', chatId: null};
  const m = path.match(/^\/chat\/(\d+)$/);
  return {view: 'chat', chatId: m ? (parseInt(m[1], 10) || null) : null};
}
function applyRoute() {
  const route = routeFromPath(location.pathname);
  showView(route.view);
  if (route.view === 'chat') {
    if (route.chatId && route.chatId !== renderedChatId) openChat(route.chatId, false);
    else if (!route.chatId && currentChatId && renderedChatId === null) openChat(currentChatId, false);
  }
}
function navigateTo(path) {
  if (location.pathname !== path) history.pushState({}, '', path);
  applyRoute();
}
window.addEventListener('popstate', applyRoute);
document.querySelectorAll('.nav-btn').forEach(a => a.addEventListener('click', e => {
  if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return; // new tab: let the real URL work
  const href = a.getAttribute('href') || '';
  if (!href.startsWith('/')) return;   // external link: let the browser open it
  e.preventDefault();
  navigateTo(href);
}));
/* ---------------- random welcome suggestions ----------------
   Every new chat shows 5 chips picked at random from this pool, so the
   suggestions differ each time instead of the same fixed five. */
const SUGGESTION_POOL = [
  ['Hello', 'Hello'],
  ['What is 17*24+9?', 'What is 17*24+9?'],
  ['Capital of Nepal?', 'What is the capital of Nepal?'],
  ['Explain photosynthesis', 'Explain photosynthesis in two lines'],
  ['remember that I am learning Python', 'remember that I am learning Python'],
  ['Time now?', 'What is the time now?'],
  ['15% of 240?', 'What is 15% of 240?'],
  ['Tell me a joke', 'Tell me a joke'],
  ['Provinces in Nepal?', 'How many provinces are in Nepal?'],
  ['Districts in Gandaki?', 'How many districts are in Gandaki Pradesh?'],
  ['Area of a circle', 'What is the formula for the area of a circle?'],
  ['Hello in Nepali', 'How do you say hello in Nepali?'],
  ['Capital of Japan?', 'What is the capital of Japan?'],
  ['Gravity, simply', 'Explain gravity in simple words'],
  ['Haiku: Himalayas', 'Write a haiku about the Himalayas'],
  ['Nepal population?', 'What is the population of Nepal?'],
  ['Currency of Nepal?', 'What is the currency of Nepal?'],
  ['2 to the power of 10?', 'What is 2 to the power of 10?'],
  ['Study tip', 'Give me a useful study tip'],
  ['Namaste!', 'Namaste! How are you?'],
];
function shuffledCopy(arr) {
  const a = arr.slice();
  for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); const t = a[i]; a[i] = a[j]; a[j] = t; }
  return a;
}
function paintWelcomeChips() {
  if (typeof activePal === 'function' && activePal()) return;   // pal chats keep the pal's own prompts
  const chips = box.querySelector('.chips[data-suggest="pool"]');
  if (!chips) return;
  chips.innerHTML = shuffledCopy(SUGGESTION_POOL).slice(0, 5)
    .map(p => '<button class="chip" type="button" data-q="' + escH(p[1]) + '">' + escH(p[0]) + '</button>').join('');
}
function bindChips() {
  document.querySelectorAll('.chip').forEach(c => c.onclick = () => { input.value = c.dataset.q; form.requestSubmit(); });
}
function showWelcome(text) {
  if (text) box.innerHTML = '<div class="welcome">' + text + '</div>';
  else {
    const pal = activePal();
    if (pal && (pal.greeting || (pal.prompts || []).length)) box.innerHTML = palWelcomeHtml(pal);
    else if (pal) box.innerHTML = '';
    else { box.innerHTML = WELCOME_HTML; paintWelcomeChips(); }
  }
  bindChips();
  box.scrollTop = 0;
}
function newChat() {
  try { localStorage.removeItem('argon_lite_chat'); } catch (_) {}
  currentChatId = null; renderedChatId = null;
  showWelcome();
  navigateTo('/');
  renderHistory();
}
$('sGoModels').onclick = () => navigateTo('/models');
$('newChatBtn').onclick = newChat;
/* ---------------- chat search: inline in the sidebar, above the chat list ---------------- */
const chatSearchInput = $('chatSearch'), searchHintEl = $('searchHint'), searchClearBtn = $('searchClearBtn');
function updateSearchHint() {
  const q = (chatSearchInput.value || '').trim().toLowerCase();
  if (searchClearBtn) searchClearBtn.classList.toggle('show', !!q);
  if (!searchHintEl) return;
  if (!q) { searchHintEl.textContent = ''; return; }
  const n = chatsCache.filter(c => (c.title || '').toLowerCase().includes(q)).length;
  searchHintEl.textContent = n ? n + (n === 1 ? ' chat matches' : ' chats match') : 'No chats match your search';
}
if (searchClearBtn) searchClearBtn.onclick = () => {
  chatSearchInput.value = '';
  renderHistory(); updateSearchHint(); chatSearchInput.focus();
};
if (chatSearchInput) {
  chatSearchInput.addEventListener('input', () => { renderHistory(); updateSearchHint(); });
  chatSearchInput.addEventListener('keydown', ev => {
    if (ev.key === 'Enter') {
      const q = chatSearchInput.value.trim().toLowerCase();
      const first = chatsCache.find(c => !q || (c.title || '').toLowerCase().includes(q));
      if (first) { closeDrawer(); navigateTo('/chat/' + first.id); }
    } else if (ev.key === 'Escape') {
      chatSearchInput.value = '';
      renderHistory(); updateSearchHint(); chatSearchInput.blur();
    }
  });
}

/* ---------------- chat history (sidebar) ---------------- */
function linkify(text) {
  const esc = String(text || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  return esc.replace(/(https?:\/\/[^\s<]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>');
}
function addMsg(text, who, meta, msgId, reported, stats) {
  const w = $('welcome'); if (w) w.remove();
  const d = document.createElement('div');
  d.className = 'msg ' + who;
  if (msgId != null) d.dataset.mid = msgId;
  const span = document.createElement('span');
  paintAiContent(span, text, who);
  d.appendChild(span);
  if (meta) { const m = document.createElement('div'); m.className = 'meta'; m.textContent = meta; d.appendChild(m); }
  const acts = document.createElement('div'); acts.className = 'msg-actions';
  const mk = (label, title, fn, cls) => {
    const b = document.createElement('button'); b.type = 'button';
    b.innerHTML = label; b.title = title;
    if (cls) b.className = cls;
    b.onclick = ev => { ev.stopPropagation(); fn(b); };
    acts.appendChild(b);
    return b;
  };
  const liveText = () => { const s = d.querySelector('span'); return (s && s.dataset.raw) ? s.dataset.raw : (s ? s.innerText : String(text || '')); };
  mk(ICONS.copy, 'Copy message', () => copyText(liveText()));
  if (who === 'ai') mk(ICONS.volume, 'Read aloud', () => speakText(liveText()));
  if (who === 'ai') mk(ICONS.moreH, 'More actions', b => openMsgMenu(d, b), 'more-btn');
  if (who === 'user') mk(ICONS.pencil, 'Edit prompt', () => editMsg(d));
  d.appendChild(acts);
  if (who === 'ai' && reported) markReported(d);
  if (who === 'ai' && stats) paintStats(d, stats);
  box.appendChild(d);
  box.scrollTop = box.scrollHeight;
  return d;
}
function toast(msg) {
  const t = $('toast'); if (!t) return;
  t.textContent = msg; t.classList.add('show');
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), 1800);
}
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); }
  catch (_) {
    const ta = document.createElement('textarea'); ta.value = text;
    document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); } catch (_) {}
    ta.remove();
  }
  toast('Copied ✓');
}
let speaking = false;
function speakText(text, onDone) {
  const clean = String(text || '').replace(/https?:\/\/\S+/g, '').trim();
  const nv = nativeVoice();
  if (nv) {
    if (speaking) { try { nv.stopSpeaking(); } catch (_) {} speaking = false; return; }
    if (!clean) return;
    speaking = true;
    window.__saathiSpeakDone = onDone || null;
    try { nv.speak(clean); }
    catch (_) { speaking = false; window.__saathiSpeakDone = null; toast('Speech failed'); }
    return;
  }
  if (!('speechSynthesis' in window)) { toast('Speech is not supported in this browser'); return; }
  if (speaking) { speechSynthesis.cancel(); speaking = false; return; }
  if (!clean) return;
  const u = new SpeechSynthesisUtterance(clean);
  u.onend = () => { speaking = false; if (onDone) { try { onDone(); } catch (_) {} } };
  u.onerror = () => { speaking = false; };
  speaking = true;
  speechSynthesis.speak(u);
}
function fmtStats(st, replyText) {
  if (!st) return '';
  const parts = [];
  let tokens = st.tokens || 0;
  let genMs = st.gen_ms || 0;
  if (!(tokens > 1 && genMs > 0) && replyText) {
    // instant replies: estimate tokens from the reply length (~4 chars each)
    tokens = Math.max(1, Math.round(String(replyText).length / 4));
    genMs = st.ttft_ms || st.ms || 0;
  }
  if (tokens > 1 && genMs > 0) {
    const tps = tokens / (genMs / 1000);
    parts.push((tps >= 1000 ? (tps / 1000).toFixed(1) + 'k' : String(Math.round(tps))) + ' tok/s');
    const mpt = genMs / tokens;
    parts.push((mpt < 100 ? mpt.toFixed(1) : String(Math.round(mpt))) + 'ms/tok');
  }
  if (st.ttft_ms != null) parts.push('TTFT ' + Math.round(st.ttft_ms) + 'ms');
  return parts.join(' · ');
}
function paintStats(el, st) {
  const span = el.querySelector('span');
  const text = fmtStats(st, span ? span.innerText : '');
  if (!text) return;
  const acts = el.querySelector('.msg-actions'); if (!acts) return;
  let sp = acts.querySelector('.msg-stats');
  if (!sp) { sp = document.createElement('span'); sp.className = 'msg-stats'; }
  sp.textContent = text;
  const more = acts.querySelector('.more-btn');
  if (more) acts.insertBefore(sp, more); else acts.appendChild(sp);
}
function markReported(el) {
  el.classList.add('is-reported');
  el.dataset.reported = '1';
  const acts = el.querySelector('.msg-actions');
  if (acts && !acts.querySelector('.rep-flag')) {
    const f = document.createElement('span');
    f.className = 'rep-flag'; f.innerHTML = ICONS.flag; f.title = 'Reported';
    acts.appendChild(f);
  }
}
let msgMenuEl = null, msgMenuFor = null, modelsCache = null;
function closeMsgMenu() {
  if (msgMenuEl) { msgMenuEl.remove(); msgMenuEl = null; msgMenuFor = null; }
}
document.addEventListener('click', ev => {
  if (msgMenuEl && !msgMenuEl.contains(ev.target)) closeMsgMenu();
});
document.addEventListener('keydown', ev => { if (ev.key === 'Escape') closeMsgMenu(); });
async function loadModelsOnce() {
  if (!modelsCache) {
    try { modelsCache = await (await fetch('/api/models')).json(); }
    catch (_) { modelsCache = {models: []}; }
  }
  return modelsCache;
}
async function openMsgMenu(el, btn) {
  if (msgMenuFor === el) { closeMsgMenu(); return; }
  closeMsgMenu();
  const mid = el.dataset.mid;
  const menu = document.createElement('div'); menu.className = 'msg-menu';
  const item = (label, fn, cls) => {
    const b = document.createElement('button'); b.type = 'button';
    b.innerHTML = label; if (cls) b.className = cls;
    b.onclick = ev => { ev.stopPropagation(); fn(); };
    menu.appendChild(b);
    return b;
  };
  item(ICONS.refresh + 'Regenerate <span class="chev">' + ICONS.chevR + '</span>', () => sub.classList.toggle('hidden'));
  const sub = document.createElement('div'); sub.className = 'regen-sub hidden';
  menu.appendChild(sub);
  const addSub = (label, fn) => {
    const b = document.createElement('button'); b.type = 'button'; b.innerHTML = label;
    b.onclick = ev => { ev.stopPropagation(); fn(); };
    sub.appendChild(b);
  };
  addSub('Loading models…', () => {});
  loadModelsOnce().then(async data => {
    sub.innerHTML = '';
    let selected = null;
    try { selected = (await (await fetch('/api/status')).json()).selected; } catch (_) {}
    const installed = (data.models || []).filter(m => m.installed);
    if (!installed.length) {
      addSub('Instant replies (no model downloaded)', () => { closeMsgMenu(); redoMsg(el); });
      return;
    }
    installed.forEach(m => {
      const mark = (selected && m.file === selected) ? '✓ ' : '';
      addSub(mark + m.name, async () => {
        closeMsgMenu();
        if (m.file !== selected) {
          try {
            await fetch('/api/model/select', {method: 'POST', headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({file: m.file})});
          } catch (_) {}
        }
        redoMsg(el);
      });
    });
  }).catch(() => {});
  const reported = el.dataset.reported === '1';
  item(ICONS.flag + (reported ? 'Reported ✓' : 'Report content'), async () => {
    if (reported) { toast('Already reported'); return; }
    closeMsgMenu();
    if (currentChatId && mid != null) {
      try {
        await fetch('/api/chats/' + currentChatId + '/messages/' + mid + '/report',
          {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
      } catch (_) {}
    }
    markReported(el);
    toast('Reported — flagged on this device');
  });
  item(ICONS.branch + 'Branch chat', () => {
    closeMsgMenu();
    const s = el.querySelector('span');
    branchFromMsg(el, s ? s.innerText : '', 'ai');
  });
  item(ICONS.trash + 'Delete', () => { closeMsgMenu(); deleteMsgEl(el); }, 'danger');
  document.body.appendChild(menu);
  msgMenuEl = menu; msgMenuFor = el;
  const r = btn.getBoundingClientRect();
  const mw = menu.offsetWidth || 230, mh = menu.offsetHeight || 200;
  menu.style.left = Math.max(8, Math.min(r.left, window.innerWidth - mw - 8)) + 'px';
  menu.style.top = (r.bottom + mh + 12 < window.innerHeight
    ? r.bottom + 6
    : Math.max(8, r.top - mh - 6)) + 'px';
}
async function redoMsg(el) {
  if (sending) { toast('Please wait for the current reply'); return; }
  const mid = el.dataset.mid;
  if (!currentChatId || mid == null) { toast('Send a message first, then redo'); return; }
  const prev = el.previousElementSibling;
  const um = (prev && prev.classList.contains('user')) ? prev : null;
  if (!um) { toast('No prompt found above this reply'); return; }
  const sp = um.querySelector('span');
  const prompt = sp ? sp.innerText : '';
  const beforeEl = el.nextElementSibling;   // new reply lands in the same slot
  el.remove();
  await runSend(prompt, {regenMid: Number(mid), reuseUser: true, beforeEl});
}
function editMsg(el) {
  if (sending) { toast('Please wait for the current reply'); return; }
  const span = el.querySelector('span'); if (!span) return;
  const ta = document.createElement('textarea');
  ta.className = 'edit-box'; ta.rows = 3; ta.value = span.innerText;
  span.replaceWith(ta);
  const acts = el.querySelector('.msg-actions');
  if (acts) acts.style.display = 'none';
  ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length);
  let finished = false;
  const cancel = () => {
    if (finished) return; finished = true;
    ta.replaceWith(span);
    if (acts) acts.style.display = '';
  };
  const save = async () => {
    if (finished) return;
    const text = ta.value.trim();
    if (!text) { cancel(); return; }
    finished = true;
    const mid = el.dataset.mid;
    if (currentChatId && mid != null) {
      try {
        await fetch('/api/chats/' + currentChatId + '/messages/' + mid + '/edit', {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({content: text})});
      } catch (_) {}
    }
    let n = el;
    while (n) {
      const nx = n.nextElementSibling;
      if (n.classList && n.classList.contains('msg')) n.remove();
      n = nx;
    }
    await runSend(text);
  };
  ta.addEventListener('keydown', ev => {
    if (ev.key === 'Enter' && !ev.shiftKey) { ev.preventDefault(); save(); }
    else if (ev.key === 'Escape') cancel();
  });
  ta.addEventListener('blur', () => { if (!finished && ta.isConnected) cancel(); });
}
async function deleteMsgEl(el) {
  const mid = el.dataset.mid;
  if (currentChatId && mid != null) {
    await fetch('/api/chats/' + currentChatId + '/messages/' + mid, {method: 'DELETE'});
  }
  el.remove();
  const entry = chatsCache.find(c => c.id === currentChatId);
  if (entry) { entry.count = Math.max(0, (entry.count || 1) - 1); renderHistory(); }
  toast('Message deleted');
}
async function branchFromMsg(el, text, who) {
  const mid = el.dataset.mid;
  if (!currentChatId || mid == null) { toast('Send a message first, then branch from it'); return; }
  let r = null;
  try {
    r = await (await fetch('/api/chats/' + currentChatId + '/branch', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({message_id: Number(mid)})
    })).json();
  } catch (_) {}
  if (!r || !r.id) { toast('Branch failed'); return; }
  await loadHistoryList();
  navigateTo('/chat/' + r.id);
  if (who === 'user') {
    input.value = text || '';
    input.focus({preventScroll: true});
    toast('Branched — your message is in the box, edit & send to retry');
  } else {
    toast('Branched chat opened');
  }
}
/* After sending, the optimistic bubbles have no server ids yet — fetch the
   chat once and match DOM bubbles to persisted messages by role+text order. */
async function backfillMessageIds() {
  if (!currentChatId) return;
  let chat = null;
  try { chat = await (await fetch('/api/chats/' + currentChatId)).json(); } catch (_) { return; }
  const msgs = chat.messages || [];
  const els = [...box.querySelectorAll('.msg')];
  let mi = 0;
  els.forEach(el => {
    if (el.dataset.mid) return;
    const want = el.classList.contains('user') ? 'user' : 'assistant';
    const span = el.querySelector('span');
    const txt = span ? span.innerText : '';
    while (mi < msgs.length && !(msgs[mi].role === want && msgs[mi].content === txt)) mi++;
    if (mi < msgs.length) { el.dataset.mid = msgs[mi].id; mi++; }
  });
}
function metaFor(ev) {
  if (!ev) return '';
  return [ev.source || '', ev.ms != null ? Math.round(ev.ms) + 'ms' : ''].filter(Boolean).join(' · ');
}
async function ensureChat() {
  if (currentChatId) return currentChatId;
  const r = await (await fetch('/api/chats', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'})).json();
  currentChatId = r.id;
  try { localStorage.setItem('argon_lite_chat', String(currentChatId)); } catch (_) {}
  return currentChatId;
}
function sortChatsCache() {
  chatsCache.sort((a, b) => ((b.pinned ? 1 : 0) - (a.pinned ? 1 : 0))
    || ((b.updated_at || 0) - (a.updated_at || 0)));
}
async function deleteChatUI(ch) {
  if (!(await uiConfirm('Delete this chat?', 'Delete chat', {danger: true}))) return;
  await fetch('/api/chats/' + ch.id, {method: 'DELETE'});
  chatsCache = chatsCache.filter(c => c.id !== ch.id);   // local update, no refetch
  if (ch.id === currentChatId) {
    try { localStorage.removeItem('argon_lite_chat'); } catch (_) {}
    currentChatId = null; renderedChatId = null;
    try { if ('speechSynthesis' in window) speechSynthesis.cancel(); speaking = false; } catch (_) {}
    showWelcome();
    navigateTo('/');
  }
  renderHistory(); refreshStatus();
}
function chatGroupLabel(ts) {
  const day = x => new Date(x.getFullYear(), x.getMonth(), x.getDate());
  const diff = Math.round((day(new Date()) - day(new Date((ts || 0) * 1000))) / 86400000);
  if (diff <= 0) return 'Today';
  if (diff === 1) return 'Yesterday';
  if (diff <= 7) return 'Previous 7 days';
  return 'Older';
}
function chatRowEl(ch) {
  const row = document.createElement('div');
  row.dataset.chatId = ch.id;
  row.className = 'chat-row' + (ch.id === currentChatId ? ' active' : '') + (ch.read ? '' : ' unread');
  const ico = document.createElement('span');
  ico.className = 'chat-ico';
  ico.innerHTML = ch.pinned ? ICONS.pin : ICONS.chat;
  const open = document.createElement('button');
  open.className = 'open'; open.type = 'button';
  const b = document.createElement('b');
  b.textContent = ch.title || 'New chat';
  open.title = (ch.title || 'New chat') + ' · ' + fmtTime(ch.updated_at) + ' · ' + (ch.count || 0) + ' messages';
  open.appendChild(b);
  open.onclick = () => navigateTo('/chat/' + ch.id);
  row.appendChild(ico);
  row.appendChild(open);
  if (!ch.read) {
    const dot = document.createElement('span');
    dot.className = 'unread-dot'; dot.title = 'Unread';
    row.appendChild(dot);
  }
  const menuBtn = document.createElement('button');
  menuBtn.className = 'menu-btn'; menuBtn.type = 'button'; menuBtn.innerHTML = ICONS.moreV;
  menuBtn.title = 'Chat options'; menuBtn.setAttribute('aria-label', 'Chat options');
  menuBtn.onclick = ev => { ev.stopPropagation(); openChatMenu(ch, menuBtn); };
  row.appendChild(menuBtn);
  return row;
}
function updateChatHeader() {
  const t = $('chatTitle'); if (!t) return;
  const entry = chatsCache.find(c => c.id === currentChatId);
  t.textContent = (currentChatId && entry && entry.title) ? entry.title : 'Chat';
  t.title = t.textContent;
}
function renderHistory() {
  updateChatHeader();
  const list = $('historyList');
  const q = ($('chatSearch').value || '').trim().toLowerCase();
  const chats = chatsCache.filter(c => !q || (c.title || '').toLowerCase().includes(q));
  list.innerHTML = '';
  if (!chats.length) {
    const e = document.createElement('div'); e.className = 'side-empty';
    e.textContent = q ? 'No chats match your search.' : 'No saved chats yet — send a message and it appears here.';
    list.appendChild(e); return;
  }
  const groups = [];
  const pinned = chats.filter(c => c.pinned);
  if (pinned.length) groups.push(['Pinned', pinned]);
  const byLabel = new Map();
  chats.filter(c => !c.pinned).forEach(c => {
    const label = chatGroupLabel(c.updated_at);
    if (!byLabel.has(label)) byLabel.set(label, []);
    byLabel.get(label).push(c);
  });
  ['Today', 'Yesterday', 'Previous 7 days', 'Older'].forEach(label => {
    if (byLabel.has(label)) groups.push([label, byLabel.get(label)]);
  });
  groups.forEach(([label, items]) => {
    const h = document.createElement('div');
    h.className = 'side-label';
    h.textContent = label;
    list.appendChild(h);
    items.forEach(ch => list.appendChild(chatRowEl(ch)));
  });
}
async function loadHistoryList() {
  try { chatsCache = (await (await fetch('/api/chats')).json()).chats || []; } catch (_) { chatsCache = chatsCache || []; }
  renderHistory();
}
/* Bump a chat in the cached sidebar list after sending — no refetch,
   so switching sections/messages never reloads the history. */
function touchChatCache(userText) {
  if (!currentChatId) return;
  const entry = chatsCache.find(c => c.id === currentChatId);
  if (!entry) { loadHistoryList(); return; }   // brand-new chat: fetch once so it appears
  entry.updated_at = Date.now() / 1000;
  entry.count = (entry.count || 0) + 2;
  if (!entry.title || entry.title === 'New chat') {
    entry.title = String(userText || '').replace(/\s+/g, ' ').trim().slice(0, 42) || 'New chat';
  }
  sortChatsCache();   // pinned chats stay on top, then most recent
  renderHistory();
}
/* ---------------- sidebar chat ⋮ menu ---------------- */
function closeChatMenu() {
  const m = $('chatMenu'); if (m) m.classList.add('hidden');
}
function openChatMenu(ch, anchor) {
  const m = $('chatMenu');
  if (!m) return;
  m.innerHTML = '';
  const metaPost = async body => {
    try {
      const r = await (await fetch('/api/chats/' + ch.id + '/meta', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(body)})).json();
      if (r.chat) { Object.assign(ch, r.chat); sortChatsCache(); renderHistory(); }
      return r.chat;
    } catch (_) { return null; }
  };
  const item = (label, fn, danger) => {
    const b = document.createElement('button'); b.type = 'button'; b.innerHTML = label;
    if (danger) b.className = 'danger';
    b.onclick = async ev => { ev.stopPropagation(); closeChatMenu(); await fn(); };
    m.appendChild(b);
  };
  item(ICONS.pin + (ch.pinned ? 'Unpin' : 'Pin'), async () => {
    if (await metaPost({pinned: !ch.pinned})) toast(ch.pinned ? 'Unpinned' : 'Pinned');
  });
  item(ICONS.pencil + 'Rename', () => startRename(ch));
  item(ICONS.copy + 'Copy chat', async () => {
    let chat = null;
    try { chat = await (await fetch('/api/chats/' + ch.id)).json(); } catch (_) {}
    if (!chat) { toast('Could not load chat'); return; }
    const lines = (chat.messages || []).map(x => (x.role === 'user' ? 'You: ' : 'Saathi Pal: ') + x.content);
    await copyText(lines.join('\n\n'));
  });
  item((ch.read ? ICONS.mail + 'Mark as unread' : ICONS.eye + 'Mark as read'), async () => {
    await metaPost({read: !ch.read});
  });
  item(ICONS.trash + 'Delete', () => deleteChatUI(ch), true);
  m.classList.remove('hidden');
  const rect = anchor.getBoundingClientRect();
  const mw = m.offsetWidth, mh = m.offsetHeight;
  let left = Math.max(8, rect.right - mw), top = rect.bottom + 6;
  if (top + mh > innerHeight - 8) top = Math.max(8, rect.top - mh - 6);
  m.style.left = left + 'px'; m.style.top = top + 'px';
}
document.addEventListener('click', ev => {
  const m = $('chatMenu');
  if (m && !m.classList.contains('hidden') && !m.contains(ev.target)) closeChatMenu();
});
document.addEventListener('keydown', ev => { if (ev.key === 'Escape') closeChatMenu(); });
function startRename(ch) {
  const row = [...$('historyList').children].find(el => el.dataset.chatId == ch.id);
  if (!row) return;
  const b = row.querySelector('.open b'); if (!b) return;
  const inp = document.createElement('input');
  inp.className = 'rename-input'; inp.type = 'text'; inp.value = ch.title || '';
  inp.maxLength = 80;
  b.replaceWith(inp); inp.focus(); inp.select();
  let done = false;
  const finish = async save => {
    if (done) return; done = true;
    const t = inp.value.trim();
    if (save && t && t !== ch.title) {
      try {
        const r = await (await fetch('/api/chats/' + ch.id + '/meta', {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({title: t})})).json();
        if (r.chat) Object.assign(ch, r.chat);
      } catch (_) {}
    }
    renderHistory();
  };
  inp.addEventListener('click', ev => ev.stopPropagation());
  inp.addEventListener('keydown', ev => {
    ev.stopPropagation();
    if (ev.key === 'Enter') { ev.preventDefault(); finish(true); }
    if (ev.key === 'Escape') finish(false);
  });
  inp.addEventListener('blur', () => finish(true));
}

async function openChat(id) {
  let chat = null;
  try { const r = await fetch('/api/chats/' + id); if (!r.ok) throw new Error('gone'); chat = await r.json(); }
  catch (_) { try { localStorage.removeItem('argon_lite_chat'); } catch (_) {} currentChatId = null; renderedChatId = null; return; }
  currentChatId = id; renderedChatId = id;
  try { localStorage.setItem('argon_lite_chat', String(id)); } catch (_) {}
  try { if ('speechSynthesis' in window) speechSynthesis.cancel(); speaking = false; } catch (_) {}
  box.innerHTML = '';
  if (!chat.messages || !chat.messages.length) {
    showWelcome('New chat — say hello.');
  } else {
    chat.messages.forEach(m => addMsg(m.content, m.role === 'user' ? 'user' : 'ai', m.source || '', m.id, m.reported || 0, m.stats || null));
  }
  const entry = chatsCache.find(c => c.id === id);
  if (entry) {
    entry.pinned = !!chat.pinned; entry.title = chat.title || entry.title;
    if (!entry.read) {   // opening a chat marks it read
      entry.read = true;
      fetch('/api/chats/' + id + '/meta', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({read: true})}).catch(() => {});
    }
  }
  renderHistory();
}

/* ---------------- models view ---------------- */
/* ---------------- models view (PocketPal-style) ---------------- */
let modelsDataCache = null;
let modelsFilter = {hf: true, downloaded: true, group: false};
let hiddenModels = new Set();
let modelsSectionsOpen = {ready: true, avail: true};
try {
  const f = JSON.parse(localStorage.getItem('saathi_models_filter') || 'null');
  if (f) modelsFilter = Object.assign({}, modelsFilter, f);
  hiddenModels = new Set(JSON.parse(localStorage.getItem('saathi_hidden_models') || '[]'));
} catch (_) {}
function saveModelsFilter() {
  try { localStorage.setItem('saathi_models_filter', JSON.stringify(modelsFilter)); } catch (_) {}
  try { localStorage.setItem('saathi_hidden_models', JSON.stringify([...hiddenModels])); } catch (_) {}
}
function fmtSizeMb(x) {
  const v = Number(x) || 0;
  return (Math.round(v * 100) / 100).toString().replace(/\.?0+$/, '') + ' MB';
}
function modelFamily(m) {
  const n = m.name || '';
  if (/^LFM/i.test(n)) return 'LFM2.5';
  const qm = n.match(/^Qwen[\d.]*/i);
  if (qm) return qm[0];
  if (/^gemma/i.test(n)) return 'gemma';
  return (n.split(/\s+/)[0] || 'Other');
}
function isVisionModel(m) { return /VL|vision/i.test((m.name || '') + ' ' + (m.id || '') + ' ' + (m.file || '')); }
async function startModelDownload(m, btn) {
  if (autoNavOn()) navigateTo('/chat');
  if (btn) { btn.disabled = true; btn.innerHTML = ICONS.download + ' Downloading…'; }
  let r = null;
  try { r = await (await fetch('/api/model/download', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file: m.file, token: hfToken()})})).json(); } catch (_) {}
  if (!r || r.error) {
    const msg = r && r.error ? r.error : 'download failed';
    if (btn) { btn.textContent = '⚠ ' + msg; btn.disabled = false; }
    toast('⚠ ' + msg);
    return;
  }
  toast('Downloading ' + m.name + '…');
  const tick = setInterval(async () => {
    let st = null;
    try { st = await (await fetch('/api/download/status')).json(); } catch (_) {}
    if (!st) return;
    if (btn) btn.innerHTML = st.error ? 'Failed — tap to retry'
      : (st.total ? ICONS.download + ' ' + Math.round(st.done * 100 / st.total) + '%' : ICONS.download + ' Downloading…');
    if (!st.running) {
      clearInterval(tick);
      if (st.error) { if (btn) { btn.disabled = false; btn.onclick = () => startModelDownload(m, btn); } toast('Download failed'); }
      loadModels(); refreshStatus();
    }
  }, 1200);
}
function modelCardEl(m, data) {
  const card = document.createElement('div'); card.className = 'model-card';
  const top = document.createElement('div'); top.className = 'mc-top';
  const ico = document.createElement('span'); ico.className = 'mc-img'; ico.innerHTML = isVisionModel(m) ? ICONS.eye : ICONS.chat;
  const name = document.createElement('span'); name.className = 'mc-name'; name.textContent = m.name;
  const size = document.createElement('span'); size.className = 'mc-size';
  size.textContent = fmtSizeMb(m.installed && m.installed_mb != null ? m.installed_mb : m.size_mb);
  top.appendChild(ico); top.appendChild(name); top.appendChild(size);
  if (data._loaded === m.file) { const dot = document.createElement('span'); dot.className = 'mc-loaded-dot'; dot.title = 'Loaded'; top.appendChild(dot); }
  card.appendChild(top);
  if (m.recommended || !m.fits) {
    const note = document.createElement('div'); note.className = 'mc-note';
    note.textContent = m.recommended ? '✓ recommended for this device'
      : 'for higher-RAM devices (~' + (Math.round(m.min_ram_mb / 1024 * 10) / 10) + ' GB)';
    card.appendChild(note);
  }
  const acts = document.createElement('div'); acts.className = 'mc-actions';
  const primary = document.createElement('button'); primary.type = 'button'; primary.className = 'mc-primary';
  if (data._loaded === m.file) {
    primary.innerHTML = ICONS.arrowUp + ' Offload';
    primary.onclick = async () => {
      await fetch('/api/model/offload', {method: 'POST'});
      refreshStatus(); loadModels(); toast('Model offloaded');
    };
  } else if (m.installed) {
    primary.textContent = 'Use this model';
    primary.onclick = async () => {
      await fetch('/api/model/select', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file: m.file})});
      refreshStatus(); loadModels(); toast('Model: ' + m.name);
    };
  } else if (m.url) {
    primary.innerHTML = ICONS.download + ' Download';
    primary.onclick = () => startModelDownload(m, primary);
  } else {
    primary.textContent = 'Unavailable'; primary.disabled = true;
  }
  acts.appendChild(primary);
  const gear = document.createElement('button');
  gear.type = 'button'; gear.className = 'mc-ico'; gear.innerHTML = ICONS.gear; gear.title = 'Generation settings';
  gear.onclick = () => openGenSheet({mode: 'global'});
  acts.appendChild(gear);
  const second = document.createElement('button');
  second.type = 'button'; second.className = 'mc-ico';
  if (m.installed) {
    second.innerHTML = ICONS.trash; second.classList.add('danger'); second.title = 'Delete model';
    second.onclick = async () => {
      if (!(await uiConfirm('Delete ' + m.name + ' from this device?', 'Delete model', {danger: true}))) return;
      const r = await (await fetch('/api/model/delete', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file: m.file})})).json();
      if (r.deleted) { loadModels(); refreshStatus(); toast('Model deleted'); }
      else toast('Delete failed: ' + (r.error || 'unknown error'));
    };
  } else {
    second.innerHTML = ICONS.x; second.classList.add('danger'); second.title = 'Hide model';
    second.onclick = () => { hiddenModels.add(m.file); saveModelsFilter(); renderModels(); toast('Model hidden — Reset Models List brings it back'); };
  }
  acts.appendChild(second);
  const swap = document.createElement('button');
  swap.type = 'button'; swap.className = 'mc-ico'; swap.innerHTML = ICONS.info; swap.title = 'Model details';
  swap.onclick = () => openModelInfo(m, data);
  acts.appendChild(swap);
  card.appendChild(acts);
  return card;
}
function miKv(label, value) {
  const row = document.createElement('div'); row.className = 'kv';
  const a = document.createElement('span'); a.textContent = label;
  const b = document.createElement('b'); b.textContent = value == null || value === '' ? '–' : String(value);
  row.appendChild(a); row.appendChild(b);
  return row;
}
function openModelInfo(m, data) {
  $('miTitle').textContent = m.name;
  const body = $('miBody'); body.innerHTML = '';
  const status = data._loaded === m.file ? 'Loaded (in use)'
    : data._selected === m.file ? 'Selected'
    : m.installed ? 'Downloaded' : 'Not downloaded';
  body.appendChild(miKv('File', m.file));
  body.appendChild(miKv('Size', fmtSizeMb(m.installed && m.installed_mb != null ? m.installed_mb : m.size_mb)));
  body.appendChild(miKv('Minimum RAM', m.min_ram_mb ? '~' + (Math.round(m.min_ram_mb / 1024 * 10) / 10) + ' GB' : '–'));
  body.appendChild(miKv('Type', isVisionModel(m) ? 'Vision-language' : 'Text'));
  body.appendChild(miKv('Status', status));
  body.appendChild(miKv('Fits this device', m.fits ? 'Yes' : 'No — needs more RAM'));
  if (m.tag) body.appendChild(miKv('Tag', m.tag));
  if (m.note) { const p = document.createElement('p'); p.className = 'muted'; p.textContent = m.note; body.appendChild(p); }
  const act = $('miAction');
  if (data._loaded === m.file) {
    act.innerHTML = ICONS.arrowUp + ' Offload'; act.disabled = false;
    act.onclick = async () => { $('modelInfoSheet').classList.add('hidden'); await fetch('/api/model/offload', {method: 'POST'}); refreshStatus(); loadModels(); };
  } else if (m.installed) {
    act.textContent = 'Use this model'; act.disabled = false;
    act.onclick = async () => {
      $('modelInfoSheet').classList.add('hidden');
      await fetch('/api/model/select', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file: m.file})});
      refreshStatus(); loadModels();
    };
  } else if (m.url) {
    act.innerHTML = ICONS.download + ' Download'; act.disabled = false;
    act.onclick = () => { $('modelInfoSheet').classList.add('hidden'); startModelDownload(m, null); };
  } else {
    act.textContent = 'Unavailable'; act.disabled = true; act.onclick = null;
  }
  $('modelInfoSheet').classList.remove('hidden');
}
$('miClose') && ($('miClose').onclick = () => $('modelInfoSheet').classList.add('hidden'));
function secHeadEl(title, key) {
  const h = document.createElement('button');
  h.type = 'button'; h.className = 'models-sec-head';
  const t = document.createElement('span'); t.textContent = title;
  const c = document.createElement('span'); c.className = 'chev'; c.innerHTML = ICONS.chevD; c.style.transform = modelsSectionsOpen[key] ? 'rotate(180deg)' : '';
  h.appendChild(t); h.appendChild(c);
  h.onclick = () => { modelsSectionsOpen[key] = !modelsSectionsOpen[key]; renderModels(); };
  return h;
}
function renderModels() {
  const wrap = $('modelsSections'); const data = modelsDataCache;
  if (!wrap || !data) return;
  const recModel = (data.models || []).find(m => m.recommended);
  $('modelsHint').textContent = (data.ram_mb_detected ? 'Your device RAM: ' + fmtMB(data.ram_mb_detected) + '. ' : '')
    + (recModel ? 'Best match here: ' + recModel.name + '. ' : '')
    + 'Download one below, or upload your own .gguf file.';
  wrap.innerHTML = '';
  const visible = (data.models || []).filter(m => !(m.url && !m.installed && hiddenModels.has(m.file)));
  const ready = visible.filter(m => m.installed);
  let avail = visible.filter(m => !m.installed);
  if (!modelsFilter.hf) avail = avail.filter(m => !m.url);
  if (modelsFilter.downloaded && ready.length) {
    wrap.appendChild(secHeadEl('Ready to Use', 'ready'));
    if (modelsSectionsOpen.ready) ready.forEach(m => wrap.appendChild(modelCardEl(m, data)));
  }
  if (avail.length) {
    wrap.appendChild(secHeadEl('Available to Download', 'avail'));
    if (modelsSectionsOpen.avail) {
      if (!modelsFilter.group) {
        const sub = document.createElement('p'); sub.className = 'muted'; sub.style.marginTop = '0';
        sub.textContent = 'Use + button to find more models';
        wrap.appendChild(sub);
        avail.forEach(m => wrap.appendChild(modelCardEl(m, data)));
      } else {
        const groups = new Map();
        avail.forEach(m => {
          const fam = modelFamily(m);
          if (!groups.has(fam)) groups.set(fam, []);
          groups.get(fam).push(m);
        });
        groups.forEach((items, fam) => {
          const h = document.createElement('div');
          h.style.cssText = 'color:#7dd3fc;font-size:1.05rem;margin:.9rem 0 .2rem';
          h.textContent = fam;
          wrap.appendChild(h);
          items.forEach(m => wrap.appendChild(modelCardEl(m, data)));
        });
      }
    }
  }
  if (!ready.length && !avail.length) {
    const e = document.createElement('div'); e.className = 'side-empty';
    e.textContent = 'Nothing to show — use Filters → Reset Models List.';
    wrap.appendChild(e);
  }
}
async function loadModels() {
  const wrap = $('modelsSections'); if (!wrap) return;
  let data = null, st = null;
  try { data = await (await fetch('/api/models')).json(); } catch (_) {}
  if (!data) { wrap.innerHTML = '<div class="side-empty">Could not load models.</div>'; return; }
  try { st = await (await fetch('/api/status')).json(); } catch (_) {}
  data._loaded = st ? st.model_loaded : null;
  data._selected = st ? st.selected : null;
  modelsDataCache = data;
  renderModels();
  if (st) paintEngineCard(st);
}
function renderModelsFilterMenu() {
  document.querySelectorAll('#modelsFilterMenu .mf-item[data-filter]').forEach(it => {
    const on = !!modelsFilter[it.dataset.filter];
    const chk = it.querySelector('.mf-check');
    if (chk) chk.textContent = on ? '✓' : '';
  });
}
$('modelsFilterBtn') && ($('modelsFilterBtn').onclick = ev => {
  ev.stopPropagation();
  renderModelsFilterMenu();
  $('modelsFilterMenu').classList.toggle('hidden');
});
document.querySelectorAll('#modelsFilterMenu .mf-item[data-filter]').forEach(it => {
  it.onclick = () => {
    modelsFilter[it.dataset.filter] = !modelsFilter[it.dataset.filter];
    saveModelsFilter(); renderModelsFilterMenu(); renderModels();
  };
});
$('modelsResetBtn') && ($('modelsResetBtn').onclick = () => {
  modelsFilter = {hf: true, downloaded: true, group: false};
  hiddenModels.clear();
  saveModelsFilter(); renderModelsFilterMenu(); renderModels();
  toast('Models list reset');
});
$('modelFab') && ($('modelFab').onclick = ev => {
  ev.stopPropagation();
  $('modelFabMenu').classList.toggle('hidden');
});
document.querySelectorAll('#modelFabMenu button').forEach(b => {
  b.onclick = async () => {
    $('modelFabMenu').classList.add('hidden');
    if (b.dataset.fab === 'upload') { $('uploadModelBtn').click(); }
    else if (b.dataset.fab === 'hf') { openHfSheet(); }
    else if (b.dataset.fab === 'recommended') {
      const rec = modelsDataCache && (modelsDataCache.models || []).find(m => m.recommended);
      if (!rec) { toast('No recommended model for this device'); return; }
      if (rec.installed) {
        await fetch('/api/model/select', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file: rec.file})});
        refreshStatus(); loadModels(); toast('Model: ' + rec.name);
      } else startModelDownload(rec, null);
    }
  };
});
document.addEventListener('click', ev => {
  const fm = $('modelFabMenu');
  if (fm && !fm.classList.contains('hidden') && !fm.contains(ev.target) && !($('modelFab') && $('modelFab').contains(ev.target))) fm.classList.add('hidden');
  const mm = $('modelsFilterMenu');
  if (mm && !mm.classList.contains('hidden') && !mm.contains(ev.target) && !($('modelsFilterBtn') && $('modelsFilterBtn').contains(ev.target))) mm.classList.add('hidden');
});

/* ---------------- personal intelligence ---------------- */
function personalSet(id, value) { const el = $(id); if (el) el.value = value || ''; }
function personalMemRow(mem) {
  const row = document.createElement('div'); row.className = 'mem-row';
  const t = document.createElement('div'); t.className = 't';
  t.textContent = mem.text;
  const small = document.createElement('small'); small.textContent = fmtTime(mem.created_at);
  t.appendChild(small);
  const del = document.createElement('button');
  del.className = 'del-btn'; del.type = 'button'; del.innerHTML = ICONS.trash; del.title = 'Forget this';
  del.onclick = async () => {
    await fetch('/api/personal/memories/' + mem.id, {method: 'DELETE'});
    loadPersonal(); refreshStatus();
  };
  row.appendChild(t); row.appendChild(del);
  return row;
}
async function loadPersonal() {
  let p = null;
  try { p = await (await fetch('/api/personal')).json(); } catch (_) {}
  if (!p) return;
  personalSet('pName', p.name); personalSet('sPName', p.name);
  personalSet('pAbout', p.about); personalSet('sPAbout', p.about);
  ['pMemList', 'sPMemList'].forEach(listId => {
    const list = $(listId); if (!list) return;
    list.innerHTML = '';
    if (!p.memories || !p.memories.length) {
      const e = document.createElement('div'); e.className = 'side-empty';
      e.textContent = 'Nothing remembered yet. Add a fact above, or say “remember that …” in chat.';
      list.appendChild(e);
      return;
    }
    p.memories.forEach(mem => list.appendChild(personalMemRow(mem)));
  });
}
async function savePersonal(btn, nameId, aboutId) {
  await fetch('/api/personal/profile', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({name: $(nameId).value.trim(), about: $(aboutId).value.trim()})});
  if (btn) { btn.textContent = '✓ Saved'; setTimeout(() => btn.textContent = 'Save profile', 1400); }
  refreshStatus();
}
async function addMemoryFromInput(inputId) {
  const input = $(inputId); if (!input) return;
  const text = input.value.trim(); if (!text) return;
  await fetch('/api/personal/memories', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({text})});
  input.value = '';
  loadPersonal(); refreshStatus();
}
async function forgetPersonal() {
  if (!(await uiConfirm('Forget your profile and ALL remembered facts?', 'Forget everything', {danger: true}))) return;
  await fetch('/api/personal/clear', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
  loadPersonal(); refreshStatus();
}
$('pSave') && ($('pSave').onclick = () => savePersonal($('pSave'), 'pName', 'pAbout'));
$('sPSave') && ($('sPSave').onclick = () => savePersonal($('sPSave'), 'sPName', 'sPAbout'));
$('pMemAdd') && ($('pMemAdd').onclick = () => addMemoryFromInput('pMemText'));
$('sPMemAdd') && ($('sPMemAdd').onclick = () => addMemoryFromInput('sPMemText'));
$('pMemText') && $('pMemText').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); addMemoryFromInput('pMemText'); } });
$('sPMemText') && $('sPMemText').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); addMemoryFromInput('sPMemText'); } });
$('pForgetAll') && ($('pForgetAll').onclick = forgetPersonal);
$('sPForgetAll') && ($('sPForgetAll').onclick = forgetPersonal);

/* ---------------- settings actions ---------------- */
$('sClearChats').onclick = async () => {
  if (!(await uiConfirm('Delete ALL chat history on this device?', 'Delete all chats', {danger: true}))) return;
  await fetch('/api/chats', {method: 'DELETE'});
  try { localStorage.removeItem('argon_lite_chat'); } catch (_) {}
  currentChatId = null; renderedChatId = null; chatsCache = [];
  showWelcome('New chat — say hello.');
  renderHistory(); refreshStatus();
};
$('sForgetPersonal').onclick = async () => {
  if (!(await uiConfirm('Forget your profile and ALL personal memories?', 'Forget everything', {danger: true}))) return;
  await fetch('/api/personal/clear', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
  loadPersonal(); refreshStatus();
};

/* ---------------- PocketPal-style settings ---------------- */
const storeGet = (k, d) => { try { const v = localStorage.getItem(k); return v == null ? d : v; } catch (_) { return d; } };
const storeSet = (k, v) => { try { localStorage.setItem(k, v); } catch (_) {} };
function autoNavOn() { const el = $('sAutoNav'); return !!(el && el.checked); }
function handsFreeOn() { const el = $('sHandsFree'); return !!(el && el.checked); }
function spokenLang() {
  const sel = $('sSpokenLang');
  const v = sel ? sel.value : 'auto';
  if (v && v !== 'auto') return v;
  const ui = $('sLang');
  return (ui && ui.value === 'ne') ? 'ne-NP' : 'en-US';
}
function hfToken() {
  const use = $('sUseHf'), tok = $('hfToken');
  return (use && use.checked && tok) ? tok.value.trim() : '';
}
function applyServerSettings(s) {
  const ctxEl = $('sCtx');
  if (ctxEl && document.activeElement !== ctxEl) ctxEl.value = s.ctx;
  if ($('sMlock')) $('sMlock').checked = !!s.mlock;
  if ($('sMmap')) $('sMmap').checked = s.mmap !== false;
  if ($('sRepack')) $('sRepack').checked = !!s.repack;
  if ($('sServeApi')) $('sServeApi').checked = !!s.serve_api;
  if ($('sAllowNet')) $('sAllowNet').checked = !!s.allow_network;
  if ($('apiKey')) $('apiKey').placeholder = s.has_api_key ? 'Key set — type to replace' : 'No key set';
  if ($('sApiKeyState')) $('sApiKeyState').textContent = s.has_api_key
    ? 'API key is set — callers must send Authorization: Bearer <key>.'
    : 'No key: any app that can reach the server can use it, except browser pages.';
}
async function saveServerSettings(patch) {
  try {
    const r = await (await fetch('/api/settings', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(patch)})).json();
    if (r.settings) applyServerSettings(r.settings);
    return r;
  } catch (_) { toast('Could not save settings'); return {}; }
}
async function loadServerSettings() {
  try { const s = await (await fetch('/api/status')).json(); if (s.settings) applyServerSettings(s.settings); } catch (_) {}
}
(function initPocketSettings() {
  loadServerSettings();
  const ctxEl = $('sCtx');
  if (ctxEl) ctxEl.addEventListener('change', () => {
    const v = parseInt(ctxEl.value, 10);
    if (!isNaN(v)) saveServerSettings({ctx: v}).then(r => { if (r.settings) toast('Context size saved — model reloads on next message'); });
  });
  const bindSw = (id, fn) => { const el = $(id); if (el) el.onchange = () => fn(el.checked); };
  bindSw('sMlock', v => saveServerSettings({mlock: v}).then(() => toast('Memory settings saved — apply on next model load')));
  bindSw('sMmap', v => saveServerSettings({mmap: v}).then(() => toast('Memory settings saved — apply on next model load')));
  bindSw('sRepack', v => saveServerSettings({repack: v}).then(() => toast('Memory settings saved — apply on next model load')));
  bindSw('sServeApi', v => saveServerSettings({serve_api: v}).then(() => toast(v ? 'Local API server ON — apps can call /v1/chat/completions' : 'Local API server OFF')));
  bindSw('sAllowNet', v => saveServerSettings({allow_network: v}));
  if ($('sReloadModel')) $('sReloadModel').onclick = async () => {
    try { await fetch('/api/model/offload', {method: 'POST'}); } catch (_) {}
    toast('Model unloaded — it reloads on your next message');
  };
  if ($('advToggle')) $('advToggle').onclick = () => {
    const b = $('advBody');
    const open = b.classList.toggle('hidden') === false;
    $('advToggle').classList.toggle('open', open);
    $('advToggle').setAttribute('aria-expanded', String(open));
  };
  const offloadBox = $('sOffload');
  if (offloadBox) { offloadBox.checked = storeGet('saathi_offload', '0') === '1'; offloadBox.onchange = () => storeSet('saathi_offload', offloadBox.checked ? '1' : '0'); }
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && offloadBox && offloadBox.checked) {
      try { fetch('/api/model/offload', {method: 'POST', keepalive: true}); } catch (_) {}
    }
  });
  const autonavBox = $('sAutoNav');
  if (autonavBox) { autonavBox.checked = storeGet('saathi_autonav', '0') === '1'; autonavBox.onchange = () => storeSet('saathi_autonav', autonavBox.checked ? '1' : '0'); }
  const voiceInBox = $('sVoiceIn');
  const applyVoiceIn = () => { if (micBtn) micBtn.style.display = (voiceInBox && !voiceInBox.checked) ? 'none' : ''; };
  if (voiceInBox) { voiceInBox.checked = storeGet('saathi_voicein', '1') === '1'; voiceInBox.onchange = () => { storeSet('saathi_voicein', voiceInBox.checked ? '1' : '0'); applyVoiceIn(); }; applyVoiceIn(); }
  const spokenSel = $('sSpokenLang');
  if (spokenSel) { spokenSel.value = storeGet('saathi_spoken', 'auto'); spokenSel.onchange = () => storeSet('saathi_spoken', spokenSel.value); }
  const langSel = $('sLang');
  if (langSel) { langSel.value = storeGet('saathi_lang', 'en'); langSel.onchange = () => storeSet('saathi_lang', langSel.value); }
  const hfBox = $('sHandsFree');
  if (hfBox) { hfBox.checked = storeGet('saathi_handsfree', '0') === '1'; hfBox.onchange = () => storeSet('saathi_handsfree', hfBox.checked ? '1' : '0'); }
  const hfTok = $('hfToken'), hfUse = $('sUseHf');
  if (hfTok) { hfTok.value = storeGet('saathi_hf_token', ''); hfTok.onchange = () => storeSet('saathi_hf_token', hfTok.value.trim()); }
  if (hfUse) { hfUse.checked = storeGet('saathi_use_hf', '0') === '1'; hfUse.onchange = () => storeSet('saathi_use_hf', hfUse.checked ? '1' : '0'); }
  if ($('sApiPort')) $('sApiPort').value = location.port || '8080';
  if ($('apiKey')) $('apiKey').onchange = () => saveServerSettings({api_key: $('apiKey').value.trim()}).then(r => { if (r.settings) toast('API key saved'); });
  if ($('sExportChats')) $('sExportChats').onclick = async () => {
    try {
      const list = await (await fetch('/api/chats')).json();
      const chats = [];
      for (const c of (list.chats || [])) {
        try { chats.push(await (await fetch('/api/chats/' + c.id)).json()); } catch (_) {}
      }
      const blob = new Blob([JSON.stringify({exported_at: new Date().toISOString(), chats}, null, 2)], {type: 'application/json'});
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'saathi-chats-export.json';
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      toast('Chats exported ✓');
    } catch (_) { toast('Export failed'); }
  };
})();

/* ---------------- pals & generation settings ---------------- */
const PAL_COLORS = ['grey', 'mono', 'sky', 'blue', 'green', 'pink', 'orange', 'wine'];
const TALENT_FALLBACK = {html_preview: false, math: true, datetime: true, web_search: true, read_page: true};
const GEN_FALLBACK = {n_predict: 256, include_thinking: true, temperature: 0.3, top_k: 40, top_p: 0.95, min_p: 0.05, xtc_threshold: 0.1, xtc_probability: 0, typical_p: 1, penalty_last_n: 64, penalty_repeat: 1, penalty_freq: 0, penalty_present: 0, mirostat: 0, seed: -1, jinja: false};
const GEN_SYSTEM_FALLBACK = Object.assign({}, GEN_FALLBACK, {n_predict: 0, temperature: 0.7, jinja: true});
let palsCache = [], globalGen = Object.assign({}, GEN_FALLBACK), systemGen = Object.assign({}, GEN_SYSTEM_FALLBACK);
let activePalId = null;
let thinkOn = true;
try { thinkOn = localStorage.getItem('saathi_think') !== '0'; } catch (_) {}
function paintThinkBtn() { const b = $('thinkBtn'); if (b) b.classList.toggle('think-on', thinkOn); }
function syncThinkFromGen() {
  try { if (localStorage.getItem('saathi_think') == null) thinkOn = globalGen.include_thinking !== false; } catch (_) {}
  paintThinkBtn();
}
try { const v = parseInt(localStorage.getItem('saathi_active_pal') || '', 10); if (v > 0) activePalId = v; } catch (_) {}
function activePal() { return palsCache.find(p => p.id === activePalId) || null; }
function paintAiContent(el, text, who) {
  el.dataset.raw = text || '';
  const pal = activePal();
  const raw = String(text || '');
  const thinkRe = /<think>([\s\S]*?)<\/think>/g;
  if (who === 'ai' && thinkRe.test(raw)) {
    el.innerHTML = '';
    const addT = t => { if (t) { const s = document.createElement('span'); s.innerHTML = linkify(t); el.appendChild(s); } };
    let last = 0, m;
    while ((m = thinkRe.exec(raw))) {
      addT(raw.slice(last, m.index));
      const d = document.createElement('details'); d.className = 'think-box';
      const sm = document.createElement('summary'); sm.textContent = 'Thinking';
      const c = document.createElement('div'); c.textContent = m[1].trim();
      d.appendChild(sm); d.appendChild(c); el.appendChild(d);
      last = m.index + m[0].length;
    }
    addT(raw.slice(last));
    return;
  }
  if (who !== 'ai' || !pal || !pal.talents || !pal.talents.html_preview || !raw.includes('```html')) {
    el.innerHTML = linkify(text); return;
  }
  el.innerHTML = '';
  const re = /```html[^\n]*\n?([\s\S]*?)```/g;
  let last = 0, m;
  const addText = t => { if (t) { const s = document.createElement('span'); s.innerHTML = linkify(t); el.appendChild(s); } };
  while ((m = re.exec(text))) {
    addText(text.slice(last, m.index));
    const f = document.createElement('iframe');
    f.className = 'html-preview'; f.setAttribute('sandbox', ''); f.title = 'HTML preview';
    f.srcdoc = m[1];
    el.appendChild(f);
    last = m.index + m[0].length;
  }
  addText(text.slice(last));
}
function palWelcomeHtml(pal) {
  const chips = shuffledCopy(pal.prompts || []).map(q => '<button class="chip" type="button" data-q="' + escH(q) + '">' + escH(q) + '</button>').join('');
  const head = pal.greeting ? '<h2>' + escH(pal.greeting) + '</h2>' : '<h2>Offline AI chat</h2>';
  return '<div class="welcome"><div class="orb">' + ICONS.sparkles + '</div>' + head
    + '<p>New chat with <b>' + escH(pal.name) + '</b> — Saathi Pal, offline.</p>'
    + (chips ? '<div class="chips">' + chips + '</div>' : '') + '</div>';
}
function updatePalBtn() {
  const btn = $('palBtn'); if (!btn) return;
  const pal = activePal();
  btn.innerHTML = '<span class="pal-chev">' + ICONS.chevD + '</span><span class="pal-dot pal-dot-' + (pal ? pal.color : 'grey') + '"></span>Pal: ' + escH(pal ? pal.name : 'None');
}
function setActivePal(id) {
  activePalId = id || null;
  try {
    if (activePalId) localStorage.setItem('saathi_active_pal', String(activePalId));
    else localStorage.removeItem('saathi_active_pal');
  } catch (_) {}
  updatePalBtn();
  if (!box.querySelector('.msg')) showWelcome();
}
async function loadPals() {
  try {
    const d = await (await fetch('/api/pals')).json();
    palsCache = d.pals || [];
    if (d.global_gen) globalGen = Object.assign({}, GEN_FALLBACK, d.global_gen);
    if (d.system_gen) systemGen = Object.assign({}, GEN_SYSTEM_FALLBACK, d.system_gen);
  } catch (_) {}
  if (activePalId && !palsCache.some(p => p.id === activePalId)) activePalId = null;
  updatePalBtn();
  renderPalsPage();
  syncThinkFromGen();
}
function palRowEl(pal, onPick) {
  const row = document.createElement('div');
  row.className = 'pal-row' + ((!pal && !activePalId) || (pal && pal.id === activePalId) ? ' active' : '');
  const sub = pal ? (pal.greeting || (pal.prompts || [])[0] || 'Custom pal') : 'Disable active pal';
  row.innerHTML = '<span class="pal-dot pal-dot-' + (pal ? pal.color : 'grey') + '"></span>'
    + '<span class="grow"><span>' + escH(pal ? pal.name : 'No Pal') + '</span>'
    + '<span class="sub" style="display:block">' + escH(sub) + '</span></span>'
    + ((!pal && !activePalId) || (pal && pal.id === activePalId) ? '<span>✓</span>' : '');
  row.onclick = () => onPick(pal);
  if (pal) {
    const ed = document.createElement('button');
    ed.type = 'button'; ed.className = 'pal-edit'; ed.textContent = '⚙'; ed.title = 'Edit pal';
    ed.onclick = ev => { ev.stopPropagation(); openEditPal(pal); };
    row.appendChild(ed);
  }
  return row;
}
let pickerTab = 'pals';
function renderPalsSheet() {
  $('pickerTabPals').classList.toggle('seg-on', pickerTab === 'pals');
  $('pickerTabModels').classList.toggle('seg-on', pickerTab === 'models');
  $('palsSheetList').classList.toggle('hidden', pickerTab !== 'pals');
  $('pickerModelsList').classList.toggle('hidden', pickerTab !== 'models');
  if (pickerTab === 'models') { renderPickerModels(); return; }
  const wrap = $('palsSheetList'); if (!wrap) return;
  wrap.innerHTML = '';
  wrap.appendChild(palRowEl(null, () => { setActivePal(null); $('palsSheet').classList.add('hidden'); toast('No pal active'); }));
  palsCache.forEach(pal => wrap.appendChild(palRowEl(pal, () => {
    setActivePal(pal.id); $('palsSheet').classList.add('hidden'); toast('Pal: ' + pal.name);
  })));
}
async function renderPickerModels() {
  const wrap = $('pickerModelsList'); if (!wrap) return;
  wrap.innerHTML = '<div class="side-empty">Loading models…</div>';
  let data = null, st = null;
  try { data = await (await fetch('/api/models')).json(); } catch (_) {}
  try { st = await (await fetch('/api/status')).json(); } catch (_) {}
  const installed = ((data && data.models) || []).filter(m => m.installed);
  wrap.innerHTML = '';
  if (!installed.length) {
    const d = document.createElement('div'); d.className = 'side-empty';
    d.textContent = 'No models downloaded yet.';
    wrap.appendChild(d);
  }
  installed.forEach(m => {
    const sel = st && (st.selected === m.file || st.model_loaded === m.file);
    const row = document.createElement('div');
    row.className = 'pal-row' + (sel ? ' active' : '');
    const sz = m.installed_mb ? ' · ' + Math.round(m.installed_mb) + ' MB' : '';
    row.innerHTML = '<span class="grow"><span>' + escH(m.name) + '</span>'
      + '<span class="sub" style="display:block">' + escH(m.file + sz) + '</span></span>'
      + (sel ? '<span>✓</span>' : '');
    row.onclick = async () => {
      await fetch('/api/model/select', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file: m.file})});
      $('palsSheet').classList.add('hidden');
      refreshStatus(); loadModels();
      toast('Model: ' + m.name);
    };
    wrap.appendChild(row);
  });
  const foot = document.createElement('button');
  foot.type = 'button'; foot.className = 'ghost'; foot.style.width = '100%';
  foot.innerHTML = ICONS.download + ' Download more models <span class="chev">' + ICONS.chevR + '</span>';
  foot.onclick = () => { $('palsSheet').classList.add('hidden'); navigateTo('/models'); };
  wrap.appendChild(foot);
}
$('pickerTabPals') && ($('pickerTabPals').onclick = () => { pickerTab = 'pals'; renderPalsSheet(); });
$('pickerTabModels') && ($('pickerTabModels').onclick = () => { pickerTab = 'models'; renderPalsSheet(); });
function renderPalsPage() {
  const wrap = $('palsPageList'); if (!wrap) return;
  wrap.innerHTML = '';
  wrap.appendChild(palRowEl(null, () => setActivePal(null)));
  palsCache.forEach(pal => wrap.appendChild(palRowEl(pal, () => setActivePal(pal.id))));
  if (!palsCache.length) {
    const d = document.createElement('div'); d.className = 'side-empty';
    d.textContent = 'No pals yet — create one below.';
    wrap.appendChild(d);
  }
}
function openPalsSheet(tab) { pickerTab = tab || 'pals'; renderPalsSheet(); $('palsSheet').classList.remove('hidden'); }
$('palBtn') && ($('palBtn').onclick = () => openPalsSheet('pals'));
$('palsSheetClose') && ($('palsSheetClose').onclick = () => $('palsSheet').classList.add('hidden'));
$('palsNewPageBtn') && ($('palsNewPageBtn').onclick = () => openEditPal(null));
$('sGoPals') && ($('sGoPals').onclick = () => navigateTo('/pals'));
$('sGoGen') && ($('sGoGen').onclick = () => openGenSheet({mode: 'global'}));

/* ---------------- edit pal sheet ---------------- */
let editingPalId = null, palDraft = null;
function renderEpPrompts() {
  const wrap = $('epPrompts'); wrap.innerHTML = '';
  (palDraft.prompts || []).forEach((q, i) => {
    const row = document.createElement('div'); row.className = 'ep-prompt-row';
    const inp = document.createElement('input');
    inp.className = 'text-input'; inp.value = q; inp.placeholder = 'Suggested prompt…' + (i + 1);
    inp.oninput = () => { palDraft.prompts[i] = inp.value; };
    const rm = document.createElement('button');
    rm.type = 'button'; rm.className = 'ghost'; rm.innerHTML = ICONS.x; rm.title = 'Remove prompt';
    rm.onclick = () => { palDraft.prompts.splice(i, 1); renderEpPrompts(); };
    row.appendChild(inp); row.appendChild(rm); wrap.appendChild(row);
  });
}
function renderEpColors() {
  const wrap = $('epColors'); wrap.innerHTML = '';
  PAL_COLORS.forEach(c => {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'pal-swatch pal-dot-' + c + (palDraft.color === c ? ' sel' : '');
    b.title = c; b.dataset.color = c;
    b.onclick = () => { palDraft.color = c; renderEpColors(); };
    wrap.appendChild(b);
  });
}
function collectPalDraft() {
  palDraft.name = $('epName').value.trim();
  palDraft.system_prompt = $('epSystem').value;
  palDraft.greeting = $('epGreeting').value;
  palDraft.talents = {
    html_preview: $('epTalHtml').checked, math: $('epTalMath').checked,
    datetime: $('epTalDate').checked, web_search: $('epTalWeb').checked,
    read_page: $('epTalRead').checked,
  };
  return palDraft;
}
/* ---------------- pal knowledge files ---------------- */
async function loadEpDocs() {
  const wrap = $('epDocs'); if (!wrap) return;
  wrap.innerHTML = '';
  if (!editingPalId) {
    const d = document.createElement('div'); d.className = 'muted';
    d.textContent = 'Save the pal first — then reopen it here to attach knowledge files.';
    wrap.appendChild(d);
    return;
  }
  try {
    const r = await (await fetch('/api/pals/' + editingPalId + '/docs')).json();
    if (r.error) {
      const d = document.createElement('div'); d.className = 'muted'; d.textContent = r.error;
      wrap.appendChild(d); return;
    }
    if (!r.docs || !r.docs.length) {
      const d = document.createElement('div'); d.className = 'muted';
      d.textContent = 'No knowledge files yet.';
      wrap.appendChild(d); return;
    }
    r.docs.forEach(doc => {
      const row = document.createElement('div'); row.className = 'doc-row';
      const mid = document.createElement('div'); mid.className = 'grow';
      const nm = document.createElement('div'); nm.textContent = doc.name;
      const sub = document.createElement('div'); sub.className = 'muted';
      sub.textContent = Math.round((doc.chars || 0) / 1000) + 'k characters · '
        + (doc.chunks || 0) + ' excerpts';
      mid.appendChild(nm); mid.appendChild(sub);
      const del = document.createElement('button');
      del.type = 'button'; del.className = 'ghost icon-btn';
      del.innerHTML = ICONS.trash; del.title = 'Remove file';
      del.onclick = async () => {
        if (!(await uiConfirm('Remove "' + doc.name + '" from this pal\u2019s knowledge?', 'Remove file', {danger: true}))) return;
        await fetch('/api/pals/' + editingPalId + '/docs/' + doc.id, {method: 'DELETE'});
        loadEpDocs();
        toast('File removed');
      };
      row.appendChild(mid); row.appendChild(del);
      wrap.appendChild(row);
    });
  } catch (_) { wrap.innerHTML = '<div class="muted">Could not load knowledge files.</div>'; }
}
if ($('epDocAdd')) $('epDocAdd').onclick = () => { if ($('epDocInput')) $('epDocInput').click(); };
if ($('epDocInput')) $('epDocInput').onchange = async () => {
  const inp = $('epDocInput');
  const f = inp.files && inp.files[0];
  inp.value = '';
  if (!f || !editingPalId) return;
  if (f.size > 2500000) { toast('File too large — about 2.5 MB max'); return; }
  try {
    const buf = new Uint8Array(await f.arrayBuffer());
    let bin = '';
    for (let i = 0; i < buf.length; i += 0x8000) {
      bin += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
    }
    const r = await (await fetch('/api/pals/' + editingPalId + '/docs', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({name: f.name, filename: f.name, file_b64: btoa(bin)})})).json();
    if (r.error) { toast('⚠ ' + r.error); return; }
    loadEpDocs();
    toast('Knowledge file added ✓');
  } catch (_) { toast('Could not add that file'); }
};
function openEditPal(pal) {
  editingPalId = pal ? pal.id : null;
  palDraft = pal ? JSON.parse(JSON.stringify(pal))
    : {name: '', system_prompt: '', greeting: '', prompts: [], color: 'grey',
       talents: Object.assign({}, TALENT_FALLBACK), gen: null};
  $('epTitle').textContent = pal ? 'Edit Pal' : 'New Pal';
  $('epName').value = palDraft.name || '';
  $('epSystem').value = palDraft.system_prompt || '';
  $('epGreeting').value = palDraft.greeting || '';
  $('epTalHtml').checked = !!palDraft.talents.html_preview;
  $('epTalMath').checked = palDraft.talents.math !== false;
  $('epTalDate').checked = palDraft.talents.datetime !== false;
  $('epTalWeb').checked = palDraft.talents.web_search !== false;
  $('epTalRead').checked = palDraft.talents.read_page !== false;
  $('epDelete').classList.toggle('hidden', !pal);
  $('epGenHint').textContent = palDraft.gen ? 'Custom generation settings' : 'Inherits global generation settings';
  renderEpPrompts(); renderEpColors();
  loadEpDocs();
  $('editPalSheet').classList.remove('hidden');
}
$('epAddPrompt') && ($('epAddPrompt').onclick = () => { palDraft.prompts.push(''); renderEpPrompts(); const ins = $('epPrompts').querySelectorAll('input'); if (ins.length) ins[ins.length - 1].focus(); });
$('epClose') && ($('epClose').onclick = () => $('editPalSheet').classList.add('hidden'));
$('epCancel') && ($('epCancel').onclick = () => $('editPalSheet').classList.add('hidden'));
$('epSave') && ($('epSave').onclick = async () => {
  const d = collectPalDraft();
  if (!d.name) { toast('Pal needs a name'); return; }
  try {
    const url = editingPalId ? '/api/pals/' + editingPalId : '/api/pals';
    const r = await (await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(d)})).json();
    if (!r.pal) { toast('⚠ ' + (r.error || 'save failed')); return; }
    $('editPalSheet').classList.add('hidden');
    await loadPals();
    toast('Pal saved ✓');
  } catch (_) { toast('Could not save pal'); }
});
$('epDelete') && ($('epDelete').onclick = async () => {
  if (!editingPalId || !(await uiConfirm('Delete this pal?', 'Delete pal', {danger: true}))) return;
  try {
    await fetch('/api/pals/' + editingPalId, {method: 'DELETE'});
    if (activePalId === editingPalId) setActivePal(null);
    $('editPalSheet').classList.add('hidden');
    await loadPals();
    toast('Pal deleted');
  } catch (_) { toast('Could not delete pal'); }
});
$('epGenBtn') && ($('epGenBtn').onclick = () => {
  collectPalDraft();
  openGenSheet({mode: 'pal', name: palDraft.name || 'Pal', initial: palDraft.gen,
    onSave: g => {
      palDraft.gen = g;
      $('epGenHint').textContent = g ? 'Custom generation settings' : 'Inherits global generation settings';
    }});
});

/* ---------------- generation settings sheet ---------------- */
const GEN_FIELDS = [
  {key: 'temperature', cap: 'TEMPERATURE', desc: 'Control creativity vs predictability. Higher values make responses more creative but less focused', min: 0, max: 2, step: 0.05},
  {key: 'top_k', cap: 'TOP K', desc: 'Control creativity by limiting word choices to the K most likely options. Lower values make responses more focused', min: 0, max: 100, step: 1},
  {key: 'top_p', cap: 'TOP P', desc: 'Balance creativity and coherence. Higher values (near 1.0) allow more creative but potentially less focused responses', min: 0, max: 1, step: 0.01},
  {key: 'min_p', cap: 'MIN P', desc: 'The minimum probability for a token to be considered. Filter out unlikely words to reduce nonsensical or out-of-context responses', min: 0, max: 1, step: 0.01},
  {key: 'xtc_threshold', cap: 'XTC THRESHOLD', desc: 'Set a minimum probability threshold for tokens to be removed via XTC sampler. (> 0.5 disables XTC)', min: 0, max: 1, step: 0.01},
  {key: 'xtc_probability', cap: 'XTC PROBABILITY', desc: 'Set the chance for token removal via XTC sampler. 0 is disabled', min: 0, max: 1, step: 0.01},
  {key: 'typical_p', cap: 'TYPICAL P', desc: 'Enable locally typical sampling with parameter p. 1.0 is disabled', min: 0, max: 1, step: 0.01},
  {key: 'penalty_last_n', cap: 'PENALTY LAST N', desc: 'How far back to check for repetition. Larger values help prevent long-term repetition', min: 0, max: 512, step: 1},
  {key: 'penalty_repeat', cap: 'PENALTY REPEAT', desc: 'Discourage word repetition. Higher values make responses use more diverse language', min: 0, max: 2, step: 0.05},
  {key: 'penalty_freq', cap: 'PENALTY FREQ', desc: 'Penalize overused words. Higher values encourage using a broader vocabulary', min: -2, max: 2, step: 0.05},
  {key: 'penalty_present', cap: 'PENALTY PRESENT', desc: 'Reduce repetition of themes and ideas. Higher values encourage more diverse content', min: -2, max: 2, step: 0.05},
];
let genCtx = null, genPalCtx = null, genCleared = false;
function buildGenFields() {
  const wrap = $('genFields'); if (!wrap || wrap.childNodes.length) return;
  GEN_FIELDS.forEach(f => {
    const cap = document.createElement('div'); cap.className = 'gen-cap'; cap.textContent = f.cap;
    const desc = document.createElement('div'); desc.className = 'muted'; desc.textContent = f.desc;
    const row = document.createElement('div'); row.className = 'gen-slider-row';
    const range = document.createElement('input');
    range.type = 'range'; range.min = f.min; range.max = f.max; range.step = f.step; range.id = 'gf_' + f.key;
    const num = document.createElement('input');
    num.className = 'text-input gen-num'; num.id = 'gn_' + f.key; num.setAttribute('inputmode', 'decimal');
    range.oninput = () => { num.value = range.value; genCleared = false; };
    num.onchange = () => {
      let v = parseFloat(num.value);
      if (isNaN(v)) v = parseFloat(range.value) || 0;
      v = Math.max(f.min, Math.min(f.max, v));
      range.value = v; num.value = v; genCleared = false;
    };
    row.appendChild(range); row.appendChild(num);
    wrap.appendChild(cap); wrap.appendChild(desc); wrap.appendChild(row);
  });
}
function fillGenSheet(g) {
  buildGenFields();
  const custom = (g.n_predict || 0) > 0;
  $('genNpUnlim').classList.toggle('seg-on', !custom);
  $('genNpCustom').classList.toggle('seg-on', custom);
  $('genNpNumWrap').classList.toggle('hidden', !custom);
  if (custom) $('genNpNum').value = g.n_predict;
  $('genThink').checked = g.include_thinking !== false;
  GEN_FIELDS.forEach(f => {
    const r = $('gf_' + f.key), n = $('gn_' + f.key);
    if (r && n) { r.value = g[f.key]; n.value = g[f.key]; }
  });
  document.querySelectorAll('#genMiroSeg button').forEach(b =>
    b.classList.toggle('seg-on', parseInt(b.dataset.v, 10) === (g.mirostat || 0)));
  $('genSeed').value = g.seed != null ? g.seed : -1;
  $('genJinja').checked = !!g.jinja;
}
function readGenSheet() {
  const g = {n_predict: 0, include_thinking: $('genThink').checked, seed: -1, mirostat: 0, jinja: $('genJinja').checked};
  if ($('genNpCustom').classList.contains('seg-on')) {
    const v = parseInt($('genNpNum').value, 10);
    g.n_predict = isNaN(v) ? 256 : Math.max(1, Math.min(8192, v));
  }
  GEN_FIELDS.forEach(f => {
    const n = $('gn_' + f.key);
    let v = n ? parseFloat(n.value) : NaN;
    if (isNaN(v)) v = GEN_FALLBACK[f.key];
    g[f.key] = f.step >= 1 ? Math.round(v) : v;
  });
  const segOn = document.querySelector('#genMiroSeg button.seg-on');
  g.mirostat = segOn ? parseInt(segOn.dataset.v, 10) : 0;
  const seed = parseInt($('genSeed').value, 10);
  g.seed = isNaN(seed) ? -1 : seed;
  return g;
}
async function saveGlobalGen(g) {
  const r = await saveServerSettings({gen: g});
  if (r && r.settings && r.settings.gen) globalGen = Object.assign({}, GEN_FALLBACK, r.settings.gen);
  return r;
}
function openGenSheet(ctx) {
  genCtx = ctx; genCleared = false;
  $('genResetMenu').classList.add('hidden');
  if (ctx.mode === 'pal') {
    genPalCtx = ctx;
    $('genTitle').textContent = 'Generation Settings - ' + ctx.name;
    const inherited = !ctx.initial;
    $('genBanner').classList.toggle('hidden', !inherited);
    if (inherited) $('genBannerText').textContent = 'Inherited settings for ' + ctx.name;
    $('genResetClear').classList.remove('hidden');
    fillGenSheet(ctx.initial ? Object.assign({}, globalGen, ctx.initial) : Object.assign({}, globalGen));
  } else {
    $('genTitle').textContent = 'Generation Settings';
    $('genBanner').classList.add('hidden');
    $('genResetClear').classList.add('hidden');
    fillGenSheet(Object.assign({}, globalGen));
  }
  $('genSheet').classList.remove('hidden');
}
$('genBanner') && ($('genBanner').onclick = () => {
  openGenSheet({mode: 'global', fromBanner: true,
    onSave: async g => { await saveGlobalGen(g); toast('Global generation settings saved'); if (genPalCtx) openGenSheet(genPalCtx); }});
});
$('genNpUnlim') && ($('genNpUnlim').onclick = () => { $('genNpUnlim').classList.add('seg-on'); $('genNpCustom').classList.remove('seg-on'); $('genNpNumWrap').classList.add('hidden'); genCleared = false; });
$('genNpCustom') && ($('genNpCustom').onclick = () => { $('genNpCustom').classList.add('seg-on'); $('genNpUnlim').classList.remove('seg-on'); $('genNpNumWrap').classList.remove('hidden'); if (!$('genNpNum').value) $('genNpNum').value = 256; genCleared = false; });
document.querySelectorAll('#genMiroSeg button').forEach(b => {
  b.onclick = () => {
    document.querySelectorAll('#genMiroSeg button').forEach(x => x.classList.remove('seg-on'));
    b.classList.add('seg-on'); genCleared = false;
  };
});
$('genResetBtn') && ($('genResetBtn').onclick = () => $('genResetMenu').classList.toggle('hidden'));
document.querySelectorAll('#genResetMenu button').forEach(b => {
  b.onclick = () => {
    $('genResetMenu').classList.add('hidden');
    if (b.dataset.act === 'global') { fillGenSheet(Object.assign({}, globalGen)); genCleared = false; }
    else if (b.dataset.act === 'system') { fillGenSheet(Object.assign({}, systemGen)); genCleared = false; }
    else if (b.dataset.act === 'clear') { fillGenSheet(Object.assign({}, globalGen)); genCleared = true; }
  };
});
$('genClose') && ($('genClose').onclick = () => $('genSheet').classList.add('hidden'));
$('genSave') && ($('genSave').onclick = async () => {
  const g = readGenSheet();
  const ctx = genCtx || {mode: 'global'};
  $('genSheet').classList.add('hidden');
  if (ctx.mode === 'pal') {
    if (ctx.onSave) await ctx.onSave(genCleared ? null : g);
  } else if (ctx.onSave) {
    await ctx.onSave(g);
  } else {
    await saveGlobalGen(g);
    toast('Global generation settings saved');
  }
});
['palsSheet', 'editPalSheet', 'genSheet', 'legalSheet', 'modelInfoSheet'].forEach(id => {
  const el = $(id);
  if (el) el.addEventListener('click', e => { if (e.target === el) el.classList.add('hidden'); });
});
loadPals();

/* ---------------- PocketPal chat header & composer ---------------- */
function downloadJSON(obj, filename) {
  const blob = new Blob([JSON.stringify(obj, null, 2)], {type: 'application/json'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}
async function exportAllChats() {
  try {
    const list = await (await fetch('/api/chats')).json();
    const chats = [];
    for (const c of (list.chats || [])) {
      try { chats.push(await (await fetch('/api/chats/' + c.id)).json()); } catch (_) {}
    }
    downloadJSON({exported_at: new Date().toISOString(), chats}, 'saathi-chats-export.json');
    toast('Chats exported ✓');
  } catch (_) { toast('Export failed'); }
}
function currentChatEntry() { return chatsCache.find(c => c.id === currentChatId) || null; }
let modelNameByFile = {};
async function fillModelNames() {
  try {
    const d = await (await fetch('/api/models')).json();
    (d.models || []).forEach(m => { modelNameByFile[m.file] = m.name; });
    refreshStatus();
  } catch (_) {}
}
fillModelNames();
function paintSendBtn() { if (!sending) sendBtn.innerHTML = input.value.trim() ? ICONS.send : ICONS.arrowUp; }
function openChatHeaderMenu(anchor) {
  const m = $('chatMenu'); if (!m || !anchor) return;
  const place = () => {
    m.classList.remove('hidden');
    const rect = anchor.getBoundingClientRect();
    const mw = m.offsetWidth, mh = m.offsetHeight;
    let left = Math.max(8, Math.min(rect.right - mw, innerWidth - mw - 8));
    let top = rect.bottom + 6;
    if (top + mh > innerHeight - 8) top = Math.max(8, rect.top - mh - 6);
    m.style.left = left + 'px'; m.style.top = top + 'px';
  };
  const item = (label, fn, danger) => {
    const b = document.createElement('button'); b.type = 'button'; b.innerHTML = label;
    if (danger) b.className = 'danger';
    b.onclick = ev => { ev.stopPropagation(); fn(); };
    m.appendChild(b);
    return b;
  };
  const sep = () => { const d = document.createElement('div'); d.className = 'mf-sep'; m.appendChild(d); };
  const showMain = () => {
    m.innerHTML = '';
    item(ICONS.gear + 'Generation settings', async () => {
      closeChatMenu();
      const pal = activePal();
      if (pal) {
        openGenSheet({mode: 'pal', name: pal.name, initial: pal.gen,
          onSave: async g => {
            await fetch('/api/pals/' + pal.id, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({gen: g})});
            await loadPals();
            toast('Generation settings saved for ' + pal.name);
          }});
      } else openGenSheet({mode: 'global'});
    });
    item(ICONS.box + 'Model <span class="chev">' + ICONS.chevR + '</span>', showModelsSub);
    sep();
    item(ICONS.copy + 'Duplicate chat history', async () => {
      if (!currentChatId) { toast('No chat yet — send a message first'); closeChatMenu(); return; }
      const r = await (await fetch('/api/chats/' + currentChatId + '/duplicate', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'})).json();
      closeChatMenu();
      if (r.chat && r.chat.id) { await loadHistoryList(); navigateTo('/chat/' + r.chat.id); toast('Chat duplicated'); }
      else toast('Duplicate failed: ' + (r.error || 'unknown error'));
    });
    item(ICONS.pencil + 'Rename', async () => {
      closeChatMenu();
      const entry = currentChatEntry();
      if (!currentChatId || !entry) { toast('No chat yet — send a message first'); return; }
      const t = await uiPrompt('Rename chat', entry.title || '');
      if (t == null) return;
      const title = t.trim();
      if (!title) return;
      const r = await (await fetch('/api/chats/' + currentChatId + '/meta', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({title})})).json();
      if (r.chat) { Object.assign(entry, r.chat); renderHistory(); toast('Renamed ✓'); }
    });
    item(ICONS.trash + 'Delete', async () => {
      closeChatMenu();
      if (!currentChatId) { toast('No chat yet'); return; }
      if (!(await uiConfirm('Delete this chat?', 'Delete chat', {danger: true}))) return;
      await fetch('/api/chats/' + currentChatId, {method: 'DELETE'});
      await loadHistoryList();
      newChat();
      toast('Chat deleted');
    }, true);
    item(ICONS.upload + 'Export/Import <span class="chev">' + ICONS.chevR + '</span>', showExportSub);
    place();
  };
  const showModelsSub = async () => {
    m.innerHTML = '';
    item(ICONS.chevL + 'Back', showMain);
    sep();
    let data = null, st = null;
    try { data = await (await fetch('/api/models')).json(); } catch (_) {}
    try { st = await (await fetch('/api/status')).json(); } catch (_) {}
    const installed = ((data && data.models) || []).filter(x => x.installed);
    if (!installed.length) item('No models downloaded', () => { closeChatMenu(); navigateTo('/models'); });
    installed.forEach(x => {
      const sel = st && (st.selected === x.file || st.model_loaded === x.file);
      item((sel ? '✓ ' : '') + x.name, async () => {
        await fetch('/api/model/select', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file: x.file})});
        closeChatMenu();
        refreshStatus(); loadModels();
        toast('Model: ' + x.name);
      });
    });
    sep();
    item('Open Models page <span class="chev">' + ICONS.chevR + '</span>', () => { closeChatMenu(); navigateTo('/models'); });
    place();
  };
  const showExportSub = () => {
    m.innerHTML = '';
    item(ICONS.chevL + 'Back', showMain);
    sep();
    item('Export this chat', async () => {
      if (!currentChatId) { toast('No chat yet — send a message first'); closeChatMenu(); return; }
      let chat = null;
      try { chat = await (await fetch('/api/chats/' + currentChatId)).json(); } catch (_) {}
      closeChatMenu();
      if (!chat) { toast('Could not load chat'); return; }
      const name = ((chat.title || 'saathi-chat').replace(/[^\w\- ]+/g, '').trim() || 'saathi-chat') + '.json';
      downloadJSON(chat, name);
      toast('Chat exported ✓');
    });
    item('Export all chats', async () => { closeChatMenu(); await exportAllChats(); });
    item('Import chats…', () => { closeChatMenu(); const f = $('importFileInput'); if (f) f.click(); });
    place();
  };
  showMain();
}
$('chatHeadMenuBtn') && ($('chatHeadMenuBtn').onclick = ev => {
  ev.stopPropagation();
  const m = $('chatMenu');
  if (m && !m.classList.contains('hidden')) closeChatMenu();
  else openChatHeaderMenu($('chatHeadMenuBtn'));
});
$('headerNewBtn') && ($('headerNewBtn').onclick = () => newChat());
$('importFileInput') && ($('importFileInput').onchange = async ev => {
  const f = ev.target.files && ev.target.files[0];
  ev.target.value = '';
  if (!f) return;
  try {
    const parsed = JSON.parse(await f.text());
    const payload = (parsed && parsed.chats) ? parsed
      : (parsed && parsed.messages) ? {chats: [parsed]} : parsed;
    const r = await (await fetch('/api/chats/import', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)})).json();
    if (r.imported) { await loadHistoryList(); toast('Imported ' + r.imported + ' chat(s) ✓'); }
    else toast('Import failed: ' + (r.error || 'unknown error'));
  } catch (_) { toast('That file is not a Saathi Pal chat export'); }
});
$('thinkBtn') && ($('thinkBtn').onclick = () => {
  thinkOn = !thinkOn;
  try { localStorage.setItem('saathi_think', thinkOn ? '1' : '0'); } catch (_) {}
  paintThinkBtn();
  toast(thinkOn ? 'Think on — reasoning included' : 'Think off — reasoning stripped');
});
paintThinkBtn();
$('attachBtn') && ($('attachBtn').onclick = () => openPalsSheet('models'));
function syncVoiceBtn() {
  const cb = $('sHandsFree'), b = $('voiceBtn');
  if (cb && b) b.classList.toggle('on', cb.checked);
}
$('voiceBtn') && ($('voiceBtn').onclick = () => {
  const cb = $('sHandsFree');
  if (!cb) return;
  cb.checked = !cb.checked;
  if (cb.onchange) cb.onchange();
  syncVoiceBtn();
  toast(cb.checked ? 'Hands-free voice on' : 'Hands-free voice off');
});
const hfSettingsBox = $('sHandsFree');
if (hfSettingsBox) hfSettingsBox.addEventListener('change', syncVoiceBtn);
syncVoiceBtn();

/* ---------------- app info legal sheets ---------------- */
const LEGAL_TEXTS = {
  privacy: {title: 'Privacy Policy', body:
    'Saathi Pal runs entirely on this device. There are no accounts, no analytics and no cloud servers.\n\n'
    + 'Your chats, pals, memories and settings are stored only in the local database and browser storage on this device.\n\n'
    + 'Things that contact the internet — only when you use them:\n'
    + '• Downloading a model from Hugging Face\n'
    + '• Web search / read-page talents, which open or fetch the page you asked for\n\n'
    + 'Your Hugging Face token (optional, for gated models) never leaves this device except to Hugging Face itself when you download.'},
  terms: {title: 'Terms of Service', body:
    'Saathi Pal is provided for personal use, as-is, without warranty of any kind.\n\n'
    + 'Model weights are downloaded under their own licenses (for example Apache-2.0, the Gemma Terms, or Liquid\'s license — see each model\'s Hugging Face card). Please follow those terms.\n\n'
    + 'AI outputs can be wrong. You are responsible for anything you do with them.'},
  notices: {title: 'Open-source notices', body:
    'Built on open-source work:\n'
    + '• llama.cpp (llama-server) — MIT License\n'
    + '• Python standard library only (server)\n'
    + '• Offline knowledge pack adapted from the Buddy project (github.com/loginsilent1/buddy)\n'
    + '• Model weights under their own licenses — see each model\'s Hugging Face card\n\n'
    + 'Everything runs locally on your device; no data leaves it unless you use a web feature.'},
};
function openLegal(kind) {
  const t = LEGAL_TEXTS[kind]; if (!t) return;
  $('legalTitle').textContent = t.title;
  $('legalBody').textContent = t.body;
  $('legalSheet').classList.remove('hidden');
}
$('infoPrivacy') && ($('infoPrivacy').onclick = () => openLegal('privacy'));
$('infoTerms') && ($('infoTerms').onclick = () => openLegal('terms'));
$('infoNotices') && ($('infoNotices').onclick = () => openLegal('notices'));
$('legalClose') && ($('legalClose').onclick = () => $('legalSheet').classList.add('hidden'));

/* ---------------- floating dialogs (replace alert/confirm/prompt) ---------------- */
let uiDialogResolve = null, uiDialogMode = 'confirm';
function uiDialogOpen(opts) {
  if (uiDialogResolve) { const r = uiDialogResolve; uiDialogResolve = null; r(false); }
  return new Promise(resolve => {
    uiDialogResolve = resolve;
    uiDialogMode = opts.input ? 'prompt' : (opts.okOnly ? 'alert' : 'confirm');
    $('uiDialogTitle').textContent = opts.title || 'Saathi Pal';
    $('uiDialogMsg').textContent = opts.message || '';
    const inp = $('uiDialogInput');
    inp.classList.toggle('hidden', !opts.input);
    inp.value = opts.initial || '';
    inp.maxLength = 120;
    const yes = $('uiDialogYes'), no = $('uiDialogNo');
    yes.textContent = opts.yesLabel || 'Yes';
    no.textContent = opts.noLabel || 'No';
    no.classList.toggle('hidden', !!opts.okOnly);
    yes.classList.toggle('danger', !!opts.danger);
    $('uiDialog').classList.remove('hidden');
    setTimeout(() => { if (opts.input) { inp.focus(); inp.select(); } else if (!opts.okOnly) no.focus(); else yes.focus(); }, 40);
  });
}
function uiDialogClose(result) {
  const mode = uiDialogMode;
  const value = $('uiDialogInput') ? $('uiDialogInput').value : '';
  $('uiDialog').classList.add('hidden');
  const r = uiDialogResolve; uiDialogResolve = null;
  if (!r) return;
  if (mode === 'prompt') r(result ? value : null);
  else if (mode === 'alert') r(undefined);
  else r(!!result);
}
function uiConfirm(message, title, opts) {
  return uiDialogOpen({title: title || 'Are you sure?', message, danger: !!(opts && opts.danger)});
}
function uiAlert(message, title) {
  return uiDialogOpen({title: title || 'Saathi Pal', message, okOnly: true, yesLabel: 'OK'});
}
function uiPrompt(title, initial) {
  return uiDialogOpen({title: title || 'Saathi Pal', message: '', input: true, initial: initial || '', yesLabel: 'Save', noLabel: 'Cancel'});
}
$('uiDialogYes') && ($('uiDialogYes').onclick = () => uiDialogClose(true));
$('uiDialogNo') && ($('uiDialogNo').onclick = () => uiDialogClose(false));
$('uiDialog') && $('uiDialog').addEventListener('click', e => { if (e.target === $('uiDialog')) uiDialogClose(false); });
document.addEventListener('keydown', e => {
  if (!$('uiDialog') || $('uiDialog').classList.contains('hidden')) return;
  if (e.key === 'Escape') { e.preventDefault(); uiDialogClose(false); }
  else if (e.key === 'Enter' && e.target === $('uiDialogInput')) { e.preventDefault(); uiDialogClose(true); }
});

/* ---------------- Saathi Pal Plus ---------------- */
let plusAmount = null;
async function refreshPlus() {
  const hfSub = $('plusHandsSub');
  if (hfSub) {
    const on = storeGet('saathi_handsfree', '0') === '1';
    hfSub.textContent = on ? 'On — replies are spoken aloud' : 'Off — turn on in Settings or tap the voice button in chat';
  }
  try {
    const s = await (await fetch('/api/status')).json();
    const apiSub = $('plusApiSub');
    if (apiSub && s && s.settings) {
      apiSub.textContent = s.settings.serve_api ? 'On — serving /v1/chat/completions' : 'Off — turn on in Settings';
    }
  } catch (_) {}
}
document.querySelectorAll('#plusAmounts .plus-amt').forEach(b => {
  b.onclick = () => {
    document.querySelectorAll('#plusAmounts .plus-amt').forEach(x => x.classList.remove('sel'));
    b.classList.add('sel');
    plusAmount = b.dataset.amt;
    const cta = $('plusCta');
    cta.disabled = false;
    cta.classList.add('ready');
    cta.textContent = 'Get Plus · ' + plusAmount;
  };
});
$('plusCta') && ($('plusCta').onclick = async () => {
  if (!plusAmount) return;
  const ok = await uiDialogOpen({
    title: 'Saathi Pal Plus',
    message: 'Saathi Pal is free and open source — Hands-free voice and the Local API server are already unlocked in your app, no payment needed.\n\nIf you enjoy it, supporting the project on GitHub is the best way to keep it free.',
    yesLabel: 'Star on GitHub', noLabel: 'Close',
  });
  if (ok) window.open('https://github.com/loginsilent1/argon-omega', '_blank');
});
$('plusRestore') && ($('plusRestore').onclick = () => uiAlert(
  'Nothing to restore — every Saathi Pal feature is already unlocked. Hands-free voice and the Local API server are included free.', 'Saathi Pal Plus'));
$('plusClose') && ($('plusClose').onclick = () => navigateTo('/chat'));
$('plusRowVoice') && ($('plusRowVoice').onclick = () => navigateTo('/settings'));
$('plusRowApi') && ($('plusRowApi').onclick = () => navigateTo('/settings'));

/* ---------------- app info & benchmark ---------------- */
$('infoVer') && ($('infoVer').onclick = () => {
  const t = 'Saathi Pal v1.0.0 (lite)';
  if (navigator.clipboard) navigator.clipboard.writeText(t).then(toast('Copied version'));
  else toast(t);
});
$('infoTour') && ($('infoTour').onclick = () => newChat());
$('sGoInfo') && ($('sGoInfo').onclick = () => navigateTo('/info'));
$('sGoBenchmark') && ($('sGoBenchmark').onclick = () => navigateTo('/benchmark'));

const BENCH_PROMPT = 'Write a short paragraph about the Himalayas.';
function escH(t) {
  return String(t == null ? '' : t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}
function benchFmt(ms) {
  if (!ms) return '–';
  const s = Math.round(ms) / 1000;
  if (s < 60) return s.toFixed(1) + 's';
  return Math.floor(s / 60) + 'm ' + Math.floor(s % 60) + 's';
}
/* ---------------- benchmark (PocketPal-style) ---------------- */
let benchRamTotalMb = null, benchModelSizes = {};
function benchReadList() {
  try { return JSON.parse(localStorage.getItem('saathi_bench') || '[]'); } catch (_) { return []; }
}
function benchSaveList(list) {
  try { localStorage.setItem('saathi_bench', JSON.stringify(list.slice(0, 10))); } catch (_) {}
}
function paintBenchResults() {
  const wrap = $('bResults'); if (!wrap) return;
  const list = benchReadList();
  wrap.innerHTML = '';
  if (!list.length) { wrap.innerHTML = '<div class="side-empty">No results yet.</div>'; return; }
  list.forEach((r, idx) => {
    const card = document.createElement('div'); card.className = 'bench-card';
    const head = document.createElement('div'); head.className = 'bench-head';
    const title = document.createElement('b'); title.textContent = r.system || 'Model';
    const del = document.createElement('button');
    del.type = 'button'; del.className = 'mc-ico danger'; del.innerHTML = ICONS.trash; del.title = 'Delete result';
    del.onclick = () => {
      const l = benchReadList();
      l.splice(idx, 1);
      benchSaveList(l);
      paintBenchResults();
    };
    head.appendChild(title); head.appendChild(del);
    card.appendChild(head);
    const sub = document.createElement('div'); sub.className = 'muted';
    const subParts = [];
    if (r.sizeMb) subParts.push(fmtSizeMb(r.sizeMb));
    if (r.model) subParts.push(r.model);
    if (!r.loaded) subParts.push('⚠ instant mode (no model)');
    sub.textContent = subParts.join(' • ');
    card.appendChild(sub);
    const sec1 = document.createElement('div'); sec1.className = 'bench-sec';
    const s1t = document.createElement('div'); s1t.className = 'bsec-title'; s1t.textContent = 'Benchmark Config';
    const s1v = document.createElement('div');
    s1v.textContent = 'PP: ' + (r.ppTokens || 512) + ' • TG: ' + (r.tgTokens || 128) + ' • PL: 1 • Rep: ' + (r.reps || 1);
    sec1.appendChild(s1t); sec1.appendChild(s1v);
    card.appendChild(sec1);
    const sec2 = document.createElement('div'); sec2.className = 'bench-sec';
    const s2t = document.createElement('div'); s2t.className = 'bsec-title'; s2t.textContent = 'Model Settings';
    const s2a = document.createElement('div');
    s2a.textContent = 'Context: ' + (r.ctx || '–') + ' • Batch: 512 • UBatch: 512';
    const s2b = document.createElement('div');
    s2b.textContent = 'CPU Threads: ' + (r.threads || '–') + ' • GPU Layers: 0 • Device: CPU';
    const s2c = document.createElement('div');
    s2c.textContent = 'Flash Attention Disabled • Cache Types: q8_0 attempt, f16 fallback';
    sec2.appendChild(s2t); sec2.appendChild(s2a); sec2.appendChild(s2b); sec2.appendChild(s2c);
    card.appendChild(sec2);
    const metrics = document.createElement('div'); metrics.className = 'bench-metrics';
    const grid = document.createElement('div'); grid.className = 'bench-grid'; grid.style.marginTop = '0';
    const cell = (num, label, sub2) => {
      const d = document.createElement('div');
      const n = document.createElement('div'); n.className = 'bench-num'; n.textContent = num;
      const l = document.createElement('div'); l.className = 'muted'; l.textContent = label;
      d.appendChild(n); d.appendChild(l);
      if (sub2) { const s = document.createElement('div'); s.className = 'muted'; s.textContent = sub2; d.appendChild(s); }
      return d;
    };
    grid.appendChild(cell(r.pp ? r.pp.toFixed(2) + ' t/s' : '–', 'Prompt Processing'));
    grid.appendChild(cell(r.tg ? r.tg.toFixed(2) + ' t/s' : '–', 'Token Generation'));
    grid.appendChild(cell(benchFmt(r.total), 'Total Time'));
    grid.appendChild(cell(r.memPct ? r.memPct.toFixed(1) + '%' : '–', 'Peak Memory',
      r.memMb ? Math.round(r.memMb) + ' MB / ' + (r.ramGb || '–') + ' GB' : ''));
    metrics.appendChild(grid);
    const when = document.createElement('div'); when.className = 'muted'; when.style.marginTop = '.6rem';
    when.textContent = new Date(r.ts).toLocaleString();
    metrics.appendChild(when);
    card.appendChild(metrics);
    const foot = document.createElement('div'); foot.className = 'muted'; foot.style.marginTop = '.6rem';
    foot.innerHTML = '<i>Cannot share</i> <span title="Benchmark results stay on this device">ⓘ</span>';
    card.appendChild(foot);
    wrap.appendChild(card);
  });
}
const BENCH_BASE = 'Write a short paragraph about mountain landscapes, rivers and village life. ';
async function benchRunOnce(file, ppTokens, tgTokens) {
  let prompt = BENCH_BASE;
  while (prompt.length < ppTokens * 4) prompt += BENCH_BASE;
  const res = await fetch('/api/chat/stream', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({prompt, max_tokens: tgTokens})
  });
  if (!res.ok || !res.body) throw new Error('HTTP ' + res.status);
  const reader = res.body.getReader(), dec = new TextDecoder();
  let buf = '', doneEv = null;
  while (true) {
    const {value, done} = await reader.read(); if (done) break;
    buf += dec.decode(value, {stream: true});
    const lines = buf.split('\n'); buf = lines.pop();
    for (const line of lines) {
      if (!line.startsWith('data: ')) continue;
      let ev; try { ev = JSON.parse(line.slice(6)); } catch (_) { continue; }
      if (ev.type === 'done') doneEv = ev;
    }
  }
  if (!doneEv) throw new Error('No result from server');
  return doneEv;
}
async function loadBenchmark() {
  $('bCores').textContent = navigator.hardwareConcurrency || '–';
  $('bBrowser').textContent = (navigator.userAgent || '').slice(0, 60) + '…';
  const summary = $('bDevSummary');
  try {
    const s = await (await fetch('/api/status')).json();
    if (s) {
      if (s.ram_total_mb) {
        benchRamTotalMb = s.ram_total_mb;
        $('bRam').textContent = (s.ram_used_mb / 1024).toFixed(1) + ' GB used of ' + (s.ram_total_mb / 1024).toFixed(1) + ' GB';
      }
      if (s.storage) $('bStorage').textContent = fmtBytes(s.storage.free) + ' free of ' + fmtBytes(s.storage.total);
      const line1 = navigator.platform || 'This device';
      const line2 = (navigator.hardwareConcurrency || '?') + ' cores'
        + (s.ram_total_mb ? ' • ' + Math.round(s.ram_total_mb / 1024) + ' GB' : '');
      if (summary) summary.innerHTML = escH(line1) + '<br>' + escH(line2);
      const sel = s.selected || '';
      const ms = await (await fetch('/api/models')).json();
      benchModelSizes = {};
      const opts = ((ms && ms.models) || []).filter(m => m.installed);
      opts.forEach(m => { benchModelSizes[m.file] = m.installed_mb != null ? m.installed_mb : m.size_mb; });
      $('bModel').innerHTML = opts.length
        ? opts.map(m => '<option value="' + escH(m.file) + '"' + (m.file === sel ? ' selected' : '') + '>' + escH(m.name) + '</option>').join('')
        : '<option value="">No model downloaded — use Models page</option>';
    }
  } catch (_) {}
  paintBenchResults();
}
$('benchDevToggle') && ($('benchDevToggle').onclick = () => {
  const b = $('benchDevBody'), open = b && !b.classList.contains('hidden');
  if (b) b.classList.toggle('hidden', open);
  $('benchDevToggle').setAttribute('aria-expanded', String(!open));
});
$('bAdvancedToggle') && ($('bAdvancedToggle').onclick = () => {
  const b = $('bAdvanced'), open = b && !b.classList.contains('hidden');
  if (b) b.classList.toggle('hidden', open);
  $('bAdvancedToggle').setAttribute('aria-expanded', String(!open));
});
$('bClear') && ($('bClear').onclick = () => { benchSaveList([]); paintBenchResults(); });
function benchClamp(v, lo, hi, fallback) {
  const n = parseInt(v, 10);
  return isNaN(n) ? fallback : Math.max(lo, Math.min(hi, n));
}
$('bStart') && ($('bStart').onclick = async () => {
  const btn = $('bStart'), st = $('bStatus'), file = $('bModel').value;
  const ppTokens = benchClamp($('bPP') && $('bPP').value, 64, 2048, 512);
  const tgTokens = benchClamp($('bTG') && $('bTG').value, 16, 512, 128);
  const reps = benchClamp($('bRep') && $('bRep').value, 1, 5, 3);
  btn.disabled = true;
  try {
    if (file) {
      await fetch('/api/model/select', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file})});
    }
    const runs = [];
    for (let i = 0; i < reps; i++) {
      st.textContent = 'Running generation… rep ' + (i + 1) + '/' + reps;
      runs.push(await benchRunOnce(file, ppTokens, tgTokens));
    }
    const pick = ev => ({
      pp: ev.pp_tok_s || (ev.stats && ev.stats.pp_tok_s) || 0,
      tg: ev.tg_tok_s || (ev.stats && ev.stats.tg_tok_s) || 0,
      ms: ev.ms || (ev.stats && ev.stats.ms) || 0,
      rss: ev.rss_mb || 0,
      loaded: String(ev.source || '').startsWith('model:'),
      model: ev.model || file,
    });
    const stats = runs.map(pick);
    const avg = k => stats.reduce((a, x) => a + (x[k] || 0), 0) / (stats.length || 1);
    const memMb = Math.max.apply(null, stats.map(x => x.rss || 0).concat([0]));
    let ctx = null, ramTotal = benchRamTotalMb;
    try {
      const s = await (await fetch('/api/status')).json();
      if (s) { ctx = s.settings ? s.settings.ctx : null; if (s.ram_total_mb) ramTotal = s.ram_total_mb; }
    } catch (_) {}
    const selText = $('bModel').selectedOptions && $('bModel').selectedOptions[0]
      ? $('bModel').selectedOptions[0].textContent : file;
    const entry = {
      ts: Date.now(), system: selText || 'no model', loaded: stats.length ? stats[0].loaded : false,
      model: stats.length ? stats[0].model : file,
      device: (navigator.platform || 'web') + ' • ' + (navigator.hardwareConcurrency || '?') + ' cores',
      pp: avg('pp'), tg: avg('tg'),
      total: stats.reduce((a, x) => a + (x.ms || 0), 0),
      memMb, memPct: (ramTotal && memMb) ? memMb / ramTotal * 100 : 0,
      ramGb: ramTotal ? Math.round(ramTotal / 1024) : null,
      sizeMb: file ? benchModelSizes[file] : null,
      ppTokens, tgTokens, reps, ctx,
      threads: Math.max(1, Math.min(4, navigator.hardwareConcurrency || 2)),
    };
    const list = benchReadList();
    list.unshift(entry);
    benchSaveList(list);
    st.textContent = '✓ Done in ' + benchFmt(entry.total) + (entry.loaded ? '' : ' (instant mode — no model loaded)');
    paintBenchResults();
    refreshStatus();
  } catch (e) { st.textContent = e.message || 'Benchmark failed'; }
  btn.disabled = false;
});

/* ---------------- photo attach (vision chat) ----------------
   PocketPal-style: attach a photo, ask about it. The image is downscaled
   on-device and sent with the next message; a vision (VL) model +
   projector must be the active model for the reply to look at it. */
let attachedPhoto = null;
const photoBtn = $('photoBtn'), photoInput = $('photoInput'), photoPreview = $('photoPreview');
function paintPhotoPreview() {
  if (!photoPreview) return;
  photoPreview.classList.toggle('hidden', !attachedPhoto);
  if (attachedPhoto) {
    const t = $('photoThumb'); if (t) t.src = attachedPhoto;
    const n = $('photoName');
    if (n) n.textContent = 'Photo attached — a vision model is needed to see it';
  }
}
function clearAttachedPhoto() {
  attachedPhoto = null;
  if (photoInput) photoInput.value = '';
  paintPhotoPreview();
}
if (photoBtn && photoInput) photoBtn.onclick = () => photoInput.click();
if ($('photoClear')) $('photoClear').onclick = () => { clearAttachedPhoto(); toast('Photo removed'); };
if (photoInput) photoInput.onchange = () => {
  const f = photoInput.files && photoInput.files[0];
  if (!f) return;
  if (f.size > 12 * 1024 * 1024) { toast('Photo too large (max 12 MB)'); photoInput.value = ''; return; }
  const img = new Image();
  const url = URL.createObjectURL(f);
  img.onload = () => {
    try {
      const maxSide = 1024;
      const scale = Math.min(1, maxSide / Math.max(img.width, img.height));
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round(img.width * scale));
      canvas.height = Math.max(1, Math.round(img.height * scale));
      const ctx = canvas.getContext('2d');
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      URL.revokeObjectURL(url);
      attachedPhoto = canvas.toDataURL('image/jpeg', 0.85);
      paintPhotoPreview();
      toast('Photo attached — now ask about it');
    } catch (_) { toast('Could not read that photo'); }
  };
  img.onerror = () => { URL.revokeObjectURL(url); toast('Could not read that photo'); };
  img.src = url;
  photoInput.value = '';
};

/* ---------------- Hugging Face model browser ---------------- */
let hfCurrentFiles = [];
function openHfSheet() {
  $('hfSheet').classList.remove('hidden');
  const q = $('hfQuery'); if (q) q.focus();
}
if ($('hfClose')) $('hfClose').onclick = () => $('hfSheet').classList.add('hidden');
function hfRepoRow(m) {
  const row = document.createElement('div'); row.className = 'hf-row';
  const mid = document.createElement('div'); mid.className = 'grow';
  const id = document.createElement('div'); id.className = 'hf-id'; id.textContent = m.id;
  const sub = document.createElement('div'); sub.className = 'muted';
  sub.textContent = (m.pipeline_tag ? m.pipeline_tag + ' · ' : '')
    + Number(m.downloads || 0).toLocaleString() + ' downloads' + (m.gated ? ' · gated (token needed)' : '');
  mid.appendChild(id); mid.appendChild(sub);
  const btn = document.createElement('button'); btn.type = 'button'; btn.textContent = 'Files';
  btn.onclick = () => hfLoadFiles(m.id);
  row.appendChild(mid); row.appendChild(btn);
  return row;
}
async function hfSearch() {
  const q = ($('hfQuery').value || '').trim();
  const wrap = $('hfResults');
  wrap.innerHTML = '<div class="muted">Searching Hugging Face…</div>';
  try {
    const r = await (await fetch('/api/hf/search?q=' + encodeURIComponent(q))).json();
    wrap.innerHTML = '';
    if (r.error) {
      const d = document.createElement('div'); d.className = 'muted'; d.textContent = r.error;
      wrap.appendChild(d); return;
    }
    if (!r.models || !r.models.length) {
      const d = document.createElement('div'); d.className = 'muted';
      d.textContent = 'No GGUF models found' + (q ? ' for "' + q + '"' : '') + '.';
      wrap.appendChild(d); return;
    }
    r.models.forEach(m => wrap.appendChild(hfRepoRow(m)));
  } catch (_) { wrap.innerHTML = '<div class="muted">Search failed — check your connection.</div>'; }
}
if ($('hfSearchBtn')) $('hfSearchBtn').onclick = hfSearch;
if ($('hfQuery')) $('hfQuery').addEventListener('keydown', ev => {
  if (ev.key === 'Enter') { ev.preventDefault(); hfSearch(); }
});
async function hfLoadFiles(repo) {
  const wrap = $('hfFiles');
  $('hfFilesWrap').classList.remove('hidden');
  $('hfFilesTitle').textContent = 'Files — ' + repo;
  wrap.innerHTML = '<div class="muted">Loading files…</div>';
  try {
    const r = await (await fetch('/api/hf/files?repo=' + encodeURIComponent(repo))).json();
    wrap.innerHTML = '';
    if (r.error) {
      const d = document.createElement('div'); d.className = 'muted'; d.textContent = r.error;
      wrap.appendChild(d); return;
    }
    hfCurrentFiles = r.files || [];
    const mm = hfCurrentFiles.find(f => f.mmproj);
    if (!hfCurrentFiles.length) {
      const d = document.createElement('div'); d.className = 'muted';
      d.textContent = 'No .gguf files in this repo.';
      wrap.appendChild(d); return;
    }
    hfCurrentFiles.forEach(f => {
      const row = document.createElement('div'); row.className = 'hf-row';
      const mid = document.createElement('div'); mid.className = 'grow';
      const fn = document.createElement('div'); fn.className = 'hf-file'; fn.textContent = f.file;
      const sub = document.createElement('div'); sub.className = 'muted';
      sub.textContent = (f.size_mb != null ? '~' + f.size_mb + ' MB' : 'size unknown')
        + (f.mmproj ? ' · vision projector (mmproj)' : '');
      mid.appendChild(fn); mid.appendChild(sub);
      const btn = document.createElement('button'); btn.type = 'button';
      btn.textContent = f.mmproj ? 'Download projector' : 'Download';
      btn.onclick = () => hfDownload(repo, f, mm);
      row.appendChild(mid); row.appendChild(btn);
      wrap.appendChild(row);
    });
  } catch (_) { wrap.innerHTML = '<div class="muted">Could not load files.</div>'; }
}
async function hfDownload(repo, f, mm) {
  const body = {file: f.file, repo, size_mb: f.size_mb};
  if (!f.mmproj && mm) body.mmproj = mm.file;
  try {
    const r = await (await fetch('/api/model/download', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body)})).json();
    if (r.error) { toast('Download: ' + r.error); return; }
    toast('Downloading ' + f.file + ' — progress in Models');
    $('hfSheet').classList.add('hidden');
    navigateTo('/models');
  } catch (_) { toast('Download failed to start'); }
}

/* ---------------- sending ---------------- */
async function runSend(text, opts) {
  opts = opts || {};
  try { await ensureChat(); } catch (_) {}
  renderedChatId = currentChatId;
  if (!opts.reuseUser) {
    const userEl = addMsg(text, 'user');
    if (opts.image && userEl) {
      const im = document.createElement('img');
      im.className = 'msg-photo'; im.src = opts.image; im.alt = 'Attached photo';
      userEl.insertBefore(im, userEl.firstChild);
    }
  }
  const aiEl = addMsg('…', 'ai');
  if (opts.beforeEl && opts.beforeEl.isConnected) box.insertBefore(aiEl, opts.beforeEl);
  sending = true; sendBtn.innerHTML = ICONS.stop; sendBtn.classList.add('stop');
  controller = new AbortController();
  let full = '', doneEv = null;
  try {
    const payload = {prompt: text, chat_id: currentChatId};
    if (opts.image) payload.image = opts.image;
    if (activePalId) payload.pal_id = activePalId;
    payload.think = thinkOn;
    if (opts.regenMid != null) payload.regen_mid = opts.regenMid;
    const res = await fetch('/api/chat/stream', {
      method: 'POST', signal: controller.signal,
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload)
    });
    if (!res.ok || !res.body) throw new Error('HTTP ' + res.status);
    const reader = res.body.getReader(), dec = new TextDecoder();
    let buf = '';
    while (true) {
      const {value, done} = await reader.read(); if (done) break;
      buf += dec.decode(value, {stream: true});
      const lines = buf.split('\n'); buf = lines.pop();
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        let ev; try { ev = JSON.parse(line.slice(6)); } catch (_) { continue; }
        if (ev.type === 'token') { full += ev.token || ''; aiEl.firstChild.textContent = full; box.scrollTop = box.scrollHeight; }
        else if (ev.type === 'done') {
          doneEv = ev;
          if (ev.chat_id) { currentChatId = ev.chat_id; try { localStorage.setItem('argon_lite_chat', String(currentChatId)); } catch (_) {} }
          if (ev.reply) { full = ev.reply; aiEl.firstChild.innerHTML = linkify(full); }
          if (ev.stats) paintStats(aiEl, ev.stats);
        }
      }
    }
    if (!full.trim()) full = 'No response received.';
    paintAiContent(aiEl.firstChild, full, 'ai');
    const meta = metaFor(doneEv);
    if (meta) { const m = document.createElement('div'); m.className = 'meta'; m.textContent = meta; const acts = aiEl.querySelector('.msg-actions'); if (acts) aiEl.insertBefore(m, acts); else aiEl.appendChild(m); }
  } catch (err) {
    aiEl.firstChild.textContent = (err.name === 'AbortError') ? 'Stopped.' : 'Could not reach the local server.';
  } finally {
    sending = false; controller = null;
    paintSendBtn(); sendBtn.classList.remove('stop');
    input.focus({preventScroll: true});
    touchChatCache(text); refreshStatus();   // local cache bump — no history refetch
    backfillMessageIds();
    if (doneEv && handsFreeOn()) speakText(full, () => { if (micBtn && micBtn.style.display !== 'none') micBtn.click(); });
    else if (doneEv && autoSpeakOn()) speakText(full);
  }
}
async function send(e) {
  if (e) e.preventDefault();
  if (sending) { if (controller) controller.abort(); return; }
  const text = input.value.trim();
  const photo = attachedPhoto;
  if (!text && !photo) return;
  input.value = ''; input.style.height = 'auto';
  clearAttachedPhoto();
  paintSendBtn();
  await runSend(text || 'Describe this image.', photo ? {image: photo} : {});
}
form.onsubmit = send;
document.querySelectorAll('.chip').forEach(c => c.onclick = () => { input.value = c.dataset.q; form.requestSubmit(); });
input.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } });
input.addEventListener('input', () => { input.style.height = 'auto'; input.style.height = Math.min(120, input.scrollHeight) + 'px'; paintSendBtn(); });

/* ---------------- init: one URL per section ----------------
   History is fetched ONCE here. Section switches (navigateTo/popstate)
   only swap views — no page reload, no history refetch, and the open
   conversation's DOM is left untouched. */
(function init() {
  loadHistoryList();
  applyRoute();
  paintWelcomeChips(); bindChips();
  refreshStatus();
  setInterval(refreshStatus, 15000);
})();
</script>
</body>
</html>
"""


MAX_JSON_BYTES = 4 * 1024 * 1024  # generous for chat imports; absurd bodies rejected


class Handler(BaseHTTPRequestHandler):
    server_version = "SaathiPal/1.0"

    def log_message(self, fmt, *args):  # quiet on phones: no per-request logging
        pass

    def _send(self, body: bytes, content_type: str, status: int = 200) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, status: int = 200) -> None:
        self._send(json.dumps(obj).encode("utf-8"), "application/json; charset=utf-8", status)

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_JSON_BYTES:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8", errors="replace"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _post_allowed(self) -> bool:
        if TOKEN:
            sent = self.headers.get("X-Argon-Token") or urllib.parse.parse_qs(
                urllib.parse.urlparse(self.path).query).get("token", [""])[0]
            if sent != TOKEN:
                self._json({"error": "bad token (ARGON_TOKEN)"}, 403)
                return False
        origin = (self.headers.get("Origin") or "").strip()
        host = (self.headers.get("Host") or "").strip()
        if origin and host and urllib.parse.urlparse(origin).netloc != host:
            self._json({"error": "cross-origin request blocked"}, 403)
            return False
        return True

    def _handle_settings(self, data) -> None:
        changed_llama = False
        if "ctx" in data:
            try:
                ctx = int(data["ctx"])
            except (TypeError, ValueError):
                ctx = None
            if ctx is not None:
                ctx = max(256, min(16384, ctx))
                if ctx != SETTINGS["ctx"]:
                    SETTINGS["ctx"] = ctx
                    changed_llama = True
        for key in ("mlock", "mmap", "repack"):
            if key in data:
                v = bool(data[key])
                if v != SETTINGS[key]:
                    SETTINGS[key] = v
                    changed_llama = True
        if "serve_api" in data:
            SETTINGS["serve_api"] = bool(data["serve_api"])
        if "allow_network" in data:
            SETTINGS["allow_network"] = bool(data["allow_network"])
        if "api_key" in data:
            SETTINGS["api_key"] = str(data["api_key"] or "")[:128]
        if "gen" in data:
            new_gen = _clean_gen(SETTINGS["gen"], data.get("gen"))
            if new_gen.get("jinja") != SETTINGS["gen"].get("jinja"):
                changed_llama = True
            SETTINGS["gen"] = new_gen
        if changed_llama:
            _reload_llama()
        self._json({"settings": _settings_view()})

    def _v1_gate(self) -> bool:
        """Local API server gates: enabled? loopback-only? bearer key?"""
        if not SETTINGS["serve_api"]:
            self._json({"error": {"message": "Local API server is off — enable it in Settings",
                                  "type": "invalid_request_error"}}, 404)
            return False
        if not SETTINGS["allow_network"] and self.client_address[0] not in ("127.0.0.1", "::1"):
            self._json({"error": {"message": "API is limited to this device (loopback only)",
                                  "type": "invalid_request_error"}}, 403)
            return False
        key = SETTINGS["api_key"]
        if key and self.headers.get("Authorization", "") != f"Bearer {key}":
            self._json({"error": {"message": "missing or wrong API key",
                                  "type": "invalid_request_error"}}, 401)
            return False
        return True

    def _handle_v1_completions(self, data) -> None:
        if not self._v1_gate():
            return
        prompt = ""
        for m in reversed(data.get("messages") or []):
            if isinstance(m, dict) and m.get("role") == "user":
                c = m.get("content")
                if isinstance(c, str):
                    prompt = c
                elif isinstance(c, list):
                    prompt = "".join(p.get("text", "") for p in c if isinstance(p, dict))
                break
        model_name = str(data.get("model") or "saathi")
        cid = f"chatcmpl-{int(time.time() * 1000)}"
        created = int(time.time())
        if data.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()

            def _chunk(delta, finish=None):
                body = {"id": cid, "object": "chat.completion.chunk", "created": created,
                        "model": model_name,
                        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
                self.wfile.write(f"data: {json.dumps(body)}\n\n".encode("utf-8"))
                self.wfile.flush()

            try:
                _chunk({"role": "assistant"})
                for ev in stream_answer(prompt):
                    if ev.get("type") == "token":
                        _chunk({"content": ev.get("token", "")})
                _chunk({}, "stop")
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        res = answer(prompt)
        self._json({
            "id": cid, "object": "chat.completion", "created": created, "model": model_name,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": res["reply"]},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        })

    def _chat_id_from_path(self, path: str) -> int | None:
        prefix = "/api/chats/"
        if path.startswith(prefix):
            return _coerce_chat_id(path[len(prefix):])
        return None

    # Real website URLs, one per section (like home / about / settings):
    #   /            chat (home)      /personal   Personal Intelligence
    #   /chat        chat (alias)     /models     Models
    #   /chat/<id>   a conversation   /settings   Settings
    PAGE_ROUTES = {"/", "/index.html", "/chat", "/personal", "/models", "/settings", "/info", "/benchmark", "/pals", "/plus"}

    def _guarded(self, fn) -> None:
        """Run a request handler; turn unexpected exceptions into a JSON
        500 instead of a dropped connection (client went away = silence)."""
        try:
            fn()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            try:
                self._json({"error": "internal server error"}, 500)
            except Exception:
                pass

    def do_GET(self) -> None:
        self._guarded(self._do_GET)

    def _do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        chat_id = self._chat_id_from_path(path)
        is_chat_page = path.startswith("/chat/") and path[len("/chat/"):].isdigit()
        if path.startswith("/assets/"):
            name = os.path.basename(path)
            assets = {"buddy-logo-48.png": "image/png", "buddy-logo-192.png": "image/png",
                      "buddy-logo-512.png": "image/png", "plus-hero.jpg": "image/jpeg"}
            if name in assets:
                try:
                    with open(os.path.join(BASE_DIR, "assets", name), "rb") as fh:
                        self._send(fh.read(), assets[name])
                except OSError:
                    self._json({"error": "asset not found"}, 404)
            else:
                self._json({"error": "not found"}, 404)
        elif path.startswith("/static/"):
            name = os.path.basename(path)
            static = {"index.html": "text/html; charset=utf-8",
                      "styles.css": "text/css; charset=utf-8",
                      "app.js": "text/javascript; charset=utf-8",
                      "logo.png": "image/png"}
            fpath = os.path.join(FRONTEND_DIR, name)
            if name in static and os.path.isfile(fpath):
                try:
                    with open(fpath, "rb") as fh:
                        self._send(fh.read(), static[name])
                except OSError:
                    self._json({"error": "static file not found"}, 404)
            else:
                self._json({"error": "not found"}, 404)
        elif path in self.PAGE_ROUTES or is_chat_page:
            _index_path = os.path.join(FRONTEND_DIR, "index.html")
            if os.path.isfile(_index_path):
                try:
                    with open(_index_path, "rb") as fh:
                        self._send(fh.read(), "text/html; charset=utf-8")
                except OSError:
                    self._send(HTML_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            else:
                self._send(HTML_PAGE.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/status":
            self._json(status_view())
        elif path == "/api/engine/diagnose":
            self._json(engine_diagnose())
        elif path == "/v1/models":
            if self._v1_gate():
                mid = _loaded_file or _selected_file or "saathi"
                self._json({"object": "list", "data": [
                    {"id": mid, "object": "model", "created": int(BOOT_TIME),
                     "owned_by": "saathi"}]})
        elif path == "/api/models":
            ram_now = detect_ram_mb()
            self._json({"models": _models_view(), "ram_mb_detected": ram_now,
                        "recommended": recommend(ram_now)["id"] if ram_now else None})
        elif path == "/api/download/status":
            with _download_lock:
                self._json(dict(_download_state))
        elif path == "/api/chats":
            self._json({"chats": list_chats()})
        elif path == "/api/personal":
            self._json(get_personal())
        elif path == "/api/pals":
            self._json({"pals": list_pals(), "global_gen": dict(SETTINGS["gen"]),
                        "system_gen": GEN_SYSTEM_DEFAULTS,
                        "talent_defaults": TALENT_DEFAULTS})
        elif path == "/api/hf/search":
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result = hf_search(str((qs.get("q") or [""])[0]))
            self._json(result, 502 if "error" in result else 200)
        elif path == "/api/hf/files":
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result = hf_files(str((qs.get("repo") or [""])[0]))
            self._json(result, 502 if "error" in result else 200)
        elif path.startswith("/api/pals/") and path.endswith("/docs"):
            pid = _coerce_chat_id(path[len("/api/pals/"):-len("/docs")].strip("/"))
            if pid is None or get_pal(pid) is None:
                self._json({"error": "pal not found"}, 404)
            else:
                self._json({"docs": list_pal_docs(pid)})
        elif chat_id is not None:
            chat = get_chat(chat_id)
            self._json(chat if chat else {"error": "chat not found"},
                       404 if chat is None else 200)
        else:
            self._json({"error": "not found"}, 404)

    def do_DELETE(self) -> None:
        if not self._post_allowed():
            return
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/chats":
            self._json({"deleted": clear_all_chats()})
            return
        parts = [p for p in path.split("/") if p]
        if (len(parts) == 5 and parts[0] == "api" and parts[1] == "chats"
                and parts[3] == "messages"):
            cid = _coerce_chat_id(parts[2])
            mid = _coerce_chat_id(parts[4])
            if cid is not None and mid is not None and delete_message(cid, mid):
                self._json({"deleted": True, "id": mid})
            else:
                self._json({"error": "message not found"}, 404)
            return
        if (len(parts) == 5 and parts[0] == "api" and parts[1] == "pals"
                and parts[3] == "docs"):
            pid = _coerce_chat_id(parts[2])
            did = _coerce_chat_id(parts[4])
            if pid is not None and did is not None and delete_pal_doc(pid, did):
                self._json({"deleted": True, "id": did})
            else:
                self._json({"error": "document not found"}, 404)
            return
        mem_prefix = "/api/personal/memories/"
        if path.startswith(mem_prefix):
            mid = _coerce_chat_id(path[len(mem_prefix):])
            if mid is not None and delete_memory(mid):
                self._json({"deleted": True, "id": mid})
            else:
                self._json({"error": "memory not found"}, 404)
            return
        if path.startswith("/api/pals/"):
            pid = _coerce_chat_id(path[len("/api/pals/"):])
            if pid is not None and delete_pal(pid):
                self._json({"deleted": True, "id": pid})
            else:
                self._json({"error": "pal not found"}, 404)
            return
        chat_id = self._chat_id_from_path(path)
        if chat_id is not None and delete_chat(chat_id):
            self._json({"deleted": True, "id": chat_id})
        else:
            self._json({"error": "chat not found"}, 404)

    def _handle_model_upload(self) -> None:
        """Stream an uploaded .gguf into MODELS_DIR (via a .part temp file)."""
        name = os.path.basename(urllib.parse.unquote(self.headers.get("X-File-Name") or ""))
        if not name.lower().endswith(".gguf"):
            self._json({"error": "only .gguf model files are accepted"}, 400)
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            self._json({"error": "empty upload"}, 400)
            return
        os.makedirs(MODELS_DIR, exist_ok=True)
        final = os.path.join(MODELS_DIR, name)
        if os.path.exists(final):
            self._json({"error": "a model with this name already exists"}, 409)
            return
        try:
            if length > shutil.disk_usage(MODELS_DIR).free:
                self._json({"error": "not enough free storage for this model"}, 413)
                return
        except OSError:
            pass
        part = final + ".part"
        got = 0
        try:
            with open(part, "wb") as fh:
                while got < length:
                    chunk = self.rfile.read(min(1024 * 1024, length - got))
                    if not chunk:
                        break
                    fh.write(chunk)
                    got += len(chunk)
        except OSError as exc:
            self._json({"error": f"write failed: {exc}"}, 500)
            return
        if got != length:
            try:
                os.remove(part)
            except OSError:
                pass
            self._json({"error": "upload incomplete"}, 400)
            return
        with open(part, "rb") as fh:
            magic = fh.read(4)
        if magic != b"GGUF":
            try:
                os.remove(part)
            except OSError:
                pass
            self._json({"error": "uploaded file is not a GGUF model"}, 400)
            return
        os.replace(part, final)
        self._json({"ok": True, "file": name, "bytes": got}, 201)

    def do_POST(self) -> None:
        self._guarded(self._do_POST)

    def _do_POST(self) -> None:
        if not self._post_allowed():
            return
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/model/upload":
            self._handle_model_upload()
            return
        data = self._read_json()
        if path == "/api/chats":
            cid = create_chat(str(data.get("title") or "") or None)
            self._json({"id": cid, "chat": get_chat(cid)}, 201)
        elif path == "/api/chats/import":
            try:
                n_imported, ids = import_chats(data)
            except ValueError as exc:
                self._json({"error": str(exc)}, 400)
                return
            self._json({"imported": n_imported, "ids": ids}, 201)
        elif path.startswith("/api/chats/"):
            chat_id = _coerce_chat_id(path[len("/api/chats/"):].split("/")[0])
            if chat_id is None:
                self._json({"error": "chat not found"}, 404)
            elif path.endswith("/meta"):
                summary = update_chat_meta(chat_id, pinned=data.get("pinned"),
                                           read=data.get("read"),
                                           title=data.get("title"))
                if summary is None:
                    self._json({"error": "chat not found"}, 404)
                else:
                    self._json({"chat": summary})
            elif path.endswith("/duplicate"):
                dup = duplicate_chat(chat_id)
                if dup is None:
                    self._json({"error": "chat not found"}, 404)
                else:
                    self._json({"chat": dup}, 201)
            elif path.endswith("/branch"):
                result = branch_chat(chat_id, _coerce_chat_id(data.get("message_id")))
                if result is None:
                    self._json({"error": "chat or message not found"}, 404)
                else:
                    self._json(result, 201)
            elif "/messages/" in path and path.endswith("/edit"):
                parts = path.split("/")
                mid = _coerce_chat_id(parts[5]) if len(parts) > 5 else None
                ok = edit_message(chat_id, mid, str(data.get("content") or "")) if mid is not None else False
                if not ok:
                    self._json({"error": "message not found"}, 404)
                else:
                    self._json({"edited": True, "chat": get_chat(chat_id)})
            elif "/messages/" in path and path.endswith("/report"):
                parts = path.split("/")
                mid = _coerce_chat_id(parts[5]) if len(parts) > 5 else None
                ok = report_message(chat_id, mid) if mid is not None else False
                if not ok:
                    self._json({"error": "message not found"}, 404)
                else:
                    self._json({"reported": True, "chat": get_chat(chat_id)})
            else:
                self._json({"error": "not found"}, 404)
        elif path == "/api/personal/profile":
            name = str(data.get("name") or "").strip()[:60] or None
            about = str(data.get("about") or "").strip()[:500] or None
            self._json(set_profile(name=name, about=about))
        elif path == "/api/personal/memories":
            try:
                mem = add_memory(str(data.get("text") or ""))
            except ValueError as exc:
                self._json({"error": str(exc)}, 400)
                return
            self._json({"memory": mem, "personal": get_personal()}, 201)
        elif path == "/api/personal/clear":
            clear_personal()
            self._json({"cleared": True, "personal": get_personal()})
        elif path == "/api/pals":
            try:
                pal = create_pal(data)
            except ValueError as exc:
                self._json({"error": str(exc)}, 400)
                return
            self._json({"pal": pal, "pals": list_pals()}, 201)
        elif path.startswith("/api/pals/") and path.endswith("/docs"):
            pid = _coerce_chat_id(path[len("/api/pals/"):-len("/docs")].strip("/"))
            try:
                name = str(data.get("name") or data.get("filename") or "document")[:120]
                _b64 = data.get("file_b64")
                if _b64:
                    if not isinstance(_b64, str) or len(_b64) > 4_000_000:
                        raise ValueError("file too large (max about 2.5 MB)")
                    text = _extract_doc_text(name, base64.b64decode(_b64))
                else:
                    text = str(data.get("text") or "")
                doc = add_pal_doc(pid, name, text)
            except ValueError as exc:
                self._json({"error": str(exc)}, 400)
            except Exception as exc:  # bad base64 etc.
                self._json({"error": f"could not read that file: {exc}"}, 400)
            else:
                self._json({"doc": doc, "docs": list_pal_docs(pid)}, 201)
        elif path.startswith("/api/pals/"):
            pid = _coerce_chat_id(path[len("/api/pals/"):])
            try:
                pal = update_pal(pid, data) if pid is not None else None
            except ValueError as exc:
                self._json({"error": str(exc)}, 400)
                return
            if pal is None:
                self._json({"error": "pal not found"}, 404)
            else:
                self._json({"pal": pal, "pals": list_pals()})
        elif path == "/api/chat":
            self._json(answer(str(data.get("prompt", "")), chat_id=data.get("chat_id"), regen_mid=data.get("regen_mid"), pal_id=data.get("pal_id"), think=data.get("think"), max_tokens=data.get("max_tokens"), image=data.get("image")))
        elif path == "/api/chat/stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                for ev in stream_answer(str(data.get("prompt", "")), chat_id=data.get("chat_id"), regen_mid=data.get("regen_mid"), pal_id=data.get("pal_id"), think=data.get("think"), max_tokens=data.get("max_tokens"), image=data.get("image")):
                    self.wfile.write(f"data: {json.dumps(ev)}\n\n".encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
        elif path == "/api/model/select":
            global _selected_file
            fname = os.path.basename(str(data.get("file", "") or ""))
            if fname:
                installed = {n.lower(): n for n in _installed_files()}
                hit = installed.get(fname.lower())
                if not hit:
                    self._json({"error": "model not downloaded"}, 400)
                    return
                _selected_file = hit
            else:
                _selected_file = None
            if _loaded_file and _selected_file != _loaded_file:
                stop_llama()
            self._json({"selected": _selected_file, "status": status_view()})
        elif path == "/api/model/delete":
            if delete_model_file(str(data.get("file", ""))):
                self._json({"deleted": True, "status": status_view()})
            else:
                self._json({"error": "model file not found"}, 404)
        elif path == "/api/model/download":
            result = _start_download(str(data.get("file", "")), str(data.get("token") or ""), repo=data.get("repo"), size_mb=data.get("size_mb"), mmproj=data.get("mmproj"))
            self._json(result, 400 if "error" in result else 200)
        elif path == "/api/engine/install":
            result = _start_engine_install()
            self._json(result, 400 if "error" in result else 200)
        elif path == "/api/engine/restart":
            _engine_reset()
            self._json({"restarted": True, "status": status_view()})
        elif path == "/api/settings":
            self._handle_settings(data)
        elif path == "/api/model/offload":
            _reload_llama()
            self._json({"offloaded": True})
        elif path == "/v1/chat/completions":
            self._handle_v1_completions(data)
        elif path == "/api/chat/clear":
            with HISTORY_LOCK:
                HISTORY.clear()
            self._json({"cleared": True})
        else:
            self._json({"error": "not found"}, 404)


def _ram_boot_text(ram) -> str:
    """Boot-log RAM label. Detection can legitimately fail (returns None
    on exotic systems); the app must still start — never int(None)."""
    return f"{int(ram)} MB" if ram else "unknown"


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    ram = detect_ram_mb()
    rec = recommend(ram)
    installed = _installed_files()
    print(f"[Saathi Pal] chat at http://127.0.0.1:{PORT}/  (bind {HOST}:{PORT})", flush=True)
    print(f"[Saathi Pal] RAM detected: {_ram_boot_text(ram)}; recommended model: {rec['id']} ({rec['file']})", flush=True)
    print(f"[Saathi Pal] installed models: {installed or 'none — instant mode until you download one'}", flush=True)
    print(f"[Saathi Pal] llama-server binary: {_find_llama_bin() or 'not found (install from Models > Install AI engine, or see README)'}", flush=True)
    print(f"[Saathi Pal] AI engine: {_engine_kind()}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_llama()
        server.server_close()


if __name__ == "__main__":
    main()
