"""Underhållslogik: förfallodatum, generering av arbetsordrar, klarmarkering."""
import calendar
import json
from datetime import date, datetime, timedelta

from . import db

UNIT_LABEL = {"day": "dag", "week": "vecka", "month": "månad", "year": "år"}


def today():
    return date.today()


def parse_date(s):
    if not s:
        return None
    if isinstance(s, date):
        return s
    return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()


def add_interval(d, value, unit):
    value = int(value or 0)
    if unit == "day":
        return d + timedelta(days=value)
    if unit == "week":
        return d + timedelta(weeks=value)
    months = value * (12 if unit == "year" else 1)
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def apply_season(d, season):
    """Flytta datumet till första tillåtna månad om planen bara får göras vissa månader."""
    months = sorted({int(x) for x in str(season or "").replace(" ", "").split(",") if x.strip().isdigit()})
    months = [m for m in months if 1 <= m <= 12]
    if not months or d.month in months:
        return d
    for add in range(1, 13):
        y, m = d.year + (d.month - 1 + add) // 12, (d.month - 1 + add) % 12 + 1
        if m in months:
            return date(y, m, 1)
    return d


def current_meter(asset_id):
    r = db.q1("SELECT value, ts FROM meter_readings WHERE asset_id=? ORDER BY ts DESC, id DESC LIMIT 1", (asset_id,))
    return r["value"] if r else None


def recompute_plan(plan_id):
    p = db.q1("SELECT * FROM plans WHERE id=?", (plan_id,))
    if not p:
        return
    next_due, next_meter = None, None
    if p["trigger_type"] == "meter":
        base = p["last_meter"]
        if base is None:
            base = current_meter(p["asset_id"])
        if base is not None and p["meter_interval"]:
            next_meter = float(base) + float(p["meter_interval"])
    else:
        last = parse_date(p["last_done"])
        if last:
            nd = add_interval(last, p["interval_value"], p["interval_unit"])
        else:
            nd = parse_date(p["start_date"]) or today()
        next_due = apply_season(nd, p["season_months"]).isoformat()
    db.execute("UPDATE plans SET next_due=?, next_meter=? WHERE id=?", (next_due, next_meter, plan_id))


def next_wo_number():
    year = today().year
    r = db.q1("SELECT number FROM workorders WHERE number LIKE ? ORDER BY id DESC LIMIT 1", (f"AO-{year}-%",))
    n = int(r["number"].split("-")[-1]) + 1 if r else 1
    return f"AO-{year}-{n:04d}"


def checklist_json(text):
    items = [line.strip().lstrip("-*• ").strip() for line in (text or "").splitlines()]
    return json.dumps([{"text": t, "done": False} for t in items if t], ensure_ascii=False)


def create_wo(data):
    number = next_wo_number()
    wo_id = db.execute(
        """INSERT INTO workorders(number, asset_id, plan_id, type, title, description, priority, status,
           due_date, planned_date, source, reported_by, assigned_to, checklist)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (number, data.get("asset_id"), data.get("plan_id"), data.get("type", "AU"), data["title"],
         data.get("description", ""), int(data.get("priority") or 2), data.get("status", "ny"),
         data.get("due_date"), data.get("planned_date"), data.get("source", "manuell"),
         data.get("reported_by", ""), data.get("assigned_to", ""),
         data.get("checklist") if isinstance(data.get("checklist"), str) and data.get("checklist", "").startswith("[")
         else checklist_json(data.get("checklist", ""))))
    db.log(f"{number} skapad: {data['title']}")
    return get_wo(wo_id)


def get_wo(wo_id):
    return db.q1("""SELECT w.*, a.name AS asset_name, a.code AS asset_code, a.location AS asset_location
                    FROM workorders w LEFT JOIN assets a ON a.id=w.asset_id WHERE w.id=?""", (wo_id,))


OPEN_STATUSES = ("ny", "planerad", "pagaende", "vantar")


def generate_due():
    """Skapa arbetsordrar för planer som förfaller inom ledtiden och saknar öppen AO."""
    created = []
    t = today()
    plans = db.q("""SELECT p.*, a.name AS asset_name FROM plans p JOIN assets a ON a.id=p.asset_id
                    WHERE p.active=1 AND NOT EXISTS (
                      SELECT 1 FROM workorders w WHERE w.plan_id=p.id AND w.status IN ('ny','planerad','pagaende','vantar'))""")
    for p in plans:
        if p["trigger_type"] == "meter":
            cur = current_meter(p["asset_id"])
            if cur is None:
                continue
            if p["last_meter"] is None:
                # Första avläsningen blir utgångsläge: nästa tillfälle = nu + intervall
                db.execute("UPDATE plans SET last_meter=? WHERE id=?", (cur, p["id"]))
                recompute_plan(p["id"])
                continue
            if p["next_meter"] is None:
                recompute_plan(p["id"])
                p = db.q1("SELECT p.*, a.name AS asset_name FROM plans p JOIN assets a ON a.id=p.asset_id WHERE p.id=?", (p["id"],))
            if p["next_meter"] is None:
                continue
            lead = float(p["meter_interval"] or 0) * 0.05
            if cur < p["next_meter"] - lead:
                continue
            due = t.isoformat() if cur >= p["next_meter"] else (t + timedelta(days=p["lead_days"] or 7)).isoformat()
        else:
            if not p["next_due"]:
                recompute_plan(p["id"])
                p = db.q1("SELECT p.*, a.name AS asset_name FROM plans p JOIN assets a ON a.id=p.asset_id WHERE p.id=?", (p["id"],))
            nd = parse_date(p["next_due"])
            if nd - timedelta(days=int(p["lead_days"] or 0)) > t:
                continue
            due = nd.isoformat()
        desc = p["instructions"] or ""
        if p["performer"] and p["performer"] != "Själv":
            desc = (desc + f"\n\nUtförs av: {p['performer']}").strip()
        wo = create_wo({
            "asset_id": p["asset_id"], "plan_id": p["id"], "type": "FU", "title": p["title"],
            "description": desc, "priority": p["priority"], "due_date": due, "source": "plan",
            "checklist": p["checklist"],
        })
        created.append(wo)
    return created


def complete_wo(wo_id, data):
    wo = get_wo(wo_id)
    if not wo:
        raise KeyError("AO saknas")
    done_date = data.get("completed") or today().isoformat()
    meter = data.get("meter_reading")
    if meter in ("", None) and wo["asset_id"]:
        meter = current_meter(wo["asset_id"])
    with db.tx() as c:
        c.execute("""UPDATE workorders SET status='klar', completed=?, time_minutes=?, cost=?, completion_note=?,
                     meter_reading=?, checklist=COALESCE(?, checklist) WHERE id=?""",
                  (done_date, data.get("time_minutes") or None, data.get("cost") or None,
                   data.get("completion_note", ""), meter,
                   json.dumps(data["checklist"], ensure_ascii=False) if isinstance(data.get("checklist"), list) else None,
                   wo_id))
        for used in data.get("parts", []) or []:
            if not used.get("part_id") or not used.get("qty"):
                continue
            c.execute("INSERT INTO wo_parts(wo_id, part_id, qty) VALUES(?,?,?)", (wo_id, used["part_id"], used["qty"]))
            c.execute("UPDATE parts SET qty = qty - ? WHERE id=?", (used["qty"], used["part_id"]))
        if wo["plan_id"]:
            c.execute("UPDATE plans SET last_done=?, last_meter=COALESCE(?, last_meter) WHERE id=?",
                      (done_date[:10], meter, wo["plan_id"]))
    if wo["plan_id"]:
        recompute_plan(wo["plan_id"])
    db.log(f"{wo['number']} klarmarkerad")
    return get_wo(wo_id)


def overview():
    t = today().isoformat()
    soon = (today() + timedelta(days=14)).isoformat()
    base = """SELECT w.id, w.number, w.title, w.due_date, w.priority, w.status, w.type, a.name AS asset_name
              FROM workorders w LEFT JOIN assets a ON a.id=w.asset_id
              WHERE w.status IN ('ny','planerad','pagaende','vantar')"""
    overdue = db.q(base + " AND w.due_date < ? ORDER BY w.due_date", (t,))
    upcoming = db.q(base + " AND (w.due_date IS NULL OR w.due_date >= ?) ORDER BY w.due_date IS NULL, w.due_date", (t,))
    faults = db.q(base + " AND w.type='AU' ORDER BY w.priority, w.created")
    low = db.q("SELECT * FROM parts WHERE qty <= min_qty AND min_qty > 0 ORDER BY name")
    next_plans = db.q("""SELECT p.id, p.title, p.next_due, p.trigger_type, p.next_meter, a.name AS asset_name, a.meter_unit
                         FROM plans p JOIN assets a ON a.id=p.asset_id WHERE p.active=1 AND p.next_due IS NOT NULL
                         AND NOT EXISTS (SELECT 1 FROM workorders w WHERE w.plan_id=p.id AND w.status IN ('ny','planerad','pagaende','vantar'))
                         ORDER BY p.next_due LIMIT 10""")
    year = today().year
    stats = db.q1("""SELECT COUNT(*) AS done, COALESCE(SUM(time_minutes),0) AS minutes, COALESCE(SUM(cost),0) AS cost
                     FROM workorders WHERE status='klar' AND substr(completed,1,4)=?""", (str(year),))
    return {
        "overdue": overdue, "upcoming": upcoming, "due_soon": [w for w in upcoming if w["due_date"] and w["due_date"] <= soon],
        "faults": faults, "low_stock": low, "next_plans": next_plans, "year_stats": stats,
        "counts": {
            "assets": db.q1("SELECT COUNT(*) n FROM assets")["n"],
            "plans": db.q1("SELECT COUNT(*) n FROM plans WHERE active=1")["n"],
            "open": len(overdue) + len(upcoming),
        },
    }
