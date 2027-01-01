# Copied from loginsilent1/buddy (assistant/voice.py) — stdlib WAV helpers.
"""Voice-message helpers: make phone audio cheap to understand, fast to answer.

The phone records 16 kHz mono PCM already, but other clients (browser, old app
versions) may send 44.1 kHz stereo — Vosk only wants 16 kHz mono. Instead of
loading numpy/scipy we do the cheapest correct thing: down-mix + decimate.
"""
import io
import wave

TARGET_RATE = 16000


def _read_wav(raw):
    """Return (frames_bytes, channels, sample_width, rate) or None."""
    try:
        with wave.open(io.BytesIO(raw), "rb") as w:
            return (w.readframes(w.getnframes()), w.getnchannels(),
                    w.getsampwidth(), w.getframerate())
    except Exception:
        return None


def _to_mono16(frames, width, channels):
    """Any 16-bit PCM stream → array('h') mono samples."""
    import array
    if width != 2:
        return None
    samples = array.array("h")
    samples.frombytes(frames[:len(frames) - (len(frames) % (2 * channels))])
    if channels == 1:
        return samples
    mono = array.array("h", [0]) * (len(samples) // channels)
    for i in range(len(mono)):
        base = i * channels
        total = 0
        for c in range(channels):
            total += samples[base + c]
        mono[i] = int(total / channels)
    return mono


def resample(values, rate, target=TARGET_RATE):
    """Linear-interpolation resampler — exact target rate, duration preserved.

    Pure stdlib on purpose: no numpy on the user's 8 GB PC, and clips are short.
    """
    import array
    n_in = len(values)
    if n_in == 0 or not rate or rate == target:
        return values, rate
    n_out = max(1, int(round(n_in * target / rate)))
    if n_in == 1:
        return array.array("h", [values[0]]), target
    out = array.array("h", [0]) * n_out
    step = (n_in - 1) / max(1, n_out - 1)
    for i in range(n_out):
        pos = i * step
        left = int(pos)
        right = min(left + 1, n_in - 1)
        frac = pos - left
        out[i] = int(values[left] + (values[right] - values[left]) * frac)
    return out, target


def normalise_wav(raw, max_seconds=30.0):
    """Return 16 kHz mono 16-bit WAV bytes (or the original if it already is)."""
    parsed = _read_wav(raw)
    if parsed is None:
        return raw                     # not a WAV — let the STT layer complain
    frames, channels, width, rate = parsed
    orig_len = len(frames)

    limit = int(rate * max_seconds) * width * channels
    if limit and len(frames) > limit:
        frames = frames[:limit]        # a voice command is never a podcast

    if rate == TARGET_RATE and channels == 1 and width == 2 and len(frames) == orig_len:
        return raw                     # already perfect and not trimmed

    mono = _to_mono16(frames, width, channels)
    if mono is None:
        return raw                          # 8-bit/24-bit: leave it to the STT layer
    samples, new_rate = resample(mono, rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(new_rate or TARGET_RATE)
        w.writeframes(samples.tobytes())
    return buf.getvalue()


def duration_ms(wav_bytes):
    """How long the clip is, in ms (0 when unknown)."""
    parsed = _read_wav(wav_bytes)
    if not parsed:
        return 0
    frames, channels, width, rate = parsed
    if not rate or not width or not channels:
        return 0
    return int(len(frames) / (rate * width * channels) * 1000)


def latency_line(info):
    """'heard in 380 ms · answered in 4 ms · total 0.5 s' for the UI."""
    stt = info.get("stt_ms")
    ans = info.get("answer_ms")
    total = info.get("total_ms")
    bits = []
    if stt is not None:
        bits.append(f"heard in {stt} ms")
    if ans is not None:
        bits.append(f"answered in {ans} ms")
    if total is not None:
        bits.append(f"total {total / 1000:.1f} s")
    return " · ".join(bits)
