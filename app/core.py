"""Pylo — turni della Medicina D (10° piano Ala Lunga, Ospedale Maggiore): dati, calendario, regole, generatore, controlli e statistiche.

Turni di un giorno (come nel foglio del reparto):
- feriali: RESPO (R, solo chi lo fa e solo se avanza, lun-ven), Settore 1, Settore 2, Pomeriggio;
- prefestivi (sabato o vigilia di festivo): Settore 1, Settore 2, Pomeriggio prefestivo (una persona);
- festivi: Festivo giorno 12 h (Settore 1), oppure diviso in Festivo mattina + Festivo pomeriggio;
- notti: solo quelle che la griglia del gruppo guardie assegna al reparto (Punto 1, Punto 3, ospedale spoke).
Riposi (modificabili): notte feriale -> a casa il giorno dopo; notte prefestiva (sabato) -> a casa i due giorni
dopo (domenica e lunedì); notte festiva (domenica/festivi) -> a casa il giorno prima e il giorno dopo.
Valori che iniziano con "~" sono collaboratori esterni o altri reparti (es. "~DE TOMA", "~MeA").
"""
import copy
import re
import datetime as dt
import itertools
import json
import os
import random
import threading
import uuid

SLOT_LABEL = {"RESPO": "RESPO", "R1": "Settore 1", "R2": "Settore 2", "P": "Pomeriggio", "PP": "Pomeriggio prefestivo",
              "FG": "Festivo giorno (12 h)", "FM": "Festivo mattina", "FP": "Festivo pomeriggio",
              "N1": "Notte Punto 1", "N3": "Notte Punto 3"}
SLOT_SHORT = {"RESPO": "RE", "R1": "S1", "R2": "S2", "P": "P", "PP": "PP", "FG": "FG", "FM": "FM", "FP": "FP",
              "N1": "N", "N3": "N"}
SLOT_TIME = {"RESPO": "8-14", "R1": "8-14", "R2": "8-14", "P": "14-20", "PP": "14-20", "FG": "8-20", "FM": "8-14", "FP": "14-20",
             "N1": "20-8", "N3": "20-8"}
HOURS = {"RESPO": 6, "R1": 6, "R2": 6, "P": 6, "PP": 6, "FG": 12, "FM": 6, "FP": 6, "N1": 12, "N3": 12}
ORDER = ["RESPO", "R1", "R2", "P", "PP", "FG", "FM", "FP", "N1", "N3"]
NIGHTS = ("N1", "N3")
GRID_NIGHTS = NIGHTS
# attività: turni feriali di mattina (8-14, 6 h) oltre ai settori; l'elenco si modifica in Impostazioni
DEFAULT_ACTIVITIES = [{"id": "altre", "name": "Altre attività", "time": "8-14", "hours": 6},
                      {"id": "amb", "name": "Ambulatorio", "time": "8-14", "hours": 6},
                      {"id": "ds", "name": "Day service", "time": "8-14", "hours": 6},
                      {"id": "cons", "name": "Consulenza", "time": "8-14", "hours": 6}]
ACTIVITIES = [a["name"] for a in DEFAULT_ACTIVITIES]


def activity_hours(settings, name):
    for a in settings.get("activities") or DEFAULT_ACTIVITIES:
        if a.get("name", "").lower() == str(name or "").lower():
            return float(a.get("hours") or 6)
    return float(settings.get("activityHours") or 6)
DAY_FEST = ("FG", "FM", "FP")
TWELVE_H = set(NIGHTS) | {"FG"}
OPTIONAL = {"RESPO"}
# priorità quando manca personale (più alto = più importante da coprire)
PRIORITY = {"N1": 1500, "N3": 1500, "FG": 1400, "FM": 1300, "FP": 1300, "R1": 1000, "R2": 950, "P": 900, "PP": 900, "RESPO": 0}

WEEKDAYS = ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"]
MONTHS = ["Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", "Luglio", "Agosto",
          "Settembre", "Ottobre", "Novembre", "Dicembre"]

# gruppi usati nella tabella "turni esclusi per giorno della settimana"
SLOT_GROUPS = {"settori": ["R1", "R2", "RESPO"], "pomeriggio": ["P", "PP"], "notte": list(NIGHTS), "festivo": list(DAY_FEST)}
# turni extra orario in altri ospedali (es. Vergato, Loiano, Porretta): {"FV": {"type": "N"|"G", "place": "Vergato"}} in row["_extra"]
EXTRA_LABEL = {"N": "notte extra", "G": "giorno extra", "M": "mattina extra"}
# prestazione esterna: "ist" = esterna istituzionale (orario di servizio, conta nelle ore) | "alp" = Similalp (a gettone,
# fuori dall'orario di servizio: si tiene solo traccia). Turno: notte 20-8 o giorno 8-20 (12 ore), mattina 8-14 (6 ore).
EXTRA_HOURS = 12
EXTRA_TYPES = {"N": ("Notte", "20-8", 12), "G": ("Giorno", "8-20", 12), "M": ("Mattina", "8-14", 6)}
EXTRA_KIND_LABEL = {"ist": "Esterna", "alp": "Similalp"}


def extra_hours(e):
    """Durata del turno esterno: 12 ore notte/giorno, 6 ore mattina."""
    return EXTRA_TYPES.get((e or {}).get("type") or "N", EXTRA_TYPES["N"])[2]


def extra_kind(e):
    k = (e or {}).get("kind")
    if k in ("ist", "alp"):
        return k
    return "alp" if "ALP" in str((e or {}).get("place") or "").upper().replace(" ", "") else "ist"


def extra_service_hours(row, doc):
    """Ore di servizio di un turno esterno istituzionale di quel giorno (0 se non c'è o se è Similalp)."""
    e = (row.get("_extra") or {}).get(doc)
    return extra_hours(e) if e and extra_kind(e) == "ist" else 0

DEFAULT_RULES = {
    "noNotti": False, "noFestivi": False, "no12h": False, "noPomeriggi": False, "noReparto1": False, "noReparto2": False,
    "faRespo": False,
    "faEsterne": False,               # fa turni in altri ospedali (esterne istituzionali / Similalp): compare nella finestra ⊕
    "giorniEsclusi": [],              # giorni interi: 0 = lunedì ... 6 = domenica
    "esclusioniSettimanali": {},      # {"1": ["R1","R2","P",...]} turni esclusi in quel giorno della settimana
    "impegniFissi": {},               # {"1": "Ambulatorio"} solo promemoria visibile in tabella
    "maxNottiMese": None, "maxPomeriggiMese": None, "maxFestiviMese": None,
}
DEFAULT_REST = {   # [giorni a casa prima, giorni a casa dopo]
    "N_fer": [0, 1], "N_pre": [0, 2], "N_fest": [1, 1], "FG": [0, 0], "FHALF": [0, 0],
}
REST_LABEL = {"N_fer": "Notte feriale", "N_pre": "Notte prefestiva (sabato o vigilia)", "N_fest": "Notte festiva (domenica o festivo)",
              "FG": "Festivo giorno 12 h", "FHALF": "Festivo mezza giornata"}

PALETTE = ["#1e63c4", "#1f9447", "#9a6bd6", "#d9690a", "#d6478a", "#8a5a2e", "#1a9aa6", "#5b6b82"]
OLD_PALETTE = ["#0f8a5f", "#2f6fb5", "#b5562f", "#7a4fb5", "#b58a1f", "#2fa3a3", "#b52f6f", "#5f7a2f"]
# colori ben distinguibili, scelti dal reparto (niente giallo né rosso: si confondono con avvisi e scoperti)
DOC_COLORS = {"BALDINI": "#1e63c4", "ANSALONI": "#9a6bd6", "CENNI": "#d9690a", "ATTANASIO": "#d6478a",
              "VITALE": "#1f9447", "BAIGORRIA": "#8a5a2e"}


def _doc(initials, name, color, rules=None, exemptions=None, note=""):
    r = copy.deepcopy(DEFAULT_RULES)
    r.update(rules or {})
    return {"id": initials, "initials": initials, "name": name, "color": color, "active": True,
            "rules": r, "exemptions": exemptions or [], "note": note}


CENNI_RULES = {"esclusioniSettimanali": {"0": ["N1", "N3"], "1": ["R1", "R2", "RESPO", "P", "PP", "N1", "N3"]},
               "impegniFissi": {"1": "Ambulatorio"}}
CENNI_EX = [{"id": "amb", "label": "Ambulatorio il martedì pomeriggio", "detail": "Martedì niente settori né pomeriggio; niente notte il lunedì e il martedì."}]
MCA_RULES = {"noNotti": True, "no12h": True}
MCA_EX = [{"id": "over60", "label": "Esenzione over 60", "detail": "Niente notti e niente turni di 12 ore: i festivi solo a mezza giornata (mattina o pomeriggio)."}]


def default_data():
    return {
        "version": 7,
        "doctors": [
            _doc("LB", "Lorenzo Baldini", DOC_COLORS["BALDINI"], {"faRespo": True}, note="Responsabile: fa il RESPO le mattine feriali in cui non serve altrove."),
            _doc("FV", "Filippa Vitale", DOC_COLORS["VITALE"], {"faEsterne": True}, note="Può fare turni extra orario (notti e festivi) negli ospedali spoke: Vergato, Loiano, Porretta."),
            _doc("MCA", "Maria Chiara Ansaloni", DOC_COLORS["ANSALONI"], MCA_RULES, MCA_EX),
            _doc("AC", "Andrea Cenni", DOC_COLORS["CENNI"], CENNI_RULES, CENNI_EX),
            _doc("LA", "Laila Attanasio", DOC_COLORS["ATTANASIO"]),
        ],
        "assignments": {},      # "AAAA-MM-GG": {"R1": "LB", "N1": "~C8", "_locked": [...], "_note": "", "_att": {"AC": "Ambulatorio"}}
        "history": {},
        "historyFiles": [],
        "rullo": {},            # dal foglio RULLO: {categoria: {doc: [date]}}
        "grid": {},             # griglia guardie: {"AAAA-MM": {"set": true, "days": {"AAAA-MM-GG": ["N1"]}, "split": ["AAAA-MM-GG"]}}
        "absences": [],
        "desiderata": [],
        "settings": {
            "apiKey": "", "model": "claude-opus-5-5",
            "openaiKey": "", "openaiModel": "gpt-5.6-terra",
            "engine": "auto",
            "holidaysAsSunday": True, "patronDay": "10-04", "extraHolidays": [],
            "rest": copy.deepcopy(DEFAULT_REST),
            "historyWeight": 1.0, "reportoContinuity": 1.0, "continuityDays": 3, "respoPreference": 1.0,
            "minWeeklyHours": 38, "activityHours": 6, "generateFrom": "2027-01-01",
            "activities": copy.deepcopy(DEFAULT_ACTIVITIES),
            "wardName": "Medicina D · 10° piano Ala Lunga",
            "guideSeen": False,
        },
        "undo": [],
        "chat": {"messages": [], "display": []},
        "attachments": [],
    }


def migrate(d):
    base = default_data()
    for k, v in base.items():
        d.setdefault(k, copy.deepcopy(v))
    for k, v in base["settings"].items():
        d["settings"].setdefault(k, copy.deepcopy(v))
    for k, v in DEFAULT_REST.items():
        d["settings"]["rest"].setdefault(k, list(v))
    d["settings"].pop("sundayIncludesNight", None)
    for k in ("ollamaModel", "ollamaUrl", "ollamaAuto", "ollamaCtx"):      # Ollama tolto dalla 1.5.0
        d["settings"].pop(k, None)
    if d["settings"].get("engine") == "ollama":
        d["settings"]["engine"] = "auto"
    d.get("chat", {}).pop("ollama", None)
    if not d["settings"].get("activities"):
        d["settings"]["activities"] = copy.deepcopy(DEFAULT_ACTIVITIES)
    for doc in d["doctors"]:
        for k, v in DEFAULT_RULES.items():
            doc.setdefault("rules", {}).setdefault(k, copy.deepcopy(v))
        doc.setdefault("exemptions", [])
        doc.setdefault("note", "")
    if d.get("version", 1) < 2:
        by = {x["id"]: x for x in d["doctors"]}
        if "MCA" in by:
            by["MCA"]["rules"].update(MCA_RULES)
            by["MCA"]["rules"]["noFestivi"] = False
            by["MCA"]["exemptions"] = [e for e in by["MCA"]["exemptions"] if e.get("id") != "over60"] + MCA_EX
        if "AC" in by:
            by["AC"]["rules"].update(copy.deepcopy(CENNI_RULES))
            by["AC"]["exemptions"] += [e for e in CENNI_EX if e["id"] not in {x.get("id") for x in by["AC"]["exemptions"]}]
        if "LB" in by:
            by["LB"]["rules"]["faRespo"] = True
        # vecchio modello: F (festivo unico) -> FG, N -> N1, P del sabato -> PP; lo storico vecchio non serve più
        for store in ("assignments",):
            for iso, row in d[store].items():
                if "F" in row:
                    row["FG"] = row.pop("F")
                if "N" in row:
                    row["N1"] = row.pop("N")
                row["_locked"] = [{"F": "FG", "N": "N1"}.get(s, s) for s in row.get("_locked", [])]
        d["history"] = {}
        d["historyFiles"] = []
        d["version"] = 2
    if d.get("version", 1) < 3:
        for store in ("assignments", "history"):
            for iso, row in d[store].items():
                if row.get("NS"):
                    x = row.pop("NS")
                    if not is_ext(x):
                        row.setdefault("_extra", {})[x] = {"type": "N", "place": "spoke"}
                row.pop("NS", None)
                row["_locked"] = [k for k in row.get("_locked", []) if k != "NS"]
        for g in d["grid"].values():
            for k in list(g.get("days", {})):
                g["days"][k] = [s for s in g["days"][k] if s != "NS"]
                if not g["days"][k]:
                    del g["days"][k]
        for doc in d["doctors"]:
            for k, v in (doc["rules"].get("esclusioniSettimanali") or {}).items():
                doc["rules"]["esclusioniSettimanali"][k] = [s for s in v if s != "NS"]
        if d["settings"].get("reportoContinuity", 0) == 0:
            d["settings"]["reportoContinuity"] = 1.0
        d["version"] = 3
    if d.get("version", 1) < 4:
        # colori nuovi, più distinguibili: solo per chi ha ancora un colore predefinito (quelli scelti a mano restano)
        for doc in d["doctors"]:
            sur = (doc.get("name") or "").strip().split()[-1].upper() if doc.get("name") else ""
            if (doc.get("color") or "").lower() in OLD_PALETTE + [""]:
                doc["color"] = DOC_COLORS.get(sur) or PALETTE[d["doctors"].index(doc) % len(PALETTE)]
        d["version"] = 4
    if d.get("version", 1) < 5:
        # turni esterni: tipo di prestazione esplicito (istituzionale o Similalp), luogo senza «(simil ALP)»
        for store in ("assignments", "history"):
            for row in d.get(store, {}).values():
                for e in (row.get("_extra") or {}).values():
                    e["kind"] = extra_kind(e)
                    e["place"] = re.sub(r"\s*\(?\s*simil\s*-?\s*alp\s*\)?", "", str(e.get("place") or ""), flags=re.I).strip() or "altro ospedale"
        d["version"] = 5
    if d.get("version", 1) < 6:
        # chi fa turni in altri ospedali: chi ne ha già almeno uno
        has = {doc for store in ("assignments", "history") for row in d.get(store, {}).values() for doc in (row.get("_extra") or {})}
        for doc in d["doctors"]:
            if doc["id"] in has:
                doc["rules"]["faEsterne"] = True
        d["version"] = 6
    if d.get("version", 1) < 7:
        _fix_vitale_luglio_2026(d)                  # v6 la saltava se luglio era stato toccato o reimportato
        d["version"] = 7
    return d


# Vitale, luglio 2026: l'import aveva messo «notte Spoke» tutti i giorni dal 12 al 25. Turni veri (dati dal reparto):
# esterne istituzionali a Vergato + una guardia Similalp il 16. Rimessi anche dopo ogni importazione Excel.
VITALE_LUGLIO_2026 = {
    "2026-07-13": ("M", "ist"), "2026-07-14": ("G", "ist"), "2026-07-16": ("G", "alp"), "2026-07-17": ("N", "ist"),
    "2026-07-20": ("G", "ist"), "2026-07-21": ("M", "ist"), "2026-07-22": ("N", "ist"), "2026-07-24": ("M", "ist"),
    "2026-07-25": ("G", "ist"),
}


def _fix_vitale_luglio_2026(d):
    """Mette i turni veri della Vitale dal 12 al 25 luglio 2026 (dati a mano dal reparto), sia nei turni sia nello
    storico: toglie quello che c'era dei suoi turni esterni in quei giorni (es. «notte Spoke» dell'import Excel)."""
    fv = next((x["id"] for x in d["doctors"] if (x.get("name") or "").strip().upper().endswith("VITALE")), None)
    if not fv:
        return False
    days = [(dt.date(2026, 7, 12) + dt.timedelta(days=i)).isoformat() for i in range(14)]
    stores = [d.setdefault("assignments", {}), d.setdefault("history", {})]
    want = {k: {"type": t, "place": "Vergato", "kind": kd} for k, (t, kd) in VITALE_LUGLIO_2026.items()}
    if all((((stores[0].get(k) or {}).get("_extra") or {}).get(fv) == want.get(k)) for k in days) \
            and not any(fv in ((stores[1].get(k) or {}).get("_extra") or {}) for k in days):
        return False                                # già a posto
    for rows in stores:
        for k in days:
            row = rows.get(k)
            if row and row.get("_extra"):
                row["_extra"].pop(fv, None)
                if not row["_extra"]:
                    row.pop("_extra")
    for k, e in want.items():
        row = stores[0].setdefault(k, {})            # i turni prevalgono sullo storico (merged_map)
        row.setdefault("_extra", {})[fv] = dict(e)
        for rows in stores:
            r = rows.get(k) or {}
            for sl, x in list(r.items()):
                if not sl.startswith("_") and x == fv:
                    r[sl] = None
    return True


# ---------------------------------------------------------------- archivio

class Store:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.on_save = None             # archivio condiviso: avvisato a ogni salvataggio
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.fresh = not os.path.exists(path)     # primo avvio su questo computer (nessun dato salvato)
        self.data = self._load()

    def _load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    return migrate(json.load(f))
            except Exception:
                os.replace(self.path, self.path + ".rotto-" + dt.datetime.now().strftime("%Y%m%d%H%M%S"))
        return default_data()

    def save(self, quiet=False):
        with self.lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self.path)
        if self.on_save and not quiet:
            self.on_save()

    def snapshot(self, label):
        with self.lock:
            self.data["undo"].append({"label": label, "at": dt.datetime.now().isoformat(timespec="seconds"),
                                      "assignments": copy.deepcopy(self.data["assignments"]),
                                      "grid": copy.deepcopy(self.data["grid"])})
            self.data["undo"] = self.data["undo"][-25:]

    def undo(self):
        with self.lock:
            if not self.data["undo"]:
                return None
            s = self.data["undo"].pop()
            self.data["assignments"] = s["assignments"]
            if "grid" in s:
                self.data["grid"] = s["grid"]
            self.save()
            return s["label"]


def new_id():
    return uuid.uuid4().hex[:10]


def is_ext(v):
    return isinstance(v, str) and v.startswith("~")


# ---------------------------------------------------------------- calendario

def parse_date(s):
    if isinstance(s, dt.datetime):
        return s.date()
    if isinstance(s, dt.date):
        return s
    return dt.date.fromisoformat(str(s)[:10])


def daterange(a, b):
    a, b = parse_date(a), parse_date(b)
    while a <= b:
        yield a
        a += dt.timedelta(days=1)


def month_bounds(d):
    d = parse_date(d)
    first = d.replace(day=1)
    return first, (first.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)


def easter(y):
    a = y % 19; b = y // 100; c = y % 100; d = b // 4; e = b % 4; f = (b + 8) // 25; g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30; i = c // 4; k = c % 4; l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451; month = (h + l - 7 * m + 114) // 31; day = ((h + l - 7 * m + 114) % 31) + 1
    return dt.date(y, month, day)


def holidays(year, settings):
    names = {"01-01": "Capodanno", "01-06": "Epifania", "04-25": "Liberazione", "05-01": "Festa del lavoro",
             "06-02": "Festa della Repubblica", "08-15": "Ferragosto", "11-01": "Ognissanti",
             "12-08": "Immacolata", "12-25": "Natale", "12-26": "Santo Stefano"}
    out = {f"{year}-{md}": n for md, n in names.items()}
    pd = settings.get("patronDay")
    if pd:
        out[f"{year}-{pd}"] = "San Petronio"
    e = easter(year)
    out[e.isoformat()] = "Pasqua"
    out[(e + dt.timedelta(days=1)).isoformat()] = "Pasquetta"
    for x in settings.get("extraHolidays") or []:
        if str(x).startswith(str(year)):
            out[str(x)[:10]] = "Festivo"
    return out


_hol_cache = {}


def is_festivo(d, settings):
    d = parse_date(d)
    if d.weekday() == 6:
        return True
    if not settings.get("holidaysAsSunday", True):
        return False
    key = (d.year, json.dumps([settings.get("patronDay"), settings.get("extraHolidays")]))
    if key not in _hol_cache:
        _hol_cache[key] = holidays(d.year, settings)
    return d.isoformat() in _hol_cache[key]


def day_type(d, settings):
    d = parse_date(d)
    if is_festivo(d, settings):
        return "festivo"
    if is_festivo(d + dt.timedelta(days=1), settings):
        return "prefestivo"
    return "feriale"


def is_super(d, slot, settings):
    """Super-festivi del RULLO: 24 notte, 25 giorno e notte, 31 notte, 1 gennaio giorno, Pasqua giorno e notte."""
    d = parse_date(d)
    md = d.strftime("%m-%d")
    night = slot in NIGHTS
    if md == "12-24" or md == "12-31":
        return night
    if md == "12-25":
        return True
    if md == "01-01":
        return not night
    return d == easter(d.year)


def grid_month(data, d):
    return data.get("grid", {}).get(parse_date(d).isoformat()[:7])


MEA = "~MeA"


def mea_afternoon(d, data):
    """Pomeriggio coperto da Medicina A (segnato nella griglia del mese)."""
    g = grid_month(data, d) or {}
    return parse_date(d).isoformat() in (g.get("mea") or [])


def grid_slots(d, data):
    g = grid_month(data, d)
    if not g:
        return []
    return [s for s in GRID_NIGHTS if s in (g.get("days", {}).get(parse_date(d).isoformat()) or [])]


def day_slots(d, data):
    """Turni del giorno, in ordine di tabella."""
    d = parse_date(d)
    st = data["settings"]
    t = day_type(d, st)
    if t == "festivo":
        g = grid_month(data, d) or {}
        base = ["FM", "FP"] if d.isoformat() in (g.get("split") or []) else ["FG"]
    else:
        base = ["R1", "R2", "PP" if t == "prefestivo" else "P"]
        if d.weekday() < 5:
            base = ["RESPO"] + base
    return base + grid_slots(d, data)


def rest_key(slot, d, settings):
    if slot == "XN":
        return "N_fer"          # notte extra in altro ospedale: a casa solo il giorno dopo
    if slot in NIGHTS:
        t = day_type(d, settings)
        return {"festivo": "N_fest", "prefestivo": "N_pre"}.get(t, "N_fer")
    if slot in ("FG", "XG"):
        return "FG"
    if slot in ("FM", "FP"):
        return "FHALF"
    return None


def rest_of(slot, d, settings):
    k = rest_key(slot, d, settings)
    if not k:
        return (0, 0)
    v = (settings.get("rest") or DEFAULT_REST).get(k) or DEFAULT_REST[k]
    return (int(v[0] or 0), int(v[1] or 0))


def _row_slots(row):
    return [(s, x) for s, x in row.items() if not s.startswith("_") and x and not is_ext(x)]


def _row_busy(row):
    """Turni del reparto + turni extra in altri ospedali (come pseudo-turni XN / XG)."""
    return _row_slots(row) + [("X" + (e.get("type") or "N"), doc) for doc, e in (row.get("_extra") or {}).items()]


# ---------------------------------------------------------------- regole

class Rules:
    def __init__(self, data):
        self.data = data
        self.settings = data["settings"]
        self.doctors = [d for d in data["doctors"] if d.get("active", True)]
        self.by_id = {d["id"]: d for d in data["doctors"]}
        self.absent = {}
        for a in data["absences"]:
            for d in daterange(a["from"], a.get("to") or a["from"]):
                self.absent[(a["doc"], d.isoformat())] = a.get("type", "assenza")
        self.des = {}
        for w in data["desiderata"]:
            for d in daterange(w["from"], w.get("to") or w["from"]):
                self.des.setdefault(d.isoformat(), []).append(w)
        rest = self.settings.get("rest") or DEFAULT_REST
        self.max_before = max(int(v[0] or 0) for v in rest.values())
        self.max_after = max(int(v[1] or 0) for v in rest.values())

    def rules(self, doc):
        return self.by_id.get(doc, {}).get("rules", DEFAULT_RULES)

    def base_unavailable(self, doc, d):
        d = parse_date(d)
        iso = d.isoformat()
        if (doc, iso) in self.absent:
            return self.absent[(doc, iso)].capitalize()
        for w in self.des.get(iso, []):
            if w["doc"] == doc and w.get("hard") and w.get("kind") == "libero":
                return "Desiderata: giorno libero"
        if d.weekday() in (self.rules(doc).get("giorniEsclusi") or []):
            return f"Non lavora di {WEEKDAYS[d.weekday()].lower()}"
        return None

    def extra_on(self, doc, d, amap):
        e = ((amap.get(parse_date(d).isoformat()) or {}).get("_extra") or {}).get(doc)
        return f"Turno extra: {EXTRA_LABEL.get(e.get('type'), 'extra')} a {e.get('place') or 'altro ospedale'}" if e else None

    def rest_reason(self, doc, d, amap):
        """Riposo dovuto a una notte o a un festivo fatto prima, o a una notte festiva del giorno dopo."""
        d = parse_date(d)
        for k in range(1, self.max_after + 1):
            e = d - dt.timedelta(days=k)
            for s, x in _row_busy(amap.get(e.isoformat()) or {}):
                if x == doc and rest_of(s, e, self.settings)[1] >= k:
                    return f"A casa dopo {SLOT_LABEL.get(s, {'XN': 'la notte extra', 'XM': 'la mattina extra'}.get(s, 'il turno extra di 12 ore')).lower()} di {WEEKDAYS[e.weekday()].lower()} {e.day}"
        for k in range(1, self.max_before + 1):
            e = d + dt.timedelta(days=k)
            for s, x in _row_busy(amap.get(e.isoformat()) or {}):
                if x == doc and rest_of(s, e, self.settings)[0] >= k:
                    return f"A casa: {WEEKDAYS[e.weekday()].lower()} {e.day} c'è {SLOT_LABEL.get(s, {'XN': 'la notte extra', 'XM': 'la mattina extra'}.get(s, 'il turno extra di 12 ore')).lower()}"
        return None

    def unavailable(self, doc, d, amap):
        return self.base_unavailable(doc, d) or self.extra_on(doc, d, amap) or self.rest_reason(doc, d, amap)

    def can_ever(self, doc, slot):
        r = self.rules(doc)
        if slot in NIGHTS and (r.get("noNotti") or r.get("no12h")):
            return False
        if slot in DAY_FEST and r.get("noFestivi"):
            return False
        if slot == "FG" and r.get("no12h"):
            return False
        if slot in ("P", "PP") and r.get("noPomeriggi"):
            return False
        if slot == "RESPO" and not r.get("faRespo"):
            return False
        return True

    def slot_block(self, doc, slot, d, month_counts=None, amap=None):
        """Motivo per cui `doc` non può fare `slot` il giorno `d` (o None)."""
        r = self.rules(doc)
        d = parse_date(d)
        if slot in NIGHTS and r.get("noNotti"):
            return "Esente dalle notti"
        if slot in TWELVE_H and r.get("no12h"):
            return "Non fa turni di 12 ore"
        if slot in DAY_FEST and r.get("noFestivi"):
            return "Esente dai festivi"
        if slot in NIGHTS and r.get("noFestivi") and day_type(d, self.settings) == "festivo":
            return "Esente dai festivi"
        if slot in ("P", "PP") and r.get("noPomeriggi"):
            return "Esente dai pomeriggi"
        if slot == "R1" and r.get("noReparto1"):
            return "Non assegnabile al Settore 1"
        if slot == "R2" and r.get("noReparto2"):
            return "Non assegnabile al Settore 2"
        if slot == "RESPO" and not r.get("faRespo"):
            return "Non fa il RESPO"
        if slot in ((r.get("esclusioniSettimanali") or {}).get(str(d.weekday())) or []):
            imp = (r.get("impegniFissi") or {}).get(str(d.weekday()))
            return f"{imp} il {WEEKDAYS[d.weekday()].lower()}" if imp else f"Non fa {SLOT_LABEL[slot].lower()} di {WEEKDAYS[d.weekday()].lower()}"
        iso = d.isoformat()
        for w in self.des.get(iso, []):
            if w["doc"] == doc and w.get("hard") and w.get("kind") == "non_vorrei" and _slot_match(w.get("slot"), slot):
                return f"Desiderata: non vuole {SLOT_LABEL[slot].lower()}"
        if month_counts is not None:
            if slot in NIGHTS:
                lim, n = r.get("maxNottiMese"), sum(month_counts.get(s, 0) for s in NIGHTS)
            elif slot in ("P", "PP"):
                lim, n = r.get("maxPomeriggiMese"), month_counts.get("P", 0) + month_counts.get("PP", 0)
            elif slot in DAY_FEST:
                lim, n = r.get("maxFestiviMese"), sum(month_counts.get(s, 0) for s in DAY_FEST)
            else:
                lim, n = None, 0
            if lim not in (None, "") and n >= int(lim):
                return f"Raggiunto il massimo mensile ({lim})"
        if amap is not None:
            before, after = rest_of(slot, d, self.settings)
            for k in range(1, before + 1):
                e = d - dt.timedelta(days=k)
                if any(x == doc for _, x in _row_busy(amap.get(e.isoformat()) or {})):
                    return f"Ha lavorato {WEEKDAYS[e.weekday()].lower()} {e.day} (serve il riposo prima)"
                if self.base_unavailable(doc, e) is None and False:
                    pass
            for k in range(1, after + 1):
                e = d + dt.timedelta(days=k)
                if any(x == doc for _, x in _row_busy(amap.get(e.isoformat()) or {})):
                    return f"Lavora già {WEEKDAYS[e.weekday()].lower()} {e.day} (serve il riposo dopo)"
        return None

    def soft_score(self, doc, slot, d):
        s = 0
        for w in self.des.get(parse_date(d).isoformat(), []):
            if w["doc"] != doc or w.get("hard"):
                continue
            match = _slot_match(w.get("slot"), slot)
            if w["kind"] == "vorrei" and match:
                s -= 30
            elif w["kind"] == "non_vorrei" and match:
                s += 30
            elif w["kind"] == "libero":
                s += 45
        return s


def _slot_match(want, slot):
    if want in (None, "", "any"):
        return True
    if want == "N":
        return slot in NIGHTS
    if want == "F":
        return slot in DAY_FEST
    if want == "P":
        return slot in ("P", "PP")
    return want == slot


# ---------------------------------------------------------------- storico e rotazione

def category(slot, d, settings):
    """Categoria per l'equilibrio e per il RULLO."""
    if slot in NIGHTS:
        return "NFER" if day_type(d, settings) == "feriale" else "NPF"
    if slot in DAY_FEST:
        return "FEST"
    if slot == "PP":
        return "PP"
    return slot


def history_profile(data):
    wk, n_days = {}, 0
    settings = data["settings"]
    for iso, row in data.get("history", {}).items():
        try:
            d = parse_date(iso)
        except Exception:
            continue
        n_days += 1
        for s, doc in _row_slots(row):
            wk[(doc, d.weekday(), s)] = wk.get((doc, d.weekday(), s), 0) + 1
    last = {}   # (doc, categoria) -> ultima data (storico + rullo)
    for iso, row in data.get("history", {}).items():
        for s, doc in _row_slots(row):
            c = category(s, iso, settings)
            if iso > last.get((doc, c), ""):
                last[(doc, c)] = iso
    for cat, per in (data.get("rullo") or {}).items():
        for doc, dates in per.items():
            for x in dates:
                if x > last.get((doc, cat), ""):
                    last[(doc, cat)] = x
    return {"wk": wk, "days": n_days, "last": last}


# ---------------------------------------------------------------- generatore

CNT_KEYS = ["RESPO", "R1", "R2", "P", "PP", "FG", "FM", "FP", "N1", "N3", "NFER", "NPF", "FEST", "NIGHT", "H"]


def _empty_counts(docs):
    return {d["id"]: {**{k: 0 for k in CNT_KEYS}, "_m": {}, "_last": {}} for d in docs}     # niente dict | dict: sul NAS c'è Python 3.8


def _count_row(counts, row, d, settings):
    ym = d.isoformat()[:7]
    for s, doc in _row_slots(row):
        if doc not in counts:
            continue
        c = counts[doc]
        c[s] = c.get(s, 0) + 1
        cat = category(s, d, settings)
        if cat in ("NFER", "NPF", "FEST"):
            c[cat] += 1
        if s in NIGHTS:
            c["NIGHT"] += 1
        c["H"] += HOURS.get(s, 6)
        c["_last"][cat] = d.isoformat()
        mk = c["_m"].setdefault(ym, {})
        mk[s] = mk.get(s, 0) + 1


def _mc(counts, doc, d):
    return counts.get(doc, {}).get("_m", {}).get(parse_date(d).isoformat()[:7], {})


class Generator:
    def __init__(self, data, seed=None):
        self.data = data
        self.R = Rules(data)
        self.settings = data["settings"]
        self.rng = random.Random(seed)
        self.hist = history_profile(data)
        self.hw = float(self.settings.get("historyWeight") or 0)

    def _hist_bonus(self, doc, d, slot):
        if not self.hw or not self.hist["days"]:
            return 0
        weeks = max(1, self.hist["days"] / 7)
        return -8 * self.hw * min(1.0, self.hist["wk"].get((doc, d.weekday(), slot), 0) / weeks)

    def _recency(self, doc, cat, d, counts):
        """Rotazione come nel RULLO: chi l'ha fatto più di recente aspetta."""
        last = counts[doc]["_last"].get(cat) or self.hist["last"].get((doc, cat))
        if not last:
            return -6
        days = (parse_date(d) - parse_date(last)).days
        return max(0, 40 - days) * 0.5 - min(days, 120) * 0.05

    def _mean(self, counts, key, slot, d):
        el = [c for c in counts if self.R.can_ever(c, slot)]
        return sum(counts[c][key] for c in el) / max(1, len(el))

    def _pick_big(self, d, slot, cands, amap, counts, noise):
        """Notti e festivi: equilibrio, rotazione, riposi già coperti da assenze."""
        best, best_s = None, None
        cat = category(slot, d, self.settings)
        key = cat if cat in ("NFER", "NPF", "FEST") else slot
        m_key, m_tot = self._mean(counts, key, slot, d), self._mean(counts, "NIGHT", slot, d)
        before, after = rest_of(slot, d, self.settings)
        for x in cands:
            s = (counts[x][key] - m_key) * 14
            if slot in NIGHTS:
                s += (counts[x]["NIGHT"] - m_tot) * 6
            s += self._recency(x, cat, d, counts)
            # i giorni di riposo che cadono su assenze già previste non costano nulla
            free = sum(1 for k in range(1, after + 1) if (x, (d + dt.timedelta(days=k)).isoformat()) in self.R.absent)
            s -= 20 * free
            # se dopo il riposo i colleghi rimasti non bastano, meglio di no
            for k in range(1, after + 1):
                e = d + dt.timedelta(days=k)
                need = len([z for z in day_slots(e, self.data) if z not in OPTIONAL])
                avail = [y["id"] for y in self.R.doctors if y["id"] != x and not self.R.base_unavailable(y["id"], e)]
                if len(avail) < need:
                    s += 25
            s += self.R.soft_score(x, slot, d) + self._hist_bonus(x, d, slot)
            s += self.rng.random() * noise
            if best_s is None or s < best_s:
                best, best_s = x, s
        return best

    def _assign_small(self, d, need, pool, amap, counts, noise):
        """Settori e pomeriggio: la combinazione migliore."""
        best, best_s = None, None
        k = min(len(need), len(pool))
        prev = amap.get((d - dt.timedelta(days=1)).isoformat()) or {}
        has_respo = "RESPO" in day_slots(d, self.data)
        rp = float(self.settings.get("respoPreference") or 0)
        cont = float(self.settings.get("reportoContinuity") or 0)
        target = int(self.settings.get("continuityDays") or 3)
        # mattine precedenti (saltando festivi): quanti giorni di fila ognuno è già stato su quel settore
        runs = {}
        if cont:
            for sl in ("R1", "R2"):
                e, n, who = d, 0, None
                for _ in range(10):
                    e = e - dt.timedelta(days=1)
                    if day_type(e, self.settings) == "festivo":
                        continue
                    x = (amap.get(e.isoformat()) or {}).get(sl)
                    if who is None:
                        who = x
                    if not x or x != who:
                        break
                    n += 1
                if who:
                    runs[sl] = (who, n)
        hmean = sum(counts[c]["H"] for c in counts) / max(1, len(counts))
        for people in itertools.permutations(pool, k):
            for slots in (itertools.permutations(need, k) if k < len(need) else [tuple(need)]):
                s, ok = 0, True
                for x, sl in zip(people, slots):
                    if self.R.slot_block(x, sl, d, _mc(counts, x, d)):
                        ok = False
                        break
                    s += counts[x][sl] * 4 + self.R.soft_score(x, sl, d) + self._hist_bonus(x, d, sl)
                    if sl in ("P", "PP") and prev.get(sl) == x:
                        s += 6
                    if sl == "PP":
                        s += self._recency(x, "PP", d, counts)
                    if cont and sl in ("R1", "R2") and sl in runs:
                        who, n = runs[sl]
                        if who == x:
                            s += (-22 if n < target else 14) * cont   # blocchi di ~3 mattine sullo stesso settore
                        elif n < target and who in pool:
                            s += 8 * cont                            # non interrompere un blocco a metà
                    s += (counts[x]["H"] - hmean) * 0.15                 # chi ha meno ore lavora di più
                    if has_respo and rp and self.R.rules(x).get("faRespo"):
                        s += 7 * rp          # chi fa il RESPO resta preferibilmente libero per farlo
                    s += self.rng.random() * noise
                if not ok:
                    continue
                s += sum(PRIORITY.get(m, 1000) for m in need if m not in slots)
                if best_s is None or s < best_s:
                    best, best_s = dict(zip(slots, people)), s
        return best or {}

    def _reserve_for_tomorrow(self, d, amap, pool, working):
        """Se domani c'è una notte festiva (riposo il giorno prima), tiene libero oggi qualcuno che possa farla."""
        t = d + dt.timedelta(days=1)
        trow = amap.get(t.isoformat()) or {}
        need = [s for s in day_slots(t, self.data) if s in NIGHTS and not trow.get(s) and rest_of(s, t, self.settings)[0] >= 1]
        if not need:
            return None
        def ok_tomorrow(x):
            return (not self.R.base_unavailable(x, t) and all(not self.R.slot_block(x, s, t) for s in need[:1])
                    and not self.R.rest_reason(x, t, {k: v for k, v in amap.items() if k != t.isoformat()}))
        free_already = [x["id"] for x in self.R.doctors if x["id"] not in working and x["id"] not in pool and ok_tomorrow(x["id"])]
        if len(free_already) >= len(need):
            return None
        cands = [x for x in pool if ok_tomorrow(x)]
        return cands[: len(need) - len(free_already)] if cands else None

    def gen_day(self, d, amap, counts, noise=3.0):
        iso = d.isoformat()
        slots = day_slots(d, self.data)
        cur = amap.get(iso) or {}
        locked = [s for s in cur.get("_locked", []) if s in slots and cur.get(s)]
        row = {s: cur[s] for s in locked}
        for s in slots:                         # i collaboratori esterni restano sempre
            if is_ext(cur.get(s)):
                row[s] = cur[s]
                if s not in locked:
                    locked.append(s)
        for s in slots:                         # pomeriggi coperti da Medicina A (griglia)
            if s in ("P", "PP") and not row.get(s) and mea_afternoon(d, self.data):
                row[s] = MEA
                if s not in locked:
                    locked.append(s)
        for k in ("_note", "_att", "_extra", "_file", "_ok", "_ward"):
            if cur.get(k):
                row[k] = cur[k]
        if locked:
            row["_locked"] = locked
        used = {row[s] for s in row if not s.startswith("_") and not is_ext(row[s])}
        avail = [x["id"] for x in self.R.doctors if x["id"] not in used and not self.R.unavailable(x["id"], d, amap)]
        amap[iso] = row
        # 1) notti e festivi (12 h prima)
        big = [s for s in slots if s in NIGHTS or s in DAY_FEST]
        big.sort(key=lambda s: (s not in TWELVE_H, s))
        for s in big:
            if row.get(s):
                continue
            cands = [x for x in avail if x not in used and not self.R.slot_block(x, s, d, _mc(counts, x, d), amap)]
            pick = self._pick_big(d, s, cands, amap, counts, noise) if cands else None
            row[s] = pick
            if pick:
                used.add(pick)
        # 2) riserva per la notte festiva di domani
        pool = [x for x in avail if x not in used]
        small = [s for s in slots if s in ("R1", "R2", "P", "PP") and not row.get(s)]
        res = self._reserve_for_tomorrow(d, amap, pool, used)
        if res:
            pool = [x for x in pool if x not in res]
        # 3) settori e pomeriggio
        if small:
            got = self._assign_small(d, small, pool, amap, counts, noise)
            row.update(got)
            used |= set(got.values())
        # 4) RESPO a chi avanza
        if "RESPO" in slots and not row.get("RESPO"):
            free = [x for x in avail if x not in used and not (res and x in res) and not self.R.slot_block(x, "RESPO", d)]
            row["RESPO"] = free[0] if free else None
        for s in slots:
            row.setdefault(s, None)
        _count_row(counts, row, d, self.settings)

    def _cost(self, amap, start, end, counts):
        cost = 0
        for d in daterange(start, end):
            row = amap.get(d.isoformat()) or {}
            for s in day_slots(d, self.data):
                if not row.get(s):
                    cost += PRIORITY.get(s, 1000)
                elif not is_ext(row[s]):
                    cost += max(0, self.R.soft_score(row[s], s, d))
        for key, slot, w in (("NFER", "N1", 6), ("NPF", "N1", 8), ("FEST", "FG", 8), ("NIGHT", "N1", 6), ("PP", "PP", 4),
                             ("P", "P", 2), ("R1", "R1", 1.5), ("R2", "R2", 1.5)):
            vals = [counts[c][key] for c in counts if self.R.can_ever(c, slot) or (slot == "FG" and self.R.can_ever(c, "FM"))]
            if len(vals) > 1:
                m = sum(vals) / len(vals)
                cost += sum((v - m) ** 2 for v in vals) * w
        return cost

    def generate(self, start, end, restarts=40):
        start, end = parse_date(start), parse_date(end)
        base = self.data["assignments"]
        best, best_cost = None, None
        for i in range(restarts):
            amap = {k: dict(v) for k, v in base.items()}
            for d in daterange(start, end):           # tolgo i turni non bloccati del periodo
                row = amap.get(d.isoformat())
                if row:
                    keep = set(row.get("_locked", [])) | {s for s, v in row.items() if is_ext(v)}
                    amap[d.isoformat()] = {k: v for k, v in row.items() if k.startswith("_") or k in keep}
            counts = _empty_counts(self.R.doctors)
            for iso, row in sorted(amap.items()):
                if iso[:4] == str(start.year) and iso < start.isoformat():
                    _count_row(counts, row, parse_date(iso), self.settings)
            noise = 0.5 if i == 0 else 4.0
            for d in daterange(start, end):
                self.gen_day(d, amap, counts, noise)
            c = self._cost(amap, start, end, counts)
            if best_cost is None or c < best_cost:
                best, best_cost = amap, c
        return {k: v for k, v in best.items() if start <= parse_date(k) <= end}

    def generate_by_month(self, start, end, restarts=40):
        start, end = parse_date(start), parse_date(end)
        out = {}
        cur = start
        while cur <= end:
            last = min(end, month_bounds(cur)[1])
            part = self.generate(cur, last, restarts)
            self.data["assignments"].update(part)
            out.update(part)
            cur = last + dt.timedelta(days=1)
        return out


# ---------------------------------------------------------------- controlli

def validate(data, start, end):
    R = Rules(data)
    amap = data["assignments"]
    issues = []
    for d in daterange(start, end):
        iso = d.isoformat()
        row = amap.get(iso) or {}
        slots = day_slots(d, data)
        if not any(row.get(s) for s in slots if s not in OPTIONAL):
            continue
        seen = {}
        mcount = {}
        for s in slots:
            doc = row.get(s)
            if not doc:
                if s not in OPTIONAL:
                    issues.append({"date": iso, "slot": s, "level": "error", "msg": f"{SLOT_LABEL[s]} scoperto"})
                continue
            if is_ext(doc):
                continue
            agreed = s in (row.get("_ok") or [])
            if doc in seen:
                issues.append({"date": iso, "slot": s, "doc": doc, "level": "error",
                               "msg": f"{doc} ha due turni lo stesso giorno ({SLOT_LABEL[seen[doc]]} e {SLOT_LABEL[s]})"})
            seen[doc] = s
            why = None if agreed else R.unavailable(doc, d, amap)
            if why:
                issues.append({"date": iso, "slot": s, "doc": doc, "level": "error", "msg": f"{doc}: {why}"})
            if doc not in mcount:
                mcount[doc] = {}
                first = d.replace(day=1)
                for e in daterange(first, d - dt.timedelta(days=1)):
                    for s2, x in _row_slots(amap.get(e.isoformat()) or {}):
                        if x == doc:
                            mcount[doc][s2] = mcount[doc].get(s2, 0) + 1
            why = None if agreed else R.slot_block(doc, s, d, mcount[doc])
            mcount[doc][s] = mcount[doc].get(s, 0) + 1
            if why:
                issues.append({"date": iso, "slot": s, "doc": doc, "level": "error", "msg": f"{doc}: {why}"})
            if not agreed and R.soft_score(doc, s, d) > 0:
                issues.append({"date": iso, "slot": s, "doc": doc, "level": "warn", "msg": f"{doc}: contro un desiderata"})
        for doc_, act in (row.get("_att") or {}).items():
            sl = seen.get(doc_)
            if sl in ("R1", "R2", "RESPO", "FG", "FM") and sl not in (row.get("_ok") or []):
                issues.append({"date": iso, "slot": sl, "doc": doc_, "level": "warn", "msg": f"{doc_}: ha sia {SLOT_LABEL[sl]} sia l'attività «{act}» la mattina"})
        for doc_, e in (row.get("_extra") or {}).items():
            if doc_ in seen:
                issues.append({"date": iso, "slot": seen[doc_], "doc": doc_, "level": "error", "msg": f"{doc_}: ha anche un turno extra a {e.get('place') or 'altro ospedale'}"})
        for k in [k for k in row if not k.startswith("_") and k not in slots and row.get(k)]:
            issues.append({"date": iso, "slot": k, "level": "warn",
                           "msg": f"{SLOT_LABEL.get(k, k)} non previsto quel giorno" + (" (non è nella griglia guardie)" if k in NIGHTS else "")})
    issues += hours_issues(data, start, end)
    return issues


def fixed_activity(R, doc, d, row):
    """Attività del giorno: segnata nel foglio o impegno fisso settimanale (es. ambulatorio del martedì)."""
    if doc in (row.get("_att") or {}):
        return row["_att"][doc]
    d = parse_date(d)
    if day_type(d, R.settings) == "festivo" or (doc, d.isoformat()) in R.absent:
        return None
    return (R.rules(doc).get("impegniFissi") or {}).get(str(d.weekday()))


def hours_of(data, doc, start, end, R=None, amap=None):
    """Ore del reparto (turni + attività) e ore riconosciute per assenze, in un periodo."""
    R = R or Rules(data)
    amap = amap or data["assignments"]
    st = data["settings"]
    ah = float(st.get("activityHours") or 6)
    wk = float(st.get("minWeeklyHours") or 38)
    worked = credit = 0.0
    for d in daterange(start, end):
        row = amap.get(d.isoformat()) or {}
        worked += sum(HOURS.get(s, 6) for s, x in _row_slots(row) if x == doc)
        worked += extra_service_hours(row, doc)            # esterna istituzionale: orario di servizio
        act = (row.get("_att") or {}).get(doc) or (fixed_activity(R, doc, d, row) if _row_slots(row) else None)
        if act:
            worked += activity_hours(st, act)
        if (doc, d.isoformat()) in R.absent and day_type(d, st) != "festivo":
            credit += wk / 6
    return worked, credit


def first_seen(data):
    """Primo giorno in cui ogni medico compare (turni, storico, assenze): le ore si contano da lì."""
    out = {}
    for store in ("history", "assignments"):
        for iso, row in data.get(store, {}).items():
            for doc in {x for _, x in _row_slots(row)} | set((row.get("_att") or {}).keys()):
                if iso < out.get(doc, "9999"):
                    out[doc] = iso
    for a in data.get("absences", []):
        if a["from"] < out.get(a["doc"], "9999"):
            out[a["doc"]] = a["from"]
    return out


def hours_issues(data, start, end):
    """Media settimanale per medico, mese per mese (solo mesi pianificati)."""
    out = []
    R = Rules(data)
    wk = float(data["settings"].get("minWeeklyHours") or 38)
    if not wk:
        return out
    cur = parse_date(start).replace(day=1)
    gf = data["settings"].get("generateFrom")
    if gf:                                   # i mesi presi dal foglio sono chiusi: niente avvisi sulle ore
        cur = max(cur, parse_date(gf).replace(day=1))
    while cur <= parse_date(end):
        first, last = month_bounds(cur)
        planned = sum(1 for dd in daterange(first, last) if any(_row_slots(data["assignments"].get(dd.isoformat()) or {})))
        if planned >= 20:
            seen = first_seen(data)
            for doc in R.doctors:
                f0 = max(first, parse_date(seen.get(doc["id"], first.isoformat())))
                if f0 > last:
                    continue
                weeks = ((last - f0).days + 1) / 7
                w, c = hours_of(data, doc["id"], f0, last, R)
                avg = (w + c) / weeks
                if avg < wk - 0.05:
                    out.append({"date": first.isoformat(), "slot": "ORE", "doc": doc["id"], "level": "warn",
                                "msg": f"{doc['id']}: media {avg:.1f} h/settimana a {MONTHS[first.month - 1].lower()} (minimo {wk:g}): "
                                       f"mancano {max(1, round(wk * weeks - w - c))} h, assegnagli attività nei giorni in cui è «in più»"})
        cur = last + dt.timedelta(days=1)
    return out


def free_doctors(data, d, amap=None, R=None):
    """Chi avanza quel giorno: in servizio, senza turno, non a riposo, non assente, senza turno extra."""
    R = R or Rules(data)
    amap = amap or data["assignments"]
    if day_type(d, data["settings"]) == "festivo":
        return []
    row = amap.get(parse_date(d).isoformat()) or {}
    busy = {x for s, x in _row_slots(row) if s != "RESPO"}
    return [doc["id"] for doc in R.doctors if doc["id"] not in busy and not R.unavailable(doc["id"], d, amap)
            and not fixed_activity(R, doc["id"], d, row)]


# ---------------------------------------------------------------- statistiche

STAT_KEYS = ["ORE", "MEDIA", "NFER", "NPF", "FEST", "SG", "PP", "P", "R1", "R2", "RESPO", "ATT", "INPIU", "EXTRA", "EST", "ESTN", "ALP", "SAB", "RIP", "ASS", "TOT"]
STAT_LABEL = {"NFER": "Notti feriali", "NPF": "Notti festive e prefestive", "FEST": "Festivi giorno", "SG": "Super festivi",
              "PP": "Pomeriggi prefestivi", "P": "Pomeriggi feriali", "R1": "Settore 1", "R2": "Settore 2", "RESPO": "RESPO",
              "SAB": "Sabati lavorati", "RIP": "Giorni a casa per riposo", "ASS": "Giorni di assenza", "TOT": "Turni totali",
              "ORE": "Ore lavorate", "MEDIA": "Media ore/settimana", "ATT": "Attività (ambulatorio, altro)", "INPIU": "Giorni «in più»",
              "EXTRA": "Turni in altri ospedali", "EST": "Ore esterne istituzionali", "ESTN": "Turni esterni istituzionali", "ALP": "Turni Similalp"}


def merged_map(data):
    m = {k: v for k, v in data.get("history", {}).items()}
    m.update(data["assignments"])
    return m


def stats(data, year):
    amap = merged_map(data)
    R = Rules(data)
    st = data["settings"]
    docs = [d["id"] for d in data["doctors"]]
    res = {doc: [{k: 0 for k in STAT_KEYS} for _ in range(12)] for doc in docs}
    ext_places = {}                                          # medico -> {"Esterna Loiano": {turni, ore}, "Similalp Vergato": …}
    for d in daterange(dt.date(year, 1, 1), dt.date(year, 12, 31)):
        iso = d.isoformat()
        row = amap.get(iso) or {}
        m = d.month - 1
        for doc in docs:
            cell = res[doc][m]
            mine = [s for s, x in _row_slots(row) if x == doc]
            for s in mine:
                cat = category(s, d, st)
                if cat in ("NFER", "NPF", "FEST", "PP", "P", "R1", "R2", "RESPO"):
                    cell[cat] += 1
                if (s in NIGHTS or s in DAY_FEST) and is_super(d, s, st):
                    cell["SG"] += 1
                if s != "RESPO":
                    cell["TOT"] += 1
            if mine and d.weekday() == 5:
                cell["SAB"] += 1
            if not mine and doc not in (row.get("_extra") or {}) and R.rest_reason(doc, d, amap):
                cell["RIP"] += 1
            if (doc, iso) in R.absent:
                cell["ASS"] += 1
                if day_type(d, st) != "festivo":
                    cell["_cred"] = cell.get("_cred", 0) + float(st.get("minWeeklyHours") or 38) / 6
            cell["ORE"] += sum(HOURS.get(s, 6) for s in mine)
            planned = bool(_row_slots(row))
            act = (row.get("_att") or {}).get(doc) or (fixed_activity(R, doc, d, row) if planned else None)
            if act:
                cell["ATT"] += 1
                cell["ORE"] += activity_hours(st, act)
            e = (row.get("_extra") or {}).get(doc)
            if e:
                cell["EXTRA"] += 1
                place = (e.get("place") or "altro ospedale").strip()
                if extra_kind(e) == "ist":                    # orario di servizio: entra nelle ore e nella media
                    cell["EST"] += extra_hours(e)
                    cell["ESTN"] += 1
                    cell["ORE"] += extra_hours(e)
                    key = "Esterna " + place
                else:                                          # Similalp: solo traccia, fuori dall'orario di servizio
                    cell["ALP"] += 1
                    key = "Similalp " + place
                byplace = ext_places.setdefault(doc, {}).setdefault(key, {"turni": 0, "ore": 0})
                byplace["turni"] += 1
                byplace["ore"] += extra_hours(e)
            if planned and not mine and d.weekday() < 6 and doc in free_doctors(data, d, amap, R):
                cell["INPIU"] += 1
    seen = first_seen(data)
    for doc in docs:
        for i, cell in enumerate(res[doc]):
            first, last = month_bounds(dt.date(year, i + 1, 1))
            f0 = max(first, parse_date(seen.get(doc, first.isoformat())))
            cell["MEDIA"] = round((cell["ORE"] + cell.pop("_cred", 0)) / (((last - f0).days + 1) / 7), 1) if f0 <= last else 0
    totals = {doc: {k: sum(mm[k] for mm in res[doc]) for k in STAT_KEYS} for doc in docs}
    for doc in docs:
        act = [mm["MEDIA"] for mm in res[doc] if mm["ORE"] or mm["ASS"]]
        totals[doc]["MEDIA"] = round(sum(act) / len(act), 1) if act else 0
    years = sorted({int(k[:4]) for k in amap if k[:4].isdigit()})
    # rotazione come nel RULLO: ultima volta (fino a oggi compreso il futuro pianificato) per categoria
    rot = {}
    for iso, row in amap.items():
        for s, doc in _row_slots(row):
            for cat in {category(s, iso, st)} | ({"SG"} if (s in NIGHTS or s in DAY_FEST) and is_super(iso, s, st) else set()):
                if cat not in ("NFER", "NPF", "FEST", "PP", "SG"):
                    continue
                e = rot.setdefault(cat, {}).setdefault(doc, {"dates": set()})
                e["dates"].add(iso)
    for cat, per in (data.get("rullo") or {}).items():
        for doc, dates in per.items():
            rot.setdefault(cat, {}).setdefault(doc, {"dates": set()})["dates"].update(dates)
    today = dt.date.today().isoformat()
    rotation = {}
    for cat, per in rot.items():
        for doc, e in per.items():
            ds = sorted(e["dates"])
            past = [x for x in ds if x <= today]
            rotation.setdefault(cat, {})[doc] = {"last": past[-1] if past else None, "next": next((x for x in ds if x > today), None),
                                                 "total": len(ds), "year": sum(1 for x in ds if x[:4] == str(year))}
    return {"year": year, "months": res, "totals": totals, "years": years, "keys": STAT_KEYS, "labels": STAT_LABEL, "rotation": rotation,
            "external": ext_places}
