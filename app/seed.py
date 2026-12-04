"""Förifyllda mallar (villa, lägenhet). Väljs vid första start eller läses in automatiskt (SEED_TEMPLATE)."""
from datetime import timedelta

from . import db, maintenance as m

# (kod, namn, kategori, plats, föräldrakod, extra)
ASSETS = [
    ("HUS", "Villan", "Byggnad", "", None, {}),
    ("HUS.TAK", "Tak, takavvattning och skorsten", "Byggnad", "Utvändigt", "HUS", {}),
    ("HUS.FAS", "Fasad och sockel", "Byggnad", "Utvändigt", "HUS", {}),
    ("HUS.FON", "Fönster och ytterdörrar", "Byggnad", "", "HUS", {}),
    ("HUS.VVS", "Vatten och avlopp", "Installation", "", "HUS", {}),
    ("HUS.VVB", "Varmvattenberedare", "Installation", "Teknikutrymme", "HUS.VVS", {}),
    ("HUS.VENT", "Ventilation", "Installation", "", "HUS", {}),
    ("HUS.VARME", "Uppvärmning / värmepump", "Installation", "", "HUS", {"meter_unit": "h"}),
    ("HUS.EL", "El och elcentral", "Installation", "", "HUS", {}),
    ("HUS.BRAND", "Brandskydd", "Säkerhet", "", "HUS", {}),
    ("VIT", "Vitvaror", "Vitvaror", "", None, {}),
    ("VIT.KYL", "Kylskåp", "Vitvaror", "Kök", "VIT", {}),
    ("VIT.FRYS", "Frysskåp", "Vitvaror", "Kök", "VIT", {}),
    ("VIT.DISK", "Diskmaskin", "Vitvaror", "Kök", "VIT", {}),
    ("VIT.TVATT", "Tvättmaskin", "Vitvaror", "Tvättstuga", "VIT", {}),
    ("VIT.FLAKT", "Spis och köksfläkt", "Vitvaror", "Kök", "VIT", {}),
    ("UTE", "Tomt och utemiljö", "Trädgård", "Utvändigt", None, {}),
    ("UTE.TRALL", "Altan / trall", "Trädgård", "Utvändigt", "UTE", {}),
    ("UTE.DRAN", "Dränering och dagvatten", "Trädgård", "Utvändigt", "UTE", {}),
    ("UTE.KLIP", "Gräsklippare", "Maskin", "Förråd", "UTE", {"meter_unit": "h"}),
    ("TEK", "Teknik", "Teknik", "", None, {}),
    ("TEK.NAT", "Router och nätverk", "Teknik", "", "TEK", {}),
    ("TEK.DATA", "Datorer och säkerhetskopior", "Teknik", "", "TEK", {}),
]

# (objektkod, titel, intervall, enhet, säsong, ledtid, minuter, prio, utförare, checklista, instruktion, trigger, mätarintervall)
PLANS = [
    ("HUS.TAK", "Rensa hängrännor och stuprör", 6, "month", "4,5,10,11", 21, 90, 2, "Själv",
     "Rensa löv och skräp ur hängrännor\nSpola stuprör och kontrollera utkastare\nKontrollera rännkrokar och skarvar",
     "Använd stege med stegstopp. Gör det efter lövfällning på hösten och efter vintern.", "time", None),
    ("HUS.TAK", "Okulär besiktning av tak", 1, "year", "4,5", 21, 45, 2, "Själv",
     "Trasiga eller förskjutna pannor/plåtar\nPlåtdetaljer och genomföringar\nMossa och påväxt\nSnörasskydd och takstege fastsatta\nKontrollera vinden efter fukt",
     "Gör från marken med kikare om taket är brant.", "time", None),
    ("HUS.TAK", "Sotning / brandskyddskontroll (ta bort om eldstad saknas)", 1, "year", "", 30, 0, 2, "Sotare",
     "", "Kommunen kallar normalt till sotning. Notera datum här.", "time", None),
    ("HUS.FAS", "Kontrollera fasad, sockel och målning", 1, "year", "5,6", 21, 60, 3, "Själv",
     "Flagnande färg och sprickor\nRöta i nedre panelbrädor\nSockel: sprickor och fukt\nVäxtlighet mot fasad",
     "", "time", None),
    ("HUS.FAS", "Måla om fasad", 10, "year", "6,7,8", 120, 0, 2, "Hantverkare",
     "", "Ange när fasaden senast målades under Senast utförd. Planera i god tid och begär offerter (ROT-avdrag).", "time", None),
    ("HUS.FON", "Kontrollera tätningslister, smörj lås och gångjärn", 1, "year", "9,10", 21, 60, 2, "Själv",
     "Tätningslister på fönster och dörrar\nSmörj gångjärn och beslag\nSmörj cylinderlås med låsspray\nKontrollera fönsterkitt och droppbleck",
     "Inför vintern ger hela listor lägre värmekostnad.", "time", None),
    ("HUS.FON", "Fönsterputs", 6, "month", "4,5,9,10", 14, 120, 3, "Själv", "", "", "time", None),
    ("HUS.VVS", "Rensa golvbrunnar och vattenlås", 6, "month", "", 14, 45, 2, "Själv",
     "Golvbrunn badrum\nGolvbrunn tvättstuga\nVattenlås handfat och dusch\nKontrollera klämring och tätskikt runt brunn",
     "", "time", None),
    ("HUS.VVS", "Motionera avstängningsventiler och leta läckor", 1, "year", "", 14, 30, 2, "Själv",
     "Huvudkran\nVentiler under diskbänk och handfat\nToalettens avstängning\nTitta efter fukt under diskbänk och diskmaskin",
     "Vrid fram och tillbaka så de inte kärvar fast.", "time", None),
    ("HUS.VVS", "Stäng av utekranar inför vintern", 1, "year", "10,11", 14, 15, 1, "Själv",
     "Stäng inre avstängning\nÖppna utekranen och töm\nKoppla bort slangar", "", "time", None),
    ("HUS.VVB", "Kontrollera säkerhetsventil på varmvattenberedare", 1, "year", "", 14, 15, 2, "Själv",
     "Vrid på säkerhetsventilen tills vatten rinner ut\nKontrollera att det slutar droppa efteråt",
     "", "time", None),
    ("HUS.VENT", "Rengör ventilationsdon och byt filter", 6, "month", "", 14, 45, 2, "Själv",
     "Rengör frånluftsdon i kök, bad och tvättstuga\nByt/rengör filter i aggregat eller tilluftsdon\nKontrollera att friskluftsventiler är öppna",
     "", "time", None),
    ("HUS.VARME", "Service av värmepump", 1, "year", "8,9", 30, 0, 2, "Hantverkare",
     "", "Anteckna gärna servicefirma och avtal under objektet.", "time", None),
    ("HUS.VARME", "Rengör filter och utedel på värmepump", 3, "month", "", 7, 30, 2, "Själv",
     "Rengör inomhusfilter\nTa bort löv/snö kring utedelen\nKontrollera att avfrostningsvatten rinner undan", "", "time", None),
    ("HUS.EL", "Testa jordfelsbrytare", 6, "month", "", 7, 10, 1, "Själv",
     "Tryck på testknappen på varje jordfelsbrytare\nÅterställ och kontrollera att allt fått ström igen",
     "", "time", None),
    ("HUS.BRAND", "Testa brandvarnare", 3, "month", "", 7, 15, 1, "Själv", "Testa varje brandvarnare med testknappen", "", "time", None),
    ("HUS.BRAND", "Byt batterier i brandvarnare och kontrollera släckutrustning", 1, "year", "12", 14, 30, 1, "Själv",
     "Byt batterier i alla brandvarnare\nKontrollera manometer på brandsläckare\nKontrollera att brandfilten sitter åtkomligt",
     "1 december är Brandvarnarens dag.", "time", None),
    ("VIT.KYL", "Rengör kylskåp och kontrollera dörrtätning", 6, "month", "", 7, 30, 3, "Själv",
     "Torka ur hyllor och lådor\nRengör dörrtätning\nDammsug kondensor/ventilationsgaller\nKontrollera att temperaturen är +4 °C", "", "time", None),
    ("VIT.FRYS", "Rengör frysskåp och kontrollera dörrtätning", 1, "year", "", 7, 30, 3, "Själv",
     "Rengör dörrtätning\nDammsug ventilationsgaller\nKontrollera att temperaturen är −18 °C", "", "time", None),
    ("VIT.DISK", "Rengör diskmaskinens filter", 1, "month", "", 3, 10, 3, "Själv",
     "Ta ur och skölj grovfilter och finfilter\nKontrollera spolarmarnas hål\nTorka luckans tätning", "", "time", None),
    ("VIT.DISK", "Maskinrengöring och avkalkning diskmaskin", 6, "month", "", 7, 10, 3, "Själv", "", "", "time", None),
    ("VIT.TVATT", "Rengör tvättmaskinens pumpfilter och fack", 3, "month", "", 7, 20, 3, "Själv",
     "Töm och rengör pumpfiltret\nRengör tvättmedelsfacket\nTorka gummibälgen\nKör maskinrengöring 90 °C", "", "time", None),
    ("VIT.FLAKT", "Rengör fettfilter i köksfläkten", 3, "month", "", 7, 15, 3, "Själv",
     "Diska fettfilter i diskmaskin eller varmt vatten\nByt kolfilter om fläkten har sådant", "", "time", None),
    ("UTE.TRALL", "Tvätta och olja trallen", 1, "year", "5,6", 30, 240, 3, "Själv",
     "Tvätta med trallrengöring\nLåt torka 2–3 dygn\nOlja i torrt väder", "", "time", None),
    ("UTE.DRAN", "Kontrollera dagvattenbrunnar och marklutning", 1, "year", "4,5", 21, 45, 2, "Själv",
     "Öppna och rensa dagvatten-/spygattbrunnar\nKontrollera att marken lutar från huset\nTitta efter fukt på källar-/sockelväggar", "", "time", None),
    ("UTE.KLIP", "Service gräsklippare", 1, "year", "3,4", 21, 60, 3, "Själv",
     "Slipa eller byt kniv\nRengör kåpa\nByt olja/tändstift (bensin) eller kontrollera batteri", "", "time", None),
    ("TEK.NAT", "Uppdatera routerns programvara", 1, "year", "", 14, 30, 3, "Själv",
     "Logga in på routern och sök efter uppdateringar\nKontrollera att gästnätet är separat\nStarta om routern", "", "time", None),
    ("TEK.DATA", "Kontrollera säkerhetskopior av bilder och dokument", 3, "month", "", 7, 20, 2, "Själv",
     "Kontrollera att backupen har körts\nÖppna en slumpvis vald fil från backupen\nSpara en säkerhetskopia av Underhåll (Inställningar)", "", "time", None),
    ("TEK.DATA", "Rensa damm ur datorer", 1, "year", "", 14, 20, 3, "Själv", "", "", "time", None),
]

PARTS = [
    # Antal 0 = fyll i vad du har hemma. Miniminivå 0 = ingen köpvarning.
    ("Ventilationsfilter", "HUS.VENT", 0, 0, "st"),
    ("Batteri 9V till brandvarnare", "HUS.BRAND", 0, 0, "st"),
    ("Låsspray", "HUS.FON", 0, 0, "st"),
    ("Avkalkningsmedel diskmaskin", "VIT.DISK", 0, 0, "st"),
    ("Kolfilter köksfläkt", "VIT.FLAKT", 0, 0, "st"),
    ("Trallolja", "UTE.TRALL", 0, 0, "liter"),
]

# ---------- Lägenhet / bostadsrätt ----------
ASSETS_LGH = [
    ("LGH", "Lägenheten", "Bostad", "", None, {}),
    ("LGH.VENT", "Ventilation", "Installation", "", "LGH", {}),
    ("LGH.VVS", "Vatten och avlopp", "Installation", "Badrum och kök", "LGH", {}),
    ("LGH.EL", "El och proppskåp", "Installation", "Hall", "LGH", {}),
    ("LGH.BRAND", "Brandskydd", "Säkerhet", "", "LGH", {}),
    ("LGH.FON", "Fönster och dörrar", "Byggnad", "", "LGH", {}),
    ("LGH.BALK", "Balkong", "Byggnad", "", "LGH", {}),
    ("VIT", "Vitvaror", "Vitvaror", "", None, {}),
    ("VIT.KYL", "Kyl och frys", "Vitvaror", "Kök", "VIT", {}),
    ("VIT.DISK", "Diskmaskin", "Vitvaror", "Kök", "VIT", {}),
    ("VIT.TVATT", "Tvättmaskin", "Vitvaror", "Badrum", "VIT", {}),
    ("VIT.FLAKT", "Spis och köksfläkt", "Vitvaror", "Kök", "VIT", {}),
]
PLANS_LGH = [
    ("LGH.VENT", "Rengör ventilationsdon och friskluftsventiler", 6, "month", "", 14, 30, 2, "Själv",
     "Rengör frånluftsdon i kök och badrum\nKontrollera att friskluftsventiler är öppna och rena", "", "time", None),
    ("LGH.VVS", "Rensa golvbrunn och vattenlås", 6, "month", "", 14, 30, 2, "Själv",
     "Golvbrunn i badrummet\nVattenlås under handfat och diskbänk\nKontrollera fogar och tätskikt runt brunnen", "", "time", None),
    ("LGH.VVS", "Leta läckor och motionera avstängningsventiler", 1, "year", "", 14, 20, 2, "Själv",
     "Titta efter fukt under diskbänk och diskmaskin\nVrid avstängningsventilerna fram och tillbaka\nKontrollera att toaletten inte står och rinner", "", "time", None),
    ("LGH.EL", "Testa jordfelsbrytare", 6, "month", "", 7, 10, 1, "Själv",
     "Tryck på testknappen\nÅterställ och kontrollera att allt fått ström igen", "", "time", None),
    ("LGH.BRAND", "Testa brandvarnare", 3, "month", "", 7, 10, 1, "Själv", "Testa varje brandvarnare med testknappen", "", "time", None),
    ("LGH.BRAND", "Byt batterier i brandvarnare och kontrollera släckutrustning", 1, "year", "12", 14, 20, 1, "Själv",
     "Byt batterier\nKontrollera brandsläckarens manometer\nKontrollera att brandfilten sitter åtkomligt",
     "1 december är Brandvarnarens dag.", "time", None),
    ("LGH.FON", "Kontrollera tätningslister och smörj beslag", 1, "year", "9,10", 21, 30, 3, "Själv",
     "Tätningslister på fönster och ytterdörr\nSmörj gångjärn och fönsterbeslag", "", "time", None),
    ("LGH.FON", "Fönsterputs", 6, "month", "4,5,9,10", 14, 90, 3, "Själv", "", "", "time", None),
    ("LGH.BALK", "Rensa balkongens avlopp och golv", 1, "year", "4,5", 14, 30, 3, "Själv",
     "Rensa avloppet/spygatten från löv\nKontrollera räcke och infästningar", "", "time", None),
    ("VIT.KYL", "Rengör kyl och frys och kontrollera dörrtätning", 6, "month", "", 7, 30, 3, "Själv",
     "Torka ur hyllor och lådor\nRengör dörrtätningar\nDammsug ventilationsgallret\nKyl +4 °C, frys −18 °C", "", "time", None),
    ("VIT.DISK", "Rengör diskmaskinens filter", 1, "month", "", 3, 10, 3, "Själv",
     "Ta ur och skölj filtren\nKontrollera spolarmarnas hål", "", "time", None),
    ("VIT.TVATT", "Rengör tvättmaskinens pumpfilter och fack", 3, "month", "", 7, 20, 3, "Själv",
     "Töm och rengör pumpfiltret\nRengör tvättmedelsfacket\nKör maskinrengöring 90 °C", "", "time", None),
    ("VIT.FLAKT", "Rengör fettfilter i köksfläkten", 3, "month", "", 7, 15, 3, "Själv",
     "Diska fettfiltret\nByt kolfilter om fläkten har sådant", "", "time", None),
]
PARTS_LGH = [
    ("Batteri 9V till brandvarnare", "LGH.BRAND", 0, 0, "st"),
    ("Kolfilter köksfläkt", "VIT.FLAKT", 0, 0, "st"),
    ("Avkalkningsmedel diskmaskin", "VIT.DISK", 0, 0, "st"),
]

TEMPLATES = {
    "villa": ("Villa", ASSETS, PLANS, PARTS),
    "lagenhet": ("Lägenhet", ASSETS_LGH, PLANS_LGH, PARTS_LGH),
}

INTERVAL_DAYS = {"day": 1, "week": 7, "month": 30, "year": 365}


def is_empty():
    return db.q1("SELECT COUNT(*) n FROM assets")["n"] == 0


def load_villa_template():
    load_template("villa")


def load_template(key):
    label, assets, plans, parts = TEMPLATES[key]
    ids = {}
    for code, name, cat, loc, parent, extra in assets:
        ids[code] = db.execute(
            """INSERT INTO assets(code, name, category, location, parent_id, manufacturer, model, meter_unit)
               VALUES(?,?,?,?,?,?,?,?)""",
            (code, name, cat, loc, ids.get(parent), extra.get("manufacturer", ""), extra.get("model", ""),
             extra.get("meter_unit", "")))
    t = m.today()
    for i, (code, title, iv, unit, season, lead, mins, prio, perf, check, instr, trig, miv) in enumerate(plans):
        start = None
        if trig == "time":
            if unit == "year" and iv >= 5:
                # Långa intervall: ange senast utförd i planen, annars ligger den om tre år
                start = m.add_interval(t, 3, "year").isoformat()
            elif season:
                # Säsongsplaner: närmaste tillåtna månad (kan vara nu)
                start = t.isoformat()
            else:
                # Sprid ut första tillfället så att inte allt förfaller samtidigt
                span = min(INTERVAL_DAYS[unit] * iv, 120)
                start = (t + timedelta(days=7 + (i * 11) % max(span, 1))).isoformat()
        pid = db.execute(
            """INSERT INTO plans(asset_id, title, instructions, checklist, trigger_type, interval_value, interval_unit,
               season_months, meter_interval, lead_days, est_minutes, priority, performer, start_date)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (ids[code], title, instr, check, trig, iv, unit, season, miv, lead, mins, prio, perf, start))
        m.recompute_plan(pid)
    for name, code, qty, min_qty, unit in parts:
        pid = db.execute("INSERT INTO parts(name, qty, min_qty, unit) VALUES(?,?,?,?)", (name, qty, min_qty, unit))
        db.execute("INSERT INTO asset_parts(asset_id, part_id) VALUES(?,?)", (ids[code], pid))
    db.set_setting("setup_done", "1")
    db.log(f"Mallen {label} inläst")
