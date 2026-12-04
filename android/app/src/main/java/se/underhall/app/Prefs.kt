package se.underhall.app

import android.content.Context
import android.net.Uri
import android.os.Build

/** Sparad server och hjälp för att tolka adresser från QR-koder. */
object Prefs {
    private const val FILE = "underhall"
    private const val KEY_SERVER = "server"

    fun server(ctx: Context): String? =
        ctx.getSharedPreferences(FILE, Context.MODE_PRIVATE).getString(KEY_SERVER, null)

    fun setServer(ctx: Context, base: String?) {
        ctx.getSharedPreferences(FILE, Context.MODE_PRIVATE).edit().putString(KEY_SERVER, base).apply()
    }

    /**
     * Tolkar det som skannats eller skrivits in.
     * Returnerar (bas-adress, adress att öppna först) eller null om det inte är en webbadress.
     * En parkopplingslänk (/pair?k=...) får telefonens namn tillagt.
     */
    fun parse(input: String): Pair<String, String>? {
        var text = input.trim()
        if (text.isEmpty()) return null
        if (!text.startsWith("http://") && !text.startsWith("https://")) text = "http://$text"
        val uri = Uri.parse(text)
        val host = uri.host ?: return null
        if (uri.scheme != "http" && uri.scheme != "https") return null
        val base = uri.scheme + "://" + host + (if (uri.port > 0) ":" + uri.port else "")
        val start = if (uri.path == "/pair" && uri.getQueryParameter("k") != null) {
            uri.buildUpon().appendQueryParameter("name", deviceName()).build().toString()
        } else {
            "$base/"
        }
        return base to start
    }

    fun deviceName(): String {
        val m = Build.MODEL ?: "Telefon"
        val brand = Build.MANUFACTURER ?: ""
        return if (m.lowercase().startsWith(brand.lowercase())) m else "${brand.replaceFirstChar { it.uppercase() }} $m".trim()
    }
}
