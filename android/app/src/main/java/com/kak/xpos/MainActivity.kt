package com.kak.xpos

import android.annotation.SuppressLint
import android.content.Context
import android.net.Uri
import android.os.Bundle
import android.print.PrintAttributes
import android.print.PrintManager
import android.provider.Settings
import android.view.WindowManager
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.PermissionRequest
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.EditText
import androidx.activity.OnBackPressedCallback
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import java.security.MessageDigest

/**
 * The X POS cashier screen in a full-screen WebView.
 *
 * - Ties the device to this phone: a hash of ANDROID_ID goes to the server in the "xpos_hw" cookie,
 *   so an approved device cannot be copied to another phone.
 * - Works offline: the POS caches itself (service worker + IndexedDB) and queues orders.
 * - window.print() sends the page to Android printing (receipts, shift reports).
 */
class MainActivity : AppCompatActivity() {
    private lateinit var web: WebView
    private var printing: WebView? = null
    private val prefs by lazy { getSharedPreferences("xpos", Context.MODE_PRIVATE) }

    private val server: String
        get() = (prefs.getString("server", null) ?: BuildConfig.SERVER_URL).trimEnd('/')

    @SuppressLint("SetJavaScriptEnabled", "HardwareIds")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        web = WebView(this)
        setContentView(web)

        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            databaseEnabled = true
            cacheMode = WebSettings.LOAD_DEFAULT
            mediaPlaybackRequiresUserGesture = false
            userAgentString = "$userAgentString XPOS-Android/${BuildConfig.VERSION_NAME}"
        }
        CookieManager.getInstance().setAcceptCookie(true)
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, true)
        setHardwareCookie()

        web.addJavascriptInterface(Bridge(), "XPOSAndroid")
        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                // Stay inside the app for our server; open anything else (WhatsApp, maps) outside.
                val url = request.url
                if (url.host == Uri.parse(server).host) return false
                runCatching { startActivity(android.content.Intent(android.content.Intent.ACTION_VIEW, url)) }
                return true
            }

            override fun onPageFinished(view: WebView, url: String) {
                view.evaluateJavascript(
                    "window.print = function(){ XPOSAndroid.print(document.title || 'XPOS'); };", null
                )
                CookieManager.getInstance().flush()
            }
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onPermissionRequest(request: PermissionRequest) {
                // Camera for the barcode scanner.
                runOnUiThread { request.grant(request.resources) }
            }
        }

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (web.canGoBack()) web.goBack() else finish()
            }
        })

        if (savedInstanceState == null) web.loadUrl("$server/xpos") else web.restoreState(savedInstanceState)
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        web.saveState(outState)
    }

    /** A stable, private id for this phone + app: ANDROID_ID hashed, never the raw value. */
    @SuppressLint("HardwareIds")
    private fun hardwareId(): String {
        val androidId = Settings.Secure.getString(contentResolver, Settings.Secure.ANDROID_ID) ?: "unknown"
        val digest = MessageDigest.getInstance("SHA-256").digest("xpos:$packageName:$androidId".toByteArray())
        return "android-" + digest.take(16).joinToString("") { "%02x".format(it) }
    }

    private fun setHardwareCookie() {
        val cookie = "xpos_hw=${hardwareId()}; Path=/; Max-Age=315360000; Secure; SameSite=Lax"
        CookieManager.getInstance().setCookie(server, cookie)
        CookieManager.getInstance().flush()
    }

    private fun changeServer() {
        val input = EditText(this).apply { setText(server) }
        AlertDialog.Builder(this)
            .setTitle("عنوان السيرفر")
            .setView(input)
            .setPositiveButton("حفظ") { _, _ ->
                val value = input.text.toString().trim()
                if (value.startsWith("https://")) {
                    prefs.edit().putString("server", value).apply()
                    setHardwareCookie()
                    web.loadUrl("$server/xpos")
                }
            }
            .setNegativeButton("إلغاء", null)
            .show()
    }

    inner class Bridge {
        @JavascriptInterface
        fun print(title: String) = runOnUiThread {
            val manager = getSystemService(Context.PRINT_SERVICE) as PrintManager
            manager.print(title, web.createPrintDocumentAdapter(title), PrintAttributes.Builder().build())
        }

        /** Print a ready HTML document (receipts, shift reports) through Android printing. */
        @JavascriptInterface
        fun printHtml(html: String, title: String) = runOnUiThread {
            val printer = WebView(this@MainActivity)
            printing = printer // keep it alive until the print job has its content
            printer.webViewClient = object : WebViewClient() {
                override fun onPageFinished(view: WebView, url: String) {
                    view.postDelayed({
                        val manager = getSystemService(Context.PRINT_SERVICE) as PrintManager
                        manager.print(title, view.createPrintDocumentAdapter(title), PrintAttributes.Builder().build())
                    }, 300)
                }
            }
            printer.loadDataWithBaseURL(server, html, "text/html", "UTF-8", null)
        }

        @JavascriptInterface
        fun hardwareId(): String = this@MainActivity.hardwareId()

        @JavascriptInterface
        fun changeServer() = runOnUiThread { this@MainActivity.changeServer() }

        @JavascriptInterface
        fun version(): String = BuildConfig.VERSION_NAME
    }
}
