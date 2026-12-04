"""Koppling till Home Assistant via REST-API:t."""
import os
from datetime import date, datetime

import httpx

from . import db, maintenance as m

SETTING_KEYS = ["ha_url", "ha_token", "ha_todo_entity", "ha_sync_minutes", "ha_enabled", "public_url"]


def config():
    cfg = {
        "ha_url": db.get_setting("ha_url") or os.environ.get("HA_URL", ""),
        "ha_token": db.get_setting("ha_token") or os.environ.get("HA_TOKEN", ""),
        "ha_todo_entity": db.get_setting("ha_todo_entity") or os.environ.get("HA_TODO_ENTITY", ""),
        "ha_sync_minutes": int(db.get_setting("ha_sync_minutes") or os.environ.get("HA_SYNC_MINUTES", 5)),
        "ha_enabled": (db.get_setting("ha_enabled") or os.environ.get("HA_ENABLED", "1")) in ("1", "true", "True"),
        "public_url": db.get_setting("public_url") or os.environ.get("PUBLIC_URL", ""),
    }
    cfg["ha_url"] = cfg["ha_url"].rstrip("/")
    return cfg


def configured():
    c = config()
    return bool(c["ha_enabled"] and c["ha_url"] and c["ha_token"])


class HA:
    def __init__(self, cfg=None):
        self.cfg = cfg or config()
        self.client = httpx.AsyncClient(
            base_url=self.cfg["ha_url"], timeout=15,
            headers={"Authorization": f"Bearer {self.cfg['ha_token']}", "Content-Type": "application/json"})

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        await self.client.aclose()

    async def ping(self):
        r = await self.client.get("/api/")
        r.raise_for_status()
        return r.json()

    async def states(self):
        r = await self.client.get("/api/states")
        r.raise_for_status()
        return r.json()

    async def state(self, entity_id):
        r = await self.client.get(f"/api/states/{entity_id}")
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    async def set_state(self, entity_id, state, attributes):
        r = await self.client.post(f"/api/states/{entity_id}", json={"state": state, "attributes": attributes})
        r.raise_for_status()

    async def fire(self, event_type, data):
        r = await self.client.post(f"/api/events/{event_type}", json=data)
        r.raise_for_status()

    async def service(self, domain, service, data, response=False):
        url = f"/api/services/{domain}/{service}" + ("?return_response" if response else "")
        r = await self.client.post(url, json=data)
        r.raise_for_status()
        return r.json()


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


async def read_meters(ha):
    assets = db.q("SELECT id, name, meter_entity FROM assets WHERE meter_entity != ''")
    for a in assets:
        st = await ha.state(a["meter_entity"])
        val = _num(st["state"]) if st else None
        if val is None:
            continue
        last = m.current_meter(a["id"])
        if last is None or abs(last - val) > 1e-9:
            db.execute("INSERT INTO meter_readings(asset_id, value, source) VALUES(?,?, 'ha')", (a["id"], val))


def _wo_line(w):
    return {"ao": w["number"], "titel": w["title"], "objekt": w.get("asset_name"), "forfaller": w["due_date"],
            "prioritet": w["priority"]}


async def publish(ha, ov):
    attr = {"icon": "mdi:wrench-clock", "unit_of_measurement": "st", "state_class": "measurement"}
    url = config()["public_url"]
    await ha.set_state("sensor.underhall_forsenade", len(ov["overdue"]),
                       {**attr, "friendly_name": "Underhåll försenade", "icon": "mdi:alert-circle",
                        "arbetsordrar": [_wo_line(w) for w in ov["overdue"]], "url": url})
    await ha.set_state("sensor.underhall_kommande", len(ov["due_soon"]),
                       {**attr, "friendly_name": "Underhåll kommande 14 dagar",
                        "arbetsordrar": [_wo_line(w) for w in ov["due_soon"]], "url": url})
    await ha.set_state("sensor.underhall_oppna", ov["counts"]["open"],
                       {**attr, "friendly_name": "Underhåll öppna arbetsordrar", "url": url})
    await ha.set_state("sensor.underhall_felanmalningar", len(ov["faults"]),
                       {**attr, "friendly_name": "Underhåll öppna felanmälningar", "icon": "mdi:alert",
                        "arbetsordrar": [_wo_line(w) for w in ov["faults"]]})
    await ha.set_state("sensor.underhall_lagt_lager", len(ov["low_stock"]),
                       {**attr, "friendly_name": "Underhåll reservdelar under miniminivå", "icon": "mdi:package-variant",
                        "artiklar": [{"namn": p["name"], "antal": p["qty"], "min": p["min_qty"]} for p in ov["low_stock"]]})
    nxt = (ov["overdue"] + ov["upcoming"])[:1]
    if nxt:
        w = nxt[0]
        await ha.set_state("sensor.underhall_nasta", w["title"][:250],
                           {"friendly_name": "Underhåll nästa uppgift", "icon": "mdi:calendar-check",
                            "forfaller": w["due_date"], "objekt": w["asset_name"], "ao": w["number"]})
    else:
        await ha.set_state("sensor.underhall_nasta", "Inget planerat",
                           {"friendly_name": "Underhåll nästa uppgift", "icon": "mdi:calendar-check"})


def _todo_summary(w):
    return f"{w['number']} {w['title']}"[:255]


async def sync_todo(ha, entity):
    resp = await ha.service("todo", "get_items", {"entity_id": entity}, response=True)
    items = (resp.get("service_response") or {}).get(entity, {}).get("items", [])
    by_uid = {i.get("uid"): i for i in items}
    by_summary = {i.get("summary"): i for i in items}

    # 1. Avbockat i HA -> klarmarkera AO; borttaget i HA -> sluta spegla
    for w in db.q("SELECT * FROM workorders WHERE ha_todo_uid IS NOT NULL AND ha_todo_uid != 'avlankad' AND status IN ('ny','planerad','pagaende','vantar')"):
        item = by_uid.get(w["ha_todo_uid"])
        if item is None:
            db.execute("UPDATE workorders SET ha_todo_uid='avlankad' WHERE id=?", (w["id"],))
        elif item.get("status") == "completed":
            m.complete_wo(w["id"], {"completion_note": "Avbockad i Home Assistant"})
            await ha.service("todo", "remove_item", {"entity_id": entity, "item": w["ha_todo_uid"]})

    # 2. Klar/makulerad här -> ta bort i HA
    for w in db.q("SELECT * FROM workorders WHERE ha_todo_uid IS NOT NULL AND status IN ('klar','makulerad')"):
        if w["ha_todo_uid"] in by_uid:
            await ha.service("todo", "remove_item", {"entity_id": entity, "item": w["ha_todo_uid"]})
        db.execute("UPDATE workorders SET ha_todo_uid='avlankad' WHERE id=?", (w["id"],))

    # 3. Nya öppna AO -> lägg till i HA
    new = db.q("""SELECT w.*, a.name AS asset_name FROM workorders w LEFT JOIN assets a ON a.id=w.asset_id
                  WHERE w.ha_todo_uid IS NULL AND w.status IN ('ny','planerad','pagaende','vantar')""")
    if not new:
        return
    for w in new:
        summary = _todo_summary(w)
        if summary not in by_summary:
            data = {"entity_id": entity, "item": summary,
                    "description": f"{w['asset_name'] or ''}\n{w['description'] or ''}".strip()[:1000]}
            if w["due_date"]:
                data["due_date"] = w["due_date"]
            try:
                await ha.service("todo", "add_item", data)
            except httpx.HTTPStatusError:
                # Listan kanske inte stöder förfallodatum/beskrivning (t.ex. Inköpslista)
                await ha.service("todo", "add_item", {"entity_id": entity, "item": summary})
    resp = await ha.service("todo", "get_items", {"entity_id": entity}, response=True)
    items = (resp.get("service_response") or {}).get(entity, {}).get("items", [])
    by_summary = {i.get("summary"): i for i in items}
    for w in new:
        item = by_summary.get(_todo_summary(w))
        if item and item.get("uid"):
            db.execute("UPDATE workorders SET ha_todo_uid=? WHERE id=?", (item["uid"], w["id"]))


async def sync():
    """Ett helt synkpass. Körs periodiskt och vid knapptryck."""
    result = {"ha": False, "created": [], "error": None}
    cfg = config()
    try:
        if configured():
            async with HA(cfg) as ha:
                await read_meters(ha)
                result["created"] = m.generate_due()
                for w in result["created"]:
                    await ha.fire("underhall_ao_skapad", _wo_line(w))
                t = date.today().isoformat()
                for w in db.q("""SELECT w.*, a.name AS asset_name FROM workorders w LEFT JOIN assets a ON a.id=w.asset_id
                                 WHERE w.status IN ('ny','planerad','pagaende','vantar') AND w.due_date < ? AND w.notified_overdue=0""", (t,)):
                    await ha.fire("underhall_ao_forsenad", _wo_line(w))
                    db.execute("UPDATE workorders SET notified_overdue=1 WHERE id=?", (w["id"],))
                if cfg["ha_todo_entity"]:
                    await sync_todo(ha, cfg["ha_todo_entity"])
                await publish(ha, m.overview())
                result["ha"] = True
        else:
            result["created"] = m.generate_due()
        db.set_setting("last_sync", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        db.set_setting("last_sync_error", "")
    except Exception as e:  # noqa: BLE001
        result["error"] = f"{type(e).__name__}: {e}"
        db.set_setting("last_sync_error", result["error"])
        db.log(f"Synk mot Home Assistant misslyckades: {result['error']}", "error")
    return result


async def fire_completed(wo):
    if not configured():
        return
    try:
        async with HA() as ha:
            await ha.fire("underhall_ao_klar", _wo_line(wo))
    except Exception as e:  # noqa: BLE001
        db.log(f"Kunde inte skicka händelse till HA: {e}", "error")
