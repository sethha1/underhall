package se.underhall.app

import android.content.Intent
import android.os.Bundle
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.EditText
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions

/** Första skärmen: skanna QR-koden från Underhåll på datorn, eller skriv in adressen. */
class SetupActivity : AppCompatActivity() {

    private val scanner = registerForActivityResult(ScanContract()) { result ->
        result.contents?.let { connect(it) }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_setup)

        val url = findViewById<EditText>(R.id.url)
        Prefs.server(this)?.let { url.setText(it) }

        intent?.data?.let { uri ->
            if (uri.scheme == "underhall") uri.getQueryParameter("url")?.let { connect(it); return }
        }

        findViewById<Button>(R.id.scan).setOnClickListener {
            scanner.launch(
                ScanOptions()
                    .setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                    .setPrompt(getString(R.string.scan_prompt))
                    .setBeepEnabled(false)
                    .setOrientationLocked(false)
            )
        }
        findViewById<Button>(R.id.connect).setOnClickListener { connect(url.text.toString()) }
        url.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == EditorInfo.IME_ACTION_GO) {
                connect(url.text.toString()); true
            } else false
        }
    }

    private fun connect(input: String) {
        val parsed = Prefs.parse(input)
        if (parsed == null) {
            Toast.makeText(this, R.string.invalid_url, Toast.LENGTH_LONG).show()
            return
        }
        // Testa först att servern svarar, så att felet syns direkt i stället för en tom skärm
        val dlg = android.app.ProgressDialog.show(this, null, "Ansluter till ${parsed.first}…", true)
        Thread {
            val result = try {
                val c = java.net.URL(parsed.first + "/health").openConnection() as java.net.HttpURLConnection
                c.connectTimeout = 6000
                c.readTimeout = 6000
                c.setRequestProperty("User-Agent", "UnderhallApp")
                val code = c.responseCode
                val body = (if (code < 400) c.inputStream else c.errorStream)?.bufferedReader()?.use { it.readText() } ?: ""
                c.disconnect()
                if (code == 200 && body.contains("\"ok\"")) null else "Servern svarade med kod $code"
            } catch (e: Exception) {
                "${e.javaClass.simpleName}: ${e.message}"
            }
            runOnUiThread {
                dlg.dismiss()
                if (result == null) open(parsed) else {
                    androidx.appcompat.app.AlertDialog.Builder(this)
                        .setTitle("Når inte Underhåll")
                        .setMessage("Adress: ${parsed.first}\n\n$result\n\nÄr telefonen på samma wifi som servern, och stämmer adressen och porten?")
                        .setPositiveButton("Anslut ändå") { _, _ -> open(parsed) }
                        .setNegativeButton("Avbryt", null)
                        .show()
                }
            }
        }.start()
    }

    private fun open(parsed: Pair<String, String>) {
        Prefs.setServer(this, parsed.first)
        startActivity(
            Intent(this, MainActivity::class.java)
                .putExtra(MainActivity.EXTRA_START_URL, parsed.second)
                .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_NEW_TASK)
        )
        finish()
    }
}
