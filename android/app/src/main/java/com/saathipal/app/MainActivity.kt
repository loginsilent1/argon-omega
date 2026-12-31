package com.saathipal.app

import android.app.Activity
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.webkit.WebView
import android.webkit.WebViewClient
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File

/**
 * Saathi Pal shell: starts the bundled Python app (app.py, via Chaquopy)
 * on 127.0.0.1:18080 in a background thread, then shows it in a WebView.
 * Chats/personal/models live in the app's private files directory.
 */
class MainActivity : Activity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val webView = WebView(this)
        webView.settings.javaScriptEnabled = true
        webView.settings.domStorageEnabled = true
        webView.webViewClient = WebViewClient()
        setContentView(webView)

        Thread {
            try {
                if (!Python.isStarted()) {
                    Python.start(AndroidPlatform(this@MainActivity))
                }
                val py = Python.getInstance()
                val dir = filesDir
                File(dir, "models").mkdirs()
                val environ: PyObject = py.getModule("os").get("environ")!!
                fun setEnv(key: String, value: String) {
                    environ.callAttr("__setitem__", key, value)
                }
                setEnv("ARGON_HOST", "127.0.0.1")
                setEnv("ARGON_PORT", "18080")
                setEnv("ARGON_HISTORY_DB", File(dir, "chat_history.db").absolutePath)
                setEnv("ARGON_MODELS_DIR", File(dir, "models").absolutePath)
                py.getModule("saathi_entry").callAttr("start")
            } catch (t: Throwable) {
                t.printStackTrace()
            }
            Handler(Looper.getMainLooper()).postDelayed({
                webView.loadUrl("http://127.0.0.1:18080/")
            }, 2500)
        }.start()
    }
}
