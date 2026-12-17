package com.kak.xpos

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.view.View
import android.widget.FrameLayout
import java.io.ByteArrayOutputStream
import java.net.InetSocketAddress
import java.net.Socket
import kotlin.concurrent.thread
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
    private lateinit var root: FrameLayout
    private var printing: WebView? = null
    private var pendingCamera: PermissionRequest? = null
    private var pendingGeo: Pair<String, android.webkit.GeolocationPermissions.Callback>? = null

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == 9) {
            pendingGeo?.let { (origin, cb) -> cb.invoke(origin, grantResults.firstOrNull() == android.content.pm.PackageManager.PERMISSION_GRANTED, true) }
            pendingGeo = null
            return
        }
        if (requestCode == 8) {
            web.reload() // camera/location now allowed
            return
        }
        val req = pendingCamera ?: return
        pendingCamera = null
        if (grantResults.firstOrNull() == android.content.pm.PackageManager.PERMISSION_GRANTED) req.grant(req.resources) else req.deny()
    }
    private val prefs by lazy { getSharedPreferences("xpos", Context.MODE_PRIVATE) }

    private val server: String
        get() = (prefs.getString("server", null) ?: BuildConfig.SERVER_URL).trimEnd('/')

    @SuppressLint("SetJavaScriptEnabled", "HardwareIds")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        // Lets a print page be drawn whole into an image (network printers).
        WebView.enableSlowWholeDocumentDraw()

        root = FrameLayout(this)
        web = WebView(this)
        root.addView(web, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        setContentView(root)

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
        web.settings.setGeolocationEnabled(true)
        if (BuildConfig.START_PATH != "/xpos") {
            // The attendance phone needs the camera and the location from the start.
            val need = arrayOf(android.Manifest.permission.CAMERA, android.Manifest.permission.ACCESS_FINE_LOCATION)
                .filter { checkSelfPermission(it) != android.content.pm.PackageManager.PERMISSION_GRANTED }
            if (need.isNotEmpty()) requestPermissions(need.toTypedArray(), 8)
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onGeolocationPermissionsShowPrompt(origin: String, callback: android.webkit.GeolocationPermissions.Callback) {
                if (checkSelfPermission(android.Manifest.permission.ACCESS_FINE_LOCATION) == android.content.pm.PackageManager.PERMISSION_GRANTED) {
                    callback.invoke(origin, true, true)
                } else {
                    pendingGeo = origin to callback
                    requestPermissions(arrayOf(android.Manifest.permission.ACCESS_FINE_LOCATION), 9)
                }
            }

            override fun onPermissionRequest(request: PermissionRequest) {
                // Camera for the barcode scanner and the attendance photo.
                runOnUiThread {
                    if (checkSelfPermission(android.Manifest.permission.CAMERA) == android.content.pm.PackageManager.PERMISSION_GRANTED) {
                        request.grant(request.resources)
                    } else {
                        pendingCamera = request
                        requestPermissions(arrayOf(android.Manifest.permission.CAMERA), 7)
                    }
                }
            }
        }

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (web.canGoBack()) web.goBack() else finish()
            }
        })

        if (savedInstanceState == null) web.loadUrl("$server${BuildConfig.START_PATH}") else web.restoreState(savedInstanceState)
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
                    web.loadUrl("$server${BuildConfig.START_PATH}")
                }
            }
            .setNegativeButton("إلغاء", null)
            .show()
    }

    private fun done(callbackId: String, ok: Boolean, error: String) = runOnUiThread {
        val safe = error.replace("\\", " ").replace("'", " ").take(200)
        web.evaluateJavascript("window.__xposPrintDone && window.__xposPrintDone('$callbackId', $ok, '$safe')", null)
    }

    /** Lay the page out at a ticket's width off screen and draw it into a bitmap printerDots wide. */
    @SuppressLint("SetJavaScriptEnabled")
    private fun renderForPrinter(html: String, printerDots: Int, onReady: (Bitmap?) -> Unit) {
        val cssWidth = if (printerDots <= 384) 210 else 300
        val scale = printerDots.toFloat() / cssWidth // physical pixels per CSS pixel
        val view = WebView(this)
        view.settings.javaScriptEnabled = true
        view.settings.loadWithOverviewMode = false
        view.settings.useWideViewPort = false
        view.setInitialScale((scale * 100).toInt())
        view.setBackgroundColor(Color.WHITE)
        view.translationX = -4f * printerDots // attached (so it paints) but off screen
        root.addView(view, FrameLayout.LayoutParams(printerDots, printerDots))
        val fit = "<style>@page{margin:0}html,body{width:100% !important;max-width:100% !important;" +
            "margin:0 !important;padding:0 !important;background:#fff !important}</style>"
        val page = if (html.contains("</head>", true)) html.replaceFirst("</head>", "$fit</head>", true) else fit + html
        var started = false
        fun finish(bitmap: Bitmap?) {
            root.removeView(view)
            view.destroy()
            onReady(bitmap)
        }
        view.webViewClient = object : WebViewClient() {
            override fun onPageFinished(v: WebView, url: String) {
                if (started) return
                started = true
                v.postDelayed({
                    v.evaluateJavascript("Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)") { h ->
                        val pxHeight = ((h?.toFloatOrNull() ?: 0f) * scale).toInt().coerceIn(50, 16000)
                        v.layoutParams = FrameLayout.LayoutParams(printerDots, pxHeight)
                        v.requestLayout()
                        v.postDelayed({
                            try {
                                val bitmap = Bitmap.createBitmap(printerDots, pxHeight, Bitmap.Config.ARGB_8888)
                                bitmap.eraseColor(Color.WHITE)
                                v.draw(Canvas(bitmap))
                                finish(bitmap)
                            } catch (e: Throwable) {
                                finish(null)
                            }
                        }, 400)
                    }
                }, 500)
            }
        }
        view.loadDataWithBaseURL(server, page, "text/html", "UTF-8", null)
    }

    /** ESC/POS raster image (GS v 0) in bands, then feed and cut. Works on most thermal printers. */
    private fun sendEscPos(bitmap: Bitmap, ip: String, port: Int, widthDots: Int) {
        val bytesPerRow = widthDots / 8
        val out = ByteArrayOutputStream()
        out.write(byteArrayOf(0x1B, 0x40)) // initialise
        val band = 128
        var y = 0
        val row = IntArray(widthDots)
        while (y < bitmap.height) {
            val rows = minOf(band, bitmap.height - y)
            out.write(byteArrayOf(0x1D, 0x76, 0x30, 0x00,
                (bytesPerRow and 0xFF).toByte(), ((bytesPerRow shr 8) and 0xFF).toByte(),
                (rows and 0xFF).toByte(), ((rows shr 8) and 0xFF).toByte()))
            for (r in 0 until rows) {
                bitmap.getPixels(row, 0, widthDots, 0, y + r, widthDots, 1)
                for (b in 0 until bytesPerRow) {
                    var value = 0
                    for (bit in 0 until 8) {
                        val px = row[b * 8 + bit]
                        val lum = (Color.red(px) * 299 + Color.green(px) * 587 + Color.blue(px) * 114) / 1000
                        if (Color.alpha(px) > 128 && lum < 160) value = value or (0x80 shr bit)
                    }
                    out.write(value)
                }
            }
            y += rows
        }
        out.write(byteArrayOf(0x1B, 0x64, 0x04)) // feed 4 lines
        out.write(byteArrayOf(0x1D, 0x56, 0x42, 0x00)) // cut
        Socket().use { socket ->
            socket.connect(InetSocketAddress(ip, port), 5000)
            socket.soTimeout = 15000
            socket.getOutputStream().apply { write(out.toByteArray()); flush() }
        }
        bitmap.recycle()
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

        /** Render the document to an image and send it to an ESC/POS printer at ip:port. */
        @JavascriptInterface
        fun printNetwork(html: String, ip: String, port: Int, widthDots: Int, callbackId: String) = runOnUiThread {
            renderForPrinter(html, widthDots) { bitmap ->
                if (bitmap == null) {
                    done(callbackId, false, "render failed")
                    return@renderForPrinter
                }
                thread {
                    val error = runCatching { sendEscPos(bitmap, ip, port, widthDots) }.exceptionOrNull()
                    done(callbackId, error == null, error?.message ?: "")
                }
            }
        }

        @JavascriptInterface
        fun hardwareId(): String = this@MainActivity.hardwareId()

        @JavascriptInterface
        fun changeServer() = runOnUiThread { this@MainActivity.changeServer() }

        @JavascriptInterface
        fun version(): String = BuildConfig.VERSION_NAME
    }
}
