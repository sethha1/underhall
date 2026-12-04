"""Underhåll som Windows-app.

Startar servern i bakgrunden (utan konsolfönster) och öppnar gränssnittet i ett eget
appfönster via Microsoft Edge i app-läge. Servern stängs av när appfönstret har varit
stängt en stund. Startas man appen igen medan den redan kör öppnas bara ett nytt fönster.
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

# Ingen konsol under pythonw: skicka utskrifter till en loggfil (börja om när den blir stor)
_logpath = os.path.join(DATA, "underhall.log")
if os.path.exists(_logpath) and os.path.getsize(_logpath) > 1_000_000:
    os.replace(_logpath, _logpath + ".old")
_log = open(_logpath, "a", encoding="utf-8", buffering=1)
sys.stdout = sys.stderr = _log
print(f"\n=== Start {time.strftime('%Y-%m-%d %H:%M:%S')} ===")

os.environ.setdefault("DATA_DIR", DATA)
os.environ.setdefault("TZ", "Europe/Stockholm")
sys.path.insert(0, ROOT)

PREFERRED_PORT = int(os.environ.get("UNDERHALL_PORT", 48090 if INSTALLED else 8090))

# Medföljande Python: se till att dess DLL-filer hittas
if INSTALLED and hasattr(os, "add_dll_directory"):
    try:
        os.add_dll_directory(os.path.dirname(sys.executable))
    except OSError:
        pass
IDLE_SHUTDOWN = int(os.environ.get("UNDERHALL_IDLE", 180))  # sekunder utan livstecken innan servern stängs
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
        return h.get("ok") is True and os.path.normcase(h.get("data_dir", DATA)) == os.path.normcase(DATA)
    except Exception:
        return False


def port_free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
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


def main():
    # Redan igång? Öppna bara ett fönster till.
    if our_server_on(PREFERRED_PORT):
        open_window(f"http://127.0.0.1:{PREFERRED_PORT}/")
        return

    port = PREFERRED_PORT
    while not port_free(port) and port < PREFERRED_PORT + 20:
        port += 1

    try:
        import uvicorn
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

    print(f"Server på http://127.0.0.1:{port}")
    started = time.time()
    open_window(f"http://127.0.0.1:{port}/")

    # Vänta tills inget fönster har hört av sig på ett tag
    while t.is_alive():
        time.sleep(5)
        last = appmain.ACTIVITY["last_seen"]
        idle_since = last if last else started
        if time.time() - idle_since > IDLE_SHUTDOWN:
            print("Inga fönster öppna längre, stänger av.")
            break
    server.should_exit = True
    t.join(timeout=10)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
