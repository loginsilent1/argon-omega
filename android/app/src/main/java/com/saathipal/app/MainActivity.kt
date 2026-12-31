package com.saathipal.app

import android.app.Activity
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File

/**
 * Saathi Pal shell: starts the bundled Python app (app.py, via Chaquopy)
 * on 127.0.0.1:18080 in a background thread, then shows it in a WebView.
 * Chats/personal/models live in the app's private files directory.
 * The llama.cpp engine (llama-cpp-python) is bundled into the APK, so
 * downloaded models run in-process — no server binary needed.
 */
class MainActivity : Activity() {

    private lateinit var webView: WebView
    private var loadTries = 0

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        webView = WebView(this)
        webView.settings.javaScriptEnabled = true
        webView.settings.domStorageEnabled = true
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
    override fun onBackPressed() {
        if (::webView.isInitialized && webView.canGoBack()) {
            webView.goBack()
        } else {
            super.onBackPressed()
        }
    }

    companion object {
        private const val SERVER_URL = "http://127.0.0.1:18080/"
    }
}
