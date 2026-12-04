"""Mobilåtkomst: parkoppling av telefoner med QR-kod och skydd för anrop från nätverket.

Två lägen:
- Skrivbordsläge (Windows-appen, UNDERHALL_DESKTOP=1): programmet lyssnar bara på datorn själv.
  När mobilåtkomst slås på startar startprogrammet en extra server på nätverket (UNDERHALL_LAN_PORT),
  och alla anrop därifrån kräver en parkopplad enhet.
- Serverläge (Proxmox/Docker): programmet lyssnar redan på nätverket. Parkoppling krävs bara om
  inställningen require_pairing är på.
"""
import hashlib
import ipaddress
import os
import secrets
import socket
import time

from . import db

DESKTOP = os.environ.get("UNDERHALL_DESKTOP") == "1"
COOKIE = "uh_device"
CODE_TTL = 600  # sekunder som en QR-kod gäller
LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY,
    name TEXT DEFAULT '',
    token_hash TEXT UNIQUE NOT NULL,
    user_agent TEXT DEFAULT '',
    created TEXT DEFAULT (datetime('now','localtime')),
    last_seen TEXT
);
"""


def init():
    db.get_conn().executescript(SCHEMA)


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def enabled():
    return db.get_setting("mobile_enabled") == "1"


def require_pairing():
    return DESKTOP or db.get_setting("require_pairing") == "1"


def is_local(host):
    return (host or "") in LOCAL_HOSTS


def lan_port():
    p = db.get_setting("lan_port")
    return int(p) if p else int(os.environ.get("UNDERHALL_LAN_PORT", 48091))


def lan_addresses():
    """Datorns adresser på det lokala nätverket, bästa gissningen först."""
    found = []
    try:  # adressen som används mot internet (inget skickas)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        found.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.append(info[4][0])
    except OSError:
        pass
    out = []
    for a in found:
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            continue
        if ip.is_private and not ip.is_loopback and not ip.is_link_local and a not in out:
            out.append(a)
    return out


def current_code(renew=False):
    code, exp = db.get_setting("pair_code"), float(db.get_setting("pair_expires") or 0)
    if renew or not code or exp < time.time():
        code = secrets.token_urlsafe(9)
        exp = time.time() + CODE_TTL
        db.set_setting("pair_code", code)
        db.set_setting("pair_expires", exp)
    return code, exp


def check_code(code):
    good, exp = db.get_setting("pair_code"), float(db.get_setting("pair_expires") or 0)
    return bool(code and good and secrets.compare_digest(code, good) and exp >= time.time())


def add_device(name, user_agent):
    token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO devices(name, token_hash, user_agent, last_seen) VALUES(?,?,?,datetime('now','localtime'))",
               ((name or "Telefon")[:80], _hash(token), (user_agent or "")[:300]))
    current_code(renew=True)  # koden är engångs: ny kod till nästa telefon
    db.log(f"Ny enhet parkopplad: {name or 'Telefon'}")
    return token


_seen = {}


def device_for(token):
    if not token:
        return None
    h = _hash(token)
    d = db.q1("SELECT id, name FROM devices WHERE token_hash=?", (h,))
    if d and time.time() - _seen.get(d["id"], 0) > 60:
        _seen[d["id"]] = time.time()
        db.execute("UPDATE devices SET last_seen=datetime('now','localtime') WHERE id=?", (d["id"],))
    return d


def devices():
    return db.q("SELECT id, name, user_agent, created, last_seen FROM devices ORDER BY created DESC")


def remove_device(did):
    db.execute("DELETE FROM devices WHERE id=?", (did,))


def qr_svg(text):
    try:
        import segno
    except ImportError:
        return ""
    return segno.make(text, error="m").svg_inline(scale=5, border=2, dark="#111", light="#fff")


# ---------- Start med Windows (bara i skrivbordsläge på Windows) ----------
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Underhall"


def autostart_supported():
    return DESKTOP and os.name == "nt" and bool(os.environ.get("UNDERHALL_LAUNCH_CMD"))


def autostart_get():
    if not autostart_supported():
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except OSError:
        return False


def autostart_set(on):
    if not autostart_supported():
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, os.environ["UNDERHALL_LAUNCH_CMD"] + " --bakgrund")
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except OSError:
                pass


NOT_PAIRED_HTML = """<!DOCTYPE html><html lang="sv"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Underhåll</title>
<style>body{font-family:system-ui,sans-serif;background:#f6f7f6;color:#1c2421;display:flex;min-height:100vh;
align-items:center;justify-content:center;margin:0;padding:20px}div{background:#fff;border:1px solid #e2e6e4;
border-radius:14px;padding:28px;max-width:420px}h1{font-size:20px;color:#0f6e6a;margin-top:0}p{line-height:1.5}</style>
</head><body><div><h1>{title}</h1><p>{text}</p></div></body></html>"""


def page(title, text, status=403):
    from fastapi.responses import HTMLResponse
    return HTMLResponse(NOT_PAIRED_HTML.replace("{title}", title).replace("{text}", text), status_code=status)
