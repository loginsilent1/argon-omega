from __future__ import annotations

"""Tiny-model catalog for the lite phone chatbot.

Sizes are approximate on-disk GGUF sizes (Q4_K_M); the downloader reports the
real byte count it received. ``min_ram_mb`` is the *device* RAM we recommend
before using that model on a phone: weights are memory-mapped, so file size
is not identical to resident RAM, but on a 1 GB device the OS + browser +
Python server also need headroom. When in doubt, pick the 0.5B model.
"""

MODELS = [
    {
        "id": "phone",
        "file": "qwen2.5-0.5b-instruct-q4_k_m.gguf",
        "name": "Qwen2.5 0.5B Instruct (Q4_K_M)",
        "url": "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf",
        "size_mb": 397,
        "min_ram_mb": 1024,
        "tag": "📱 Phone · 1 GB RAM",
        "note": "Recommended for 1 GB RAM phones. Fastest answers; small-model quality.",
    },
    {
        "id": "phone-plus",
        "file": "qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "name": "Qwen2.5 1.5B Instruct (Q4_K_M)",
        "url": "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "size_mb": 986,
        "min_ram_mb": 2048,
        "tag": "📱 Phone+ / PC · 2 GB RAM",
        "note": "Noticeably smarter. Needs roughly 2 GB free-device RAM.",
    },
    {
        "id": "gemma-1b",
        "file": "gemma-3-1b-it-Q4_K_M.gguf",
        "name": "Gemma 3 1B IT (Q4_K_M)",
        "url": "https://huggingface.co/bartowski/google_gemma-3-1b-it-GGUF/resolve/main/google_gemma-3-1b-it-Q4_K_M.gguf",
        "size_mb": 815,
        "min_ram_mb": 2048,
        "tag": "📱 Phone+ / PC · 2 GB RAM",
        "note": "Strong English chat. Heavier than the 1.5B Qwen at similar quality.",
    },
    {
        "id": "pc",
        "file": "qwen2.5-3b-instruct-q4_k_m.gguf",
        "name": "Qwen2.5 3B Instruct (Q4_K_M)",
        "url": "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf",
        "size_mb": 1931,
        "min_ram_mb": 4096,
        "tag": "💻 PC · 4 GB RAM",
        "note": "PC-only in practice. Do not use on a 1–2 GB phone.",
    },
    {
        "id": "lfm25-350m",
        "file": "LFM2.5-350M-Q4_K_M.gguf",
        "name": "LFM2.5 350M (Q4_K_M)",
        "url": "https://huggingface.co/LiquidAI/LFM2.5-350M-GGUF/resolve/main/LFM2.5-350M-Q4_K_M.gguf",
        "size_mb": 219,
        "min_ram_mb": 1024,
        "tag": "📱 Phone · 1 GB RAM",
        "note": "Liquid AI's tiny on-device hybrid model — the fastest here. Great for extraction and structured replies; weaker on deep knowledge.",
    },
    {
        "id": "qwen35-08b",
        "file": "Qwen_Qwen3.5-0.8B-Q4_K_M.gguf",
        "name": "Qwen3.5 0.8B (Q4_K_M)",
        "url": "https://huggingface.co/bartowski/Qwen_Qwen3.5-0.8B-GGUF/resolve/main/Qwen_Qwen3.5-0.8B-Q4_K_M.gguf",
        "size_mb": 580,
        "min_ram_mb": 2048,
        "tag": "📱 Phone+ · 2 GB RAM",
        "note": "Newest small Qwen (0.8B). Smarter than the 0.5B, still phone-sized.",
    },
    {
        "id": "lfm25-vl-450m",
        "file": "LFM2.5-VL-450M-Q4_K_M.gguf",
        "name": "LFM2.5-VL 450M (Q4_K_M)",
        "url": "https://huggingface.co/LiquidAI/LFM2.5-VL-450M-GGUF/resolve/main/LFM2.5-VL-450M-Q4_K_M.gguf",
        "size_mb": 229,
        "min_ram_mb": 1024,
        "tag": "📱 Phone · 1 GB RAM",
        "note": "Vision-language tiny model. Saathi downloads the text backbone only (no vision projector), so it runs as a chat model here.",
    },
]

_BY_FILE = {m["file"].lower(): m for m in MODELS}
_BY_ID = {m["id"].lower(): m for m in MODELS}


def get_model(key: str | None) -> dict | None:
    """Look up a catalog entry by id (``phone``) or filename (``*.gguf``)."""
    if not key:
        return None
    k = str(key).strip().lower()
    return _BY_ID.get(k) or _BY_FILE.get(k)


def fits_ram(entry: dict, ram_mb: float | None) -> bool:
    """True when the entry's recommended minimum device RAM is satisfied.

    Unknown RAM (could not be detected) is treated conservatively as fitting
    only the 1 GB phone model.
    """
    if ram_mb is None:
        return entry["min_ram_mb"] <= 1024
    return ram_mb >= entry["min_ram_mb"]


def recommend(ram_mb: float | None) -> dict:
    """Best model for a device with ``ram_mb`` total RAM (smallest safe pick
    is upgraded when the device can comfortably run a bigger one)."""
    if ram_mb is None:
        return MODELS[0]
    if ram_mb < 2048:
        return MODELS[0]          # phone (1 GB class)
    if ram_mb < 4096:
        return MODELS[1]          # phone-plus (2-3 GB class)
    return MODELS[3]              # pc (4 GB+)


def win_phys_ram_mb() -> tuple[float | None, float | None]:
    """(total, available) physical RAM in MB on Windows, via
    GlobalMemoryStatusEx; (None, None) anywhere else or on failure.
    (detect_ram_mb used to return None on every Windows machine —
    /proc/meminfo and os.sysconf do not exist there.)"""
    try:
        import ctypes
        from ctypes import wintypes

        class _MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        st = _MemoryStatus()
        st.dwLength = ctypes.sizeof(_MemoryStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            total = st.ullTotalPhys / (1024 * 1024)
            avail = st.ullAvailPhys / (1024 * 1024)
            return (total or None), (avail or None)
    except Exception:
        pass
    return None, None


def detect_ram_mb() -> float | None:
    """Best-effort total-RAM detection: /proc/meminfo (Linux/Termux),
    then sysconf, then Windows GlobalMemoryStatusEx."""
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) / 1024.0  # kB -> MB
    except Exception:
        pass
    try:
        import os
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        if pages and page_size:
            return pages * page_size / (1024 * 1024)
    except Exception:
        pass
    total, _avail = win_phys_ram_mb()
    return total
