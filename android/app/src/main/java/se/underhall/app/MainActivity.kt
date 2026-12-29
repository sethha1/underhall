package se.underhall.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.DownloadManager
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.net.Uri
import android.os.Bundle
import android.os.Environment
import android.provider.MediaStore
import android.view.View
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout
import java.io.File

/** Underhåll i en WebView, kopplad till den dator eller server som parkopplats. */
class MainActivity : AppCompatActivity() {

    companion object {
        const val EXTRA_START_URL = "start_url"
    }

    private lateinit var web: WebView
    private lateinit var swipe: SwipeRefreshLayout
    private lateinit var progress: ProgressBar
    private lateinit var errorView: View
    private var base: String = ""
    private var mainFrameFailed = false
    private var pageRendered = false
    private var pageFinished = false
    private val diag = ArrayDeque<String>()
    private val handler = android.os.Handler(android.os.Looper.getMainLooper())
    private val watchdog = Runnable { checkRendered() }

    /** Logg som visas i felinfo-rutan (och i logcat). */
    private fun note(text: String) {
        val t = java.text.SimpleDateFormat("HH:mm:ss", java.util.Locale.ROOT).format(java.util.Date())
        android.util.Log.i("Underhall", text)
        diag.addLast("$t $text")
        while (diag.size > 40) diag.removeFirst()
    }

    // Filval och kamera för <input type="file">
    private var filePathCallback: ValueCallback<Array<Uri>>? = null
    private var cameraUri: Uri? = null
    private var pendingCameraAction: (() -> Unit)? = null

    private val pickFiles = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { res ->
        val cb = filePathCallback ?: return@registerForActivityResult
        filePathCallback = null
        var uris = WebChromeClient.FileChooserParams.parseResult(res.resultCode, res.data)
        if (uris == null && res.resultCode == RESULT_OK && cameraUri != null) uris = arrayOf(cameraUri!!)
        if (uris == null && res.resultCode == RESULT_OK) {
            // Flera filer valda
            val clip = res.data?.clipData
            if (clip != null) uris = Array(clip.itemCount) { clip.getItemAt(it).uri }
        }
        cb.onReceiveValue(uris)
    }

    private val takePicture = registerForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        val cb = filePathCallback ?: return@registerForActivityResult
        filePathCallback = null
        cb.onReceiveValue(if (ok && cameraUri != null) arrayOf(cameraUri!!) else null)
    }

    private val cameraPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        val action = pendingCameraAction
        pendingCameraAction = null
        if (granted) action?.invoke() else {
            Toast.makeText(this, R.string.no_camera, Toast.LENGTH_LONG).show()
            filePathCallback?.onReceiveValue(null)
            filePathCallback = null
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val saved = Prefs.server(this)
        if (saved == null) {
            startActivity(Intent(this, SetupActivity::class.java))
            finish()
            return
        }
        base = saved
        setContentView(R.layout.activity_main)
        web = findViewById(R.id.web)
        swipe = findViewById(R.id.swipe)
        progress = findViewById(R.id.progress)
        errorView = findViewById(R.id.error)

        setupWebView()
        swipe.setColorSchemeColors(ContextCompat.getColor(this, R.color.accent))
        swipe.setOnRefreshListener { web.reload() }
        swipe.setOnChildScrollUpCallback { _, _ -> web.scrollY > 0 }

        findViewById<Button>(R.id.retry).setOnClickListener { showError(false); load(base + "/") }
        findViewById<Button>(R.id.changeServer).setOnClickListener { openSetup() }
        findViewById<TextView>(R.id.errorTitle).setOnLongClickListener { showDiagnostics("Felinfo"); true }
        note("Start, server $base")

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (errorView.visibility != View.VISIBLE && web.canGoBack()) web.goBack() else finish()
            }
        })

        if (savedInstanceState != null) web.restoreState(savedInstanceState)
        else load(intent.getStringExtra(EXTRA_START_URL) ?: "$base/")
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        intent.getStringExtra(EXTRA_START_URL)?.let {
            base = Prefs.server(this) ?: base
            showError(false)
            load(it)
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        if (::web.isInitialized) web.saveState(outState)
    }

    override fun onPause() {
        super.onPause()
        CookieManager.getInstance().flush()
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun setupWebView() {
        // Gör det möjligt att felsöka sidan via chrome://inspect och loggar
        WebView.setWebContentsDebuggingEnabled(true)
        CookieManager.getInstance().setAcceptCookie(true)
        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            cacheMode = WebSettings.LOAD_DEFAULT
            userAgentString = "$userAgentString UnderhallApp/${BuildConfig.VERSION_NAME}"
        }
        web.addJavascriptInterface(Bridge(), "UnderhallApp")

        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val url = request.url
                val sameServer = url.toString().startsWith(base)
                if (sameServer) return false
                // Länkar ut på nätet (t.ex. nedladdning av appen) öppnas i webbläsaren
                return try {
                    startActivity(Intent(Intent.ACTION_VIEW, url)); true
                } catch (e: ActivityNotFoundException) {
                    false
                }
            }

            override fun onPageStarted(view: WebView, url: String, favicon: Bitmap?) {
                mainFrameFailed = false
                pageRendered = false
                progress.visibility = View.VISIBLE
                note("Laddar: $url")
            }

            override fun onPageFinished(view: WebView, url: String) {
                note("Sidan laddad: $url")
                pageFinished = true
                progress.visibility = View.GONE
                swipe.isRefreshing = false
                if (mainFrameFailed) return
                // Servern svarar men telefonen är inte (längre) parkopplad?
                view.evaluateJavascript(
                    "(function(){var t=document.body?document.body.innerText:'';" +
                        "return t.indexOf('inte parkopplad')>=0||t.indexOf('Koden fungerar inte')>=0||t.indexOf('Mobilåtkomst är avstängd')>=0;})()"
                ) { res -> if (res == "true") showUnpaired() }
                handler.removeCallbacks(watchdog)
                handler.postDelayed(watchdog, 4000)
            }

            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                note("Fel ${error.errorCode} ${error.description} ${request.url}")
                if (request.isForMainFrame) {
                    mainFrameFailed = true
                    showError(true)
                    findViewById<TextView>(R.id.errorServer).text = base + "\n" + diag.takeLast(4).joinToString("\n")
                }
            }

            override fun onRenderProcessGone(view: WebView, detail: android.webkit.RenderProcessGoneDetail): Boolean {
                note("WebView-processen avslutades (krasch=${detail.didCrash()})")
                showDiagnostics("Sidan kraschade")
                return true
            }

            override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, errorResponse: WebResourceResponse) {
                note("HTTP ${errorResponse.statusCode} ${request.url}")
            }
        }

        web.webChromeClient = object : WebChromeClient() {
            private var lastProgressLogged = -1
            override fun onProgressChanged(view: WebView, newProgress: Int) {
                if (newProgress / 25 != lastProgressLogged) {
                    lastProgressLogged = newProgress / 25
                    note("Laddat $newProgress %")
                }
            }

            override fun onConsoleMessage(msg: android.webkit.ConsoleMessage): Boolean {
                note("JS ${msg.messageLevel()}: ${msg.message()} (${msg.sourceId()?.substringAfterLast('/')}:${msg.lineNumber()})")
                return super.onConsoleMessage(msg)
            }

            override fun onShowFileChooser(
                webView: WebView,
                callback: ValueCallback<Array<Uri>>,
                params: FileChooserParams
            ): Boolean {
                filePathCallback?.onReceiveValue(null)
                filePathCallback = callback
                val wantsImage = params.acceptTypes.any { it.startsWith("image") }
                if (params.isCaptureEnabled && wantsImage) {
                    withCamera { launchCamera() }
                } else {
                    launchPicker(params, wantsImage)
                }
                return true
            }
        }

        web.setDownloadListener { url, userAgent, contentDisposition, mimeType, _ ->
            try {
                val name = URLUtil.guessFileName(url, contentDisposition, mimeType)
                val req = DownloadManager.Request(Uri.parse(url))
                    .addRequestHeader("Cookie", CookieManager.getInstance().getCookie(url) ?: "")
                    .addRequestHeader("User-Agent", userAgent)
                    .setMimeType(mimeType)
                    .setTitle(name)
                    .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                    .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name)
                (getSystemService(DOWNLOAD_SERVICE) as DownloadManager).enqueue(req)
                Toast.makeText(this, getString(R.string.downloading, name), Toast.LENGTH_SHORT).show()
            } catch (e: Exception) {
                startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
            }
        }
    }

    private fun withCamera(action: () -> Unit) {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            action()
        } else {
            pendingCameraAction = action
            cameraPermission.launch(Manifest.permission.CAMERA)
        }
    }

    private fun newCameraUri(): Uri {
        val dir = File(cacheDir, "camera").apply { mkdirs() }
        val file = File(dir, "foto-${System.currentTimeMillis()}.jpg")
        return FileProvider.getUriForFile(this, "$packageName.files", file)
    }

    private fun launchCamera() {
        cameraUri = newCameraUri()
        try {
            takePicture.launch(cameraUri!!)
        } catch (e: ActivityNotFoundException) {
            filePathCallback?.onReceiveValue(null)
            filePathCallback = null
        }
    }

    private fun launchPicker(params: WebChromeClient.FileChooserParams, wantsImage: Boolean) {
        val pick = params.createIntent().apply {
            if (params.mode == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE) {
                putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
            }
        }
        val chooser = Intent.createChooser(pick, null)
        cameraUri = null
        val cameraAllowed = ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
        if (wantsImage || params.acceptTypes.all { it.isBlank() || it == "*/*" }) {
            if (cameraAllowed) {
                cameraUri = newCameraUri()
                val cam = Intent(MediaStore.ACTION_IMAGE_CAPTURE)
                    .putExtra(MediaStore.EXTRA_OUTPUT, cameraUri)
                    .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
                chooser.putExtra(Intent.EXTRA_INITIAL_INTENTS, arrayOf(cam))
            }
        }
        try {
            pickFiles.launch(chooser)
        } catch (e: ActivityNotFoundException) {
            filePathCallback?.onReceiveValue(null)
            filePathCallback = null
        }
    }

    private fun load(url: String) {
        pageFinished = false
        pageRendered = false
        note("Öppnar $url")
        handler.removeCallbacks(watchdog)
        handler.postDelayed(watchdog, 15000)
        web.loadUrl(url)
    }

    /** Testar servern direkt (utan WebView) och lägger resultatet i felinfon. */
    private fun probe(done: () -> Unit) {
        Thread {
            val r = try {
                val c = java.net.URL("$base/health").openConnection() as java.net.HttpURLConnection
                c.connectTimeout = 5000; c.readTimeout = 5000
                val code = c.responseCode
                c.disconnect()
                "Direkttest av $base/health: svar $code"
            } catch (e: Exception) {
                "Direkttest av $base/health: ${e.javaClass.simpleName}: ${e.message}"
            }
            runOnUiThread { note(r); done() }
        }.start()
    }

    /** Visar felinfo om sidan inte har ritat något (vit skärm). */
    private fun checkRendered() {
        if (errorView.visibility == View.VISIBLE || mainFrameFailed) return
        if (!pageFinished) {
            note("Sidan har inte laddats klart efter 15 s")
            probe { showDiagnostics("Sidan laddas inte") }
            return
        }
        var answered = false
        handler.postDelayed({
            if (!answered) { note("Sidan svarar inte på JavaScript"); probe { showDiagnostics("Sidan visas inte") } }
        }, 3000)
        web.evaluateJavascript(
            "(function(){var v=document.getElementById('view');var b=document.body;" +
                "return [document.readyState, b?b.innerText.length:-1, v?v.children.length:-1, location.href].join('|');})()"
        ) { res ->
            answered = true
            note("Kontroll: $res")
            val parts = res.trim('"').split("|")
            val textLen = parts.getOrNull(1)?.toIntOrNull() ?: -1
            pageRendered = textLen > 20
            if (!pageRendered) showDiagnostics("Sidan visas inte")
        }
    }

    private fun showDiagnostics(title: String) {
        findViewById<TextView>(R.id.errorTitle).text = title
        findViewById<TextView>(R.id.errorText).text =
            "Skicka gärna en skärmdump av detta till den som hjälper dig.\n\n" +
                "App ${BuildConfig.VERSION_NAME} · Android ${android.os.Build.VERSION.RELEASE} · " +
                "WebView ${androidx.webkit.WebViewCompat.getCurrentWebViewPackage(this)?.versionName ?: "?"}\n\n" +
                diag.joinToString("\n")
        findViewById<TextView>(R.id.errorServer).text = base
        errorView.visibility = View.VISIBLE
        progress.visibility = View.GONE
        swipe.isRefreshing = false
    }

    private fun showError(show: Boolean) {
        if (show) {
            findViewById<TextView>(R.id.errorTitle).setText(R.string.error_title)
            findViewById<TextView>(R.id.errorText).setText(R.string.error_text)
            findViewById<TextView>(R.id.errorServer).text = base
        }
        errorView.visibility = if (show) View.VISIBLE else View.GONE
        progress.visibility = View.GONE
        swipe.isRefreshing = false
    }

    private fun showUnpaired() {
        findViewById<TextView>(R.id.errorTitle).setText(R.string.unpaired_title)
        findViewById<TextView>(R.id.errorText).setText(R.string.unpaired_text)
        findViewById<TextView>(R.id.errorServer).text = base
        errorView.visibility = View.VISIBLE
    }

    private fun openSetup() {
        startActivity(Intent(this, SetupActivity::class.java))
    }

    /** Anropas från webbsidan: window.UnderhallApp.changeServer() */
    inner class Bridge {
        @JavascriptInterface
        fun changeServer() {
            runOnUiThread { openSetup() }
        }

        @JavascriptInterface
        fun version(): String = BuildConfig.VERSION_NAME
    }
}
