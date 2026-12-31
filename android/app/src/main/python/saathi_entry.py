"""Android entry point (called from MainActivity via Chaquopy).

Environment (ARGON_HOST/ARGON_PORT/ARGON_HISTORY_DB/ARGON_MODELS_DIR) is
set by Kotlin before this runs, then the regular Saathi Pal server
(app.main) is started on a daemon thread. The APK bundles
llama-cpp-python (see app/build.gradle), so downloaded models run
in-process inside the app — PocketPal-style, no server binary. It
falls back to instant mode (greetings, math, facts, memory) plus the
full UI/chat-history/pals/settings if the engine can't load.
"""
import threading

_started = False


def start():
    global _started
    if _started:
        return
    _started = True
    import app as saathi_app

    def _run():
        try:
            saathi_app.main()
        except Exception:
            import traceback

            traceback.print_exc()

    t = threading.Thread(target=_run, daemon=True, name="saathi-server")
    t.start()
