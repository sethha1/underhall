"""Underhåll som Windows-app.

- Startar servern i bakgrunden (utan konsolfönster) och öppnar gränssnittet i ett eget appfönster
  (Microsoft Edge i app-läge).
- Lägger en ikon vid klockan med meny: öppna, mobilåtkomst, starta med Windows, avsluta.
- När mobilåtkomst är påslagen startas en extra server på hemnätverket som telefoner kan nå
  (kräver parkoppling med QR-kod, se Inställningar → Mobil).
- Startas den igen medan den redan kör öppnas bara ett nytt fönster.

Argument: --bakgrund  starta utan att öppna fönstret (används vid "Starta med Windows").
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
# Installerad version (setup.exe lägger en markeringsfil bredvid skriptet):
# data per användare i %LOCALAPPDATA%\Underhall, så att programmappen kan bytas vid uppdatering.
INSTALLED = os.path.exists(os.path.join(ROOT, "installerad.txt"))
if INSTALLED:
    DATA = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Underhall", "data")
else:
    DATA = os.path.join(ROOT, "data")
os.makedirs(DATA, exist_ok=True)
BACKGROUND = "--bakgrund" in sys.argv

# Ingen konsol under pythonw: skicka utskrifter till en loggfil (börja om när den blir stor)
_logpath = os.path.join(DATA, "underhall.log")
if os.path.exists(_logpath) and os.path.getsize(_logpath) > 1_000_000:
    os.replace(_logpath, _logpath + ".old")
_log = open(_logpath, "a", encoding="utf-8", buffering=1)
if sys.stdout is None or not sys.stdout.isatty():
    sys.stdout = sys.stderr = _log
print(f"\n=== Start {time.strftime('%Y-%m-%d %H:%M:%S')} ===")

PREFERRED_PORT = int(os.environ.get("UNDERHALL_PORT", 48090 if INSTALLED else 8090))
LAN_PORT = int(os.environ.get("UNDERHALL_LAN_PORT", 48091 if INSTALLED else 8091))
IDLE_SHUTDOWN = int(os.environ.get("UNDERHALL_IDLE", 180))  # utan ikon vid klockan: stäng när inga fönster finns

os.environ.setdefault("DATA_DIR", DATA)
os.environ.setdefault("TZ", "Europe/Stockholm")
os.environ["UNDERHALL_DESKTOP"] = "1"
os.environ["UNDERHALL_LAN_PORT"] = str(LAN_PORT)
os.environ["UNDERHALL_LAUNCH_CMD"] = f'"{sys.executable}" -E -s "{os.path.abspath(__file__)}"'
os.environ.setdefault("SEED_TEMPLATE", "ask")
sys.path.insert(0, ROOT)

# Medföljande Python: se till att dess DLL-filer hittas
if INSTALLED and hasattr(os, "add_dll_directory"):
    try:
        os.add_dll_directory(os.path.dirname(sys.executable))
    except OSError:
        pass

EDGE_PATHS = [
    os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
    os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
    os.path.expandvars(r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"),
]


def our_server_on(port):
    """Svarar just den här installationen av Underhåll redan på porten?"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1.5) as r:
            h = json.load(r)
        return h.get("ok") is True and os.path.normcase(h.get("data_dir", "")) == os.path.normcase(os.path.abspath(DATA))
    except Exception:
        return False


def port_free(port, host="127.0.0.1"):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def open_window(url):
    edge = next((p for p in EDGE_PATHS if os.path.exists(p)), None)
    if not edge:
        webbrowser.open(url)
        return
    profile = os.path.join(os.environ.get("LOCALAPPDATA", DATA), "Underhall", "fonster")
    subprocess.Popen([edge, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1280,860",
                      "--no-first-run", "--no-default-browser-check", "--disable-sync"],
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def message(text):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, "Underhåll", 0x10)
    except Exception:
        print(text)


class LanServer:
    """Extra server på hemnätverket som startas/stoppas efter inställningen Mobilåtkomst."""

    def __init__(self, app, db):
        self.app, self.db = app, db
        self.server = self.thread = None
        self.port = None

    def running(self):
        return bool(self.thread and self.thread.is_alive())

    def start(self):
        import uvicorn
        port = LAN_PORT
        while not port_free(port, "0.0.0.0") and port < LAN_PORT + 10:
            port += 1
        if not port_free(port, "0.0.0.0"):
            self.db.set_setting("lan_error", f"Porten {LAN_PORT} är upptagen")
            return
        cfg = uvicorn.Config(self.app, host="0.0.0.0", port=port, log_level="warning", log_config=None, lifespan="off")
        self.server = uvicorn.Server(cfg)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        for _ in range(50):
            if self.server.started:
                break
            time.sleep(0.1)
        self.port = port
        self.db.set_setting("lan_port", port)
        self.db.set_setting("lan_running", "1" if self.server.started else "0")
        self.db.set_setting("lan_error", "" if self.server.started else "Kunde inte starta nätverksservern")
        print(f"Mobilåtkomst på port {port}: {'igång' if self.server.started else 'misslyckades'}")

    def stop(self):
        if self.server:
            self.server.should_exit = True
            self.thread.join(timeout=10)
        self.server = self.thread = None
        self.db.set_setting("lan_running", "0")
        print("Mobilåtkomst avstängd")

    def sync(self):
        want = self.db.get_setting("mobile_enabled") == "1"
        if want and not self.running():
            self.start()
        elif not want and self.running():
            self.stop()


def main():
    url_base = None
    # Redan igång? Öppna bara ett fönster till.
    if our_server_on(PREFERRED_PORT):
        if not BACKGROUND:
            open_window(f"http://127.0.0.1:{PREFERRED_PORT}/")
        return

    port = PREFERRED_PORT
    while not port_free(port) and port < PREFERRED_PORT + 20:
        port += 1

    try:
        import uvicorn
        from app import db
        from app import main as appmain
    except Exception as e:  # noqa: BLE001
        message(f"Underhåll kunde inte starta:\n\n{e}\n\nInstallera programmet igen.")
        raise

    config = uvicorn.Config(appmain.app, host="127.0.0.1", port=port, log_level="warning", log_config=None)
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()

    for _ in range(600):  # upp till 60 s (första starten kan ta tid medan Windows skannar filerna)
        if our_server_on(port):
            break
        if not t.is_alive():
            message(f"Servern startade inte. Se loggen:\n{_logpath}")
            return
        time.sleep(0.1)
    else:
        message(f"Servern svarar inte. Se loggen:\n{_logpath}")
        return

    url_base = f"http://127.0.0.1:{port}/"
    print(f"Server på {url_base}")
    lan = LanServer(appmain.app, db)
    stop = threading.Event()

    def quit_all():
        stop.set()
        lan.stop()
        server.should_exit = True

    def watcher(icon=None):
        """Håller nätverksservern i takt med inställningen och uppdaterar menyn."""
        last = None
        while not stop.is_set() and t.is_alive():
            try:
                lan.sync()
                state = (lan.running(), db.get_setting("mobile_enabled"))
                if icon is not None and state != last:
                    icon.update_menu()
                    last = state
            except Exception as e:  # noqa: BLE001
                print("Fel i bevakning:", e)
            stop.wait(2)

    if not BACKGROUND:
        open_window(url_base)

    # Ikon vid klockan (Windows). Saknas pystray körs den gamla varianten utan ikon.
    try:
        import pystray
        from PIL import Image
    except Exception as e:  # noqa: BLE001
        print("Ingen ikon vid klockan:", e)
        pystray = None

    if pystray is None:
        threading.Thread(target=watcher, daemon=True).start()
        started = time.time()
        while t.is_alive():
            time.sleep(5)
            if db.get_setting("mobile_enabled") == "1":
                continue  # mobilåtkomst på: kör tills den stängs av
            last = appmain.ACTIVITY["last_seen"] or started
            if time.time() - last > IDLE_SHUTDOWN:
                print("Inga fönster öppna längre, stänger av.")
                break
        quit_all()
        t.join(timeout=10)
        return

    from app import mobile

    ico = os.path.join(ROOT, "underhall.ico")
    image = Image.open(ico if os.path.exists(ico) else os.path.join(ROOT, "app", "static", "icon-256.png"))

    def toggle_mobile(icon, item):
        db.set_setting("mobile_enabled", "0" if db.get_setting("mobile_enabled") == "1" else "1")
        lan.sync()
        icon.update_menu()

    def toggle_autostart(icon, item):
        mobile.autostart_set(not mobile.autostart_get())
        icon.update_menu()

    def on_quit(icon, item):
        quit_all()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Öppna Underhåll", lambda i, it: open_window(url_base), default=True),
        pystray.MenuItem("Mobil: visa QR-kod", lambda i, it: open_window(url_base + "#/installningar/mobil")),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Mobilåtkomst", toggle_mobile, checked=lambda it: db.get_setting("mobile_enabled") == "1"),
        pystray.MenuItem("Starta med Windows", toggle_autostart, checked=lambda it: mobile.autostart_get(),
                         visible=mobile.autostart_supported()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Avsluta Underhåll", on_quit),
    )
    icon = pystray.Icon("Underhall", image, "Underhåll", menu)
    threading.Thread(target=watcher, args=(icon,), daemon=True).start()
    icon.run()  # blockerar tills Avsluta
    quit_all()
    t.join(timeout=10)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
