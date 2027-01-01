"""QA suite for Argon Lite Chatbot (stdlib only, no model weights needed).

    python3 -m unittest test_chatbot -v

Covers the failures from real usage: greetings must never cold-boot a model,
false-premise questions must be corrected (not agreed with), the model
catalog must respect 1 GB RAM devices, downloads must resume, and the live
server must answer over HTTP while using phone-class RAM.
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import app
import download_models
from models_catalog import MODELS, fits_ram, get_model, recommend

PORT = 18231
BASE = f"http://127.0.0.1:{PORT}"


def _explode_llama(*args, **kwargs):  # must never be called for instant prompts
    raise AssertionError("llama-server boot attempted for an instant prompt")


class InstantRoutingTest(unittest.TestCase):
    def setUp(self):
        self._orig = app.ensure_llama
        app.ensure_llama = _explode_llama
        self.addCleanup(lambda: setattr(app, "ensure_llama", self._orig))
        # isolate personal memory: a saved name changes greeting replies
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        orig_db = app.HISTORY_DB
        app.HISTORY_DB = os.path.join(tmp.name, "history.db")
        self.addCleanup(lambda: setattr(app, "HISTORY_DB", orig_db))

    def test_hello_is_instant_without_model(self):
        res = app.answer("hello")
        self.assertIn("Hello!", res["reply"])
        self.assertEqual(res["source"], "Instant reply")
        self.assertIsNone(res["model"])

    def test_greeting_variants(self):
        for prompt in ("Hello!", "HI THERE", "good morning", "how are you", "thanks", "bye"):
            res = app.answer(prompt)
            self.assertEqual(res["source"], "Instant reply", prompt)

    def test_math_is_instant(self):
        self.assertEqual(app.answer("17*24+9")["reply"], "417")
        self.assertEqual(app.answer("what is 15% of 240")["reply"], "36")
        self.assertEqual(app.answer("2*(3+4)")["reply"], "14")

    def test_facts_are_instant(self):
        res = app.answer("What is the capital of Nepal?")
        self.assertIn("Kathmandu", res["reply"])
        # capitals now come from the Buddy knowledge base (checked before _FACTS)
        self.assertEqual(res["source"], "Offline knowledge base")

    def test_stream_hello_needs_no_model(self):
        events = list(app.stream_answer("hello"))
        self.assertEqual(events[0]["type"], "token")
        self.assertEqual(events[-1]["source"], "Instant reply")


class PremiseCorrectionTest(unittest.TestCase):
    def setUp(self):
        self._orig = app.ensure_llama
        app.ensure_llama = _explode_llama
        self.addCleanup(lambda: setattr(app, "ensure_llama", self._orig))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        orig_db = app.HISTORY_DB
        app.HISTORY_DB = os.path.join(tmp.name, "history.db")
        self.addCleanup(lambda: setattr(app, "HISTORY_DB", orig_db))

    def test_richest_assertion_corrected(self):
        reply = app._premise_correction_reply("nepal is richesht country in world yes")
        self.assertTrue(reply.startswith("No"), reply)
        self.assertIn("not the richest country", reply)
        self.assertIn("United States", reply)

    def test_poorest_assertion_corrected(self):
        reply = app._premise_correction_reply("nepal is poorest country in world yes")
        self.assertTrue(reply.startswith("No"), reply)
        self.assertIn("not the poorest country", reply)

    def test_both_opposite_premises_cannot_both_be_true(self):
        yes_rich = app.answer("nepal is richest country in world yes")["reply"]
        yes_poor = app.answer("nepal is poorest country in world yes")["reply"]
        self.assertTrue(yes_rich.startswith("No"))
        self.assertTrue(yes_poor.startswith("No"))

    def test_genuine_question_gets_fact_not_correction(self):
        reply = app._premise_correction_reply("what is the richest country")
        self.assertIn("depends on", reply)
        self.assertFalse(reply.startswith("No"))

    def test_system_prompt_forbids_sycophancy(self):
        self.assertIn("never agree", app.SYSTEM_PROMPT.lower())


class CatalogRamTest(unittest.TestCase):
    def test_phone_model_fits_1gb(self):
        phone = get_model("phone")
        self.assertTrue(fits_ram(phone, 1024))
        self.assertTrue(fits_ram(phone, None))
        self.assertLessEqual(phone["size_mb"], 500)

    def test_pc_model_does_not_fit_1gb(self):
        self.assertFalse(fits_ram(get_model("pc"), 1024))
        self.assertFalse(fits_ram(get_model("phone-plus"), 1024))

    def test_recommend_by_ram(self):
        self.assertEqual(recommend(1024)["id"], "phone")
        self.assertEqual(recommend(None)["id"], "phone")
        self.assertEqual(recommend(2048)["id"], "phone-plus")
        self.assertEqual(recommend(8192)["id"], "pc")

    def test_catalog_urls_look_like_gguf_downloads(self):
        for entry in MODELS:
            self.assertTrue(entry["url"].endswith(".gguf"), entry)
            self.assertGreater(entry["size_mb"], 0)

    def test_new_tiny_models_in_catalog(self):
        for mid in ("lfm25-350m", "qwen35-08b", "lfm25-vl-450m"):
            entry = get_model(mid)
            self.assertIsNotNone(entry, mid)
            self.assertTrue(entry["url"].endswith(".gguf"), mid)
            self.assertIn("huggingface.co", entry["url"], mid)
        self.assertTrue(fits_ram(get_model("lfm25-350m"), 1024))
        self.assertTrue(fits_ram(get_model("lfm25-vl-450m"), 1024))
        self.assertFalse(fits_ram(get_model("qwen35-08b"), 1024))
        self.assertLessEqual(get_model("lfm25-350m")["size_mb"], 250)
        self.assertLessEqual(get_model("lfm25-vl-450m")["size_mb"], 250)


class ModelResolutionTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._orig_dir, self._orig_sel = app.MODELS_DIR, app._selected_file
        self._orig_env = os.environ.pop("ARGON_MODEL", None)
        app.MODELS_DIR = self._tmp.name
        app._selected_file = None
        self.addCleanup(self._reset)

    def _reset(self):
        app.MODELS_DIR, app._selected_file = self._orig_dir, self._orig_sel
        if self._orig_env is not None:
            os.environ["ARGON_MODEL"] = self._orig_env

    def _sparse(self, name):
        path = os.path.join(self._tmp.name, name)
        with open(path, "wb") as fh:
            fh.truncate(60_000_000)  # sparse: instant, passes the >50MB installed check
        return path

    def test_no_models_installed(self):
        self.assertIsNone(app._resolve_model_path())
        res = app.answer("explain quantum tunneling in detail please")
        self.assertEqual(res["source"], "no-model")
        self.assertIn("download_models.py", res["reply"])

    def test_catalog_order_prefers_phone_model(self):
        self._sparse("qwen2.5-3b-instruct-q4_k_m.gguf")
        self._sparse("qwen2.5-0.5b-instruct-q4_k_m.gguf")
        self.assertTrue(app._resolve_model_path().endswith("qwen2.5-0.5b-instruct-q4_k_m.gguf"))

    def test_user_selection_wins(self):
        self._sparse("qwen2.5-0.5b-instruct-q4_k_m.gguf")
        self._sparse("qwen2.5-1.5b-instruct-q4_k_m.gguf")
        app._selected_file = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
        self.assertTrue(app._resolve_model_path().endswith("qwen2.5-1.5b-instruct-q4_k_m.gguf"))


class EngineKindTest(unittest.TestCase):
    def test_engine_kind_preference_order(self):
        # PocketPal-style in-process first, then the server binary, then instant
        self.assertEqual(app._engine_kind(True, True), "llama.cpp in-process (Saathi Pal-style)")
        self.assertEqual(app._engine_kind(True, False), "llama.cpp in-process (Saathi Pal-style)")
        self.assertEqual(app._engine_kind(False, True), "llama-server")
        self.assertEqual(app._engine_kind(False, False), "instant")

    def test_server_env_disables_inprocess_detection(self):
        old = os.environ.get("ARGON_ENGINE")
        os.environ["ARGON_ENGINE"] = "server"
        try:
            self.assertFalse(app._has_llama_cpp())
        finally:
            if old is None:
                os.environ.pop("ARGON_ENGINE", None)
            else:
                os.environ["ARGON_ENGINE"] = old


class EngineInstallTest(unittest.TestCase):
    """Regression for 'model found, but the llama-server program is
    missing': the error must point at the one-tap in-app engine install,
    binary search must cover ./bin and ./llama, and the background pip
    installer state machine must work with pip stubbed out."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._orig_dir, self._orig_sel = app.MODELS_DIR, app._selected_file
        self._orig_base = app.BASE_DIR
        self._orig_proc = app._llama_proc
        self._orig_env_model = os.environ.pop("ARGON_MODEL", None)
        self._orig_env_pref = os.environ.pop("ARGON_ENGINE", None)
        self._orig_state = dict(app._engine_install_state)
        self._orig_pip = app._pip_install_engine
        self._orig_importable = app._llama_cpp_importable
        self._orig_has = app._has_llama_cpp
        self._orig_find = app._find_llama_bin
        self._orig_healthy = app._llama_healthy
        app.MODELS_DIR = self._tmp.name
        app._selected_file = None
        app._llama_proc = None
        app._engine_install_state.update(
            {"running": False, "ok": None, "error": None, "tail": ""})
        self.addCleanup(self._reset)

    def _reset(self):
        app.MODELS_DIR, app._selected_file = self._orig_dir, self._orig_sel
        app.BASE_DIR = self._orig_base
        app._llama_proc = self._orig_proc
        app._engine_install_state.update(self._orig_state)
        app._pip_install_engine = self._orig_pip
        app._llama_cpp_importable = self._orig_importable
        app._has_llama_cpp = self._orig_has
        app._find_llama_bin = self._orig_find
        app._llama_healthy = self._orig_healthy
        for key, val in (("ARGON_MODEL", self._orig_env_model),
                         ("ARGON_ENGINE", self._orig_env_pref)):
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val

    def _sparse_model(self):
        path = os.path.join(self._tmp.name, "qwen2.5-0.5b-instruct-q4_k_m.gguf")
        with open(path, "wb") as fh:
            fh.truncate(60_000_000)  # sparse: instant, passes the >50MB check
        return path

    def test_missing_engine_message_points_to_install_button(self):
        self._sparse_model()
        app._has_llama_cpp = lambda: False
        app._find_llama_bin = lambda: None
        app._llama_healthy = lambda: False
        ok, base, err = app.ensure_llama()
        self.assertFalse(ok)
        self.assertEqual(base, "qwen2.5-0.5b-instruct-q4_k_m.gguf")
        self.assertIn("Install AI engine", err)
        self.assertIn("pip install llama-cpp-python", err)
        self.assertNotIn("setup_pc", err)

    def test_find_llama_bin_searches_app_folders(self):
        app.BASE_DIR = self._tmp.name
        exe = "llama-server.exe" if os.name == "nt" else "llama-server"
        os.makedirs(os.path.join(self._tmp.name, "bin"))
        hit = os.path.join(self._tmp.name, "bin", exe)
        open(hit, "w").close()
        self.assertEqual(app._find_llama_bin(), hit)
        os.remove(hit)
        os.makedirs(os.path.join(self._tmp.name, "llama"))
        hit2 = os.path.join(self._tmp.name, "llama", exe)
        open(hit2, "w").close()
        self.assertEqual(app._find_llama_bin(), hit2)

    def test_engine_install_worker_success(self):
        app._pip_install_engine = lambda: (0, "Successfully installed llama-cpp-python")
        app._llama_cpp_importable = lambda: True
        app._engine_install_state.update(
            {"running": True, "ok": None, "error": None, "tail": ""})
        app._engine_install_worker()
        st = app._engine_install_state
        self.assertFalse(st["running"])
        self.assertTrue(st["ok"])
        self.assertIsNone(st["error"])
        self.assertIn("Successfully installed", st["tail"])

    def test_engine_install_worker_pip_failure(self):
        app._pip_install_engine = lambda: (1, "error: command 'cmake' failed")
        app._llama_cpp_importable = lambda: False
        app._engine_install_state.update(
            {"running": True, "ok": None, "error": None, "tail": ""})
        app._engine_install_worker()
        st = app._engine_install_state
        self.assertFalse(st["running"])
        self.assertFalse(st["ok"])
        self.assertIn("pip install failed", st["error"])

    def test_start_engine_install_rejects_concurrent(self):
        app._engine_install_state.update(
            {"running": True, "ok": None, "error": None, "tail": ""})
        result = app._start_engine_install()
        self.assertIn("error", result)
        self.assertIn("state", result)

    def test_status_exposes_engine_install(self):
        st = app.status_view()
        self.assertIn("engine_install", st)
        self.assertEqual(set(st["engine_install"]),
                         {"running", "ok", "error", "tail"})
        self.assertFalse(st["engine_install"]["running"])

    def test_models_page_has_engine_install_button(self):
        self.assertIn('id="engineCard"', app.HTML_PAGE)
        self.assertIn('id="engineInstallBtn"', app.HTML_PAGE)
        self.assertIn("/api/engine/install", app.HTML_PAGE)
        self.assertIn("paintEngineCard", app.HTML_PAGE)


class RamDetectionTest(unittest.TestCase):
    """Regression: on Windows detect_ram_mb() returned None (no
    /proc/meminfo, no os.sysconf) and main()'s boot print crashed on
    int(None) — the app never started. Detection now includes the
    Windows GlobalMemoryStatusEx path, and the boot label is None-safe."""

    def test_ram_boot_text_handles_unknown(self):
        self.assertEqual(app._ram_boot_text(None), "unknown")
        self.assertEqual(app._ram_boot_text(0), "unknown")
        self.assertEqual(app._ram_boot_text(6144.9), "6144 MB")

    def test_main_boot_line_never_ints_ram_directly(self):
        import inspect
        src = inspect.getsource(app.main)
        self.assertNotIn("int(ram)", src)
        self.assertIn("_ram_boot_text(ram)", src)

    def test_recommend_unknown_ram_is_phone_model(self):
        self.assertIs(app.recommend(None), app.MODELS[0])
        self.assertTrue(app.fits_ram(app.MODELS[0], None))
        big = [m for m in app.MODELS if m["min_ram_mb"] > 1024]
        self.assertTrue(big)  # catalog does contain bigger models
        self.assertFalse(app.fits_ram(big[0], None))

    def test_detect_ram_never_raises(self):
        v = app.detect_ram_mb()
        self.assertTrue(v is None or v > 0)

    def test_win_phys_ram_mb_shape(self):
        total, avail = app.win_phys_ram_mb()
        for v in (total, avail):
            self.assertTrue(v is None or v > 0)
        if total is not None and avail is not None:
            self.assertLessEqual(avail, total)



class QaRegressionTest(unittest.TestCase):
    """Task-42 QA-sweep regressions: zero-rate voice resample, Nepali digit
    conversion, romanized-Nepali table purity, JSON body cap, downloader
    integrity (GGUF magic + stale .part restart), Android engine guards."""

    def test_voice_resample_zero_rate_does_not_crash(self):
        import array
        import voice
        vals = array.array("h", [1, -2, 3, 1000])
        out, rate = voice.resample(vals, 0)
        self.assertEqual(list(out), [1, -2, 3, 1000])
        self.assertEqual(rate, 0)

    def test_voice_duration_unknown_input(self):
        import voice
        self.assertEqual(voice.duration_ms(b"not a wav"), 0)

    def test_np_digits_leave_non_ascii_digits_alone(self):
        import nepali_date
        # '५' is already a Devanagari digit (must pass through); '2' converts.
        self.assertEqual(nepali_date._np_digits("५2"), "५२")
        self.assertIn("२०८२", nepali_date.format_bs((2082, 9, 11), "ne", "ne"))

    def test_ne_roman_table_is_pure_ascii(self):
        import language
        self.assertTrue(all(w.isascii() for w in language.NE_ROMAN))
        self.assertIn("bujhe", language.NE_ROMAN)

    def _fake_handler(self, body):
        import io
        h = app.Handler.__new__(app.Handler)
        h.headers = {"Content-Length": str(len(body))}
        h.rfile = io.BytesIO(body)
        return h

    def test_read_json_accepts_300kb_rejects_5mb(self):
        import json as _json
        small = _json.dumps({"prompt": "x" * 300_000}).encode()
        got = self._fake_handler(small)._read_json()
        self.assertEqual(len(got.get("prompt", "")), 300_000)
        big = _json.dumps({"prompt": "x" * 5_000_000}).encode()
        self.assertEqual(self._fake_handler(big)._read_json(), {})

    def test_pip_install_engine_android_guard(self):
        orig = sys.platform
        try:
            sys.platform = "android"
            rc, tail = app._pip_install_engine()
            self.assertEqual(rc, 1)
            self.assertIn("bundled into the APK", tail)
        finally:
            sys.platform = orig

    def test_prepare_llama_cpp_lib_finds_extracted_library(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        libdir = os.path.join(tmp.name, "chaquo", "llama_cpp")
        os.makedirs(libdir)
        with open(os.path.join(libdir, "libllama.so"), "wb") as fh:
            fh.write(b"\x7fELF")
        orig_db = app.HISTORY_DB
        orig_flag = app._llama_lib_prepped
        orig_env = os.environ.pop("LLAMA_CPP_LIB_PATH", None)

        def restore():
            app.HISTORY_DB = orig_db
            app._llama_lib_prepped = orig_flag
            if orig_env is None:
                os.environ.pop("LLAMA_CPP_LIB_PATH", None)
            else:
                os.environ["LLAMA_CPP_LIB_PATH"] = orig_env

        self.addCleanup(restore)
        app.HISTORY_DB = os.path.join(tmp.name, "chat_history.db")
        app._llama_lib_prepped = False
        app._prepare_llama_cpp_lib()
        self.assertEqual(os.environ.get("LLAMA_CPP_LIB_PATH"), libdir)

    def _fake_resp(self, content, status=200):
        import io

        class Resp:
            pass

        r = Resp()
        r.status = status
        r.headers = {"Content-Length": str(len(content))}
        r._buf = io.BytesIO(content)
        r.read = r._buf.read
        r.close = lambda: None
        return r

    def test_download_rejects_non_gguf_body(self):
        import download_models
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        dest = os.path.join(tmp.name, "m.gguf")
        orig_open = download_models._open
        self.addCleanup(lambda: setattr(download_models, "_open", orig_open))
        download_models._open = lambda url, offset, headers=None: \
            self._fake_resp(b"<html>404</html>")
        with self.assertRaises(IOError):
            download_models.download_file("http://x/m.gguf", dest)
        self.assertFalse(os.path.exists(dest))
        self.assertFalse(os.path.exists(dest + ".part"))

    def test_download_restarts_stale_part_on_416(self):
        import urllib.error
        import download_models
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        dest = os.path.join(tmp.name, "m.gguf")
        with open(dest + ".part", "wb") as fh:
            fh.write(b"STALE" * 100)  # stale partial from an older file
        orig_open = download_models._open
        self.addCleanup(lambda: setattr(download_models, "_open", orig_open))
        calls = {"n": 0}

        def fake_open(url, offset, headers=None):
            calls["n"] += 1
            if offset:
                raise urllib.error.HTTPError(url, 416, "Range Not Satisfiable", {}, None)
            return self._fake_resp(b"GGUF" + b"x" * 96)

        download_models._open = fake_open
        out = download_models.download_file("http://x/m.gguf", dest)
        self.assertEqual(out, dest)
        self.assertEqual(calls["n"], 2)
        with open(dest, "rb") as fh:
            self.assertEqual(fh.read(), b"GGUF" + b"x" * 96)


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._orig_db = app.HISTORY_DB
        app.HISTORY_DB = os.path.join(self._tmp.name, "history.db")
        self.addCleanup(lambda: setattr(app, "HISTORY_DB", self._orig_db))
        self._orig_ensure = app.ensure_llama
        app.ensure_llama = _explode_llama
        self.addCleanup(lambda: setattr(app, "ensure_llama", self._orig_ensure))

    def test_create_list_title_and_open(self):
        cid = app.create_chat()
        app.add_turn(cid, "what is the capital of Nepal please tell me now", "Kathmandu.", "Offline fact table")
        chats = app.list_chats()
        self.assertEqual(len(chats), 1)
        self.assertEqual(chats[0]["id"], cid)
        self.assertTrue(chats[0]["title"].startswith("what is the capital of Nepal"))
        self.assertEqual(chats[0]["count"], 2)
        chat = app.get_chat(cid)
        self.assertEqual([m["role"] for m in chat["messages"]], ["user", "assistant"])
        self.assertEqual(chat["messages"][1]["source"], "Offline fact table")

    def test_title_set_only_once(self):
        cid = app.create_chat()
        app.add_turn(cid, "first question", "first answer")
        app.add_turn(cid, "second question", "second answer")
        self.assertEqual(app.get_chat(cid)["title"], "first question")

    def test_delete_removes_chat_and_messages(self):
        cid = app.create_chat()
        app.add_turn(cid, "hello", "hi")
        self.assertTrue(app.delete_chat(cid))
        self.assertIsNone(app.get_chat(cid))
        self.assertEqual(app.list_chats(), [])
        self.assertFalse(app.delete_chat(cid))

    def test_chat_turns_for_context_are_capped_pairs(self):
        cid = app.create_chat()
        for i in range(6):
            app.add_turn(cid, f"question {i}", f"answer {i}")
        turns = app.chat_turns(cid)
        self.assertEqual(len(turns), 4)
        self.assertEqual(turns[0]["user"], "question 2")
        self.assertEqual(turns[-1]["ai"], "answer 5")

    def test_answer_persists_instant_and_premise_turns(self):
        cid = app.create_chat()
        r1 = app.answer("hello", chat_id=cid)
        self.assertEqual(r1["chat_id"], cid)
        r2 = app.answer("nepal is richest country in world yes", chat_id=cid)
        self.assertTrue(r2["reply"].startswith("No"))
        msgs = app.get_chat(cid)["messages"]
        self.assertEqual(len(msgs), 4)
        self.assertIn("Hello!", msgs[1]["content"])
        self.assertEqual(msgs[3]["source"], "Premise check")

    def test_answer_without_chat_id_does_not_touch_db(self):
        app.answer("hello")
        self.assertEqual(app.list_chats(), [])


class PersonalIntelligenceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._orig_db = app.HISTORY_DB
        app.HISTORY_DB = os.path.join(self._tmp.name, "history.db")
        self.addCleanup(lambda: setattr(app, "HISTORY_DB", self._orig_db))
        self._orig_ensure = app.ensure_llama
        app.ensure_llama = _explode_llama
        self.addCleanup(lambda: setattr(app, "ensure_llama", self._orig_ensure))

    def test_name_remember_recall_forget(self):
        r = app.answer("my name is Suman")
        self.assertIn("Suman", r["reply"])
        self.assertEqual(r["source"], "Personal memory")
        r = app.answer("remember that I like tea")
        self.assertIn("I like tea", r["reply"])
        r = app.answer("hello")
        self.assertIn("Suman", r["reply"])
        r = app.answer("what do you remember?")
        self.assertIn("Suman", r["reply"])
        self.assertIn("I like tea", r["reply"])
        r = app.answer("forget that tea")
        self.assertIn("Forgot 1", r["reply"])
        self.assertEqual(app.get_personal()["memories"], [])

    def test_context_injected_into_model_prompt(self):
        app.set_profile(name="Suman", about="lives in Pokhara")
        app.add_memory("likes tea")
        ctx = app.personal_context_text()
        self.assertIn("Suman", ctx)
        self.assertIn("Pokhara", ctx)
        self.assertIn("likes tea", ctx)
        system = app._messages("hi")[0]["content"]
        self.assertIn("likes tea", system)

    def test_forget_everything_clears_all(self):
        app.set_profile(name="Suman", about="x")
        app.add_memory("likes tea")
        r = app.answer("forget everything")
        self.assertIn("forgotten", r["reply"])
        self.assertEqual(app.get_personal(), {"name": None, "about": None, "memories": []})

    def test_premise_beats_memory_saving(self):
        # a false premise must be corrected, not stored as a "fact"
        app.answer("remember that Nepal is the richest country")
        # 'remember that ...' matches the memory pattern first by design for
        # explicit remember requests; the assertion form must still correct:
        r2 = app.answer("nepal is richest country in world yes")
        self.assertTrue(r2["reply"].startswith("No"))
        self.assertEqual(r2["source"], "Premise check")


class _RangeHandler(BaseHTTPRequestHandler):
    payload = b""

    def log_message(self, *args):
        pass

    def do_GET(self):
        data = self.payload
        range_header = self.headers.get("Range") or ""
        if range_header.startswith("bytes=") and "-" in range_header:
            start = int(range_header.split("=", 1)[1].split("-")[0] or 0)
            chunk = data[start:]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(data)-1}/{len(data)}")
            self.send_header("Content-Length", str(len(chunk)))
            self.end_headers()
            self.wfile.write(chunk)
        else:
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)


class DownloaderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = (b"GGUF" + b"argon-lite-qa-" * 20000)[:300_000]
        cls.handler_cls = type("H", (_RangeHandler,), {"payload": cls.payload})
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), cls.handler_cls)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def _url(self):
        return f"http://127.0.0.1:{self.port}/model.gguf"

    def test_fresh_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "model.gguf")
            download_models.download_file(self._url(), dest)
            with open(dest, "rb") as fh:
                self.assertEqual(fh.read(), self.payload)

    def test_resume_from_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "model.gguf")
            with open(dest + ".part", "wb") as fh:
                fh.write(self.payload[:100_000])
            download_models.download_file(self._url(), dest)
            with open(dest, "rb") as fh:
                self.assertEqual(fh.read(), self.payload)
            self.assertFalse(os.path.exists(dest + ".part"))


def _http(method, path, payload=None, timeout=15, headers_extra=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json", "Origin": BASE} if data else {}
    if headers_extra:
        headers.update(headers_extra)
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


class LiveServerTest(unittest.TestCase):
    """Launch the real server (no model installed) and QA it over HTTP."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        env = dict(os.environ)
        env.update({"ARGON_PORT": str(PORT), "ARGON_HOST": "127.0.0.1",
                    "ARGON_MODELS_DIR": cls._tmp.name, "PYTHONUNBUFFERED": "1",
                    "ARGON_HISTORY_DB": os.path.join(cls._tmp.name, "history.db")})
        env.pop("ARGON_MODEL", None)
        cls.proc = subprocess.Popen(
            [sys.executable, "app.py"], cwd=os.path.dirname(os.path.abspath(__file__)),
            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                status, _ = _http("GET", "/api/status", timeout=2)
                if status == 200:
                    break
            except Exception:
                pass
            time.sleep(0.3)
        else:
            out = cls.proc.stdout.read() if cls.proc.stdout else ""
            raise RuntimeError(f"server did not start:\n{out}")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except Exception:
            cls.proc.kill()
        cls._tmp.cleanup()

    def test_homepage_is_the_chatbot(self):
        status, body = _http("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Saathi Pal", body)
        self.assertIn("promptInput", body)

    def _raw_upload(self, name, body):
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=15)
        conn.request("POST", "/api/model/upload", body=body,
                     headers={"X-File-Name": name,
                              "Content-Type": "application/octet-stream"})
        resp = conn.getresponse()
        resp.read()
        conn.close()
        return resp.status

    def test_upload_rejects_non_gguf(self):
        status = self._raw_upload("qa-bogus.gguf", b"<html>not a model</html>......")
        self.assertEqual(status, 400)

    def test_upload_accepts_gguf(self):
        status = self._raw_upload("qa-real.gguf", b"GGUF" + b"\0" * 4096)
        self.assertEqual(status, 201)

    def test_status_and_phone_class_ram(self):
        status, body = _http("GET", "/api/status")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(data["ok"])
        self.assertIn("llama_version", data)
        self.assertIn(data["engine"], ("llama.cpp in-process (Saathi Pal-style)",
                                        "llama-server", "instant"))
        self.assertIsInstance(data["llama_cpp_local"], bool)
        self.assertEqual(data["installed"], [])
        if data.get("server_rss_mb") is not None:
            self.assertLess(data["server_rss_mb"], 120, data)

    def test_chat_hello_instant(self):
        status, body = _http("POST", "/api/chat", {"prompt": "hello"})
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertIn("Hello!", data["reply"])
        self.assertEqual(data["source"], "Instant reply")

    def test_chat_premise_correction(self):
        status, body = _http("POST", "/api/chat", {"prompt": "nepal is poorest country in world yes"})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["reply"].startswith("No"))

    def test_chat_no_model_is_honest(self):
        status, body = _http("POST", "/api/chat", {"prompt": "explain quantum tunneling in detail"})
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["source"], "no-model")
        self.assertIn("download_models.py", data["reply"])

    def test_stream_shape(self):
        status, body = _http("POST", "/api/chat/stream", {"prompt": "hello"})
        self.assertEqual(status, 200)
        self.assertIn('"type": "token"', body)
        self.assertIn('"type": "done"', body)
        self.assertIn("Instant reply", body)

    def test_unknown_path_404(self):
        status, _ = _http("GET", "/nope")
        self.assertEqual(status, 404)

    def test_section_urls_are_real_pages(self):
        # one URL per section, like a website: home / other pages
        for path in ("/", "/chat", "/personal", "/models", "/settings",
                     "/info", "/benchmark", "/pals", "/plus", "/chat/1", "/index.html"):
            status, body = _http("GET", path)
            self.assertEqual(status, 200, path)
            self.assertIn("view-chat", body)
            self.assertIn("view-personal", body)
            self.assertIn("view-info", body)
            self.assertIn("view-benchmark", body)
            self.assertIn("view-pals", body)
        _, body = _http("GET", "/settings")
        self.assertIn('href="/settings"', body)
        # PocketPal-style drawer: Chat/Pals/Models/Benchmark/Settings/Plus/App Info.
        # Personal Intelligence is embedded in Settings too (and keeps its own /personal page).
        for view in ("chat", "pals", "models", "benchmark", "settings", "info", "plus"):
            self.assertIn(f'data-view="{view}"', body)
        self.assertIn("Saathi Pal Plus", body)
        self.assertIn("Hands-free voice, Local API server", body)
        self.assertNotIn('href="/personal"', body)
        self.assertNotIn('id="sGoPersonal"', body)
        # full Personal Intelligence section inside Settings (same endpoints as /personal)
        for pid in ("settingsPersonal", "sPName", "sPAbout", "sPSave",
                    "sPMemText", "sPMemAdd", "sPMemList", "sPForgetAll"):
            self.assertIn(f'id="{pid}"', body)
        self.assertIn('id="sGoModels"', body)
        # App Info + Benchmark open from Settings too (PocketPal-style pages)
        self.assertIn('id="sGoInfo"', body)
        self.assertIn('id="sGoBenchmark"', body)
        self.assertIn("path === '/info'", body)
        self.assertIn("path === '/benchmark'", body)
        self.assertIn('id="bStart"', body)
        self.assertIn('id="bResults"', body)
        self.assertIn("saathi_bench", body)
        # the JS routes by pathname (refreshing /settings stays on settings)
        self.assertIn("location.pathname", body)
        self.assertIn("/chat/' + ch.id", body)

    def test_section_switching_never_reloads_history(self):
        # in-place History-API navigation: URL changes, page/history don't reload
        _, body = _http("GET", "/")
        self.assertIn("history.pushState", body)
        self.assertIn("popstate", body)
        self.assertIn("navigateTo", body)
        self.assertNotIn("location.reload", body)
        self.assertNotIn("location.href", body)
        # history list is fetched only at init (plus once for a brand-new
        # chat, once after branching, and after header-menu duplicate /
        # import / delete) — never on section switches
        self.assertEqual(body.count("loadHistoryList();"), 6)
        for path in ("/unknownpage", "/chat/abc", "/personal/extra"):
            status, _ = _http("GET", path)
            self.assertEqual(status, 404, path)

    def _chat_msgs(self, cid):
        status, body = _http("GET", f"/api/chats/{cid}")
        self.assertEqual(status, 200)
        return json.loads(body)["messages"]

    def test_edit_over_http(self):
        _, body = _http("POST", "/api/chats", {})
        cid = json.loads(body)["id"]
        _http("POST", "/api/chat", {"prompt": "2+2", "chat_id": cid})
        _http("POST", "/api/chat", {"prompt": "3+3", "chat_id": cid})
        msgs = self._chat_msgs(cid)
        self.assertEqual(len(msgs), 4)
        # like/dislike feedback endpoint is gone for good
        status, _ = _http("POST", f"/api/chats/{cid}/messages/{msgs[1]['id']}/feedback",
                          {"feedback": 1})
        self.assertEqual(status, 404)
        # edit the first prompt: everything after it is dropped
        status, body = _http("POST", f"/api/chats/{cid}/messages/{msgs[0]['id']}/edit",
                             {"content": "5+5"})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["edited"])
        msgs = self._chat_msgs(cid)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["content"], "5+5")
        # editing an assistant reply -> 404  (msgs: user, user, assistant)
        _http("POST", "/api/chat", {"prompt": "2+2", "chat_id": cid})
        msgs = self._chat_msgs(cid)
        self.assertEqual(len(msgs), 3)
        status, _ = _http("POST", f"/api/chats/{cid}/messages/{msgs[2]['id']}/edit",
                          {"content": "nope"})
        self.assertEqual(status, 404)

    def test_report_over_http(self):
        _, body = _http("POST", "/api/chats", {})
        cid = json.loads(body)["id"]
        _http("POST", "/api/chat", {"prompt": "2+2", "chat_id": cid})
        msgs = self._chat_msgs(cid)
        self.assertEqual(msgs[1]["reported"], 0)
        status, body = _http("POST", f"/api/chats/{cid}/messages/{msgs[1]['id']}/report", {})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["reported"])
        self.assertEqual(self._chat_msgs(cid)[1]["reported"], 1)
        # reporting your own prompt -> 404
        status, _ = _http("POST", f"/api/chats/{cid}/messages/{msgs[0]['id']}/report", {})
        self.assertEqual(status, 404)

    def test_stream_done_carries_stats(self):
        _, body = _http("POST", "/api/chats", {})
        cid = json.loads(body)["id"]
        status, body = _http("POST", "/api/chat/stream", {"prompt": "hello", "chat_id": cid})
        self.assertEqual(status, 200)
        self.assertIn('"ttft_ms"', body)
        msgs = self._chat_msgs(cid)
        self.assertIsNotNone(msgs[1]["stats"])              # persisted for reloads
        self.assertIn("ttft_ms", msgs[1]["stats"])

    def test_settings_and_v1_over_http(self):
        try:
            data = json.loads(_http("GET", "/api/status")[1])
            self.assertEqual(data["settings"]["ctx"], 1024)
            self.assertFalse(data["settings"]["serve_api"])
            # API off -> /v1 is 404
            status, _ = _http("POST", "/v1/chat/completions",
                              {"messages": [{"role": "user", "content": "2+2"}]})
            self.assertEqual(status, 404)
            # change ctx + memory flag + enable API
            status, body = _http("POST", "/api/settings",
                                 {"ctx": 2048, "serve_api": True, "mlock": True})
            self.assertEqual(status, 200)
            st = json.loads(body)["settings"]
            self.assertEqual(st["ctx"], 2048)
            self.assertTrue(st["mlock"])
            self.assertTrue(st["serve_api"])
            # completions work end-to-end (instant math, no model needed)
            status, body = _http("POST", "/v1/chat/completions",
                                 {"messages": [{"role": "user", "content": "2+2"}]})
            self.assertEqual(status, 200)
            self.assertIn("4", json.loads(body)["choices"][0]["message"]["content"])
            # streaming shape
            status, body = _http("POST", "/v1/chat/completions",
                                 {"messages": [{"role": "user", "content": "2+2"}],
                                  "stream": True})
            self.assertEqual(status, 200)
            self.assertIn("chat.completion.chunk", body)
            self.assertIn("[DONE]", body)
            # models list
            status, body = _http("GET", "/v1/models")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["data"][0]["object"], "model")
            # api-key gate: 401 without, 200 with Bearer
            _http("POST", "/api/settings", {"api_key": "testkey123"})
            status, _ = _http("POST", "/v1/chat/completions",
                              {"messages": [{"role": "user", "content": "2+2"}]})
            self.assertEqual(status, 401)
            status, _ = _http("POST", "/v1/chat/completions",
                              {"messages": [{"role": "user", "content": "2+2"}]},
                              headers_extra={"Authorization": "Bearer testkey123"})
            self.assertEqual(status, 200)
            # ctx clamping
            _, body = _http("POST", "/api/settings", {"ctx": 99999})
            self.assertEqual(json.loads(body)["settings"]["ctx"], 16384)
        finally:
            _http("POST", "/api/settings",
                  {"ctx": 1024, "mlock": False, "serve_api": False, "api_key": ""})

    def test_pals_crud_and_talent_gating_over_http(self):
        # seeded example pal (Pip) exists
        status, body = _http("GET", "/api/pals")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(any(p["name"] == "Pip" for p in data["pals"]))
        self.assertIn("temperature", data["global_gen"])
        self.assertIn("temperature", data["system_gen"])
        # create a pal with math talent OFF and custom gen
        status, body = _http("POST", "/api/pals", {
            "name": "Pirate", "system_prompt": "You are a pirate.",
            "greeting": "Ahoy!", "prompts": ["Sing a sea shanty"],
            "color": "wine", "talents": {"math": False},
            "gen": {"temperature": 1.2, "n_predict": 0}})
        self.assertEqual(status, 201, body)
        pal = json.loads(body)["pal"]
        pid = pal["id"]
        self.assertEqual(pal["gen"]["temperature"], 1.2)
        self.assertEqual(pal["gen"]["n_predict"], 0)
        self.assertFalse(pal["talents"]["math"])
        self.assertTrue(pal["talents"]["datetime"])   # merged default
        # math gated OFF for this pal -> falls through to (missing) model
        status, body = _http("POST", "/api/chat", {"prompt": "2+2", "pal_id": pid})
        self.assertEqual(json.loads(body)["source"], "no-model")
        # no pal -> instant math still works
        status, body = _http("POST", "/api/chat", {"prompt": "2+2"})
        self.assertEqual(json.loads(body)["source"], "Instant math")
        # update: math back ON, gen cleared (inherit global)
        status, body = _http("POST", f"/api/pals/{pid}", {"talents": {"math": True}, "gen": None})
        self.assertEqual(status, 200, body)
        pal = json.loads(body)["pal"]
        self.assertTrue(pal["talents"]["math"])
        self.assertIsNone(pal["gen"])
        status, body = _http("POST", "/api/chat", {"prompt": "2+2", "pal_id": pid})
        self.assertEqual(json.loads(body)["source"], "Instant math")
        # delete
        status, body = _http("DELETE", f"/api/pals/{pid}")
        self.assertEqual(status, 200, body)
        status, body = _http("GET", "/api/pals")
        self.assertNotIn(pid, [p["id"] for p in json.loads(body)["pals"]])
        # name required
        status, _ = _http("POST", "/api/pals", {"name": "  "})
        self.assertEqual(status, 400)

    def test_global_gen_settings_over_http(self):
        try:
            status, body = _http("POST", "/api/settings",
                                 {"gen": {"temperature": 1.5, "jinja": True, "bogus": 9}})
            self.assertEqual(status, 200)
            gen = json.loads(body)["settings"]["gen"]
            self.assertEqual(gen["temperature"], 1.5)
            self.assertTrue(gen["jinja"])
            self.assertNotIn("bogus", gen)          # unknown keys dropped
            self.assertEqual(gen["top_k"], 40)      # defaults kept
        finally:
            _http("POST", "/api/settings",
                  {"gen": {"temperature": 0.3, "jinja": False}})

    def test_model_delete_over_http(self):
        path = os.path.join(self._tmp.name, "deleteme.gguf")
        with open(path, "wb") as fh:
            fh.truncate(51 * 1024 * 1024)
        status, body = _http("POST", "/api/model/delete", {"file": "deleteme.gguf"})
        self.assertEqual(status, 200, body)
        self.assertTrue(json.loads(body)["deleted"])
        self.assertFalse(os.path.exists(path))
        status, _ = _http("POST", "/api/model/delete", {"file": "deleteme.gguf"})
        self.assertEqual(status, 404)

    def test_chat_duplicate_and_import_over_http(self):
        _, body = _http("POST", "/api/chats", {})
        cid = json.loads(body)["id"]
        _http("POST", "/api/chat", {"prompt": "2+2", "chat_id": cid})
        status, body = _http("POST", f"/api/chats/{cid}/duplicate", {})
        self.assertEqual(status, 201, body)
        dup = json.loads(body)["chat"]
        self.assertNotEqual(dup["id"], cid)
        self.assertEqual(len(dup["messages"]), 2)
        # import (PocketPal Export/Import)
        status, body = _http("POST", "/api/chats/import", {"chats": [{
            "title": "Imported One",
            "messages": [{"role": "user", "content": "hello there"},
                         {"role": "assistant", "content": "hi!", "source": "Instant reply"}]}]})
        self.assertEqual(status, 201, body)
        imp = json.loads(body)
        self.assertEqual(imp["imported"], 1)
        _, body = _http("GET", f"/api/chats/{imp['ids'][0]}")
        chat = json.loads(body)
        self.assertEqual(chat["title"], "Imported One")
        self.assertEqual(len(chat["messages"]), 2)
        self.assertEqual(chat["messages"][1]["content"], "hi!")
        status, _ = _http("POST", "/api/chats/import", {})
        self.assertEqual(status, 400)

    def test_plus_page_and_hero_asset(self):
        status, body = _http("GET", "/plus")
        self.assertEqual(status, 200)
        self.assertIn("view-plus", body)
        self.assertIn("Push local AI further.", body)
        self.assertIn('href="/plus"', body)        # drawer Plus entry
        status, body = _http("GET", "/assets/plus-hero.jpg")
        self.assertEqual(status, 200)
        self.assertGreater(len(body), 1000)

    def test_regen_over_http(self):
        _, body = _http("POST", "/api/chats", {})
        cid = json.loads(body)["id"]
        _http("POST", "/api/chat", {"prompt": "2+2", "chat_id": cid})
        _http("POST", "/api/chat", {"prompt": "3+3", "chat_id": cid})
        msgs = self._chat_msgs(cid)
        self.assertEqual(len(msgs), 4)
        first_ai = msgs[1]["id"]
        status, body = _http("POST", "/api/chat/stream",
                             {"prompt": "2+2", "chat_id": cid,
                              "regen_mid": first_ai})
        self.assertEqual(status, 200)
        self.assertIn('"done"', body)
        msgs = self._chat_msgs(cid)
        self.assertEqual(len(msgs), 4)                 # prompt not duplicated
        self.assertEqual(msgs[0]["content"], "2+2")
        self.assertEqual(msgs[1]["id"], first_ai)      # regenerated in place
        self.assertEqual(msgs[1]["role"], "assistant")
        self.assertEqual(msgs[2]["content"], "3+3")    # later turn untouched

    def test_model_upload_over_http(self):
        import http.client
        # >50 MB for the success case (partial-download guard counts it as
        # installed); tiny bodies for the early-reject cases, where the
        # server replies before reading the request body.
        big = b"GGUFxxxx" + b"x" * (51 * 1024 * 1024)
        small = b"GGUFxxxx" + b"x" * 64

        def raw_post(name, body):
            conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
            conn.request("POST", "/api/model/upload", body=body,
                         headers={"X-File-Name": name})
            resp = conn.getresponse()
            text = resp.read().decode("utf-8", "replace")
            conn.close()
            return resp.status, text

        path = os.path.join(self._tmp.name, "my-test-model.gguf")
        try:
            status, body = raw_post("my-test-model.gguf", big)
            self.assertEqual(status, 201, body)
            self.assertIn("my-test-model.gguf", body)
            status, _ = raw_post("my-test-model.gguf", small)
            self.assertEqual(status, 409)                    # duplicate name
            status, _ = raw_post("notes.txt", small)
            self.assertEqual(status, 400)                    # only .gguf accepted
            status, body = _http("GET", "/api/models")
            self.assertIn("my-test-model.gguf", body)        # shows as custom model
            self.assertIn('"recommended"', body)
        finally:
            if os.path.exists(path):                         # keep dir clean
                os.remove(path)                             # for other tests

    def test_chat_meta_branch_and_message_delete_over_http(self):
        status, body = _http("POST", "/api/chats", {})
        self.assertEqual(status, 201)
        cid = json.loads(body)["id"]
        _http("POST", "/api/chat", {"prompt": "hello", "chat_id": cid})
        status, body = _http("GET", f"/api/chats/{cid}")
        mid = json.loads(body)["messages"][0]["id"]
        status, body = _http("POST", f"/api/chats/{cid}/meta",
                             {"pinned": True, "read": False})
        summary = json.loads(body)["chat"]
        self.assertTrue(summary["pinned"])
        self.assertFalse(summary["read"])
        status, _ = _http("DELETE", f"/api/chats/{cid}/messages/{mid}")
        self.assertEqual(status, 200)
        status, body = _http("GET", f"/api/chats/{cid}")
        messages = json.loads(body)["messages"]
        self.assertEqual(len(messages), 1)          # only the reply remains
        status, _ = _http("DELETE", f"/api/chats/{cid}/messages/{mid}")
        self.assertEqual(status, 404)               # already deleted
        status, body = _http("POST", f"/api/chats/{cid}/branch",
                             {"message_id": messages[0]["id"]})
        self.assertEqual(status, 201)
        self.assertEqual(json.loads(body)["copied"], 1)

    def test_history_flow_create_send_open_delete(self):
        status, body = _http("POST", "/api/chats", {})
        self.assertEqual(status, 201)
        cid = json.loads(body)["id"]
        # send two turns into that chat (stream persists too)
        s2, b2 = _http("POST", "/api/chat", {"prompt": "hello", "chat_id": cid})
        self.assertEqual(s2, 200)
        self.assertEqual(json.loads(b2)["chat_id"], cid)
        s3, b3 = _http("POST", "/api/chat/stream",
                       {"prompt": "what is 17*24+9", "chat_id": cid})
        self.assertEqual(s3, 200)
        self.assertIn(f'"chat_id": {cid}', b3)
        # list shows it, newest first, titled from the first user message
        status, body = _http("GET", "/api/chats")
        chats = json.loads(body)["chats"]
        mine = [c for c in chats if c["id"] == cid]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["title"], "hello")
        self.assertEqual(mine[0]["count"], 4)
        # open it back up
        status, body = _http("GET", f"/api/chats/{cid}")
        msgs = json.loads(body)["messages"]
        self.assertEqual([m["role"] for m in msgs], ["user", "assistant", "user", "assistant"])
        self.assertIn("417", msgs[3]["content"])
        # status counts histories
        _, body = _http("GET", "/api/status")
        self.assertGreaterEqual(json.loads(body)["history_chats"], 1)
        # delete, then it's gone
        status, _ = _http("DELETE", f"/api/chats/{cid}")
        self.assertEqual(status, 200)
        status, _ = _http("GET", f"/api/chats/{cid}")
        self.assertEqual(status, 404)

    def test_history_unknown_chat_404(self):
        status, _ = _http("GET", "/api/chats/999999")
        self.assertEqual(status, 404)
        status, _ = _http("DELETE", "/api/chats/999999")
        self.assertEqual(status, 404)

    def test_homepage_has_sidebar_and_sections_ui(self):
        _, body = _http("GET", "/")
        for needle in ("sidebar", "historyList", "chatSearch", "usageBox",
                       "view-settings", "view-personal", "view-models", "view-chat",
                       "data-view=\"settings\"",
                       "/api/chats", "/api/personal"):
            self.assertIn(needle, body)

    def test_personal_intelligence_flow(self):
        # teach it in chat, then read it back through the API
        status, body = _http("POST", "/api/chat", {"prompt": "my name is Maya"})
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["source"], "Personal memory")
        self.assertIn("Maya", data["reply"])
        status, body = _http("POST", "/api/chat", {"prompt": "remember that I live in Pokhara"})
        self.assertIn("Pokhara", json.loads(body)["reply"])
        status, body = _http("GET", "/api/personal")
        personal = json.loads(body)
        self.assertEqual(personal["name"], "Maya")
        self.assertEqual([m["text"] for m in personal["memories"]], ["I live in Pokhara"])
        mid = personal["memories"][0]["id"]
        # greeting is personalised, recall works in chat
        _, body = _http("POST", "/api/chat", {"prompt": "hello"})
        self.assertIn("Maya", json.loads(body)["reply"])
        _, body = _http("POST", "/api/chat", {"prompt": "what do you remember?"})
        self.assertIn("Pokhara", json.loads(body)["reply"])
        # profile + memory management via API
        status, body = _http("POST", "/api/personal/profile",
                             {"name": "Maya K.", "about": "learning Python"})
        self.assertEqual(json.loads(body)["name"], "Maya K.")
        self.assertEqual(json.loads(body)["about"], "learning Python")
        status, body = _http("POST", "/api/personal/memories", {"text": "likes tea"})
        self.assertEqual(status, 201)
        status, _ = _http("DELETE", f"/api/personal/memories/{mid}")
        self.assertEqual(status, 200)
        status, body = _http("POST", "/api/personal/clear", {})
        self.assertEqual(json.loads(body)["personal"]["memories"], [])
        self.assertIsNone(json.loads(body)["personal"]["name"])

    def test_clear_all_chats(self):
        _http("POST", "/api/chats", {})
        _http("POST", "/api/chats", {})
        status, body = _http("DELETE", "/api/chats")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(json.loads(body)["deleted"], 1)
        _, body = _http("GET", "/api/chats")
        self.assertEqual(json.loads(body)["chats"], [])


FAKE_LLAMA = r'''
import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer

pidfile = os.environ.get("FAKE_LLAMA_PIDFILE")
if pidfile:
    with open(pidfile, "w") as fh:
        fh.write(str(os.getpid()))

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def do_GET(self):
        body = b'{"status":"ok"}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        msgs = req.get("messages", [])
        last = msgs[-1]["content"] if msgs else ""
        if req.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for tok in ["FAKE ", "STREAM ", last[:30]]:
                line = "data: " + json.dumps({"choices": [{"delta": {"content": tok}}]}) + "\n\n"
                self.wfile.write(line.encode()); self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
        else:
            body = json.dumps({"choices": [{"message": {"role": "assistant",
                "content": f"FAKE:{last[:40]}|msgs={len(msgs)}"}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

_port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8081
HTTPServer(("127.0.0.1", _port), H).serve_forever()
'''


def _http_on(port, method, path, payload=None, timeout=20):
    data = json.dumps(payload).encode() if payload is not None else None
    base = f"http://127.0.0.1:{port}"
    headers = {"Content-Type": "application/json", "Origin": base} if data else {}
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


class FakeLlamaIntegrationTest(unittest.TestCase):
    """Prove the real inference path (boot llama-server -> ask -> stream ->
    history) with a fake llama.cpp binary, since no weights exist here."""

    PORT2 = 18232

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        models_dir = os.path.join(cls._tmp.name, "models")
        os.makedirs(models_dir)
        with open(os.path.join(models_dir, "qwen2.5-0.5b-instruct-q4_k_m.gguf"), "wb") as fh:
            fh.truncate(60_000_000)
        cls.fake = os.path.join(cls._tmp.name, "fake_llama.py")
        with open(cls.fake, "w") as fh:
            fh.write("#!" + sys.executable + "\n" + FAKE_LLAMA)
        os.chmod(cls.fake, 0o755)
        cls.pidfile = os.path.join(cls._tmp.name, "fake.pid")
        env = dict(os.environ)
        env.update({"ARGON_PORT": str(cls.PORT2), "ARGON_HOST": "127.0.0.1",
                    "ARGON_HISTORY_DB": os.path.join(cls._tmp.name, "history.db"),
                    "ARGON_MODELS_DIR": models_dir, "ARGON_LLAMA_BIN": cls.fake,
                    "FAKE_LLAMA_PIDFILE": cls.pidfile, "PYTHONUNBUFFERED": "1"})
        cls.proc = subprocess.Popen(
            [sys.executable, "app.py"], cwd=os.path.dirname(os.path.abspath(__file__)),
            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                if _http_on(cls.PORT2, "GET", "/api/status", timeout=2)[0] == 200:
                    break
            except Exception:
                pass
            time.sleep(0.3)
        else:
            raise RuntimeError("app did not start for fake-llama test")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except Exception:
            cls.proc.kill()
        try:  # the fake llama child may outlive a SIGTERM'd app
            with open(cls.pidfile) as fh:
                os.kill(int(fh.read()), 9)
        except Exception:
            pass
        cls._tmp.cleanup()

    def test_model_path_boots_and_answers(self):
        status, body = _http_on(self.PORT2, "POST", "/api/chat",
                                {"prompt": "explain photosynthesis"})
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(data["reply"].startswith("FAKE:explain photosynthesis"), data)
        self.assertIn("qwen2.5-0.5b", data["source"])
        # system + user (no history yet on first turn)
        self.assertIn("msgs=2", data["reply"])

    def test_model_path_stream_and_history(self):
        _http_on(self.PORT2, "POST", "/api/chat", {"prompt": "first question here"})
        status, body = _http_on(self.PORT2, "POST", "/api/chat/stream",
                                {"prompt": "second question here"})
        self.assertEqual(status, 200)
        self.assertIn("FAKE STREAM", body)
        done = [ln for ln in body.splitlines() if '"done"' in ln][0]
        reply = json.loads(done[len("data: "):])["reply"]
        # history included: system + prev user/assistant + this user = 4
        self.assertIn("second question here", reply)


class BuddyKbTest(unittest.TestCase):
    """Offline knowledge base copied from loginsilent1/buddy (kbdata packs)."""

    def setUp(self):
        self._orig = app.ensure_llama
        app.ensure_llama = _explode_llama
        self.addCleanup(lambda: setattr(app, "ensure_llama", self._orig))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        orig_db = app.HISTORY_DB
        app.HISTORY_DB = os.path.join(tmp.name, "history.db")
        self.addCleanup(lambda: setattr(app, "HISTORY_DB", orig_db))

    def kb(self, prompt):
        res = app.answer(prompt)
        self.assertEqual(res["source"], "Offline knowledge base", prompt)
        return res["reply"]

    def test_country_facts(self):
        self.assertIn("Tokyo", self.kb("capital of japan"))
        self.assertIn("123,366,734", self.kb("population of japan"))
        self.assertIn("rupee", self.kb("currency of nepal").lower())
        self.assertIn("+977", self.kb("what is the calling code of nepal"))
        self.assertIn("377,930", self.kb("area of japan"))
        self.assertIn("68,997,455", self.kb("how many people live in france"))

    def test_conversions(self):
        self.assertIn("22.22", self.kb("convert 72 fahrenheit to celsius"))
        self.assertTrue(self.kb("5 km to miles").startswith("5 km is 3.10686"))
        self.assertIn("1 m", self.kb("100 cm to m"))
        self.assertIn("508.72", self.kb("1 ropani to sqm"))

    def test_nepal_provinces_and_districts(self):
        self.assertIn("7 provinces", self.kb("how many provinces in nepal"))
        self.assertIn("77 districts", self.kb("how many districts in nepal"))
        self.assertIn("Bagmati", self.kb("which province is chitwan in"))
        self.assertIn("11 districts", self.kb("districts in gandaki"))
        self.assertIn("Pokhara", self.kb("capital of gandaki"))

    def test_city_and_phrases(self):
        self.assertIn("Gandaki Pradesh", self.kb("where is pokhara"))
        self.assertIn("600,051", self.kb("population of pokhara"))
        self.assertIn("नमस्ते", self.kb("how do you say hello in nepali"))
        self.assertIn("hello", self.kb("what does namaste mean").lower())

    def test_formula_and_constant(self):
        self.assertIn("π × r²", self.kb("formula for area of a circle"))
        self.assertTrue(self.kb("what is the value of pi").startswith(
            "The value of π (pi) is 3.14159"))

    def test_nepali_date(self):
        import nepali_date
        y, m, d = nepali_date.today_bs()
        reply = self.kb("what is the nepali date today")
        self.assertIn(str(y), reply)
        self.assertIn(nepali_date.MONTHS_EN[m - 1], reply)
        self.assertIn("BS", self.kb("what is the date today"))

    def test_unknown_topics_fall_through(self):
        self.assertIsNone(app.instant_reply("capital of atlantis"))
        self.assertIsNone(app.instant_reply("what is photosynthesis"))
        self.assertIsNone(app._kb_reply("explain quantum computing"))

    def test_kb_facts_count_and_logo(self):
        self.assertEqual(app._kb_facts_count(), 36126)
        self.assertIn("/assets/buddy-logo-48.png", app.HTML_PAGE)
        self.assertIn('rel="icon"', app.HTML_PAGE)


class DeviceUsageTest(unittest.TestCase):
    """Real device RAM + storage (ROM/SSD) reporting in /api/status."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        orig_db = app.HISTORY_DB
        app.HISTORY_DB = os.path.join(tmp.name, "history.db")
        self.addCleanup(lambda: setattr(app, "HISTORY_DB", orig_db))

    def test_system_ram_real_values(self):
        total, used = app._system_ram()
        self.assertIsNotNone(total)
        self.assertGreater(total, 0)
        if used is not None:
            self.assertGreaterEqual(used, 0)
            self.assertLessEqual(used, total)

    def test_storage_view_real_disk(self):
        sv = app._storage_view()
        self.assertGreater(sv["total_bytes"], 100 * 1024 * 1024)
        self.assertGreaterEqual(sv["free_bytes"], 0)
        self.assertLessEqual(sv["used_bytes"] + sv["free_bytes"],
                             sv["total_bytes"] + 1024 * 1024)
        self.assertTrue(os.path.isdir(sv["path"]))
        self.assertGreater(sv["kb_bytes"], 0)  # knowledge packs are on disk

    def test_status_includes_real_usage(self):
        st = app.status_view()
        self.assertIn("ram_used_mb", st)
        self.assertIn("storage", st)
        self.assertGreater(st["storage"]["total_bytes"], 0)
        self.assertIn("models_bytes", st["storage"])
        self.assertIn("db_bytes", st["storage"])
        self.assertIn("kb_bytes", st["storage"])

    def test_usage_ui_needles(self):
        for needle in ('id="uStorage"', 'id="storageFill"', 'id="sStorage"',
                       'id="sAppSize"', "fmtBytes", "fmtRam",
                       'id="usageToggle"', 'id="usageBody"', "usage-head",
                       "Device info &amp; usage", "saathi_usage_open",
                       'id="sCtx"', 'id="sMlock"', 'id="sServeApi"',
                       'id="sExportChats"', "Model Initialization Settings",
                       "Local API server", "Hands-free voice",
                       "initPocketSettings"):
            self.assertIn(needle, app.HTML_PAGE)


class ChatActionsTest(unittest.TestCase):
    """Sidebar ⋮ menu backend: pin / rename / read-unread / branch / delete."""

    def setUp(self):
        self._orig = app.ensure_llama
        app.ensure_llama = _explode_llama
        self.addCleanup(lambda: setattr(app, "ensure_llama", self._orig))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        orig_db = app.HISTORY_DB
        app.HISTORY_DB = os.path.join(tmp.name, "history.db")
        self.addCleanup(lambda: setattr(app, "HISTORY_DB", orig_db))

    def _two_chats(self):
        c1 = app.create_chat(); app.add_turn(c1, "first chat hello", "Hi one!")
        c2 = app.create_chat(); app.add_turn(c2, "second chat question", "Answer two")
        return c1, c2

    def test_pin_puts_chat_first(self):
        c1, c2 = self._two_chats()
        self.assertEqual([c["id"] for c in app.list_chats()], [c2, c1])
        app.update_chat_meta(c1, pinned=True)
        self.assertEqual([c["id"] for c in app.list_chats()], [c1, c2])
        app.update_chat_meta(c1, pinned=False)
        self.assertEqual([c["id"] for c in app.list_chats()], [c2, c1])

    def test_rename_survives_new_messages(self):
        c1, _ = self._two_chats()
        app.update_chat_meta(c1, title="Renamed chat")
        app.add_turn(c1, "a brand new message", "reply")
        self.assertEqual(app.get_chat(c1)["title"], "Renamed chat")

    def test_read_unread_toggle(self):
        c1, _ = self._two_chats()
        self.assertFalse(app.update_chat_meta(c1, read=False)["read"])
        self.assertFalse(app.get_chat(c1)["read"])
        self.assertTrue(app.update_chat_meta(c1, read=True)["read"])

    def test_branch_from_assistant_copies_up_to_it(self):
        c1, _ = self._two_chats()
        app.add_turn(c1, "follow up question", "Second answer")
        msgs = app.get_chat(c1)["messages"]
        br = app.branch_chat(c1, msgs[1]["id"])   # first assistant reply
        self.assertEqual(br["copied"], 2)
        self.assertEqual(br["chat"]["messages"][1]["content"], "Hi one!")

    def test_branch_from_user_excludes_it(self):
        c1, _ = self._two_chats()
        app.add_turn(c1, "follow up question", "Second answer")
        msgs = app.get_chat(c1)["messages"]
        br = app.branch_chat(c1, msgs[2]["id"])   # second user message
        self.assertEqual(br["copied"], 2)
        self.assertEqual(br["chat"]["messages"][-1]["content"], "Hi one!")

    def test_delete_single_message(self):
        c1, _ = self._two_chats()
        mid = app.get_chat(c1)["messages"][0]["id"]
        self.assertTrue(app.delete_message(c1, mid))
        self.assertEqual(len(app.get_chat(c1)["messages"]), 1)
        self.assertFalse(app.delete_message(c1, mid))      # already gone
        self.assertFalse(app.delete_message(9999, mid))    # wrong chat

    def test_edit_message_truncates_after(self):
        c1, _ = self._two_chats()
        app.add_turn(c1, "follow up question", "Second answer")
        msgs = app.get_chat(c1)["messages"]
        self.assertTrue(app.edit_message(c1, msgs[0]["id"], "rewritten prompt"))
        after = app.get_chat(c1)["messages"]
        self.assertEqual(len(after), 1)                       # later turns dropped
        self.assertEqual(after[0]["content"], "rewritten prompt")
        self.assertFalse(app.edit_message(c1, msgs[1]["id"], "x"))  # assistant/gone
        self.assertFalse(app.edit_message(c1, msgs[0]["id"], "  ")) # blank text

    def test_regen_replaces_reply_without_duplicating_prompt(self):
        c1 = app.create_chat()
        app.add_turn(c1, "2+2", "STALE REPLY")
        app.add_turn(c1, "3+3", "6")
        mid = app.get_chat(c1)["messages"][1]["id"]
        res = app.answer("2+2", chat_id=c1, regen_mid=mid)
        after = app.get_chat(c1)["messages"]
        self.assertEqual(len(after), 4)                        # nothing duplicated
        self.assertEqual(after[0]["content"], "2+2")           # prompt not duplicated
        self.assertEqual(after[1]["id"], mid)                  # regenerated in place
        self.assertEqual(after[1]["role"], "assistant")
        self.assertEqual(after[1]["content"], res["reply"])
        self.assertNotEqual(after[1]["content"], "STALE REPLY")
        self.assertEqual(after[2]["content"], "3+3")           # later turn intact
        self.assertEqual(after[3]["content"], "6")

    def test_stream_regen_replaces_reply(self):
        c1 = app.create_chat()
        app.add_turn(c1, "2+2", "STALE REPLY")
        mid = app.get_chat(c1)["messages"][1]["id"]
        evs = list(app.stream_answer("2+2", chat_id=c1, regen_mid=mid))
        done = [e for e in evs if e["type"] == "done"][-1]
        after = app.get_chat(c1)["messages"]
        self.assertEqual(len(after), 2)
        self.assertEqual(after[1]["content"], done["reply"])

    def test_instant_stats_stored(self):
        c1 = app.create_chat()
        app.answer("2+2", chat_id=c1)
        st = app.get_chat(c1)["messages"][1]["stats"]
        self.assertIsNotNone(st)
        self.assertIn("ms", st)
        self.assertIn("ttft_ms", st)

    def test_stream_model_stats_tracked(self):
        c1 = app.create_chat()
        orig_llama, orig_stream = app.ensure_llama, app.stream_model
        app.ensure_llama = lambda *a, **k: (True, "fake.gguf", "")
        app.stream_model = lambda prompt, chat_id=None, pal=None, max_tokens=None: iter(["Hel", "lo", "!"])
        self.addCleanup(lambda: setattr(app, "ensure_llama", orig_llama))
        self.addCleanup(lambda: setattr(app, "stream_model", orig_stream))
        evs = list(app.stream_answer("explain quantum tunneling in detail", chat_id=c1))
        done = [e for e in evs if e["type"] == "done"][-1]
        self.assertEqual(done["stats"]["tokens"], 3)
        self.assertGreaterEqual(done["stats"]["ttft_ms"], 0)
        msgs = app.get_chat(c1)["messages"]
        self.assertEqual(msgs[1]["stats"]["tokens"], 3)
        self.assertIn("Hello", msgs[1]["content"])

    def test_report_message(self):
        c1, _ = self._two_chats()
        msgs = app.get_chat(c1)["messages"]
        self.assertEqual(msgs[1]["reported"], 0)
        self.assertTrue(app.report_message(c1, msgs[1]["id"]))   # assistant
        self.assertEqual(app.get_chat(c1)["messages"][1]["reported"], 1)
        self.assertFalse(app.report_message(c1, msgs[0]["id"]))  # user prompt
        self.assertFalse(app.report_message(c1, 99999))          # unknown

    def test_meta_unknown_chat(self):
        self.assertIsNone(app.update_chat_meta(9999, pinned=True))
        self.assertIsNone(app.branch_chat(9999, 1))


class BuddyCommandsTest(unittest.TestCase):
    """Web-safe commands ported from loginsilent1/buddy."""

    def setUp(self):
        self._orig = app.ensure_llama
        app.ensure_llama = _explode_llama
        self.addCleanup(lambda: setattr(app, "ensure_llama", self._orig))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        orig_db = app.HISTORY_DB
        app.HISTORY_DB = os.path.join(tmp.name, "history.db")
        self.addCleanup(lambda: setattr(app, "HISTORY_DB", orig_db))

    def cmd(self, prompt):
        res = app.answer(prompt)
        self.assertEqual(res["source"], "Buddy command", prompt)
        return res["reply"]

    def test_coin_and_dice(self):
        reply = self.cmd("flip a coin")   # roll once — don't re-ask per check
        self.assertTrue("Heads!" in reply or "Tails!" in reply, reply)
        reply = self.cmd("roll a dice")
        self.assertTrue(any(f"rolled a {n}" in reply for n in range(1, 7)), reply)
        self.assertIn("Rolls:", self.cmd("roll 3 dice"))

    def test_password_length(self):
        token = self.cmd("password 20").split()[-1]
        self.assertEqual(len(token), 20)

    def test_web_links(self):
        self.assertIn("https://www.youtube.com", self.cmd("open youtube"))
        self.assertIn("youtube.com/results?search_query=",
                      self.cmd("play lofi beats on youtube"))
        self.assertIn("google.com/search?q=pokhara+lake", self.cmd("search pokhara lake"))
        self.assertIn("google.com/maps/search/", self.cmd("maps pokhara"))
        self.assertIn("en.wikipedia.org/wiki/", self.cmd("wikipedia mount everest"))

    def test_time_joke_quote(self):
        self.assertIn("Kathmandu", self.cmd("time in kathmandu"))
        self.assertIn(":", self.cmd("what time is it"))
        self.assertGreater(len(self.cmd("joke")), 15)
        self.assertIn("—", self.cmd("quote"))


class ChatActionsUiTest(unittest.TestCase):
    def test_new_ui_needles(self):
        for needle in ('id="micBtn"', 'id="chatMenu"', 'id="sbToggle"',
                       'id="sAutoSpeak"', 'id="toast"', "Saathi Pal — offline",
                       "Saathi Pal", "pp_tok_s", "tg_tok_s",
                       'id="view-pals"', 'id="palBtn"', 'id="editPalSheet"',
                       'id="genSheet"', "Configure Generation Settings",
                       "Inherited settings for", "Suggested prompts",
                       "Add prompt", "Greeting message", "GEN_FIELDS",
                       "paintAiContent", "html_preview", "pal_id",
                       "msg-actions", "unread-dot", "SpeechRecognition",
                       "sb-collapsed", "chatGroupLabel", "Previous 7 days",
                       "chat-ico", "::-webkit-scrollbar", 'id="sideSearch"',
                       "All chats", "side-search", "svg-ico", "ICONS",
                       'id="uploadModelBtn"',
                       'id="modelFileInput"', "Choose model",
                       "del-btn", "More actions", "Report content",
                       "msg-menu", "openMsgMenu", "markReported",
                       "paintStats", "fmtStats", "msg-stats", "more-btn", "TTFT",
                       "Edit prompt", "Read aloud", "redoMsg", "editMsg",
                       "runSend", "grayscale(1)",
                       "#micBtn:not(.listening){filter:grayscale(1)}",
                       "#sendBtn{", 'id="chatTitle"', 'id="thinkBtn"', 'id="voiceBtn"',
                       'id="attachBtn"', 'id="chatHeadMenuBtn"', "Duplicate chat history",
                       "Export/Import", "openChatHeaderMenu", 'id="modelsFilterBtn"',
                       'id="modelFab"', "Ready to Use", "Available to Download",
                       "Reset Models List", "Group by Model Type", 'id="bAdvancedToggle"',
                       "Advanced Settings", "could run for up to 2", "Cannot share",
                       "Benchmark Config", 'id="infoLlama"', "Privacy Policy",
                       "pickerTabModels", "renderPickerModels", "/api/chats/import",
                       "Type your message here", "think-box", "paintSendBtn",
                       "modelNameByFile", "ICONS.send", 'id="uiDialog"', "uiConfirm",
                       "uiPrompt", "uiAlert", 'id="uiDialogYes"', 'id="uiDialogNo"',
                       'id="view-plus"', "Push local AI further.", "Saathi Pal Plus",
                       "/assets/plus-hero.jpg", "plus-hero", 'id="plusAmounts"',
                       "Choose an amount", "Get Plus ·", "plusCta", "refreshPlus",
                       "SUGGESTION_POOL", "paintWelcomeChips", 'data-suggest="pool"',
                       "sEngine", "AI engine"):
            self.assertIn(needle, app.HTML_PAGE)
        # in-chat usage strip + "Instant mode" pill text are gone
        self.assertNotIn('id="usageBar"', app.HTML_PAGE)
        # PocketPal's picker sheet has no "+ New Pal" footer on either tab
        self.assertNotIn('id="palNewBtn"', app.HTML_PAGE)
        # search lives inline in the sidebar now — no overlay popup/toggle
        self.assertNotIn('id="searchOverlay"', app.HTML_PAGE)
        self.assertNotIn('id="searchToggleBtn"', app.HTML_PAGE)
        # emoji icons are gone everywhere — clean SVG stroke icons instead
        self.assertNotIn("🔍", app.HTML_PAGE)
        self.assertNotIn("💬", app.HTML_PAGE)
        self.assertNotIn("🎤", app.HTML_PAGE)
        # native browser dialogs are gone — the centered floating dialog
        # (uiConfirm/uiPrompt/uiAlert) handles delete/rename/etc. instead
        self.assertNotIn('confirm(', app.HTML_PAGE)
        self.assertNotIn('prompt(', app.HTML_PAGE)
        self.assertNotIn('alert(', app.HTML_PAGE)
        self.assertNotIn("Instant mode", app.HTML_PAGE)
        # old labelled/bordered message-action buttons are gone (icon-only now)
        # (the sidebar ⋮ menu keeps its own "⧉ Copy chat" item — different thing)
        self.assertNotIn("mk('⧉ Copy'", app.HTML_PAGE)
        self.assertNotIn("mk('⎇ Branch'", app.HTML_PAGE)
        self.assertNotIn("mk('🔊 Speak'", app.HTML_PAGE)
        # regenerate/branch/delete live in the ⋯ menu now, not the visible row
        self.assertNotIn("mk('↻', 'Regenerate response'", app.HTML_PAGE)
        self.assertNotIn("mk('⎇', 'Branch chat from here'", app.HTML_PAGE)
        self.assertNotIn("'🎧'", app.HTML_PAGE)   # Listen icon gone; Read aloud now
        # your own messages carry only Copy + Edit prompt icons
        self.assertEqual(app.HTML_PAGE.count("mk(ICONS.volume,"), 1)   # Read aloud: replies only
        self.assertEqual(app.HTML_PAGE.count("mk(ICONS.pencil,"), 1)   # Edit: your messages only
        self.assertNotIn("mk('🗑'", app.HTML_PAGE)            # no inline delete icon
        # scrollbars are black + slim (chat area, pages, sidebar)
        self.assertIn("#chatBox::-webkit-scrollbar-thumb,.page::-webkit-scrollbar-thumb{background:#000", app.HTML_PAGE)
        self.assertIn(".side-list::-webkit-scrollbar-thumb{background:#000", app.HTML_PAGE)
        self.assertNotIn("scrollbar-color:#404040", app.HTML_PAGE)
        # your ⧉✏️ icons take the exact output-icon styling (no special rule)
        self.assertNotIn(".msg.user .msg-actions button{", app.HTML_PAGE)
        # your messages have no bubble background (same text colour as replies)
        self.assertIn(".msg.user{align-self:flex-end;background:transparent;color:#eee", app.HTML_PAGE)
        self.assertNotIn(".msg.user{align-self:flex-end;background:#10a37f", app.HTML_PAGE)
        # reply bubbles are transparent too
        self.assertIn(".msg.ai{align-self:flex-start;background:transparent;color:#eee", app.HTML_PAGE)
        self.assertNotIn(".msg.ai{align-self:flex-start;background:#262626", app.HTML_PAGE)
        # tok/s + ms/tok always shown ahead of TTFT (estimated for instant replies)
        self.assertIn("estimate tokens from the reply length", app.HTML_PAGE)
        # like/dislike feedback is gone from the page entirely
        self.assertNotIn("👍", app.HTML_PAGE)
        self.assertNotIn("fb-btn", app.HTML_PAGE)
        self.assertNotIn("setFeedback", app.HTML_PAGE)
        # typing-box send button is grey now, not green (and stop is not red)
        self.assertNotIn("#sendBtn.stop{background:#b91c1c}", app.HTML_PAGE)


class ModelsViewTest(unittest.TestCase):
    def test_recommended_and_custom_entries(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        orig = app.MODELS_DIR
        app.MODELS_DIR = tmp.name
        self.addCleanup(lambda: setattr(app, "MODELS_DIR", orig))
        with open(os.path.join(tmp.name, "my-own.gguf"), "wb") as fh:
            fh.truncate(51 * 1024 * 1024)   # sparse, >50 MB installed guard
        view = app._models_view()
        recs = [m for m in view if m.get("recommended")]
        self.assertLessEqual(len(recs), 1)   # zero when RAM is undetectable
        custom = [m for m in view if m["file"] == "my-own.gguf"]
        self.assertEqual(len(custom), 1)
        self.assertTrue(custom[0]["installed"])


class BenchmarkStatsTest(unittest.TestCase):
    def test_stream_done_carries_pp_tg_and_rss(self):
        # fake a loaded model + slow-ish token stream; done must carry
        # pp_tok_s / tg_tok_s (Benchmark page) and rss_mb.
        def fake_stream(prompt, chat_id=None, pal=None, max_tokens=None):
            for tok in ("The ", "Himalayas ", "are ", "tall."):
                time.sleep(0.01)
                yield tok
        orig_ensure, orig_stream = app.ensure_llama, app.stream_model
        app.ensure_llama = lambda: (True, "fake.gguf", "")
        app.stream_model = fake_stream
        try:
            events = list(app.stream_answer("Write a short paragraph about the Himalayas."))
        finally:
            app.ensure_llama, app.stream_model = orig_ensure, orig_stream
        done = [e for e in events if e.get("type") == "done"]
        self.assertEqual(len(done), 1)
        ev = done[0]
        self.assertIn("pp_tok_s", ev)
        self.assertIn("tg_tok_s", ev)
        self.assertIn("rss_mb", ev)
        self.assertGreater(ev["tg_tok_s"], 0)
        self.assertGreater(ev["stats"]["pp_tok_s"], 0)
        self.assertGreater(ev["stats"]["tg_tok_s"], 0)


class PalsUnitTest(unittest.TestCase):
    def test_payload_uses_pal_gen(self):
        orig = app.personal_context_text
        app.personal_context_text = lambda: ""
        try:
            pal = {"system_prompt": "You are a pirate.", "gen": {
                "temperature": 1.2, "n_predict": 0, "top_k": 10, "seed": 42,
                "typical_p": 0.9, "xtc_probability": 0.3, "xtc_threshold": 0.2,
                "mirostat": 2, "penalty_repeat": 1.1}}
            body = json.loads(app._payload("ahoy", False, None, pal))
        finally:
            app.personal_context_text = orig
        self.assertEqual(body["messages"][0]["content"], "You are a pirate.")
        self.assertEqual(body["temperature"], 1.2)
        self.assertEqual(body["top_k"], 10)
        self.assertNotIn("max_tokens", body)        # n_predict 0 = unlimited
        self.assertEqual(body["seed"], 42)
        self.assertEqual(body["typical_p"], 0.9)
        self.assertEqual(body["xtc_threshold"], 0.2)
        self.assertEqual(body["mirostat"], 2)
        self.assertEqual(body["repeat_penalty"], 1.1)

    def test_payload_defaults_without_pal(self):
        orig = app.personal_context_text
        app.personal_context_text = lambda: ""
        try:
            body = json.loads(app._payload("hi", False, None, None))
        finally:
            app.personal_context_text = orig
        self.assertEqual(body["temperature"], 0.3)   # pre-Pals behaviour
        self.assertEqual(body["max_tokens"], 256)
        self.assertNotIn("seed", body)
        self.assertNotIn("typical_p", body)
        self.assertNotIn("mirostat", body)

    def test_payload_max_tokens_override(self):
        orig = app.personal_context_text
        app.personal_context_text = lambda: ""
        try:
            body = json.loads(app._payload("x", False, None, None, max_tokens=33))
        finally:
            app.personal_context_text = orig
        self.assertEqual(body["max_tokens"], 33)    # benchmark TG override wins

    def test_think_toggle_strips_reasoning(self):
        def fake_stream(prompt, chat_id=None, pal=None, max_tokens=None):
            yield "<think>secret plan</think>"
            yield "The answer."
        orig_ensure, orig_stream = app.ensure_llama, app.stream_model
        app.ensure_llama = lambda *a, **k: (True, "fake.gguf", "")
        app.stream_model = fake_stream
        try:
            off = list(app.stream_answer("explain something here please", think=False))
            on = list(app.stream_answer("explain something here please", think=True))
        finally:
            app.ensure_llama, app.stream_model = orig_ensure, orig_stream
        done_off = [e for e in off if e.get("type") == "done"][-1]
        done_on = [e for e in on if e.get("type") == "done"][-1]
        self.assertEqual(done_off["reply"], "The answer.")
        self.assertIn("secret plan", done_on["reply"])

    def test_read_page_talent(self):
        on = dict(app.TALENT_DEFAULTS, read_page=True)
        orig = app._read_url_text
        app._read_url_text = lambda url: "Some readable page text."
        try:
            hit = app.instant_reply("read https://example.com/story", on)
        finally:
            app._read_url_text = orig
        self.assertIsNotNone(hit)
        self.assertIn("Some readable page text.", hit[0])
        self.assertEqual(hit[1], "Read web page")
        # talent OFF -> the read branch is skipped entirely
        off = dict(app.TALENT_DEFAULTS, read_page=False)
        self.assertIsNone(app.instant_reply("read https://example.com/story", off))

    def test_read_page_blocks_local_addresses(self):
        hit = app.instant_reply("read http://127.0.0.1:8080/secret", dict(app.TALENT_DEFAULTS))
        self.assertIsNotNone(hit)
        self.assertIn("blocked", hit[0])


class PocketPalParity42Test(unittest.TestCase):
    """Task #42: PocketPal 1.25.1 parity — expanded catalog + vision
    models, Hugging Face browser helpers, photo validation, mmproj
    discovery, pal knowledge documents, native voice bridge markers."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        orig_db = app.HISTORY_DB
        app.HISTORY_DB = os.path.join(tmp.name, "history.db")
        self.addCleanup(lambda: setattr(app, "HISTORY_DB", orig_db))

    # ---- catalog ----
    def test_catalog_expanded_with_pocketpal_models(self):
        ids = {m["id"] for m in app.MODELS}
        for want in ["qwen35-2b", "qwen35-4b", "qwen25-coder-05b", "phi4-mini",
                     "ministral-3b", "ling-tiny", "granite-42-3b", "tiny-aya",
                     "gemma-3-4b", "gemma-4-e4b", "lfm25-12b", "lfm25-26b",
                     "lfm25-8b-a1b", "smolvlm-500m", "lfm3-vl-2b",
                     "bonsai-2-2b", "bonsai-2-4b"]:
            self.assertIn(want, ids)
        q = app.get_model("Qwen3.5-2B-Q4_K_M.gguf")
        self.assertIsNotNone(q)
        self.assertIn("unsloth/Qwen3.5-2B-GGUF", q["url"])
        self.assertGreaterEqual(len(app.MODELS), 24)

    def test_vision_catalog_entries_have_mmproj(self):
        for mid in ["lfm25-vl-450m", "smolvlm-500m", "lfm3-vl-2b",
                    "bonsai-2-2b", "bonsai-2-4b"]:
            entry = app.get_model(mid)
            self.assertIsNotNone(entry, mid)
            self.assertTrue(entry.get("mmproj"), mid)
            self.assertTrue(entry["mmproj_url"].startswith("https://huggingface.co/"), mid)
            self.assertTrue(entry["mmproj"].lower().endswith(".gguf"), mid)

    # ---- HF browser helpers ----
    def test_hf_repo_guard(self):
        self.assertEqual(app._hf_clean_repo("unsloth/Qwen3.5-2B-GGUF"),
                         "unsloth/Qwen3.5-2B-GGUF")
        self.assertEqual(app._hf_clean_repo("/bartowski/x-GGUF/"), "bartowski/x-GGUF")
        for bad in ["../etc", "a/b/c", "a//b", "no-slash", "a/../b", "", None, "a b/c"]:
            self.assertIsNone(app._hf_clean_repo(bad), bad)

    def test_hf_entry_builds_download_urls(self):
        e = app._hf_entry("unsloth/Qwen3.5-2B-GGUF", "Qwen3.5-2B-Q4_K_M.gguf", 1400)
        self.assertEqual(
            e["url"],
            "https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/main/Qwen3.5-2B-Q4_K_M.gguf")
        self.assertEqual(e["file"], "Qwen3.5-2B-Q4_K_M.gguf")
        self.assertIsNone(app._hf_entry("unsloth/Qwen3.5-2B-GGUF", "readme.md"))
        self.assertIsNone(app._hf_entry("bad repo!", "m.gguf"))
        e2 = app._hf_entry("ggml-org/SmolVLM-500M-Instruct-GGUF",
                           "SmolVLM-500M-Instruct-Q8_0.gguf", 640,
                           "mmproj-SmolVLM-500M-Instruct-Q8_0.gguf")
        self.assertTrue(e2["mmproj_url"].endswith("/mmproj-SmolVLM-500M-Instruct-Q8_0.gguf"))

    def test_hf_search_and_files_with_stubbed_http(self):
        from unittest import mock

        class _Resp:
            def __init__(self, payload):
                self._payload = payload

            def read(self):
                return json.dumps(self._payload).encode()

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        seen = {}

        def fake_open(req, timeout=None):
            seen["url"] = req.full_url
            if "blobs=true" in req.full_url:
                return _Resp({"siblings": [
                    {"rfilename": "model-Q4_K_M.gguf", "size": 1_400_000_000},
                    {"rfilename": "mmproj-model-Q8_0.gguf", "size": 450_000_000},
                    {"rfilename": "README.md", "size": 1000},
                    {"rfilename": "sub/inner.gguf", "size": 5},
                ]})
            return _Resp([{"id": "unsloth/Qwen3.5-2B-GGUF", "downloads": 1234,
                           "likes": 56, "pipeline_tag": "text-generation",
                           "gated": False}])

        with mock.patch("urllib.request.urlopen", fake_open):
            found = app.hf_search("qwen3")
            self.assertIn("filter=gguf", seen["url"])
            self.assertEqual(found["models"][0]["id"], "unsloth/Qwen3.5-2B-GGUF")
            self.assertEqual(found["models"][0]["downloads"], 1234)
            files = app.hf_files("unsloth/Qwen3.5-2B-GGUF")
            self.assertEqual(len(files["files"]), 2)  # README + nested dropped
            self.assertFalse(files["files"][0]["mmproj"])  # models listed first
            self.assertTrue(files["files"][1]["mmproj"])
            self.assertEqual(files["files"][1]["size_mb"], 450.0)
        with mock.patch("urllib.request.urlopen", side_effect=OSError("down")):
            self.assertIn("error", app.hf_search("x"))
            self.assertIn("error", app.hf_files("unsloth/Qwen3.5-2B-GGUF"))
        self.assertIn("error", app.hf_files("../etc/passwd"))

    def test_download_model_fetches_mmproj_companion(self):
        calls = []

        def fake_download_file(url, dest, progress=None, headers=None, chunk=262144):
            calls.append(os.path.basename(dest))
            with open(dest, "wb") as fh:
                fh.write(b"GGUF")
                fh.truncate(60_000_000)
            if progress:
                progress(60_000_000, 60_000_000)
            return dest

        orig = download_models.download_file
        download_models.download_file = fake_download_file
        self.addCleanup(lambda: setattr(download_models, "download_file", orig))
        with tempfile.TemporaryDirectory() as td:
            entry = app.get_model("smolvlm-500m")
            download_models.download_model(entry, td)
            self.assertIn("SmolVLM-500M-Instruct-Q8_0.gguf", calls)
            self.assertIn("mmproj-SmolVLM-500M-Instruct-Q8_0.gguf", calls)
            calls.clear()
            download_models.download_model(entry, td)  # both present: no refetch
            self.assertEqual(calls, [])

    # ---- vision plumbing ----
    def test_clean_image_validation(self):
        import base64 as _b64
        good = "data:image/png;base64," + _b64.b64encode(b"\x89PNG\r\n\x1a\n").decode()
        self.assertEqual(app._clean_image(good), good)
        self.assertIsNone(app._clean_image(None))
        self.assertIsNone(app._clean_image(""))
        self.assertIsNone(app._clean_image("https://example.com/x.png"))
        self.assertIsNone(app._clean_image("data:image/png;base64,!!!nope!!!"))
        self.assertIsNone(app._clean_image("data:image/png;base64," + "A" * 3_500_000))
        self.assertIsNone(app._clean_image("data:text/plain;base64,aGk="))
        self.assertIsNone(app._clean_image(12345))

    def test_image_message_shape(self):
        import base64 as _b64
        img = "data:image/jpeg;base64," + _b64.b64encode(b"\xff\xd8\xff").decode()
        msgs = app._messages("what is this?", None, None, image=img)
        content = msgs[-1]["content"]
        self.assertIsInstance(content, list)
        self.assertEqual(content[0], {"type": "text", "text": "what is this?"})
        self.assertEqual(content[1]["type"], "image_url")
        self.assertEqual(content[1]["image_url"]["url"], img)
        plain = app._messages("hello there", None, None)
        self.assertEqual(plain[-1]["content"], "hello there")

    def test_bad_image_gets_friendly_vision_reply(self):
        out = app.answer("", image="data:image/png;base64,junk!!")
        self.assertEqual(out["source"], "vision")
        self.assertIn("couldn't be read", out["reply"])
        out2 = app.answer("")
        self.assertEqual(out2["reply"], "Type a message first.")

    def test_local_create_refuses_text_fallback_for_images(self):
        class _FakeLLM:
            def create_chat_completion(self, **kw):
                raise TypeError("chat handler needed for images")

            def create_completion(self, **kw):
                return {"choices": [{"message": {"content": "fallback-used"}}]}

        with self.assertRaises(TypeError):
            app._local_create(_FakeLLM(),
                              [{"role": "user", "content": "x"}],
                              False, None, 16, image_ok=True)
        out = app._local_create(_FakeLLM(),
                                [{"role": "user", "content": "x"}],
                                False, None, 16)
        self.assertEqual(out["choices"][0]["message"]["content"], "fallback-used")

    def test_mmproj_discovery_and_installed_exclusion(self):
        with tempfile.TemporaryDirectory() as td:
            def _mk(name, size):
                p = os.path.join(td, name)
                with open(p, "wb") as fh:
                    fh.truncate(size)
                return p

            model = _mk("SmolVLM-500M-Instruct-Q8_0.gguf", 60_000_000)
            _mk("mmproj-SmolVLM-500M-Instruct-Q8_0.gguf", 110_000_000)
            _mk("other-model.gguf", 60_000_000)
            orig = app.MODELS_DIR
            app.MODELS_DIR = td
            self.addCleanup(lambda: setattr(app, "MODELS_DIR", orig))
            found = app._find_mmproj(model)
            self.assertIsNotNone(found)
            self.assertTrue(found.endswith("mmproj-SmolVLM-500M-Instruct-Q8_0.gguf"))
            installed = app._installed_files()
            self.assertNotIn("mmproj-SmolVLM-500M-Instruct-Q8_0.gguf", installed)
            self.assertIn("SmolVLM-500M-Instruct-Q8_0.gguf", installed)
            # no catalog link, but exactly one projector exists -> that one
            self.assertIsNotNone(app._find_mmproj(os.path.join(td, "other-model.gguf")))

    # ---- pal knowledge ----
    def test_pal_doc_lifecycle_and_retrieval(self):
        pal = app.create_pal({"name": "Scholar"})
        pid = pal["id"]
        text = ("Pokhara is a city in Nepal beside Phewa Lake.\n\n"
                "The capital of Nepal is Kathmandu. Kathmandu has many temples.\n\n"
                "Cooking rice needs water and heat for about twenty minutes.")
        doc = app.add_pal_doc(pid, "notes.txt", text)
        self.assertGreater(doc["chunks"], 0)
        docs = app.list_pal_docs(pid)
        self.assertEqual(len(docs), 1)
        pal_now = app.get_pal(pid)
        hit = app._pal_knowledge_context(pal_now, "what is the capital of Nepal?")
        self.assertIn("Kathmandu", hit)
        self.assertIn("Knowledge files attached", hit)
        miss = app._pal_knowledge_context(pal_now, "quantum chromodynamics lecture")
        self.assertEqual(miss, "")
        self.assertTrue(app.delete_pal_doc(pid, doc["id"]))
        self.assertEqual(app.list_pal_docs(pid), [])
        self.assertFalse(app.delete_pal_doc(pid, doc["id"]))

    def test_pal_doc_rejects_empty_and_unknown_pal(self):
        with self.assertRaises(ValueError):
            app.add_pal_doc(999999, "x.txt", "some text here")
        pal = app.create_pal({"name": "Empty"})
        with self.assertRaises(ValueError):
            app.add_pal_doc(pal["id"], "x.txt", "   ")

    def test_doc_text_extraction_pdf_docx_txt(self):
        import io as _io
        import zipfile as _zf
        stream = b"BT (Hello from the PDF) Tj ET"
        pdf = (b"%PDF-1.4\n1 0 obj<</Length " + str(len(stream)).encode()
               + b">>stream\n" + stream + b"\nendstream endobj")
        self.assertIn("Hello from the PDF", app._extract_doc_text("a.pdf", pdf))
        buf = _io.BytesIO()
        with _zf.ZipFile(buf, "w") as zf:
            zf.writestr("word/document.xml", "<w:p><w:t>Word &amp; doc</w:t></w:p>")
        self.assertIn("Word & doc", app._extract_doc_text("a.docx", buf.getvalue()))
        self.assertEqual(app._extract_doc_text("a.txt", "héllo".encode("utf-8")), "héllo")
        with self.assertRaises(ValueError):
            app._extract_doc_text("a.pdf", b"%PDF-1.4 no text streams here")
        with self.assertRaises(ValueError):
            app._extract_doc_text("a.exe", b"\x00\x01\x02binary")

    def test_chunk_text_splits_long_paragraphs(self):
        chunks = app._chunk_text("word " * 900)
        self.assertGreater(len(chunks), 3)
        self.assertTrue(all(len(c) <= 1200 for c in chunks))

    def test_messages_include_pal_knowledge(self):
        pal = app.create_pal({"name": "Guide"})
        app.add_pal_doc(pal["id"], "geo.txt",
                        "The Phewa Lake is in Pokhara.\n\nMountains are tall.")
        msgs = app._messages("Tell me about Phewa Lake in Pokhara", None,
                             app.get_pal(pal["id"]))
        self.assertIn("Phewa Lake", msgs[0]["content"])
        self.assertIn("Knowledge files attached", msgs[0]["content"])

    # ---- UI markers ----
    def test_voice_bridge_and_new_ui_present(self):
        html = app.HTML_PAGE
        for needle in ["SaathiVoice", "__saathiSpeechFinal", "photoBtn",
                       "photoPreview", "hfSheet", "hfSearchBtn", "epDocs",
                       "epDocInput", "Browse Hugging Face", "Knowledge files"]:
            self.assertIn(needle, html)
        kt_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "android", "app", "src", "main", "java", "com",
                               "saathipal", "app", "MainActivity.kt")
        with open(kt_path, encoding="utf-8") as fh:
            kt = fh.read()
        self.assertIn("SaathiVoice", kt)
        self.assertIn("RecognizerIntent", kt)
        self.assertIn("TextToSpeech", kt)


class PocketPalLive42Test(unittest.TestCase):
    """Task #42 over real HTTP: pal-docs endpoints, HF endpoint shapes,
    photo chat without a model, catalog vision flags."""

    PORT3 = 18233

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        models_dir = os.path.join(cls._tmp.name, "models")
        os.makedirs(models_dir)
        env = dict(os.environ)
        env.update({"ARGON_PORT": str(cls.PORT3), "ARGON_HOST": "127.0.0.1",
                    "ARGON_HISTORY_DB": os.path.join(cls._tmp.name, "history.db"),
                    "ARGON_MODELS_DIR": models_dir})
        cls.proc = subprocess.Popen(
            [sys.executable, "app.py"],
            cwd=os.path.dirname(os.path.abspath(__file__)),
            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                if _http_on(cls.PORT3, "GET", "/api/status", timeout=2)[0] == 200:
                    break
            except Exception:
                pass
            time.sleep(0.3)
        else:
            raise RuntimeError("app did not start for pocketpal42 live test")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except Exception:
            cls.proc.kill()
        cls._tmp.cleanup()

    def test_pal_docs_http_roundtrip(self):
        import base64 as _b64
        status, body = _http_on(self.PORT3, "POST", "/api/pals", {"name": "DocPal"})
        self.assertEqual(status, 201)
        pid = json.loads(body)["pal"]["id"]
        raw = "The Phewa Lake sits in Pokhara.\n\nRara Lake is in Mugu.".encode()
        status, body = _http_on(self.PORT3, "POST", f"/api/pals/{pid}/docs",
                                {"name": "lakes.txt",
                                 "file_b64": _b64.b64encode(raw).decode()})
        self.assertEqual(status, 201, body)
        doc = json.loads(body)["doc"]
        status, body = _http_on(self.PORT3, "GET", f"/api/pals/{pid}/docs")
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(body)["docs"]), 1)
        status, body = _http_on(self.PORT3, "POST", f"/api/pals/{pid}/docs",
                                {"name": "x.pdf", "file_b64": "!!!not-base64!!!"})
        self.assertEqual(status, 400, body)
        status, body = _http_on(self.PORT3, "DELETE",
                                f"/api/pals/{pid}/docs/{doc['id']}")
        self.assertEqual(status, 200, body)
        status, body = _http_on(self.PORT3, "GET", f"/api/pals/{pid}/docs")
        self.assertEqual(json.loads(body)["docs"], [])
        status, _body = _http_on(self.PORT3, "DELETE",
                                 f"/api/pals/{pid}/docs/{doc['id']}")
        self.assertEqual(status, 404)
        status, _body = _http_on(self.PORT3, "GET", "/api/pals/999999/docs")
        self.assertEqual(status, 404)

    def test_models_catalog_has_vision_flags(self):
        status, body = _http_on(self.PORT3, "GET", "/api/models")
        self.assertEqual(status, 200)
        models = {m["id"]: m for m in json.loads(body)["models"]}
        self.assertTrue(models["smolvlm-500m"]["vision"])
        self.assertFalse(models["phone"]["vision"])
        self.assertFalse(models["smolvlm-500m"]["mmproj_installed"])

    def test_hf_endpoints_respond_safely(self):
        status, body = _http_on(self.PORT3, "GET",
                                "/api/hf/files?repo=..%2Fetc%2Fpasswd")
        self.assertEqual(status, 502)
        self.assertIn("error", json.loads(body))
        status, body = _http_on(self.PORT3, "GET", "/api/hf/search?q=qwen")
        self.assertIn(status, (200, 502))
        data = json.loads(body)
        self.assertTrue("models" in data or "error" in data)

    def test_chat_photo_without_model_is_graceful(self):
        import base64 as _b64
        img = "data:image/png;base64," + _b64.b64encode(b"\x89PNG\r\n").decode()
        status, body = _http_on(self.PORT3, "POST", "/api/chat",
                                {"prompt": "look at this", "image": img})
        self.assertEqual(status, 200, body)
        data = json.loads(body)
        self.assertEqual(data["source"], "no-model")
        status, body = _http_on(self.PORT3, "POST", "/api/chat",
                                {"prompt": "look", "image": "data:image/png;base64,junk!!"})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["source"], "vision")


class EngineBundled43Test(unittest.TestCase):
    """Task #43: the engine ships inside the app (PocketPal-style) — no
    install step on the APK (bundled via Chaquopy) or the PC zip
    (bundled bin/<platform>/llama-server)."""

    def test_find_llama_bin_uses_bundled_platform_subdir(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as td:
            for sub, plat in [("linux", "linux"), ("macos", "darwin")]:
                d = os.path.join(td, "bin", sub)
                os.makedirs(d)
                exe = os.path.join(d, "llama-server")
                with open(exe, "w") as fh:
                    fh.write("fake")
                orig_base = app.BASE_DIR
                app.BASE_DIR = td
                try:
                    with mock.patch.object(sys, "platform", plat):
                        with mock.patch.dict(os.environ, {}, clear=False):
                            os.environ.pop("ARGON_LLAMA_BIN", None)
                            hit = app._find_llama_bin()
                        self.assertEqual(hit, exe)
                finally:
                    app.BASE_DIR = orig_base
                os.remove(exe)

    def test_prepare_lib_deep_walk_finds_library(self):
        with tempfile.TemporaryDirectory() as td:
            deep = os.path.join(td, "appfiles", "chaquo", "v16", "py313",
                                "arm64", "site-packages", "llama_cpp", "lib")
            os.makedirs(deep)
            with open(os.path.join(deep, "libllama.so"), "wb") as fh:
                fh.write(b"\x7fELF")
            orig_db, orig_prepped = app.HISTORY_DB, app._llama_lib_prepped
            orig_env = os.environ.get("LLAMA_CPP_LIB_PATH")
            app.HISTORY_DB = os.path.join(td, "appfiles", "chat_history.db")
            app._llama_lib_prepped = False
            os.environ.pop("LLAMA_CPP_LIB_PATH", None)
            try:
                app._prepare_llama_cpp_lib()
                self.assertEqual(os.environ.get("LLAMA_CPP_LIB_PATH"), deep)
            finally:
                app.HISTORY_DB = orig_db
                app._llama_lib_prepped = orig_prepped
                if orig_env is None:
                    os.environ.pop("LLAMA_CPP_LIB_PATH", None)
                else:
                    os.environ["LLAMA_CPP_LIB_PATH"] = orig_env

    def test_prepare_lib_no_crash_when_absent(self):
        with tempfile.TemporaryDirectory() as td:
            orig_db, orig_prepped = app.HISTORY_DB, app._llama_lib_prepped
            orig_env = os.environ.get("LLAMA_CPP_LIB_PATH")
            app.HISTORY_DB = os.path.join(td, "chat_history.db")
            app._llama_lib_prepped = False
            os.environ.pop("LLAMA_CPP_LIB_PATH", None)
            try:
                app._prepare_llama_cpp_lib()  # must simply do nothing
                self.assertIsNone(os.environ.get("LLAMA_CPP_LIB_PATH"))
            finally:
                app.HISTORY_DB = orig_db
                app._llama_lib_prepped = orig_prepped
                if orig_env is None:
                    os.environ.pop("LLAMA_CPP_LIB_PATH", None)
                else:
                    os.environ["LLAMA_CPP_LIB_PATH"] = orig_env

    def test_status_reports_is_android(self):
        view = app.status_view()
        self.assertIn("is_android", view)
        self.assertEqual(view["is_android"], sys.platform.startswith("android"))

    def test_android_engine_messages_say_bundled_not_pip(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "qwen2.5-0.5b-instruct-q4_k_m.gguf"), "wb") as fh:
                fh.truncate(60_000_000)
            orig_dir = app.MODELS_DIR
            app.MODELS_DIR = td
            try:
                with mock.patch.object(sys, "platform", "android"), \
                        mock.patch.object(app, "_has_llama_cpp", lambda: False), \
                        mock.patch.object(app, "_find_llama_bin", lambda: None), \
                        mock.patch.object(app, "_llama_healthy", lambda: False):
                    ok, model_file, msg = app.ensure_llama()
                self.assertFalse(ok)
                self.assertIsNotNone(model_file)
                self.assertIn("bundled", msg)
                self.assertNotIn("pip install", msg)
            finally:
                app.MODELS_DIR = orig_dir

    def test_engine_card_never_shown_on_android_ui(self):
        self.assertIn("!!s.is_android", app.HTML_PAGE)
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "android", "app", "build.gradle"),
                  encoding="utf-8") as fh:
            gradle = fh.read()
        self.assertIn("llama-cpp-python==0.3.32", gradle)  # engine bundled in APK

    def test_setup_scripts_skip_engine_install_when_bundled(self):
        root = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(root, "setup.bat"), encoding="utf-8") as fh:
            bat = fh.read()
        self.assertIn('bin\\windows\\llama-server.exe', bat)
        with open(os.path.join(root, "setup.sh"), encoding="utf-8") as fh:
            sh = fh.read()
        self.assertIn("bin/linux/llama-server", sh)
        self.assertIn("no install needed", sh)

    def test_workflow_bundles_llama_server_into_pc_zip(self):
        wf = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               ".github", "workflows", "build-apk.yml"),
                  encoding="utf-8").read()
        self.assertIn("bin-win-cpu-x64.zip", wf)
        self.assertIn("saathi-pal/bin/windows", wf)
        self.assertIn("saathi-pal/bin/linux", wf)
        self.assertIn("saathi-pal/bin/macos", wf)



class EditionPackaging46Test(unittest.TestCase):
    """Task #46: CI publishes easy-access APK + PC zip for the
    PocketPal-style edition to the rolling edition-latest release."""

    def _read_rel(self, rel):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), rel)
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def test_workflow_publishes_edition_release(self):
        wf = self._read_rel(".github/workflows/build-apk.yml")
        self.assertIn("tag_name: edition-latest", wf)
        self.assertIn("saathi-pal-edition.apk", wf)
        self.assertIn("saathi-pal-edition-pc.zip", wf)

    def test_edition_apk_built_from_backend_server(self):
        wf = self._read_rel(".github/workflows/build-apk.yml")
        self.assertIn("Build Saathi Pal-style edition APK", wf)
        self.assertIn("saathi-pal-edition/backend/server.py", wf)
        self.assertIn("edition app.py rebranded", wf)

    def test_edition_zip_bundles_frontend_and_engines(self):
        wf = self._read_rel(".github/workflows/build-apk.yml")
        self.assertIn("Build Saathi Pal-style edition PC zip", wf)
        self.assertIn("saathi-pal-edition/backend/bin/windows/llama-server.exe", wf)
        self.assertIn("test -f saathi-pal-edition/frontend/index.html", wf)

    def test_readmes_link_edition_downloads(self):
        for rel in ["README.md", "saathi-pal-edition/README.md"]:
            self.assertIn("releases/download/edition-latest/saathi-pal-edition.apk",
                          self._read_rel(rel), rel)
            self.assertIn("releases/download/edition-latest/saathi-pal-edition-pc.zip",
                          self._read_rel(rel), rel)



class EngineRemake47Test(unittest.TestCase):
    """Engine v2 remake: chunk parsing, chat-template fallback, robust
    lib discovery, dynamic-port llama-server spawn against a fake
    binary, diagnostics/reset, and status surfacing of engine errors."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._saved = {
            "MODELS_DIR": app.MODELS_DIR, "_selected_file": app._selected_file,
            "_loaded_file": app._loaded_file, "_llama_port": app._llama_port,
            "LLAMA_URL": app.LLAMA_URL, "LLAMA_HEALTH": app.LLAMA_HEALTH,
            "_engine_last_error": app._engine_last_error,
            "_llama_lib_prepped": app._llama_lib_prepped,
            "_llama_lib_last_try": app._llama_lib_last_try,
            "_local_llama": app._local_llama,
            "_find_llama_bin": app._find_llama_bin,
            "_has_llama_cpp": app._has_llama_cpp,
            "_find_mmproj": app._find_mmproj,
        }
        self._orig_env = os.environ.get("LLAMA_CPP_LIB_PATH")
        app._local_llama = None
        self.addCleanup(self._restore)

    def _restore(self):
        app.stop_llama()
        for key, val in self._saved.items():
            setattr(app, key, val)
        if self._orig_env is None:
            os.environ.pop("LLAMA_CPP_LIB_PATH", None)
        else:
            os.environ["LLAMA_CPP_LIB_PATH"] = self._orig_env

    def test_chunk_text_chat_and_completion_shapes(self):
        self.assertEqual(app._stream_chunk_text(
            {"choices": [{"delta": {"content": "hi"}}]}), "hi")
        self.assertEqual(app._stream_chunk_text(
            {"choices": [{"text": "yo"}]}), "yo")
        self.assertEqual(app._stream_chunk_text(
            {"choices": [{"delta": {"text": "zz"}}]}), "zz")
        self.assertEqual(app._stream_chunk_text({"choices": []}), "")
        self.assertEqual(app._stream_chunk_text({}), "")
        self.assertEqual(app._stream_chunk_text(None), "")

    def test_local_create_falls_back_without_chat_template(self):
        class FakeLLM:
            def __init__(self):
                self.completion_prompt = None

            def create_chat_completion(self, **kw):
                raise ValueError("no chat template found")

            def create_completion(self, prompt=None, **kw):
                self.completion_prompt = prompt
                return {"choices": [{"message": {"content": "fallback-ok"}}]}

        llm = FakeLLM()
        out = app._local_create(
            llm, [{"role": "user", "content": "hello"}], False, None, 16)
        self.assertEqual(out["choices"][0]["message"]["content"], "fallback-ok")
        self.assertIn("hello", llm.completion_prompt)

    def test_prepare_finds_lib_in_package_layout(self):
        import importlib.util
        spec = importlib.util.find_spec("llama_cpp")
        pkg = os.path.join(self._tmp.name, "llama_cpp", "lib")
        os.makedirs(pkg)
        open(os.path.join(pkg, "libllama.so"), "wb").close()
        app._llama_lib_prepped = False
        app._llama_lib_last_try = 0.0
        os.environ.pop("LLAMA_CPP_LIB_PATH", None)
        sys.path.insert(0, self._tmp.name)
        try:
            if spec is not None and self._tmp.name not in " ".join(
                    spec.submodule_search_locations or []):
                self.skipTest("real llama_cpp installed in this env")
            self.assertTrue(app._prepare_llama_cpp_lib())
            self.assertEqual(os.environ.get("LLAMA_CPP_LIB_PATH"), pkg)
        finally:
            sys.path.remove(self._tmp.name)
            sys.modules.pop("llama_cpp", None)

    def test_spawn_fake_llama_server_on_free_port(self):
        fake = os.path.join(self._tmp.name, "fake_llama_server.py")
        with open(fake, "w", encoding="utf-8") as fh:
            fh.write("#!" + sys.executable + "\n" + FAKE_LLAMA)
        os.chmod(fake, 0o755)
        models = os.path.join(self._tmp.name, "models")
        os.makedirs(models)
        with open(os.path.join(models, "fake.gguf"), "wb") as fh:
            fh.truncate(60_000_000)
        app.MODELS_DIR = models
        app._selected_file = "fake.gguf"
        app._find_llama_bin = lambda: fake
        app._has_llama_cpp = lambda: False
        app._find_mmproj = lambda p: None
        ok, base, err = app.ensure_llama()
        self.assertTrue(ok, err)
        self.assertEqual(base, "fake.gguf")
        self.assertTrue(app._llama_port)
        self.assertIn("127.0.0.1:" + str(app._llama_port), app.LLAMA_URL)
        tokens = "".join(app.stream_model("hello world"))
        self.assertIn("STREAM", tokens)
        self.assertTrue(app.ask_model("hello world").startswith("FAKE:"))
        diag = app.engine_diagnose()
        self.assertEqual(diag["binary"]["path"], fake)
        self.assertTrue(diag["server"]["running"])
        self.assertTrue(diag["server"]["healthy"])

    def test_diagnose_shape_status_fields_and_reset(self):
        diag = app.engine_diagnose()
        for key in ("inprocess", "binary", "server", "engine", "last_error"):
            self.assertIn(key, diag)
        self.assertIn("importable", diag["inprocess"])
        self.assertIn("stderr_tail", diag["server"])
        view = app.status_view()
        for key in ("engine_error", "llama_port", "llama_stderr_tail",
                    "llama_lib_error", "llama_cpp_import_error"):
            self.assertIn(key, view)
        app._engine_last_error = "boom"
        app._engine_reset()
        self.assertIsNone(app._engine_last_error)



class PocketPalEngine48Test(unittest.TestCase):
    """Task #48: PocketPal 1.25.1's engine (librnllama.so) is copied
    into the repo, preferred by the loader, and shipped in every
    APK/zip by CI."""

    def _root(self, rel):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), rel)

    def test_pocketpal_engine_libs_in_repo(self):
        lib = self._root("saathi-engine/arm64-v8a/librnllama.so")
        self.assertTrue(os.path.isfile(lib))
        self.assertGreater(os.path.getsize(lib), 10_000_000)
        with open(lib, "rb") as fh:
            self.assertEqual(fh.read(4), b"\x7fELF")
        self.assertTrue(os.path.isfile(
            self._root("saathi-engine/arm64-v8a/libc++_shared.so")))
        self.assertTrue(os.path.isfile(self._root("saathi-engine/ENGINE.md")))

    def test_workflow_refreshes_engine_from_native_apk(self):
        """Task #52: the build-apk job runs after the native job and
        copies librnllama.so/libc++_shared.so out of the newest
        saathi-pal-native.apk (edition-latest) before bundling, so the
        main APK always ships the engine from the current native build.
        The committed PocketPal 1.25.1 copies remain the fallback."""
        path = self._root(".github/workflows/build-apk.yml")
        with open(path, encoding="utf-8") as fh:
            wf = fh.read()
        self.assertIn("needs: build-pocketpal-native", wf)
        self.assertIn("Refresh Saathi Pal engine from newest native APK", wf)
        self.assertIn("releases/download/edition-latest/saathi-pal-native.apk", wf)
        self.assertIn("librnllama.so", wf)

    def test_no_pocketpal_name_in_app_ui_or_workflow(self):
        """Task #53: the previous Saathi Pal app is fully rebranded —
        no 'PocketPal' name anywhere in the shipped UI markup and no
        old pocketpal-engine / saathi-pal-pocketpal paths left in CI
        (folders are saathi-engine / saathi-pal-edition now). Internal
        code identifiers and the factual provenance comment in app.py
        may still mention PocketPal; user-visible text may not."""
        self.assertNotIn("PocketPal", app.HTML_PAGE)
        with open(self._root(".github/workflows/build-apk.yml"),
                  encoding="utf-8") as fh:
            wf = fh.read()
        self.assertNotIn("pocketpal-engine", wf)
        self.assertNotIn("saathi-pal-pocketpal", wf)
        self.assertIn("saathi-engine/arm64-v8a/librnllama.so", wf)
        self.assertTrue(os.path.isfile(
            self._root("saathi-engine/arm64-v8a/librnllama.so")))

    def test_prepare_prefers_pocketpal_engine_dir(self):
        with tempfile.TemporaryDirectory() as td:
            pp = os.path.join(td, "saathi-engine")
            wheel = os.path.join(td, "llama_cpp", "lib")
            for d in (pp, wheel):
                os.makedirs(d)
                open(os.path.join(d, "libllama.so"), "wb").close()
            saved = (app._llama_lib_prepped, app._llama_lib_last_try,
                     getattr(app, "_llama_lib_last_key", None),
                     os.environ.get("LLAMA_CPP_LIB_PATH"))
            app._llama_lib_prepped = False
            app._llama_lib_last_try = 0.0
            app._llama_lib_last_key = None
            os.environ.pop("LLAMA_CPP_LIB_PATH", None)
            sys.path.insert(0, td)
            try:
                self.assertTrue(app._prepare_llama_cpp_lib())
                self.assertEqual(os.environ.get("LLAMA_CPP_LIB_PATH"), pp)
            finally:
                sys.path.remove(td)
                sys.modules.pop("llama_cpp", None)
                (app._llama_lib_prepped, app._llama_lib_last_try,
                 app._llama_lib_last_key) = saved[:3]
                if saved[3] is None:
                    os.environ.pop("LLAMA_CPP_LIB_PATH", None)
                else:
                    os.environ["LLAMA_CPP_LIB_PATH"] = saved[3]

    def test_workflow_ships_pocketpal_engine(self):
        with open(self._root(".github/workflows/build-apk.yml"),
                  encoding="utf-8") as fh:
            wf = fh.read()
        self.assertIn("saathi-engine/arm64-v8a/librnllama.so", wf)
        self.assertIn("assets/chaquo/python/saathi-engine/libllama.so", wf)
        self.assertIn("jniLibs/arm64-v8a/libllama.so", wf)
        self.assertIn("cp -r saathi-engine saathi-pal/saathi-engine", wf)
        self.assertIn("saathi-pal-edition/saathi-engine", wf)



class PocketPalCopy49Test(unittest.TestCase):
    """Task #49: ALL PocketPal frontend+backend source copied into
    pocketpal-copy/ (MIT, attributed), rebranded Saathi Pal, and
    published as pocketpal-copy.zip by CI."""

    def _root(self, rel):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), rel)

    def test_frontend_and_backend_copied(self):
        base = self._root("pocketpal-copy")
        for rel in ["frontend/package.json", "frontend/src", "frontend/App.tsx",
                    "frontend/app.json", "frontend/yarn.lock",
                    "backend/android/app/build.gradle", "backend/ios",
                    "LICENSE", "README.md", "build-android.sh"]:
            self.assertTrue(os.path.exists(os.path.join(base, rel)), rel)
        with open(os.path.join(base, "LICENSE"), encoding="utf-8") as fh:
            lic = fh.read()
        self.assertIn("MIT License", lic)
        self.assertIn("Asghar Ghorbani", lic)

    def test_rebranded_saathi_pal(self):
        base = self._root("pocketpal-copy")
        with open(os.path.join(base, "frontend/app.json"),
                  encoding="utf-8") as fh:
            self.assertIn("Saathi Pal", fh.read())
        with open(os.path.join(base, "frontend/package.json"),
                  encoding="utf-8") as fh:
            self.assertIn('"name": "saathi-pal"', fh.read())
        with open(os.path.join(
                base, "backend/android/app/src/main/res/values/strings.xml"),
                encoding="utf-8") as fh:
            self.assertIn("Saathi Pal", fh.read())
        with open(os.path.join(base, "backend/android/app/build.gradle"),
                  encoding="utf-8") as fh:
            gradle = fh.read()
        self.assertIn('applicationId "com.saathipal.app"', gradle)
        self.assertNotIn('applicationId "com.pocketpalai"', gradle)

    def test_workflow_publishes_source_zip(self):
        with open(self._root(".github/workflows/build-apk.yml"),
                  encoding="utf-8") as fh:
            wf = fh.read()
        self.assertIn("pocketpal-copy.zip", wf)
        self.assertIn("Build Saathi Pal source copy zip", wf)



class PocketPalNative50Test(unittest.TestCase):
    """Task #50: CI builds the real PocketPal native APK from
    pocketpal-copy/ (llama.rn engine), stable-signed with the Saathi
    Pal key so it installs as an update — no uninstall needed."""

    def test_workflow_has_native_build_job(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            ".github/workflows/build-apk.yml")
        with open(path, encoding="utf-8") as fh:
            wf = fh.read()
        self.assertIn("build-pocketpal-native:", wf)
        self.assertIn("yarn install --frozen-lockfile", wf)
        self.assertIn("yarn build:android", wf)
        self.assertIn("saathi-pal-native.apk", wf)
        self.assertIn("android/signing/saathi.keystore", wf)
        self.assertIn("ndk;27.3.13750724", wf)
        self.assertIn("google-services.json", wf)

    def test_readme_links_native_apk(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "README.md")
        with open(path, encoding="utf-8") as fh:
            self.assertIn("saathi-pal-native.apk", fh.read())

    def test_component_name_matches_app_json(self):
        """Regression (#51): index.js registers app.json's `name` via
        AppRegistry, so MainActivity.getMainComponentName() must return
        the identical string. A mismatch (JS 'Saathi Pal' vs native
        'PocketPal') crashed the built APK on launch with
        'Invariant Violation: "PocketPal" has not been registered'."""
        root = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(root, "pocketpal-copy", "frontend",
                               "app.json"), encoding="utf-8") as fh:
            app_name = json.load(fh)["name"]
        with open(os.path.join(root, "pocketpal-copy", "backend", "android",
                               "app", "src", "main", "java", "com",
                               "pocketpalai", "MainActivity.kt"),
                  encoding="utf-8") as fh:
            kt = fh.read()
        self.assertEqual(app_name, "SaathiPal")
        self.assertIn('getMainComponentName(): String = "%s"' % app_name, kt)

    def test_workflow_caches_native_build(self):
        """#51: cold native builds take ~80 min; cache Gradle deps and
        ccache (upstream's own setup) so iteration runs are fast."""
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            ".github/workflows/build-apk.yml")
        with open(path, encoding="utf-8") as fh:
            wf = fh.read()
        self.assertIn("./.github/actions/setup-ccache", wf)
        self.assertIn("gradle-native-", wf)

    def test_database_model_sources_present(self):
        """Regression (#50): the root .gitignore `models/` pattern once
        swallowed pocketpal-copy/frontend/src/database/models/*, so the
        native Metro bundle failed on unresolved LocalPal. The pattern
        is now anchored (/models/) and these sources must exist."""
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "pocketpal-copy", "frontend", "src",
                            "database", "models")
        for name in ("LocalPal.ts", "Message.ts", "ChatSession.ts",
                     "CachedPal.ts", "CompletionSetting.ts",
                     "GlobalSetting.ts", "SyncStatus.ts", "UserLibrary.ts",
                     "index.ts"):
            self.assertTrue(os.path.isfile(os.path.join(base, name)), name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
