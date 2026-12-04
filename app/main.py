"""Underhåll – lokalt underhållssystem för fastighet och tillgångar, med Home Assistant-koppling."""
import asyncio
import base64
import json
import mimetypes
import os
import secrets
import shutil
import sqlite3
import tempfile
import zipfile
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Body, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask

from . import db, ha, maintenance as m, mobile, seed

STATIC = os.path.join(os.path.dirname(__file__), "static")
DOCS_DIR = os.path.join(db.DATA_DIR, "dokument")
UI_PASSWORD = os.environ.get("UI_PASSWORD", "")
VERSION = "1.5.0"


async def sync_loop():
    await asyncio.sleep(3)
    while True:
        await ha.sync()
        minutes = max(1, ha.config()["ha_sync_minutes"])
        await asyncio.sleep(minutes * 60)


@asynccontextmanager
async def lifespan(app):
    db.get_conn()
    mobile.init()
    os.makedirs(DOCS_DIR, exist_ok=True)
    if not db.get_setting("api_key"):
        db.set_setting("api_key", os.environ.get("API_KEY") or secrets.token_urlsafe(24))
    # SEED_TEMPLATE: "ask" (standard) = välj mall i startguiden, "villa"/"1" eller "lagenhet" = läs in direkt, "0" = tomt
    choice = os.environ.get("SEED_TEMPLATE", "ask").strip().lower()
    choice = {"1": "villa", "lägenhet": "lagenhet"}.get(choice, choice)
    if seed.is_empty() and not db.get_setting("seeded"):
        if choice in seed.TEMPLATES:
            seed.load_template(choice)
        elif choice == "0":
            db.set_setting("setup_done", "1")
    db.set_setting("seeded", "1")
    task = asyncio.create_task(sync_loop())
    yield
    task.cancel()


app = FastAPI(title="Underhåll", version=VERSION, lifespan=lifespan)


# Senaste gången gränssnittet hördes av. Windows-appen stänger servern när fönstret stängts.
ACTIVITY = {"last_seen": 0.0}


@app.middleware("http")
async def auth(request: Request, call_next):
    if request.url.path.startswith("/api/") and not request.url.path.startswith("/api/ha/"):
        ACTIVITY["last_seen"] = time.time()
    path = request.url.path
    if path.startswith("/api/ha/"):
        key = request.headers.get("x-api-key") or request.query_params.get("key")
        if not key or not secrets.compare_digest(key, db.get_setting("api_key") or ""):
            return JSONResponse({"detail": "Fel eller saknad API-nyckel"}, status_code=401)
        return await call_next(request)
    # Anrop från nätverket (telefoner): kräver parkopplad enhet där det är påslaget
    host = request.client.host if request.client else ""
    if not mobile.is_local(host) and mobile.require_pairing():
        if mobile.DESKTOP and not mobile.enabled():
            return mobile.page("Mobilåtkomst är avstängd",
                               "Slå på mobilåtkomst i Underhåll på datorn: Inställningar → Mobil.")
        if path not in PUBLIC_PATHS:
            token = request.cookies.get(mobile.COOKIE) or request.headers.get("x-device-token")
            if not mobile.device_for(token):
                if path.startswith("/api/"):
                    return JSONResponse({"detail": "Enheten är inte parkopplad"}, status_code=401)
                return mobile.page("Telefonen är inte parkopplad",
                                   "Öppna Underhåll på datorn, gå till <b>Inställningar → Mobil</b> och skanna "
                                   "QR-koden med telefonen (med kameran eller Underhåll-appen).")
        return await call_next(request)
    if UI_PASSWORD and path != "/health":
        hdr = request.headers.get("authorization", "")
        ok = False
        if hdr.lower().startswith("basic "):
            try:
                _, pw = base64.b64decode(hdr[6:]).decode().split(":", 1)
                ok = secrets.compare_digest(pw, UI_PASSWORD)
            except Exception:  # noqa: BLE001
                ok = False
        if not ok:
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="Underhall"'})
    return await call_next(request)


PUBLIC_PATHS = {"/pair", "/health", "/manifest.json", "/icon-256.png"}


def need(row, what="Posten"):
    if not row:
        raise HTTPException(404, f"{what} finns inte")
    return row


def clean(data, fields):
    out = {}
    for f in fields:
        if f in data:
            v = data[f]
            out[f] = None if v == "" and f not in ("name", "title", "notes", "description") else v
    return out


def update(table, row_id, data, fields):
    vals = clean(data, fields)
    if not vals:
        return
    sets = ", ".join(f"{k}=?" for k in vals)
    db.execute(f"UPDATE {table} SET {sets} WHERE id=?", (*vals.values(), row_id))


def insert(table, data, fields):
    vals = clean(data, fields)
    cols = ", ".join(vals)
    ph = ", ".join("?" for _ in vals)
    return db.execute(f"INSERT INTO {table}({cols}) VALUES({ph})", tuple(vals.values()))


# ---------- Översikt ----------
@app.get("/health")
def health(request: Request):
    out = {"ok": True, "version": VERSION}
    if mobile.is_local(request.client.host if request.client else ""):
        out["data_dir"] = os.path.abspath(db.DATA_DIR)  # används av startprogrammet, visas inte utåt
    return out


@app.get("/api/ping")
def ping():
    return {"ok": True}


@app.get("/api/overview")
def overview():
    return m.overview()


# ---------- Objekt ----------
ASSET_FIELDS = ["parent_id", "name", "code", "category", "location", "manufacturer", "model", "serial", "installed",
                "warranty_until", "purchase_price", "expected_life_years", "meter_entity", "meter_unit", "notes"]


@app.get("/api/assets")
def list_assets():
    rows = db.q("""SELECT a.*,
        (SELECT COUNT(*) FROM plans p WHERE p.asset_id=a.id AND p.active=1) AS plan_count,
        (SELECT COUNT(*) FROM workorders w WHERE w.asset_id=a.id AND w.status IN ('ny','planerad','pagaende','vantar')) AS open_count,
        (SELECT value FROM meter_readings r WHERE r.asset_id=a.id ORDER BY ts DESC, id DESC LIMIT 1) AS meter_value
        FROM assets a ORDER BY a.code, a.name""")
    return rows


@app.get("/api/assets/{aid}")
def get_asset(aid: int):
    a = need(db.q1("SELECT * FROM assets WHERE id=?", (aid,)), "Objektet")
    a["meter_value"] = m.current_meter(aid)
    a["plans"] = db.q("SELECT * FROM plans WHERE asset_id=? ORDER BY next_due", (aid,))
    a["open"] = db.q("SELECT * FROM workorders WHERE asset_id=? AND status IN ('ny','planerad','pagaende','vantar') ORDER BY due_date", (aid,))
    a["history"] = db.q("""SELECT w.*, (SELECT COUNT(*) FROM documents d WHERE d.wo_id=w.id) AS doc_count FROM workorders w
                           WHERE w.asset_id=? AND w.status IN ('klar','makulerad') ORDER BY w.completed DESC LIMIT 100""", (aid,))
    a["parts"] = db.q("SELECT p.* FROM parts p JOIN asset_parts ap ON ap.part_id=p.id WHERE ap.asset_id=? ORDER BY p.name", (aid,))
    a["documents"] = db.q("SELECT * FROM documents WHERE asset_id=? ORDER BY uploaded DESC", (aid,))
    a["wo_documents"] = db.q("""SELECT d.*, w.number AS wo_number, w.title AS wo_title FROM documents d
                                JOIN workorders w ON w.id=d.wo_id WHERE w.asset_id=? ORDER BY d.uploaded DESC""", (aid,))
    a["readings"] = db.q("SELECT * FROM meter_readings WHERE asset_id=? ORDER BY ts DESC, id DESC LIMIT 30", (aid,))
    a["children"] = db.q("SELECT id, name, code FROM assets WHERE parent_id=? ORDER BY code, name", (aid,))
    stats = db.q1("SELECT COUNT(*) n, COALESCE(SUM(cost),0) cost, COALESCE(SUM(time_minutes),0) minutes FROM workorders WHERE asset_id=? AND status='klar'", (aid,))
    a["stats"] = stats
    return a


@app.post("/api/assets")
def create_asset(data: dict = Body(...)):
    if not data.get("name"):
        raise HTTPException(400, "Namn krävs")
    if not data.get("code"):
        data["code"] = None
    return get_asset(insert("assets", data, ASSET_FIELDS))


@app.put("/api/assets/{aid}")
def update_asset(aid: int, data: dict = Body(...)):
    need(db.q1("SELECT id FROM assets WHERE id=?", (aid,)), "Objektet")
    if data.get("parent_id") and int(data["parent_id"]) == aid:
        raise HTTPException(400, "Ett objekt kan inte ligga under sig självt")
    update("assets", aid, data, ASSET_FIELDS)
    if "part_ids" in data:
        with db.tx() as c:
            c.execute("DELETE FROM asset_parts WHERE asset_id=?", (aid,))
            for pid in data["part_ids"]:
                c.execute("INSERT OR IGNORE INTO asset_parts(asset_id, part_id) VALUES(?,?)", (aid, pid))
    return get_asset(aid)


@app.delete("/api/assets/{aid}")
def delete_asset(aid: int):
    remove_files("asset_id=?", (aid,))
    db.execute("DELETE FROM assets WHERE id=?", (aid,))
    return {"ok": True}


@app.post("/api/assets/{aid}/meter")
def add_meter(aid: int, data: dict = Body(...)):
    need(db.q1("SELECT id FROM assets WHERE id=?", (aid,)), "Objektet")
    db.execute("INSERT INTO meter_readings(asset_id, value, source) VALUES(?,?, 'manuell')", (aid, float(data["value"])))
    created = m.generate_due()
    return {"ok": True, "created": created}


MAX_UPLOAD = int(os.environ.get("MAX_UPLOAD_MB", 50)) * 1024 * 1024
# Typer som visas direkt i webbläsaren. Allt annat laddas ner, så att t.ex. en uppladdad
# HTML-fil aldrig körs i programmets eget gränssnitt.
INLINE_TYPES = ("image/jpeg", "image/png", "image/gif", "image/webp", "application/pdf", "text/plain")


def save_upload(file: UploadFile, asset_id=None, wo_id=None):
    name = os.path.basename(file.filename or "fil")[:200] or "fil"
    ext = os.path.splitext(name)[1][:10].lower()
    stored = f"{uuid.uuid4().hex}{ext}"
    path = os.path.join(DOCS_DIR, stored)
    size = 0
    with open(path, "wb") as f:
        while chunk := file.file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_UPLOAD:
                f.close()
                os.remove(path)
                raise HTTPException(413, f"{name} är för stor (max {MAX_UPLOAD // 1024 // 1024} MB)")
            f.write(chunk)
    ctype = (file.content_type or "").split(";")[0].strip().lower()
    did = db.execute("INSERT INTO documents(asset_id, wo_id, filename, stored_name, content_type, size) VALUES(?,?,?,?,?,?)",
                     (asset_id, wo_id, name, stored, ctype, size))
    return db.q1("SELECT * FROM documents WHERE id=?", (did,))


def remove_files(where, params):
    for d in db.q(f"SELECT stored_name FROM documents WHERE {where}", params):
        try:
            os.remove(os.path.join(DOCS_DIR, d["stored_name"]))
        except OSError:
            pass


@app.post("/api/assets/{aid}/documents")
async def upload_doc(aid: int, file: UploadFile = File(...)):
    need(db.q1("SELECT id FROM assets WHERE id=?", (aid,)), "Objektet")
    return save_upload(file, asset_id=aid)


@app.post("/api/workorders/{wid}/documents")
async def upload_wo_doc(wid: int, file: UploadFile = File(...)):
    need(db.q1("SELECT id FROM workorders WHERE id=?", (wid,)), "Arbetsordern")
    return save_upload(file, wo_id=wid)


@app.get("/api/documents/{did}")
def get_doc(did: int):
    d = need(db.q1("SELECT * FROM documents WHERE id=?", (did,)), "Dokumentet")
    path = os.path.join(DOCS_DIR, d["stored_name"])
    if not os.path.exists(path):
        raise HTTPException(404, "Filen saknas på disken")
    ctype = d.get("content_type") or mimetypes.guess_type(d["filename"])[0] or ""
    if ctype in INLINE_TYPES:
        return FileResponse(path, media_type=ctype, filename=d["filename"], content_disposition_type="inline",
                            headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})
    return FileResponse(path, media_type="application/octet-stream", filename=d["filename"],
                        headers={"X-Content-Type-Options": "nosniff"})


@app.delete("/api/documents/{did}")
def delete_doc(did: int):
    need(db.q1("SELECT id FROM documents WHERE id=?", (did,)), "Dokumentet")
    remove_files("id=?", (did,))
    db.execute("DELETE FROM documents WHERE id=?", (did,))
    return {"ok": True}


# ---------- Underhållsplaner ----------
PLAN_FIELDS = ["asset_id", "title", "instructions", "checklist", "trigger_type", "interval_value", "interval_unit",
               "season_months", "meter_interval", "lead_days", "est_minutes", "priority", "performer", "active",
               "start_date", "last_done", "last_meter"]


@app.get("/api/plans")
def list_plans():
    rows = db.q("""SELECT p.*, a.name AS asset_name, a.code AS asset_code, a.meter_unit, a.meter_entity,
        (SELECT value FROM meter_readings r WHERE r.asset_id=a.id ORDER BY ts DESC, id DESC LIMIT 1) AS meter_value,
        (SELECT number FROM workorders w WHERE w.plan_id=p.id AND w.status IN ('ny','planerad','pagaende','vantar') LIMIT 1) AS open_wo
        FROM plans p JOIN assets a ON a.id=p.asset_id ORDER BY p.active DESC, p.next_due IS NULL, p.next_due, a.code""")
    return rows


@app.post("/api/plans")
def create_plan(data: dict = Body(...)):
    if not data.get("title") or not data.get("asset_id"):
        raise HTTPException(400, "Titel och objekt krävs")
    pid = insert("plans", data, PLAN_FIELDS)
    m.recompute_plan(pid)
    m.generate_due()
    return db.q1("SELECT * FROM plans WHERE id=?", (pid,))


@app.put("/api/plans/{pid}")
def update_plan(pid: int, data: dict = Body(...)):
    need(db.q1("SELECT id FROM plans WHERE id=?", (pid,)), "Planen")
    update("plans", pid, data, PLAN_FIELDS)
    m.recompute_plan(pid)
    m.generate_due()
    return db.q1("SELECT * FROM plans WHERE id=?", (pid,))


@app.delete("/api/plans/{pid}")
def delete_plan(pid: int):
    db.execute("DELETE FROM plans WHERE id=?", (pid,))
    return {"ok": True}


@app.post("/api/plans/{pid}/workorder")
def plan_to_wo(pid: int):
    p = need(db.q1("SELECT * FROM plans WHERE id=?", (pid,)), "Planen")
    open_wo = db.q1("SELECT id FROM workorders WHERE plan_id=? AND status IN ('ny','planerad','pagaende','vantar')", (pid,))
    if open_wo:
        return m.get_wo(open_wo["id"])
    return m.create_wo({"asset_id": p["asset_id"], "plan_id": pid, "type": "FU", "title": p["title"],
                        "description": p["instructions"], "priority": p["priority"],
                        "due_date": p["next_due"] or m.today().isoformat(), "source": "plan",
                        "checklist": p["checklist"]})


# ---------- Arbetsordrar ----------
WO_FIELDS = ["asset_id", "type", "title", "description", "priority", "status", "due_date", "planned_date",
             "reported_by", "assigned_to", "checklist", "time_minutes", "cost", "completion_note"]


@app.get("/api/workorders")
def list_wos(status: str = "open", asset_id: int | None = None):
    where, params = [], []
    if status == "open":
        where.append("w.status IN ('ny','planerad','pagaende','vantar')")
    elif status == "closed":
        where.append("w.status IN ('klar','makulerad')")
    if asset_id:
        where.append("w.asset_id=?")
        params.append(asset_id)
    sql = """SELECT w.*, a.name AS asset_name, a.code AS asset_code,
             (SELECT COUNT(*) FROM documents d WHERE d.wo_id=w.id) AS doc_count FROM workorders w
             LEFT JOIN assets a ON a.id=w.asset_id"""
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY " + ("w.completed DESC" if status == "closed" else "w.due_date IS NULL, w.due_date, w.priority")
    return db.q(sql + " LIMIT 500", tuple(params))


@app.get("/api/workorders/{wid}")
def get_wo(wid: int):
    w = need(m.get_wo(wid), "Arbetsordern")
    w["parts_used"] = db.q("""SELECT wp.*, p.name, p.unit FROM wo_parts wp LEFT JOIN parts p ON p.id=wp.part_id
                              WHERE wp.wo_id=?""", (wid,))
    w["suggested_parts"] = db.q("""SELECT p.* FROM parts p JOIN asset_parts ap ON ap.part_id=p.id
                                   WHERE ap.asset_id=?""", (w["asset_id"],)) if w["asset_id"] else []
    w["plan"] = db.q1("SELECT * FROM plans WHERE id=?", (w["plan_id"],)) if w["plan_id"] else None
    w["documents"] = db.q("SELECT * FROM documents WHERE wo_id=? ORDER BY uploaded", (wid,))
    return w


@app.post("/api/workorders")
def create_wo(data: dict = Body(...)):
    if not data.get("title"):
        raise HTTPException(400, "Rubrik krävs")
    data.setdefault("type", "AU")
    data.setdefault("source", "manuell")
    return m.create_wo(data)


@app.put("/api/workorders/{wid}")
def update_wo(wid: int, data: dict = Body(...)):
    need(m.get_wo(wid), "Arbetsordern")
    if isinstance(data.get("checklist"), list):
        data["checklist"] = json.dumps(data["checklist"], ensure_ascii=False)
    if data.get("status") in ("klar",):
        data.pop("status")
    update("workorders", wid, data, WO_FIELDS)
    return get_wo(wid)


@app.post("/api/workorders/{wid}/complete")
async def complete(wid: int, data: dict = Body(default={})):
    try:
        wo = m.complete_wo(wid, data)
    except KeyError:
        raise HTTPException(404, "Arbetsordern finns inte")
    await ha.fire_completed(wo)
    return wo


@app.delete("/api/workorders/{wid}")
def delete_wo(wid: int):
    remove_files("wo_id=?", (wid,))
    db.execute("DELETE FROM workorders WHERE id=?", (wid,))
    return {"ok": True}


@app.post("/api/felanmalan")
def report_fault(data: dict = Body(...)):
    if not data.get("title"):
        raise HTTPException(400, "Beskriv felet")
    return m.create_wo({**data, "type": "AU", "source": "felanmalan",
                        "due_date": data.get("due_date") or m.today().isoformat()})


# ---------- Reservdelar ----------
PART_FIELDS = ["name", "article_no", "supplier", "location", "qty", "min_qty", "unit", "price", "notes"]


@app.get("/api/parts")
def list_parts():
    return db.q("""SELECT p.*, (SELECT GROUP_CONCAT(a.name, ', ') FROM asset_parts ap JOIN assets a ON a.id=ap.asset_id
                   WHERE ap.part_id=p.id) AS used_for,
                   (SELECT GROUP_CONCAT(ap.asset_id) FROM asset_parts ap WHERE ap.part_id=p.id) AS asset_ids
                   FROM parts p ORDER BY p.name""")


@app.post("/api/parts")
def create_part(data: dict = Body(...)):
    pid = insert("parts", data, PART_FIELDS)
    for aid in data.get("asset_ids", []) or []:
        db.execute("INSERT OR IGNORE INTO asset_parts(asset_id, part_id) VALUES(?,?)", (aid, pid))
    return db.q1("SELECT * FROM parts WHERE id=?", (pid,))


@app.put("/api/parts/{pid}")
def update_part(pid: int, data: dict = Body(...)):
    update("parts", pid, data, PART_FIELDS)
    if "asset_ids" in data:
        with db.tx() as c:
            c.execute("DELETE FROM asset_parts WHERE part_id=?", (pid,))
            for aid in data["asset_ids"]:
                c.execute("INSERT OR IGNORE INTO asset_parts(asset_id, part_id) VALUES(?,?)", (aid, pid))
    return db.q1("SELECT * FROM parts WHERE id=?", (pid,))


@app.delete("/api/parts/{pid}")
def delete_part(pid: int):
    db.execute("DELETE FROM parts WHERE id=?", (pid,))
    return {"ok": True}


# ---------- Inställningar / HA ----------
@app.get("/api/settings")
def get_settings():
    c = ha.config()
    tok = c["ha_token"]
    c["ha_token"] = ("•" * 8 + tok[-4:]) if tok else ""
    c["has_token"] = bool(tok)
    c["api_key"] = db.get_setting("api_key")
    c["last_sync"] = db.get_setting("last_sync")
    c["last_sync_error"] = db.get_setting("last_sync_error")
    c["version"] = VERSION
    c["data_dir"] = os.path.abspath(db.DATA_DIR)
    return c


@app.put("/api/settings")
def put_settings(data: dict = Body(...)):
    for k in ha.SETTING_KEYS:
        if k in data:
            v = data[k]
            if k == "ha_token" and (not v or str(v).startswith("•")) and not data.get("clear_token"):
                continue
            if isinstance(v, bool):
                v = "1" if v else "0"
            db.set_setting(k, v)
    return get_settings()


@app.post("/api/settings/new-api-key")
def new_api_key():
    db.set_setting("api_key", secrets.token_urlsafe(24))
    return get_settings()


@app.post("/api/settings/test")
async def test_ha():
    if not ha.configured():
        raise HTTPException(400, "Fyll i adress och token först")
    try:
        async with ha.HA() as h:
            info = await h.ping()
        return {"ok": True, "message": info.get("message", "OK")}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "message": f"{type(e).__name__}: {e}"}


@app.get("/api/ha-entities")
async def ha_entities():
    """Listar entiteter för valrutor i gränssnittet (mätare och att-göra-listor)."""
    if not ha.configured():
        return {"meters": [], "todos": []}
    try:
        async with ha.HA() as h:
            states = await h.states()
    except Exception:  # noqa: BLE001
        return {"meters": [], "todos": []}
    meters, todos = [], []
    for s in states:
        eid = s["entity_id"]
        name = s.get("attributes", {}).get("friendly_name", eid)
        if eid.startswith("todo."):
            todos.append({"entity_id": eid, "name": name})
        elif eid.startswith(("sensor.", "counter.", "input_number.")) and not eid.startswith("sensor.underhall_"):
            try:
                float(s["state"])
            except (TypeError, ValueError):
                continue
            meters.append({"entity_id": eid, "name": name, "state": s["state"],
                           "unit": s.get("attributes", {}).get("unit_of_measurement", "")})
    meters.sort(key=lambda x: x["name"].lower())
    return {"meters": meters, "todos": todos}


@app.post("/api/sync")
async def sync_now():
    return await ha.sync()


# ---------- Mobil / parkoppling ----------
def _base_urls(request: Request):
    if mobile.DESKTOP:
        port = mobile.lan_port()
        return [f"http://{a}:{port}" for a in mobile.lan_addresses()]
    host = request.url.hostname or ""
    port = request.url.port
    hosts = [host] if host and not mobile.is_local(host) else mobile.lan_addresses()
    return [f"{request.url.scheme}://{h}{':' + str(port) if port else ''}" for h in hosts]


@app.get("/api/mobile")
def mobile_status(request: Request):
    on = mobile.enabled() or not mobile.DESKTOP
    urls = _base_urls(request) if on else []
    out = {"desktop": mobile.DESKTOP, "enabled": mobile.enabled(), "require_pairing": mobile.require_pairing(),
           "urls": urls, "devices": mobile.devices(), "autostart_supported": mobile.autostart_supported(),
           "autostart": mobile.autostart_get(), "lan_running": db.get_setting("lan_running") == "1",
           "lan_error": db.get_setting("lan_error") or "", "qr": "", "pair_url": "", "expires": None}
    if on and urls:
        if mobile.require_pairing():
            code, exp = mobile.current_code()
            out["pair_url"] = f"{urls[0]}/pair?k={code}"
            out["expires"] = int(exp)
        else:
            out["pair_url"] = urls[0] + "/"
        out["qr"] = mobile.qr_svg(out["pair_url"])
    return out


@app.post("/api/mobile")
def mobile_update(request: Request, data: dict = Body(...)):
    if "enabled" in data:
        db.set_setting("mobile_enabled", "1" if data["enabled"] else "0")
        if data["enabled"]:
            mobile.current_code(renew=True)
        db.log("Mobilåtkomst " + ("påslagen" if data["enabled"] else "avstängd"))
    if "require_pairing" in data and not mobile.DESKTOP:
        db.set_setting("require_pairing", "1" if data["require_pairing"] else "0")
    if "autostart" in data:
        mobile.autostart_set(bool(data["autostart"]))
    return mobile_status(request)


@app.post("/api/mobile/new-code")
def mobile_new_code(request: Request):
    mobile.current_code(renew=True)
    return mobile_status(request)


@app.delete("/api/mobile/devices/{did}")
def mobile_remove(did: int, request: Request):
    mobile.remove_device(did)
    db.log("En parkopplad enhet togs bort")
    return mobile_status(request)


@app.get("/pair")
def pair(request: Request, k: str = "", name: str = ""):
    if not mobile.require_pairing():
        return RedirectResponse("/")
    if not mobile.check_code(k):
        return mobile.page("Koden fungerar inte",
                           "QR-koden är för gammal eller redan använd. Visa en ny kod i Underhåll på datorn "
                           "(Inställningar → Mobil) och skanna igen.", status=400)
    ua = request.headers.get("user-agent", "")
    if not name:
        name = "Underhåll-appen" if "UnderhallApp" in ua else ("Android" if "Android" in ua else
                                                               "iPhone" if "iPhone" in ua else "Webbläsare")
    token = mobile.add_device(name, ua)
    resp = RedirectResponse("/", status_code=303)
    resp.set_cookie(mobile.COOKIE, token, max_age=5 * 365 * 24 * 3600, httponly=True, samesite="lax")
    resp.headers["X-Device-Token"] = token
    return resp


@app.get("/api/setup")
def setup_status():
    empty = seed.is_empty()
    return {
        "empty": empty,
        "needs_setup": empty and not db.get_setting("setup_done"),
        "ha_configured": ha.configured(),
        "templates": [{"key": k, "label": v[0], "assets": len(v[1]), "plans": len(v[2])} for k, v in seed.TEMPLATES.items()],
    }


@app.post("/api/setup")
def run_setup(data: dict = Body(...)):
    key = data.get("template", "tom")
    if key != "tom":
        if key not in seed.TEMPLATES:
            raise HTTPException(400, "Okänd mall")
        if not seed.is_empty():
            raise HTTPException(400, "Mallen kan bara läsas in när inga objekt finns")
        seed.load_template(key)
        m.generate_due()
    db.set_setting("setup_done", "1")
    return setup_status()


@app.post("/api/template/villa")
def load_template():
    if not seed.is_empty():
        raise HTTPException(400, "Mallen kan bara läsas in i en tom databas")
    seed.load_villa_template()
    return {"ok": True}


@app.get("/api/log")
def get_log():
    return db.q("SELECT * FROM log ORDER BY id DESC LIMIT 200")


@app.get("/api/backup")
def backup():
    """Säkerhetskopia som zip: databasen plus alla bilder och dokument."""
    tmpdir = tempfile.mkdtemp(prefix="underhall-")
    dbcopy = os.path.join(tmpdir, "underhall.db")
    db.backup_to(dbcopy)
    zpath = os.path.join(tmpdir, f"underhall-sakerhetskopia-{m.today().isoformat()}.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(dbcopy, "underhall.db")
        for name in os.listdir(DOCS_DIR):
            z.write(os.path.join(DOCS_DIR, name), f"dokument/{name}", compress_type=zipfile.ZIP_STORED)
    os.remove(dbcopy)
    return FileResponse(zpath, filename=os.path.basename(zpath), media_type="application/zip",
                        background=BackgroundTask(shutil.rmtree, tmpdir, True))


@app.post("/api/restore")
async def restore(file: UploadFile = File(...)):
    """Återställ från säkerhetskopia (.zip från /api/backup, eller en äldre .db-fil)."""
    tmpdir = tempfile.mkdtemp(prefix="underhall-restore-")
    try:
        src = os.path.join(tmpdir, "upload")
        with open(src, "wb") as f:
            shutil.copyfileobj(file.file, f)
        newdb, docs = os.path.join(tmpdir, "underhall.db"), None
        if zipfile.is_zipfile(src):
            with zipfile.ZipFile(src) as z:
                names = z.namelist()
                if "underhall.db" not in names:
                    raise HTTPException(400, "Zip-filen är inte en säkerhetskopia från Underhåll")
                docs = os.path.join(tmpdir, "dokument")
                os.makedirs(docs)
                for n in names:
                    base = os.path.basename(n)
                    if n == "underhall.db":
                        with z.open(n) as r, open(newdb, "wb") as w:
                            shutil.copyfileobj(r, w)
                    elif n.startswith("dokument/") and base and base == n[len("dokument/"):]:
                        with z.open(n) as r, open(os.path.join(docs, base), "wb") as w:
                            shutil.copyfileobj(r, w)
        else:
            os.replace(src, newdb)
        # Kontrollera att det verkligen är en Underhåll-databas
        try:
            c = sqlite3.connect(newdb)
            tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            c.execute("PRAGMA integrity_check").fetchone()
            c.close()
        except sqlite3.DatabaseError:
            raise HTTPException(400, "Filen är ingen giltig säkerhetskopia")
        if not {"assets", "plans", "workorders"} <= tables:
            raise HTTPException(400, "Filen är ingen säkerhetskopia från Underhåll")
        # Spara nuvarande data undan och byt
        stamp = time.strftime("%Y%m%d-%H%M%S")
        undan = os.path.join(db.DATA_DIR, f"fore-aterstallning-{stamp}")
        os.makedirs(undan, exist_ok=True)
        with db._lock:  # ingen annan tråd får öppna databasen under bytet
            db.backup_to(os.path.join(undan, "underhall.db"))
            db.close()
            for ext in ("", "-wal", "-shm"):
                try:
                    os.remove(db.DB_PATH + ext)
                except FileNotFoundError:
                    pass
            shutil.copyfile(newdb, db.DB_PATH)
            if docs is not None:
                if os.path.isdir(DOCS_DIR):
                    shutil.move(DOCS_DIR, os.path.join(undan, "dokument"))
                shutil.copytree(docs, DOCS_DIR)
            db.get_conn()
        db.set_setting("setup_done", "1")
        db.log(f"Återställd från säkerhetskopia ({file.filename}). Tidigare data sparad i {undan}")
        return {"ok": True, "assets": db.q1("SELECT COUNT(*) n FROM assets")["n"]}
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ---------- Inkommande från Home Assistant (kräver API-nyckel) ----------
def _find_asset(data):
    if data.get("asset_id"):
        return data["asset_id"]
    if data.get("objekt"):
        r = db.q1("SELECT id FROM assets WHERE code=? OR name=?", (data["objekt"], data["objekt"]))
        return r["id"] if r else None
    return None


@app.post("/api/ha/felanmalan")
def ha_fault(data: dict = Body(...)):
    title = data.get("title") or data.get("rubrik")
    if not title:
        raise HTTPException(400, "title/rubrik krävs")
    # Skapa inte dubbletter om samma larm triggas flera gånger
    aid = _find_asset(data)
    dup = db.q1("""SELECT id FROM workorders WHERE title=? AND COALESCE(asset_id,0)=COALESCE(?,0)
                   AND status IN ('ny','planerad','pagaende','vantar')""", (title, aid))
    if dup:
        return {"ok": True, "duplicate": True, "workorder": m.get_wo(dup["id"])}
    wo = m.create_wo({"title": title, "description": data.get("description") or data.get("beskrivning", ""),
                      "asset_id": aid, "priority": data.get("priority") or data.get("prioritet") or 1,
                      "type": "AU", "source": "ha", "reported_by": data.get("reported_by", "Home Assistant"),
                      "due_date": m.today().isoformat()})
    return {"ok": True, "workorder": wo}


@app.post("/api/ha/klar")
async def ha_complete(data: dict = Body(...)):
    r = db.q1("SELECT id FROM workorders WHERE number=?", (data.get("ao") or data.get("number"),))
    if not r:
        raise HTTPException(404, "AO finns inte")
    wo = m.complete_wo(r["id"], {"completion_note": data.get("note", "Klarmarkerad från Home Assistant")})
    await ha.fire_completed(wo)
    return {"ok": True, "workorder": wo}


@app.post("/api/ha/matarstallning")
def ha_meter(data: dict = Body(...)):
    aid = _find_asset(data)
    if not aid:
        raise HTTPException(404, "Objektet finns inte")
    db.execute("INSERT INTO meter_readings(asset_id, value, source) VALUES(?,?, 'ha')", (aid, float(data["value"])))
    return {"ok": True, "created": m.generate_due()}


@app.post("/api/ha/synk")
async def ha_sync():
    return await ha.sync()


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
