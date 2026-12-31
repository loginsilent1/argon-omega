package com.saathipal.app

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.RecognizerIntent
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.webkit.JavascriptInterface
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File
import java.util.Locale

/**
 * Saathi Pal shell: starts the bundled Python app (app.py, via Chaquopy)
 * on 127.0.0.1:18080 in a background thread, then shows it in a WebView.
 * Chats/personal/models live in the app's private files directory.
 * The llama.cpp engine (llama-cpp-python) is bundled into the APK, so
 * downloaded models run in-process — no server binary needed.
 *
 * Voice: Android WebViews have no Web Speech API, so this bridge
 * (window.SaathiVoice) proxies the system speech recognizer (listening)
 * and TextToSpeech (speaking) to the web UI — PocketPal's on-device
 * voice mode, without any extra model downloads.
 */
class MainActivity : Activity() {

    private lateinit var webView: WebView
    private var loadTries = 0

    @Volatile private var tts: TextToSpeech? = null
    @Volatile private var ttsReady = false
    @Volatile private var pendingSpeak: String? = null

    inner class VoiceBridge {

        @JavascriptInterface
        fun startRecognition(lang: String) {
            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(
                    RecognizerIntent.EXTRA_LANGUAGE_MODEL,
                    RecognizerIntent.LANGUAGE_MODEL_FREE_FORM
                )
                putExtra(
                    RecognizerIntent.EXTRA_LANGUAGE,
                    if (lang.isBlank()) Locale.getDefault().toLanguageTag() else lang
                )
                putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, false)
                putExtra(RecognizerIntent.EXTRA_PROMPT, "Listening…")
            }
            runOnUiThread {
                try {
                    @Suppress("DEPRECATION")
                    startActivityForResult(intent, REQ_SPEECH)
                } catch (e: Exception) {
                    jsSpeechError("speech recognizer not available (${e.message})")
                }
            }
        }

        @JavascriptInterface
        fun stopRecognition() {
            // The system recognizer is a modal activity; there is
            // nothing to stop from here (the user dismisses it).
        }

        @JavascriptInterface
        fun speak(text: String) {
            val t = text.trim()
            if (t.isEmpty()) {
                jsSpeakEnd()
                return
            }
            val engine = tts
            if (engine == null || !ttsReady) {
                pendingSpeak = t
                initTts()
                return
            }
            speakNow(engine, t)
        }

        @JavascriptInterface
        fun stopSpeaking() {
            tts?.stop()
            jsSpeakEnd()
        }
    }

    private fun speakNow(engine: TextToSpeech, text: String) {
        // One utterance is length-capped by the TTS engine; chunk long
        // replies and queue them. The last chunk's id signals the web
        // UI that speech has finished (hands-free loop).
        val chunks = text.chunked(1800)
        if (chunks.isEmpty()) {
            jsSpeakEnd()
            return
        }
        chunks.forEachIndexed { i, chunk ->
            val mode = if (i == 0) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD
            val id = if (i == chunks.lastIndex) "saathi-last" else "saathi-$i"
            engine.speak(chunk, mode, null, id)
        }
    }

    private fun initTts() {
        if (tts != null) return
        tts = TextToSpeech(this) { status ->
            ttsReady = status == TextToSpeech.SUCCESS
            if (ttsReady) {
                tts?.language = Locale.getDefault()
                tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                    override fun onStart(id: String?) {}
                    override fun onDone(id: String?) {
                        if (id == "saathi-last") jsSpeakEnd()
                    }

                    @Deprecated("Deprecated in Java")
                    override fun onError(id: String?) {
                        if (id == "saathi-last") jsSpeakEnd()
                    }
                })
                val pending = pendingSpeak
                pendingSpeak = null
                if (pending != null) {
                    tts?.let { speakNow(it, pending) }
                }
            } else {
                pendingSpeak = null
                jsSpeakEnd()
            }
        }
    }

    private fun evalJs(script: String) {
        runOnUiThread {
            if (!isFinishing && ::webView.isInitialized) {
                webView.evaluateJavascript(script, null)
            }
        }
    }

    private fun jsEscape(s: String): String =
        s.replace("\\", "\\\\").replace("'", "\\'").replace("\n", " ").replace("\r", " ")

    private fun jsSpeechError(msg: String) {
        evalJs("window.__saathiSpeechError && window.__saathiSpeechError('${jsEscape(msg)}')")
    }

    private fun jsSpeakEnd() {
        evalJs("window.__saathiSpeakEnd && window.__saathiSpeakEnd()")
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        webView = WebView(this)
        webView.settings.javaScriptEnabled = true
        webView.settings.domStorageEnabled = true
        webView.addJavascriptInterface(VoiceBridge(), "SaathiVoice")
        initTts()
        webView.webViewClient = object : WebViewClient() {
            override fun onReceivedError(
                view: WebView,
                request: WebResourceRequest,
                error: WebResourceError
            ) {
                // The local server may still be booting (slow first
                // start): retry instead of stranding the user on a
                // dead error page with no way to reload.
                if (request.isForMainFrame && loadTries < 20 && !isFinishing) {
                    loadTries++
                    Handler(Looper.getMainLooper()).postDelayed({
                        if (!isFinishing) webView.loadUrl(SERVER_URL)
                    }, 700)
                }
            }
        }
        setContentView(webView)

        Thread {
            var startedOk = false
            try {
                if (!Python.isStarted()) {
                    Python.start(AndroidPlatform(this@MainActivity))
                }
                val py = Python.getInstance()
                val dir = filesDir
                File(dir, "models").mkdirs()
                val environ = py.getModule("os").get("environ")!!
                fun setEnv(key: String, value: String) {
                    environ.callAttr("__setitem__", key, value)
                }
                setEnv("ARGON_HOST", "127.0.0.1")
                setEnv("ARGON_PORT", "18080")
                setEnv("ARGON_HISTORY_DB", File(dir, "chat_history.db").absolutePath)
                setEnv("ARGON_MODELS_DIR", File(dir, "models").absolutePath)
                py.getModule("saathi_entry").callAttr("start")
                startedOk = true
            } catch (t: Throwable) {
                t.printStackTrace()
            }
            Handler(Looper.getMainLooper()).postDelayed({
                if (isFinishing) return@postDelayed
                if (startedOk) {
                    webView.loadUrl(SERVER_URL)
                } else {
                    webView.loadDataWithBaseURL(
                        null,
                        "<html><body style='font-family:sans-serif;background:#141414;" +
                            "color:#eee;padding:2rem'>" +
                            "<h2>Saathi Pal couldn't start.</h2>" +
                            "<p>Please close and reopen the app. If this keeps " +
                            "happening, reinstall Saathi Pal.</p></body></html>",
                        "text/html", "utf-8", null
                    )
                }
            }, 1200)
        }.start()
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != REQ_SPEECH) return
        if (resultCode == RESULT_OK) {
            val texts = data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)
            val text = texts?.firstOrNull().orEmpty()
            evalJs("window.__saathiSpeechFinal && window.__saathiSpeechFinal('${jsEscape(text)}')")
        } else {
            jsSpeechError(
                if (resultCode == RESULT_CANCELED) "listening cancelled"
                else "no speech recognized"
            )
        }
    }

    override fun onDestroy() {
        tts?.stop()
        tts?.shutdown()
        tts = null
        super.onDestroy()
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (::webView.isInitialized && webView.canGoBack()) {
            webView.goBack()
        } else {
            super.onBackPressed()
        }
    }

    companion object {
        private const val SERVER_URL = "http://127.0.0.1:18080/"
        private const val REQ_SPEECH = 4242
    }
}
