#!/usr/bin/env python3
"""Tests for the PocketPal-style edition copy (saathi-pal-pocketpal/).

File-based checks: the frontend/backend split, the Saathi rebrand, and
the backend's /static/ serving. The live-server smoke run is done
manually (start.sh + curl); everything here is deterministic."""
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FE = os.path.join(HERE, "frontend")
BE = os.path.join(HERE, "backend")


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class FrontendSplitTest(unittest.TestCase):
    def test_frontend_files_exist(self):
        for name, min_size in [("index.html", 10000), ("styles.css", 5000),
                               ("app.js", 50000), ("logo.png", 1000)]:
            path = os.path.join(FE, name)
            self.assertTrue(os.path.isfile(path), name)
            self.assertGreater(os.path.getsize(path), min_size, name)

    def test_logo_is_png(self):
        with open(os.path.join(FE, "logo.png"), "rb") as fh:
            self.assertEqual(fh.read(4), b"\x89PNG")

    def test_index_links_external_css_js(self):
        html = _read(os.path.join(FE, "index.html"))
        self.assertIn('<link rel="stylesheet" href="/static/styles.css">', html)
        self.assertIn('<script src="/static/app.js"', html)
        self.assertNotIn("<style>", html)
        self.assertNotIn("<script>", html)  # no inline script block left

    def test_index_keeps_app_sections(self):
        html = _read(os.path.join(FE, "index.html"))
        self.assertIn("Saathi Pal", html)
        for marker in ["newChatBtn", "sidebar", "chatBox", "historyList",
                       "settings"]:
            self.assertIn(marker, html)


class RebrandTest(unittest.TestCase):
    def test_title_and_favicon_rebranded(self):
        html = _read(os.path.join(FE, "index.html"))
        self.assertIn("<title>Saathi Pal — PocketPal-style edition</title>", html)
        self.assertIn('href="/static/logo.png"', html)
        self.assertIn('<meta name="theme-color" content="#10131f">', html)

    def test_crimson_theme_applied(self):
        css = _read(os.path.join(FE, "styles.css"))
        self.assertIn("#dc143c", css)
        self.assertIn("background:#10131f", css)
        self.assertNotIn("#10a37f", css.lower())

    def test_js_palette_rebranded(self):
        # The JS never hard-coded the old green accent (all colors live in
        # styles.css), so the rebrand only had to keep it out of the JS.
        js = _read(os.path.join(FE, "app.js"))
        self.assertNotIn("#10a37f", js.lower())


class BackendCopyTest(unittest.TestCase):
    def test_backend_modules_copied(self):
        for name in ["server.py", "models_catalog.py", "download_models.py",
                     "buddy_commands.py", "voice.py", "language.py",
                     "nepali_date.py", "requirements.txt"]:
            self.assertTrue(os.path.isfile(os.path.join(BE, name)), name)
        self.assertTrue(os.path.isfile(os.path.join(BE, "kbdata", "index.json")))
        self.assertTrue(os.path.isfile(
            os.path.join(BE, "assets", "buddy-logo-512.png")))

    def test_server_serves_frontend_static(self):
        server = _read(os.path.join(BE, "server.py"))
        self.assertIn("FRONTEND_DIR", server)
        self.assertIn('path.startswith("/static/")', server)
        self.assertIn('"styles.css": "text/css; charset=utf-8"', server)
        self.assertIn('"app.js": "text/javascript; charset=utf-8"', server)
        # built-in page kept as fallback
        self.assertIn("HTML_PAGE.encode", server)
        self.assertIn("PocketPal-style edition", server)

    def test_start_scripts_point_at_backend(self):
        self.assertIn("backend", _read(os.path.join(HERE, "start.sh")))
        self.assertIn("server.py", _read(os.path.join(HERE, "start.sh")))
        self.assertIn("server.py", _read(os.path.join(HERE, "start.bat")))
        self.assertIn("backend", _read(os.path.join(HERE, "setup.sh")))


if __name__ == "__main__":
    unittest.main()
