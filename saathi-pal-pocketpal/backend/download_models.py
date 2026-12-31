#!/usr/bin/env python3
"""Download a phone-sized GGUF model for the lite chatbot (stdlib only).

Examples:
    python3 download_models.py                 # the 1 GB-RAM phone model (0.5B)
    python3 download_models.py --phone         # same, explicit
    python3 download_models.py --ram-mb 2048   # best model for 2 GB RAM
    python3 download_models.py --model phone-plus
    python3 download_models.py --model qwen2.5-3b-instruct-q4_k_m.gguf
    python3 download_models.py --list
    python3 download_models.py --mirror https://hf-mirror.com   # if HF is blocked

Downloads are resumable (HTTP Range into ``<file>.part``) and atomically
renamed on completion, so a dropped connection or a closed phone browser
never leaves a half-written ``.gguf`` in place.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from models_catalog import MODELS, detect_ram_mb, fits_ram, get_model, recommend  # noqa: E402

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DIR = os.environ.get("ARGON_MODELS_DIR") or os.path.join(BASE_DIR, "models")


def _open(url: str, offset: int, extra_headers: dict | None = None):
    headers = {"User-Agent": "argon-lite-chatbot/1.0"}
    if extra_headers:
        headers.update(extra_headers)
    if offset > 0:
        headers["Range"] = f"bytes={offset}-"
    req = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(req, timeout=60)


def download_file(url: str, dest: str, progress=None, chunk: int = 256 * 1024,
                  headers: dict | None = None) -> str:
    """Resumable download of ``url`` to ``dest`` via ``dest + '.part'``.

    ``progress(done_bytes, total_bytes)`` is called periodically when given.
    Returns the final path. Raises on HTTP/network errors (the .part file is
    kept so the next run resumes instead of starting over).
    """
    os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
    part = dest + ".part"
    offset = os.path.getsize(part) if os.path.exists(part) else 0

    try:
        resp = _open(url, offset, headers)
    except urllib.error.HTTPError as exc:
        if not (offset and exc.code == 416):
            raise
        # Stale .part from a different/older file (Range unsatisfiable):
        # discard it and restart cleanly instead of failing forever.
        try:
            os.remove(part)
        except OSError:
            pass
        offset = 0
        resp = _open(url, 0, headers)
    try:
        status = getattr(resp, "status", 200)
        if offset and status != 206:      # server ignored Range: start over
            offset = 0
        total_header = resp.headers.get("Content-Length")
        try:
            total = (int(total_header) + offset) if total_header else 0
        except ValueError:
            total = 0
        mode = "ab" if offset else "wb"
        done = offset
        with open(part, mode) as fh:
            while True:
                buf = resp.read(chunk)
                if not buf:
                    break
                fh.write(buf)
                done += len(buf)
                if progress:
                    progress(done, total)
    finally:
        resp.close()

    size = os.path.getsize(part)
    if size <= 0:
        raise IOError(f"download produced an empty file: {url}")
    if total and size != total:
        if size > total:  # corrupt/stale partial can never resume correctly
            try:
                os.remove(part)
            except OSError:
                pass
        raise IOError(f"download incomplete: got {size} of {total} bytes (rerun to resume)")
    with open(part, "rb") as fh:
        magic = fh.read(4)
    if magic != b"GGUF":  # e.g. an HTML error page saved as the model
        try:
            os.remove(part)
        except OSError:
            pass
        raise IOError(f"downloaded file is not a GGUF model (starts {magic!r})")
    os.replace(part, dest)
    return dest


def download_model(entry: dict, dest_dir: str = DEFAULT_DIR, progress=None, mirror: str | None = None,
                   headers: dict | None = None) -> str:
    """Download the entry's GGUF (skipping it when already present), plus
    its vision projector companion (``mmproj``/``mmproj_url``) when the
    entry has one — PocketPal-style VL models need both files to see
    photos, so one tap in the app fetches the pair."""
    def _url(u):
        return u.replace("https://huggingface.co", mirror.rstrip("/"), 1) if mirror else u

    dest = os.path.join(dest_dir, entry["file"])
    if os.path.isfile(dest) and os.path.getsize(dest) > 50_000_000:
        base = os.path.getsize(dest)
        if progress:
            progress(base, base)
    else:
        download_file(_url(entry["url"]), dest, progress=progress, headers=headers)
        base = os.path.getsize(dest)

    mm_file, mm_url = entry.get("mmproj"), entry.get("mmproj_url")
    if mm_file and mm_url:
        mm_dest = os.path.join(dest_dir, mm_file)
        if not (os.path.isfile(mm_dest) and os.path.getsize(mm_dest) > 5_000_000):
            def _prog(done, total, _b=base):
                if progress:
                    progress(_b + done, (_b + total) if total else 0)
            download_file(_url(mm_url), mm_dest, progress=_prog, headers=headers)
    return dest


def _resolve_entry(args) -> dict:
    if args.model:
        entry = get_model(args.model)
        if entry is None:
            raise SystemExit(f"unknown model: {args.model!r} (try --list)")
        return entry
    if args.ram_mb:
        return recommend(args.ram_mb)
    return MODELS[0]  # default: the 1 GB-RAM phone model


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Download a lite-chatbot GGUF model")
    ap.add_argument("--model", help="catalog id (phone, phone-plus, gemma-1b, pc) or .gguf filename")
    ap.add_argument("--phone", action="store_true", help="(default) the 0.5B model for 1 GB RAM phones")
    ap.add_argument("--ram-mb", type=float, default=None, help="pick the best model for this much device RAM")
    ap.add_argument("--dir", default=DEFAULT_DIR, help="models directory (default: ./models)")
    ap.add_argument("--mirror", default=None, help="HF mirror base, e.g. https://hf-mirror.com")
    ap.add_argument("--list", action="store_true", help="list catalog and exit")
    args = ap.parse_args(argv)

    detected = detect_ram_mb()
    if args.list:
        print(f"detected RAM: {int(detected)} MB" if detected else "detected RAM: unknown")
        for m in MODELS:
            installed = os.path.isfile(os.path.join(args.dir, m["file"]))
            print(f"  {m['id']:<11} {m['tag']:<26} ~{m['size_mb']} MB  "
                  f"{'installed' if installed else 'not downloaded'}  {m['file']}")
        return 0

    entry = _resolve_entry(args)
    dest = os.path.join(args.dir, entry["file"])
    mm_dest = os.path.join(args.dir, entry["mmproj"]) if entry.get("mmproj") else None
    mm_missing = bool(entry.get("mmproj")) and not (
        mm_dest and os.path.isfile(mm_dest) and os.path.getsize(mm_dest) > 5_000_000)
    if os.path.isfile(dest) and os.path.getsize(dest) > 50_000_000 and not mm_missing:
        print(f"already downloaded: {dest} ({os.path.getsize(dest)/1e6:.0f} MB)")
        return 0

    if detected and not fits_ram(entry, detected):
        print(f"warning: {entry['name']} wants ~{entry['min_ram_mb']} MB device RAM; "
              f"this device reports {int(detected)} MB. The 0.5B phone model is safer.")

    print(f"downloading {entry['name']} (~{entry['size_mb']} MB) -> {dest}")
    last = [0.0]

    def _progress(done, total):
        now = time.time()
        if now - last[0] < 0.5 and done != total:
            return
        last[0] = now
        pct = f"{done * 100 / total:5.1f}%" if total else "     "
        print(f"\r  {pct}  {done/1e6:7.1f} / {(total or done)/1e6:7.1f} MB", end="", flush=True)

    try:
        path = download_model(entry, args.dir, progress=_progress, mirror=args.mirror)
    except Exception as exc:
        print(f"\ndownload failed: {exc}")
        print("check your internet connection and rerun — the download resumes from "
              "the .part file. If huggingface.co is blocked on your network, try:")
        print("  python3 download_models.py --mirror https://hf-mirror.com")
        return 1
    print(f"\ndone: {path} ({os.path.getsize(path)/1e6:.0f} MB)")
    if entry.get("mmproj"):
        print(f"vision projector: {os.path.join(args.dir, entry['mmproj'])}")
    print("run the chatbot with:  python3 app.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
