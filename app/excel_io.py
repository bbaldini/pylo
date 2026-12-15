"""Excel: esportazione dei turni e lettura dei fogli del reparto (anche anni passati)."""
import csv
import datetime as dt
import io
import re
import unicodedata

import core

try:
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
except ImportError:  # pragma: no cover
    openpyxl = None

GREEN = "00A363"
GREEN_DARK = "00704A"
GREEN_SOFT = "E6F5EE"
FEST_FILL = "D6EFE2"
NIGHT_FILL = "DBE9FA"
EXT_FONT = "7D8F86"
POST = {"N1": "P1", "N3": "P3"}


def _light(hexcolor, amount=0.78):
    h = hexcolor.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    r, g, b = (int(c + (255 - c) * amount) for c in (r, g, b))
    return f"{r:02X}{g:02X}{b:02X}"


def _dark(hexcolor, k=0.72):
    h = hexcolor.lstrip("#")
    return "".join(f"{int(int(h[i:i + 2], 16) * k):02X}" for i in (0, 2, 4))


def _doc_color(colors, value):
    """Colore del medico nominato per primo nella cella (es. «BALDINI», «PARENTI/ANSALONI», «CENNI L104»)."""
    if not value or not isinstance(value, str):
        return None
    for tok in re.split(r"[/,\s]+", value.upper()):
        if tok in colors:
            return colors[tok]
    return None


def _who(v):
    return v[1:] if core.is_ext(v) else (v or "")


# ---------------------------------------------------------------- esportazione (formato del foglio del reparto)

WD_SHEET = ["Lun", "Mar", "Mer", "Giov", "Ven", "Sab", "Dom"]
HEADS = ["", "", "R", "SETTORE 1", "SETTORE 2", "POMERIGGIO ", "Altro 1", "Altro 2", "AMBULATORIO", "Punto 1", "Punto 3",
         "Vergato/Loiano/Porretta", "Guardia 1", "Guardia 2", "Guardia 3", "Assenze 1", "Assenze 2", "Corsi/Congressi"]


def surname(data, v):
    """Cognome in maiuscolo; esterni e altri reparti come scritti."""
    if not v:
        return ""
    if core.is_ext(v):
        return v[1:]
    d = next((x for x in data["doctors"] if x["id"] == v), None)
    return d["name"].split()[-1].upper() if d else str(v)


def export_year(data, year, path):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    thin = Side(style="thin", color="999999")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    bold = Font(bold=True)
    center = Alignment(horizontal="center", vertical="center")
    grey = PatternFill("solid", fgColor="D9D9D9")
    settings = data["settings"]
    amap = data["assignments"]
    R = core.Rules(data)
    ward = (settings.get("wardName") or "Medicina D 10° piano Ala Lunga").replace(" · ", " ")
    S = lambda v: surname(data, v)
    colors = {surname(data, d["id"]): d.get("color") for d in data["doctors"] if d.get("color")}
    for m in range(1, 13):
        first, last = core.month_bounds(dt.date(year, m, 1))
        ws = wb.create_sheet(f"{core.MONTHS[m - 1]} {year}")
        top = [f"{core.MONTHS[m - 1]} {year}", "", ward] + [""] * (len(HEADS) - 3)
        top[9], top[12], top[15] = "Notte", "Guardie", "Assenze"
        ws.append(top)
        ws.append(HEADS)
        for r in (1, 2):
            for c in ws[r]:
                c.font = bold
                c.alignment = center
        ws.merge_cells(start_row=1, start_column=3, end_row=1, end_column=9)
        for d in core.daterange(first, last):
            iso = d.isoformat()
            row = amap.get(iso) or {}
            fest = core.day_type(d, settings) == "festivo"
            line = [d, WD_SHEET[d.weekday()]] + [""] * (len(HEADS) - 2)
            line[2] = S(row.get("RESPO"))
            if fest:
                if row.get("FM") or row.get("FP"):
                    line[3] = "/".join(x for x in (S(row.get("FM")), S(row.get("FP"))) if x)
                else:
                    line[3] = S(row.get("FG"))
            else:
                line[3], line[4] = S(row.get("R1")), S(row.get("R2"))
                line[5] = S(row.get("P") or row.get("PP"))
            # attività: ambulatorio nella sua colonna, le altre in Altro 1 / Altro 2
            altro, amb = [], []
            planned = bool(core._row_slots(row))
            for doc in R.doctors:
                act = core.fixed_activity(R, doc["id"], d, row) if (planned or doc["id"] in (row.get("_att") or {})) else None
                if not act:
                    continue
                (amb if "AMBUL" in act.upper() and "INTERN" not in act.upper() else altro).append(
                    S(doc["id"]) + ("" if act.lower() in ("altre attività", "altro", "ambulatorio") or act.lower().startswith("altr") else f" {act}"))
            line[6] = altro[0] if altro else ""
            line[7] = ", ".join(altro[1:])
            line[8] = ", ".join(amb)
            # notti: nostre col cognome, degli altri reparti col codice
            ward_codes = row.get("_ward") or {}
            for col, sl in ((9, "N1"), (10, "N3")):
                line[col] = S(row.get(sl)) if row.get(sl) else ward_codes.get(sl, "")
            line[11] = ", ".join(f"{S(k)} {({'N': 'n', 'M': 'm'}).get(e.get('type'), 'g')} {e.get('place') or ''}".strip()
                                 + (" (simil ALP)" if core.extra_kind(e) == "alp" else "") for k, e in (row.get("_extra") or {}).items())
            # guardie: chi fa la notte quel giorno e chi è a casa per la guardia
            guard = [x for s, x in core._row_busy(row) if s in core.NIGHTS or s == "XN"]
            for doc in R.doctors:
                if doc["id"] not in guard and not any(x == doc["id"] for _, x in core._row_busy(row)) and R.rest_reason(doc["id"], d, amap):
                    guard.append(doc["id"])
            for i, g in enumerate(guard[:3]):
                line[12 + i] = S(g)
            # assenze e corsi
            ass, corsi = [], []
            for a in data["absences"]:
                if a["from"] <= iso <= (a.get("to") or a["from"]):
                    t = (a.get("type") or "").lower()
                    if "corso" in t or "congress" in t or "formaz" in t:
                        corsi.append(S(a["doc"]))
                    else:
                        ass.append(S(a["doc"]) + (" L104" if "104" in t else ""))
            line[15] = ass[0] if ass else ""
            line[16] = ", ".join(ass[1:])
            line[17] = ", ".join(corsi)
            ws.append(line)
            r = ws.max_row
            ws.cell(r, 1).number_format = "DD/MM/YYYY"
            for c in range(1, len(HEADS) + 1):
                cl = ws.cell(r, c)
                cl.border = border
                if c >= 3:
                    cl.alignment = center
                col = _doc_color(colors, cl.value) if c >= 3 else None
                if col:                                    # colore del medico, come in Pylo
                    cl.fill = PatternFill("solid", fgColor=_light(col))
                    cl.font = Font(color=_dark(col), bold=True)
                elif fest:
                    cl.fill = grey
        for i, w in enumerate([11, 6, 12, 18, 14, 14, 14, 12, 14, 12, 12, 22, 11, 11, 11, 15, 15, 16], 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = "C3"

    # --- RULLO: rotazione per categoria, come nel foglio del reparto
    ws = wb.create_sheet("RULLO")
    rot = {}
    for cat, per in (data.get("rullo") or {}).items():
        for doc, dates in per.items():
            rot.setdefault(cat, {}).setdefault(doc, set()).update(dates)
    for iso, row in core.merged_map(data).items():
        for s_, doc in core._row_slots(row):
            cat = core.category(s_, iso, settings)
            if cat in ("FEST", "NPF", "NFER", "PP"):
                rot.setdefault(cat, {}).setdefault(doc, set()).add(iso)
            if (s_ in core.NIGHTS or s_ in core.DAY_FEST) and core.is_super(iso, s_, settings):
                rot.setdefault("SG", {}).setdefault(doc, set()).add(iso)
    for cat, title in (("FEST", "FESTIVI GIORNO"), ("NPF", "FESTIVI e PREFESTIVI NOTTE"), ("NFER", "NOTTI FERIALI"), ("PP", "PREFESTIVI pom"), ("SG", "SUPER-G")):
        ws.append([title])
        ws.cell(ws.max_row, 1).font = bold
        for doc in data["doctors"]:
            dates = sorted(rot.get(cat, {}).get(doc["id"], []))
            if not dates and not doc.get("active", True):
                continue
            ws.append([doc["name"].split()[-1].capitalize()] + [dt.date.fromisoformat(x) for x in dates])
            for c in range(2, len(dates) + 2):
                ws.cell(ws.max_row, c).number_format = "DD/MM/YYYY"
    ws.column_dimensions["A"].width = 14
    for i in range(2, 60):
        ws.column_dimensions[get_column_letter(i)].width = 11
    wb.save(path)
    return path


# ---------------------------------------------------------------- lettura
def _norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9 ]", "", s).strip()


def doctor_aliases(data):
    al = {}
    for d in data["doctors"]:
        parts = _norm(d["name"]).split()
        cands = {_norm(d["initials"]), _norm(d["name"]), d["initials"].upper()}
        if parts:
            cands.add(parts[-1])                         # cognome
            cands.add(" ".join(parts[1:]))
            cands.add("DR " + parts[-1]); cands.add("DOTT " + parts[-1]); cands.add("DOTTSSA " + parts[-1])
            cands.add("".join(p[0] for p in parts))
            cands.add(parts[0][0] + " " + parts[-1]); cands.add(parts[-1] + " " + parts[0][0])
        for c in cands:
            if c:
                al[c.replace(" ", "")] = d["id"]
                al[c] = d["id"]
    # nome di battesimo da solo, se nessun altro medico ce l'ha
    firsts = {}
    for d in data["doctors"]:
        p = _norm(d["name"]).split()
        if p:
            firsts.setdefault(p[0], []).append(d["id"])
    for f, ids in firsts.items():
        if len(ids) == 1 and f not in al and len(f) > 2:
            al[f] = ids[0]
    return al


def match_doctors(value, aliases):
    if value is None:
        return []
    s = _norm(value)
    if not s:
        return []
    if s in aliases or s.replace(" ", "") in aliases:
        return [aliases.get(s) or aliases[s.replace(" ", "")]]
    out = []
    for tok in re.split(r"[ ,;/+\-]+", str(value)):
        t = _norm(tok)
        if t and t in aliases and aliases[t] not in out:
            out.append(aliases[t])
    return out


SLOT_WORDS = [
    (r"NOTT|^N$|GUARDIA ?NOTT", "N"),
    (r"POMER|^POM|^P$", "P"),
    (r"(REP|REPARTO|R)\s*(1|I|A)\b|^R1$|REPARTO ?1|MEDICINA ?A ?1", "R1"),
    (r"(REP|REPARTO|R)\s*(2|II|B)\b|^R2$|REPARTO ?2", "R2"),
    (r"FEST|DOMEN|^F$|^D$|^G$|GUARDIA", "F"),
    (r"MATT|^M$|REPARTO|^REP", "R?"),
]


def slot_of(label):
    s = _norm(label)
    if not s:
        return None
    for rx, slot in SLOT_WORDS:
        if re.search(rx, s):
            return slot
    return None


WEEKDAY_WORDS = {_norm(w)[:3] for w in core.WEEKDAYS}
MONTH_WORDS = {_norm(m)[:3]: i + 1 for i, m in enumerate(core.MONTHS)}


def _as_date(v, ctx_year=None, ctx_month=None):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, str):
        s = v.strip()
        m = re.match(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})", s)
        if m:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            y += 2000 if y < 100 else 0
            try:
                return dt.date(y, mo, d)
            except ValueError:
                return None
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
        if m:
            try:
                return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                return None
        m = re.match(r"^(?:[A-Za-zì]+\.?\s+)?(\d{1,2})$", s)
        if m and ctx_year and ctx_month:
            try:
                return dt.date(ctx_year, ctx_month, int(m.group(1)))
            except ValueError:
                return None
    if isinstance(v, (int, float)) and ctx_year and ctx_month and 1 <= int(v) <= 31 and float(v).is_integer():
        try:
            return dt.date(ctx_year, ctx_month, int(v))
        except ValueError:
            return None
    return None


def read_grids(name, raw):
    """Restituisce [(nome_foglio, righe)]: ogni riga è una lista di valori."""
    low = name.lower()
    if raw[:2] == b"PK":                      # xlsx/xlsm, qualunque sia l'estensione
        low = "file.xlsx"
    elif raw[:4] == b"\xd0\xcf\x11\xe0":       # vecchio .xls
        low = "file.xls"
    if low.endswith(".csv") or low.endswith(".txt"):
        text = raw.decode("utf-8-sig", errors="replace")
        dialect = csv.Sniffer().sniff(text[:4000], delimiters=";,\t") if text.strip() else csv.excel
        return [(name, [r for r in csv.reader(io.StringIO(text), dialect)])]
    if low.endswith(".xls"):
        try:
            import xlrd
        except ImportError:
            raise ValueError("Il formato .xls vecchio non è supportato: salvalo come .xlsx da Excel e riprova.")
        book = xlrd.open_workbook(file_contents=raw)
        out = []
        for sh in book.sheets():
            rows = []
            for r in range(sh.nrows):
                vals = []
                for c in range(sh.ncols):
                    cell = sh.cell(r, c)
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        vals.append(xlrd.xldate.xldate_as_datetime(cell.value, book.datemode))
                    else:
                        vals.append(cell.value)
                rows.append(vals)
            out.append((sh.name, rows))
        return out
    wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True, read_only=True)
    out = []
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        out.append((ws.title, rows))
    return out


def grids_to_text(grids, max_rows=400, max_cols=45):
    parts = []
    for title, rows in grids:
        parts.append(f"### Foglio: {title}")
        for r in rows[:max_rows]:
            vals = ["" if v is None else (v.strftime("%d/%m/%Y") if isinstance(v, (dt.date, dt.datetime)) else str(v)) for v in r[:max_cols]]
            while vals and vals[-1] == "":
                vals.pop()
            if vals:
                parts.append("\t".join(vals))
    return "\n".join(parts)


def _context(title, rows, fallback_year):
    """Anno e mese dal nome del foglio o dalle prime righe (es. 'Gennaio 2025')."""
    year, month = None, None
    texts = [title] + [str(v) for r in rows[:6] for v in r if isinstance(v, str)]
    for t in texts:
        n = _norm(t)
        y = re.search(r"(20\d\d)", n)
        if y and not year:
            year = int(y.group(1))
        for w in n.split():
            if w[:3] in MONTH_WORDS and not month:
                month = MONTH_WORDS[w[:3]]
    return year or fallback_year, month




# ---------------------------------------------------------------- foglio del reparto (formato del papà)

WARD_CODE = re.compile(r"^(?:[A-H]\d{0,2}|GERIATRIA|ECOGRAFIA|MEA|MEB|MEC|MED|MEE|MEDICINA [A-H]|GERI|ECO)(?:\s+EX\s+.*)?$")
ACTIVITY_COLS = ("AMBULATORIO", "DAY SERVICE", "ALTRA", "ALTRE", "ALTRO", "SIMILALP", "AMBULATORIO INTERNISTICO")


def _col_kind(h):
    s = _norm(h)
    if not s:
        return None
    if s == "R" or s == "RESPO" or s.startswith("RESP"):
        return "RESPO"
    if s.startswith("SETTORE 1") or s in ("SETTORE1", "S1", "REPARTO 1"):
        return "R1"
    if s.startswith("SETTORE 2") or s in ("SETTORE2", "S2", "REPARTO 2"):
        return "R2"
    if s.startswith("POMERIGG"):
        return "P"
    if s.startswith("PUNTO 1") or s == "PUNTO1":
        return "N1"
    if s.startswith("PUNTO 3") or s == "PUNTO3":
        return "N3"
    if any(w in s for w in ("VERGATO", "LOIANO", "PORRETTA", "SPOKE")):
        return "NS"
    if s.startswith("ASSENZ"):
        return "ABS"
    if s.startswith("CORSI") or s.startswith("CONGRESS"):
        return "CORSO"
    if s.startswith("GUARDIA") or s in ("NOTTE", "FESTIVO"):
        return "SKIP"           # giorni bloccati da notte/festivo: si ricalcolano dalle regole
    if any(s.startswith(a) for a in ACTIVITY_COLS):
        return "ATT:" + str(h).strip().split("(")[0].strip().capitalize()
    return None


def _find_header(rows):
    for i, r in enumerate(rows[:12]):
        kinds = [_col_kind(v) if isinstance(v, str) else None for v in r]
        if "R1" in kinds and ("P" in kinds or "R2" in kinds):
            return i, kinds
    return None, None


def _ward_value(v, aliases):
    """('doc', id) | ('ext', nome) | ('ward', codice) | ('ours', codice D) | (None, None)."""
    if v is None:
        return None, None
    s = str(v).strip()
    if not s:
        return None, None
    n = _norm(s.replace("*", ""))
    first = n.split(" EX ")[0].strip()
    docs = match_doctors(s.replace("*", ""), aliases)
    if docs:
        return "doc", docs[0]
    if re.match(r"^D\d{0,2}$", first):
        return "ours", first
    if WARD_CODE.match(n) or WARD_CODE.match(first):
        return "ward", s
    name = re.split(r"\s*[\(\[]|\s+(?:N|G|P)\s+|\s+L?104", s.replace("*", ""))[0].strip().upper()
    name = re.sub(r"\s*(MEA|MEB|MEC|MED|MEE)$", "", name).strip() or name
    return "ext", name


def _parse_ward_sheet(title, rows, data, year, aliases, report):
    hi, kinds = _find_header(rows)
    if hi is None:
        return None
    settings = data["settings"]
    out, absences, grid, att_n = {}, [], {}, 0
    # nomi nelle colonne "Guardia" (giorni bloccati da una notte del reparto), per riconoscere le notti fatte da esterni
    guard = {}
    for r in rows[hi + 1:]:
        d = _as_date(r[0] if r else None, year, None)
        if d:
            for c, k in enumerate(kinds):
                if k == "SKIP" and c < len(r) and r[c] not in (None, ""):
                    guard.setdefault(d.isoformat(), set()).add(_norm(str(r[c])).split(" ")[0])
    for r in rows[hi + 1:]:
        d = _as_date(r[0] if r else None, year, None)
        if not d:
            continue
        festivo = core.is_festivo(d, settings)
        pref = core.day_type(d, settings) == "prefestivo"
        row, att = {}, {}
        for c, k in enumerate(kinds):
            if not k or k == "SKIP" or c >= len(r):
                continue
            v = r[c]
            if v in (None, ""):
                continue
            kind, val = _ward_value(v, aliases)
            if k in ("ABS", "CORSO"):
                if kind == "doc":
                    note = str(v).strip()
                    t = "corso/congresso" if k == "CORSO" else ("L104" if "104" in note else "assenza")
                    absences.append({"doc": val, "date": d.isoformat(), "type": t, "note": note})
                continue
            if k.startswith("ATT:"):
                if kind == "doc":
                    att[val] = k[4:]
                    att_n += 1
                continue
            slot = k
            if k == "NS":                                             # turni extra orario negli ospedali spoke
                if kind == "doc":
                    txt = _norm(str(v))
                    place = next((p.capitalize() for p in ("VERGATO", "LOIANO", "PORRETTA", "BUDRIO", "BENTIVOGLIO", "BAZZANO", "SAN GIOVANNI") if p in txt), "Spoke")
                    if re.search(r"\bM\b|MATT", txt):
                        typ = "M"
                    elif re.search(r"\bN\b|NOTT", txt):
                        typ = "N"
                    elif re.search(r"\bG\b|GIORN", txt) or festivo:
                        typ = "G"
                    else:
                        typ = "N"
                    row.setdefault("_extra", {})[val] = {"type": typ, "place": place,
                                                         "kind": "alp" if "ALP" in txt.replace(" ", "") else "ist"}
                continue
            if k in core.NIGHTS:
                if kind == "doc":
                    row[slot] = val
                    grid.setdefault(d.isoformat(), []).append(slot)
                elif kind == "ours":
                    grid.setdefault(d.isoformat(), []).append(slot)   # da coprire, ancora senza nome
                elif kind == "ext" and any(val.split(" ")[0] in guard.get((d + dt.timedelta(days=k)).isoformat(), set()) for k in (-1, 0, 1)):
                    row[slot] = "~" + val                             # notte del reparto fatta da un collaboratore
                    grid.setdefault(d.isoformat(), []).append(slot)
                    report["external"].add(val)
                elif kind in ("ward", "ext"):
                    row.setdefault("_ward", {})[slot] = str(v).strip()   # notte di un altro reparto: solo per riesportarla
                continue
            if festivo:
                parts = [p.strip() for p in re.split(r"\s*/\s*", str(v).strip()) if p.strip()]
                if k == "R1" and len(parts) == 2:              # "ANSALONI/PARENTI": prima la mattina 8-14, poi il pomeriggio 14-20
                    for sl, p in zip(("FM", "FP"), parts):
                        kd, vv = _ward_value(p, aliases)
                        if kd == "doc":
                            row.setdefault(sl, vv)
                        elif kd in ("ext", "ward"):
                            if kd == "ext":
                                report["external"].add(vv)
                            row.setdefault(sl, "~" + (vv if kd == "ext" else p))
                    continue
                slot = {"R1": "FG", "R2": "FP", "P": "FP"}.get(k)
                if not slot:
                    continue
            elif k == "P" and pref:
                slot = "PP"
            elif k == "RESPO" and d.weekday() >= 5:
                continue
            if kind == "doc":
                row.setdefault(slot, val)
            elif kind in ("ext", "ward"):
                if kind == "ext":
                    report["external"].add(val)
                row.setdefault(slot, "~" + (val if kind == "ext" else str(v).strip()))
        if festivo and row.get("FP") and row.get("FG"):     # due persone nel festivo: mattina + pomeriggio
            row["FM"] = row.pop("FG")
        if festivo and row.get("FM") and not row.get("FP"):
            row["FP"] = None
        if att:
            row["_att"] = att
        if row:
            out[d.isoformat()] = row
    report["sheets"].append({"sheet": title, "layout": "foglio del reparto", "placed": sum(len(core._row_slots(x)) for x in out.values()),
                             "absences": len(absences), "nights": sum(len(v) for v in grid.values())})
    return out, absences, grid


RULLO_CATS = [("SUPER", "SG"), ("FESTIVI E PREFESTIVI NOTTE", "NPF"), ("NOTTI FERIALI", "NFER"), ("PREFESTIVI POM", "PP"), ("FESTIVI GIORNO", "FEST")]


def _parse_rullo(rows, aliases):
    out, cat = {}, None
    for r in rows:
        if not r:
            continue
        head = _norm(r[0]) if isinstance(r[0], str) else ""
        found = next((c for k, c in RULLO_CATS if head.startswith(k)), None)
        if found:
            cat = found
            continue
        if not cat or not head:
            continue
        docs = match_doctors(r[0], aliases)
        if len(docs) != 1:
            continue
        dates = [x.isoformat() for x in (_as_date(v) for v in r[1:]) if x]
        if dates:
            out.setdefault(cat, {}).setdefault(docs[0], [])
            out[cat][docs[0]] = sorted(set(out[cat][docs[0]] + dates))
    return out


# ---------------------------------------------------------------- formato generico (altri Excel)

SLOT_WORDS = [
    (r"PREFEST", "PP"),
    (r"FEST.*MATT", "FM"), (r"FEST.*POM", "FP"),
    (r"NOTT|^N$", "N1"),
    (r"POMER|^POM|^P$", "P"),
    (r"^RESP|^R$", "RESPO"),
    (r"(REP|REPARTO|SETTORE|R|S)\s*(1|I|A)\b|^R1$|^S1$", "R1"),
    (r"(REP|REPARTO|SETTORE|R|S)\s*(2|II|B)\b|^R2$|^S2$", "R2"),
    (r"FEST|DOMEN|^F$|^G$", "FG"),
    (r"MATT|^M$", "R?"),
]
NOT_SLOT = re.compile(r"ASSENZ|FERIE|CORS|CONGRESS|NOTE|GUARDIA|AMBULATORIO|ALTR")


def slot_of(label):
    s = _norm(label)
    if not s or NOT_SLOT.search(s):
        return None
    for rx, slot in SLOT_WORDS:
        if re.search(rx, s):
            return slot
    return None


def _place(out, d, slot, doc, settings):
    iso = d.isoformat()
    row = out.setdefault(iso, {})
    t = core.day_type(d, settings)
    if t == "festivo" and slot in ("R1", "R2", "P", "R?", "RESPO"):
        slot = "FG" if not row.get("FG") else None
    elif t == "prefestivo" and slot == "P":
        slot = "PP"
    if slot == "R?":
        slot = "R1" if not row.get("R1") else ("R2" if not row.get("R2") else None)
    if slot and not row.get(slot):
        row[slot] = doc
        return True
    return False


def _parse_generic(title, rows, data, year, month, aliases, report):
    settings = data["settings"]
    out = {}
    ncols = max(len(r) for r in rows)
    best_col, best_hits = None, 0
    for c in range(min(ncols, 6)):
        hits = sum(1 for r in rows if c < len(r) and _as_date(r[c], year, month))
        if hits > best_hits:
            best_col, best_hits = c, hits
    best_row, best_rhits = None, 0
    for i, r in enumerate(rows[:15]):
        hits = sum(1 for v in r if _as_date(v, year, month))
        if hits > best_rhits:
            best_row, best_rhits = i, hits
    placed = 0
    if best_hits >= 7 and best_hits >= best_rhits:
        first = next(i for i, r in enumerate(rows) if best_col < len(r) and _as_date(r[best_col], year, month))
        header = {}
        for hr in rows[max(0, first - 4):first]:
            for c, v in enumerate(hr):
                if isinstance(v, str):
                    header[c] = slot_of(v) if slot_of(v) else ("NO" if NOT_SLOT.search(_norm(v)) else header.get(c))
        for r in rows[first:]:
            d = _as_date(r[best_col], year, month) if best_col < len(r) else None
            if not d:
                continue
            for c, v in enumerate(r):
                if c == best_col or v in (None, "") or header.get(c) == "NO":
                    continue
                for doc in match_doctors(v, aliases):
                    placed += _place(out, d, header.get(c) or "R?", doc, settings)
        layout = "giorni per riga"
    elif best_rhits >= 7:
        hdr = rows[best_row]
        dates = {c: _as_date(v, year, month) for c, v in enumerate(hdr)}
        dates = {c: d for c, d in dates.items() if d}
        for r in rows[best_row + 1:]:
            label = next((v for v in r[:3] if isinstance(v, str) and v.strip()), None)
            if not label:
                continue
            row_docs = match_doctors(label, aliases)
            row_slot = slot_of(label)
            for c, d in dates.items():
                v = r[c] if c < len(r) else None
                if v in (None, ""):
                    continue
                if len(row_docs) == 1:
                    s = slot_of(v)
                    if s:
                        placed += _place(out, d, s, row_docs[0], settings)
                elif row_slot:
                    for doc in match_doctors(v, aliases):
                        placed += _place(out, d, row_slot, doc, settings)
        layout = "giorni per colonna"
    else:
        layout = "non riconosciuto"
    report["sheets"].append({"sheet": title, "layout": layout, "placed": placed})
    return out


def parse_history(name, raw, data, fallback_year=None):
    """Legge un Excel di turni. Restituisce (turni per data, assenze, griglia notti, rullo, report, fogli)."""
    aliases = doctor_aliases(data)
    grids = read_grids(name, raw)
    out, absences, grid, rullo = {}, [], {}, {}
    report = {"sheets": [], "external": set()}
    fy = fallback_year or (dt.date.today().year - 1)
    m = re.search(r"(20\d\d)", name)
    if m:
        fy = int(m.group(1))
    for title, rows in grids:
        rows = [list(r) for r in rows if r is not None]
        if not rows:
            continue
        t = _norm(title)
        if t.startswith("RULLO"):
            rullo = _parse_rullo(rows, aliases)
            report["sheets"].append({"sheet": title, "layout": "rullo (rotazione)", "placed": sum(len(v) for c in rullo.values() for v in c.values())})
            continue
        if t.startswith("POMERIGGI"):
            report["sheets"].append({"sheet": title, "layout": "rotazione pomeriggi tra reparti (non usata)", "placed": 0})
            continue
        year, month = _context(title, rows, fy)
        res = _parse_ward_sheet(title, rows, data, year, aliases, report)
        if res:
            o, a, g = res
            for iso, row in o.items():
                out.setdefault(iso, {}).update({k: v for k, v in row.items() if k not in out.get(iso, {})})
            absences += a
            for iso, sl in g.items():
                grid[iso] = sorted(set(grid.get(iso, []) + sl))
        else:
            for iso, row in _parse_generic(title, rows, data, year, month, aliases, report).items():
                out.setdefault(iso, {}).update({k: v for k, v in row.items() if k not in out.get(iso, {})})
    report["external"] = sorted(report["external"])[:40]
    report["unknown"] = []
    report["days"] = len(out)
    report["placed"] = sum(len(core._row_slots(r)) for r in out.values())
    report["absences"] = len(absences)
    report["rullo"] = sum(len(v) for c in rullo.values() for v in c.values())
    if out:
        ds = sorted(out)
        report["from"], report["to"] = ds[0], ds[-1]
    return out, absences, grid, rullo, report, grids
