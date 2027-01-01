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
        "name": "LFM2.5-VL 450M (Q4_K_M) + vision",
        "url": "https://huggingface.co/LiquidAI/LFM2.5-VL-450M-GGUF/resolve/main/LFM2.5-VL-450M-Q4_K_M.gguf",
        "size_mb": 229,
        "min_ram_mb": 1024,
        "tag": "👁 Vision · 1 GB RAM",
        "note": "Tiny vision-language model: attach a photo in chat and ask about it. The download also fetches its vision projector (mmproj), so photos work right away.",
        "mmproj": "mmproj-LFM2.5-VL-450m-Q8_0.gguf",
        "mmproj_url": "https://huggingface.co/LiquidAI/LFM2.5-VL-450M-GGUF/resolve/main/mmproj-LFM2.5-VL-450m-Q8_0.gguf",
        "mmproj_size_mb": 250,
    },
    # --- PocketPal 1.25.1 parity catalog (repos/filenames verified from the
    # app bundle the user uploaded). Sizes are approximate Q4_K_M estimates;
    # the downloader always reports the real byte count. Entries with an
    # "mmproj" companion are vision models: downloading the entry fetches
    # both files so photo chat works out of the box.
    {
        "id": "qwen25-coder-05b",
        "file": "qwen2.5-coder-0.5b-instruct-q8_0.gguf",
        "name": "Qwen2.5 Coder 0.5B (Q8_0)",
        "url": "https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct-GGUF/resolve/main/qwen2.5-coder-0.5b-instruct-q8_0.gguf",
        "size_mb": 680,
        "min_ram_mb": 1024,
        "tag": "📱 Phone · 1 GB RAM",
        "note": "Code-tuned half-billion model. Handy for quick snippets and formatting on a 1 GB phone.",
    },
    {
        "id": "lfm25-12b",
        "file": "LFM2.5-1.2B-Instruct-Q4_K_M.gguf",
        "name": "LFM2.5 1.2B Instruct (Q4_K_M)",
        "url": "https://huggingface.co/LiquidAI/LFM2.5-1.2B-Instruct-GGUF/resolve/main/LFM2.5-1.2B-Instruct-Q4_K_M.gguf",
        "size_mb": 790,
        "min_ram_mb": 2048,
        "tag": "📱 Phone+ · 2 GB RAM",
        "note": "Liquid AI's 1.2B hybrid — fast, good tool-style formatting, strong for its size.",
    },
    {
        "id": "qwen35-2b",
        "file": "Qwen3.5-2B-Q4_K_M.gguf",
        "name": "Qwen3.5 2B (Q4_K_M)",
        "url": "https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/main/Qwen3.5-2B-Q4_K_M.gguf",
        "size_mb": 1400,
        "min_ram_mb": 2048,
        "tag": "📱 Phone+ / PC · 2 GB RAM",
        "note": "Sweet-spot small Qwen: much smarter than the phone model once you have 2 GB.",
    },
    {
        "id": "ling-tiny",
        "file": "Ling-3.0-tiny-Q4_0.gguf",
        "name": "Ling 3.0 tiny (Q4_0)",
        "url": "https://huggingface.co/bartowski/Ling-3.0-tiny-GGUF/resolve/main/Ling-3.0-tiny-Q4_0.gguf",
        "size_mb": 1100,
        "min_ram_mb": 2048,
        "tag": "📱 Phone+ · 2 GB RAM",
        "note": "PocketPal's pick for a fast everyday chat model with a big context window.",
    },
    {
        "id": "lfm25-26b",
        "file": "LFM2.5-2.6B-Q4_K_M.gguf",
        "name": "LFM2.5 2.6B (Q4_K_M)",
        "url": "https://huggingface.co/LiquidAI/LFM2.5-2.6B-GGUF/resolve/main/LFM2.5-2.6B-Q4_K_M.gguf",
        "size_mb": 1700,
        "min_ram_mb": 2048,
        "tag": "📱 Phone+ / PC · 2 GB RAM",
        "note": "Liquid AI hybrid at 2.6B — quick long-context answers, good on-device manners.",
    },
    {
        "id": "qwen35-4b",
        "file": "Qwen3.5-4B-Q4_K_M.gguf",
        "name": "Qwen3.5 4B (Q4_K_M)",
        "url": "https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main/Qwen3.5-4B-Q4_K_M.gguf",
        "size_mb": 2600,
        "min_ram_mb": 4096,
        "tag": "💻 PC · 4 GB RAM",
        "note": "Proper reasoning quality for a phone-class file. PC or 4 GB+ phone territory.",
    },
    {
        "id": "phi4-mini",
        "file": "microsoft_Phi-4-mini-instruct-Q4_0.gguf",
        "name": "Phi-4-mini 3.8B (Q4_0)",
        "url": "https://huggingface.co/bartowski/microsoft_Phi-4-mini-instruct-GGUF/resolve/main/microsoft_Phi-4-mini-instruct-Q4_0.gguf",
        "size_mb": 2300,
        "min_ram_mb": 4096,
        "tag": "💻 PC · 4 GB RAM",
        "note": "Microsoft's small Phi — strong reasoning and math for its size.",
    },
    {
        "id": "ministral-3b",
        "file": "mistralai_Ministral-3-3B-Instruct-2512-Q4_K_M.gguf",
        "name": "Ministral 3 3B (Q4_K_M)",
        "url": "https://huggingface.co/bartowski/mistralai_Ministral-3-3B-Instruct-2512-GGUF/resolve/main/mistralai_Ministral-3-3B-Instruct-2512-Q4_K_M.gguf",
        "size_mb": 1950,
        "min_ram_mb": 4096,
        "tag": "💻 PC · 4 GB RAM",
        "note": "Mistral's edge model — fast, multilingual, good instruction following.",
    },
    {
        "id": "granite-42-3b",
        "file": "granite-4.2-3b-Q4_K_M.gguf",
        "name": "Granite 4.2 3B (Q4_K_M)",
        "url": "https://huggingface.co/ibm-granite/granite-4.2-3b-GGUF/resolve/main/granite-4.2-3b-Q4_K_M.gguf",
        "size_mb": 1950,
        "min_ram_mb": 4096,
        "tag": "💻 PC · 4 GB RAM",
        "note": "IBM Granite 4.2 — reliable enterprise-style chat and summaries.",
    },
    {
        "id": "tiny-aya",
        "file": "tiny-aya-global-q4_k_m.gguf",
        "name": "Tiny Aya Global (Q4_K_M)",
        "url": "https://huggingface.co/CohereLabs/tiny-aya-global-GGUF/resolve/main/tiny-aya-global-q4_k_m.gguf",
        "size_mb": 2100,
        "min_ram_mb": 4096,
        "tag": "💻 PC · 4 GB RAM",
        "note": "Cohere's multilingual tiny model — chats in 70+ languages, Nepali included.",
    },
    {
        "id": "gemma-3-4b",
        "file": "gemma-3-4b-it-Q4_K_M.gguf",
        "name": "Gemma 3 4B IT (Q4_K_M)",
        "url": "https://huggingface.co/ggml-org/gemma-3-4b-it-GGUF/resolve/main/gemma-3-4b-it-Q4_K_M.gguf",
        "size_mb": 2900,
        "min_ram_mb": 4096,
        "tag": "💻 PC · 4 GB RAM",
        "note": "The 4B Gemma 3 — excellent English, bigger embed keeps it hungry.",
    },
    {
        "id": "gemma-4-e4b",
        "file": "gemma-4-E4B-it-Q4_K_M.gguf",
        "name": "Gemma 4 E4B IT (Q4_K_M)",
        "url": "https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF/resolve/main/gemma-4-E4B-it-Q4_K_M.gguf",
        "size_mb": 2900,
        "min_ram_mb": 4096,
        "tag": "💻 PC · 4 GB RAM",
        "note": "Newest Gemma 4 effective-4B — PocketPal's flagship pick for 4 GB devices.",
    },
    {
        "id": "lfm25-8b-a1b",
        "file": "LFM2.5-8B-A1B-Q4_K_M.gguf",
        "name": "LFM2.5 8B-A1B MoE (Q4_K_M)",
        "url": "https://huggingface.co/LiquidAI/LFM2.5-8B-A1B-GGUF/resolve/main/LFM2.5-8B-A1B-Q4_K_M.gguf",
        "size_mb": 5100,
        "min_ram_mb": 8192,
        "tag": "💻 PC · 8 GB RAM",
        "note": "Mixture-of-experts: 8B total, ~1B active per token. Big download, very fast for its quality.",
    },
    {
        "id": "smolvlm-500m",
        "file": "SmolVLM-500M-Instruct-Q8_0.gguf",
        "name": "SmolVLM 500M (Q8_0) + vision",
        "url": "https://huggingface.co/ggml-org/SmolVLM-500M-Instruct-GGUF/resolve/main/SmolVLM-500M-Instruct-Q8_0.gguf",
        "size_mb": 640,
        "min_ram_mb": 1024,
        "tag": "👁 Vision · 1 GB RAM",
        "note": "PocketPal's tiny vision pick: attach a photo in chat and ask about it. Ships with its mmproj projector.",
        "mmproj": "mmproj-SmolVLM-500M-Instruct-Q8_0.gguf",
        "mmproj_url": "https://huggingface.co/ggml-org/SmolVLM-500M-Instruct-GGUF/resolve/main/mmproj-SmolVLM-500M-Instruct-Q8_0.gguf",
        "mmproj_size_mb": 110,
    },
    {
        "id": "lfm3-vl-2b",
        "file": "LFM3-VL-2B-Q8_0.gguf",
        "name": "LFM3-VL 2B (Q8_0) + vision",
        "url": "https://huggingface.co/LiquidAI/LFM3-VL-2B-GGUF/resolve/main/LFM3-VL-2B-Q8_0.gguf",
        "size_mb": 2300,
        "min_ram_mb": 4096,
        "tag": "👁 Vision · 4 GB RAM",
        "note": "Serious little vision model — photos, screenshots and documents. Includes its mmproj projector in the download.",
        "mmproj": "mmproj-LFM3-VL-2B-Q8_0.gguf",
        "mmproj_url": "https://huggingface.co/LiquidAI/LFM3-VL-2B-GGUF/resolve/main/mmproj-LFM3-VL-2B-Q8_0.gguf",
        "mmproj_size_mb": 450,
    },
    {
        "id": "bonsai-2-2b",
        "file": "Ternary-Bonsai-2-2B-Q2_0.gguf",
        "name": "Ternary Bonsai 2 2B (Q2_0) + vision",
        "url": "https://huggingface.co/prism-ml/Ternary-Bonsai-2-2B-gguf/resolve/main/Ternary-Bonsai-2-2B-Q2_0.gguf",
        "size_mb": 680,
        "min_ram_mb": 2048,
        "tag": "👁 Vision · 2 GB RAM",
        "note": "Ternary-weight 2B with vision — tiny file, surprisingly capable eye. Includes its mmproj projector.",
        "mmproj": "Ternary-Bonsai-2-2B-mmproj-Q8_0.gguf",
        "mmproj_url": "https://huggingface.co/prism-ml/Ternary-Bonsai-2-2B-gguf/resolve/main/Ternary-Bonsai-2-2B-mmproj-Q8_0.gguf",
        "mmproj_size_mb": 300,
    },
    {
        "id": "bonsai-2-4b",
        "file": "Ternary-Bonsai-2-4B-Q2_0.gguf",
        "name": "Ternary Bonsai 2 4B (Q2_0) + vision",
        "url": "https://huggingface.co/prism-ml/Ternary-Bonsai-2-4B-gguf/resolve/main/Ternary-Bonsai-2-4B-Q2_0.gguf",
        "size_mb": 1350,
        "min_ram_mb": 4096,
        "tag": "👁 Vision · 4 GB RAM",
        "note": "The 4B ternary vision sibling — small file, big brain. Includes its mmproj projector.",
        "mmproj": "Ternary-Bonsai-2-4B-mmproj-Q8_0.gguf",
        "mmproj_url": "https://huggingface.co/prism-ml/Ternary-Bonsai-2-4B-gguf/resolve/main/Ternary-Bonsai-2-4B-mmproj-Q8_0.gguf",
        "mmproj_size_mb": 350,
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
