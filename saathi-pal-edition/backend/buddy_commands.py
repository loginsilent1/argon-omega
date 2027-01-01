"""Browser-friendly commands ported from loginsilent1/buddy (assistant/commands.py).

Buddy's full engine also drives a Windows PC (apps, volume, screenshots via
system_win); those intents don't apply to this phone web app, so this module
keeps the portable ones: open/search/maps/wikipedia/YouTube links, dice,
coin flip, joke, quote, password generator, and world time. Everything is
instant, offline and stdlib-only; web intents return a real URL and the UI
linkifies it.
"""

import datetime
import random
import re
import secrets
import string
import urllib.parse

try:
    from zoneinfo import ZoneInfo
except Exception:  # very old Python — fixed offsets below still work
    ZoneInfo = None

_JOKES = [
    "Why did the smartphone go to therapy? It had too many unresolved notifications.",
    "Why don't scientists trust atoms? Because they make up everything.",
    "What do you call a fake noodle? An impasta.",
    "Why did the computer catch a cold? It left its Windows open.",
    "How do you make a tissue dance? Put a little boogie in it.",
    "Why did the scarecrow win an award? He was outstanding in his field.",
    "What does a cloud wear under its raincoat? Thunderwear.",
    "Why did the bicycle fall over? It was two-tired.",
    "I told my computer I needed a break, and now it won't stop sending me KitKat ads.",
    "Why don't skeletons fight each other? They don't have the guts.",
]

_QUOTES = [
    ("The best way to predict the future is to invent it.", "Alan Kay"),
    ("Simplicity is the soul of efficiency.", "Austin Freeman"),
    ("Whatever you are, be a good one.", "Abraham Lincoln"),
    ("The only way to do great work is to love what you do.", "Steve Jobs"),
    ("An investment in knowledge pays the best interest.", "Benjamin Franklin"),
    ("It always seems impossible until it's done.", "Nelson Mandela"),
    ("Every moment is a fresh beginning.", "T.S. Eliot"),
    ("Do what you can, with what you have, where you are.", "Theodore Roosevelt"),
]

_SITES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "facebook": "https://www.facebook.com",
    "instagram": "https://www.instagram.com",
    "tiktok": "https://www.tiktok.com",
    "twitter": "https://twitter.com",
    "x": "https://x.com",
    "wikipedia": "https://www.wikipedia.org",
    "maps": "https://maps.google.com",
    "news": "https://news.google.com",
    "reddit": "https://www.reddit.com",
}

# city -> (IANA tz, fixed UTC offset hours used only if tzdata is unavailable)
_CITIES = {
    "kathmandu": ("Asia/Kathmandu", 5.75), "katmandu": ("Asia/Kathmandu", 5.75),
    "pokhara": ("Asia/Kathmandu", 5.75),
    "delhi": ("Asia/Kolkata", 5.5), "new delhi": ("Asia/Kolkata", 5.5),
    "mumbai": ("Asia/Kolkata", 5.5), "india": ("Asia/Kolkata", 5.5),
    "dubai": ("Asia/Dubai", 4), "uae": ("Asia/Dubai", 4),
    "doha": ("Asia/Qatar", 3), "qatar": ("Asia/Qatar", 3),
    "singapore": ("Asia/Singapore", 8), "beijing": ("Asia/Shanghai", 8),
    "china": ("Asia/Shanghai", 8), "bangkok": ("Asia/Bangkok", 7),
    "tokyo": ("Asia/Tokyo", 9), "japan": ("Asia/Tokyo", 9),
    "seoul": ("Asia/Seoul", 9), "korea": ("Asia/Seoul", 9),
    "london": ("Europe/London", 0), "uk": ("Europe/London", 0),
    "paris": ("Europe/Paris", 1), "france": ("Europe/Paris", 1),
    "berlin": ("Europe/Berlin", 1), "germany": ("Europe/Berlin", 1),
    "new york": ("America/New_York", -5), "usa": ("America/New_York", -5),
    "america": ("America/New_York", -5), "los angeles": ("America/Los_Angeles", -8),
    "sydney": ("Australia/Sydney", 10), "australia": ("Australia/Sydney", 10),
}


def _fmt_offset(hours: float) -> str:
    sign = "+" if hours >= 0 else "-"
    mins = int(round(abs(hours) * 60))
    return f"UTC{sign}{mins // 60:d}:{mins % 60:02d}"


def _time_in(city: str) -> str | None:
    key = re.sub(r"^the\s+", "", city.strip().lower())
    hit = _CITIES.get(key)
    if not hit:
        return None
    tz_name, offset = hit
    label = city.strip().title()
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    if ZoneInfo is not None:
        try:
            dt = now_utc.astimezone(ZoneInfo(tz_name))
            return (f"In {label} it is {dt.strftime('%I:%M %p')} on "
                    f"{dt.strftime('%A')} ({dt.tzname()}).")
        except Exception:
            pass
    dt = now_utc + datetime.timedelta(hours=offset)
    return (f"In {label} it is approximately {dt.strftime('%I:%M %p')} on "
            f"{dt.strftime('%A')} ({_fmt_offset(offset)}).")


def _password_cmd(n: int) -> str:
    n = max(8, min(64, n))
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*()-_=+"
    pwd = "".join(secrets.choice(alphabet) for _ in range(n))
    return f"🔐 Here's a {n}-character password:\n{pwd}"


def _q(text: str) -> str:
    return urllib.parse.quote_plus(text.strip())


def try_command(prompt: str) -> str | None:
    """Reply for a Buddy-style command, else None to fall through."""
    t = re.sub(r"\s+", " ", (prompt or "").strip().lower()).rstrip("?.!").strip()
    t = re.sub(r"^please\s+", "", t)
    if not t:
        return None
    m = re.match(r"^play\s+(.+?)\s+on\s+youtube$", t)
    if m:
        return (f"▶ Playing “{m.group(1)}” on YouTube: "
                f"https://www.youtube.com/results?search_query={_q(m.group(1))}")
    if re.match(r"^play\s+.+", t):
        what = re.sub(r"^play\s+", "", t).removesuffix(" on youtube").strip()
        return (f"▶ Playing “{what}” on YouTube: "
                f"https://www.youtube.com/results?search_query={_q(what)}")
    m = re.match(r"^time in\s+(.+)$", t)
    if m:
        return _time_in(m.group(1))
    if t in ("what time is it", "what is the time", "current time", "time now"):
        now = datetime.datetime.now()
        return (f"🕐 It's {now.strftime('%I:%M %p')} ({now.strftime('%H:%M')}) "
                f"on {now.strftime('%A')}.")
    if re.match(r"^(flip|toss)( a)? coin$", t):
        return f"🪙 {'Heads!' if random.random() < 0.5 else 'Tails!'}"
    m = re.match(r"^roll\s+(?:a\s+|an\s+)?(\d+)?\s*(?:dice|die)$", t)
    if m:
        n = max(1, min(6, int(m.group(1) or 1)))
        rolls = [random.randint(1, 6) for _ in range(n)]
        if n == 1:
            return f"🎲 You rolled a {rolls[0]}."
        return "🎲 Rolls: " + ", ".join(str(r) for r in rolls) + f" (total {sum(rolls)})"
    if t in ("joke", "tell me a joke", "tell a joke", "make me laugh"):
        return "😄 " + random.choice(_JOKES)
    if t in ("quote", "give me a quote", "inspire me", "motivate me"):
        text, author = random.choice(_QUOTES)
        return f"💬 “{text}” — {author}"
    m = re.match(r"^password(?:\s+(\d{1,2}))?$", t)
    if m:
        return _password_cmd(int(m.group(1) or 16))
    m = re.match(r"^maps?\s+(?:of\s+|to\s+)?(.+)$", t)
    if m:
        return (f"🗺️ {m.group(1).title()} on Google Maps: "
                f"https://www.google.com/maps/search/{_q(m.group(1))}")
    m = re.match(r"^wikipedia\s+(?:for\s+|about\s+)?(.+)$", t)
    if m:
        return (f"📖 Wikipedia — {m.group(1).title()}: "
                f"https://en.wikipedia.org/wiki/{_q(m.group(1))}")
    m = re.match(r"^(?:search(?:\s+for)?|google(?:\s+search)?)\s+(.+)$", t)
    if m:
        return (f"🔎 Search results for “{m.group(1)}”: "
                f"https://www.google.com/search?q={_q(m.group(1))}")
    m = re.match(r"^open\s+(.+)$", t)
    if m:
        target = m.group(1).strip()
        url = _SITES.get(target) or _SITES.get(target.replace(" ", ""))
        if url:
            return f"🌐 Opening {target.title()}: {url}"
        if re.match(r"^[\w-]+(\.[\w-]+)+$", target):
            return f"🌐 Opening {target}: https://{target}"
        return (f"🌐 Opening a search for “{target}”: "
                f"https://www.google.com/search?q={_q(target)}")
    return None
