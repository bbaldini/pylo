"""PDF del foglio turni di un mese (come l'Excel del reparto), senza librerie esterne.

Una pagina A4 orizzontale: una riga per giorno, una colonna per turno. Il cognome di chi scarica è in grassetto.
"""
import datetime as dt

W, H = 842, 595            # A4 orizzontale, punti
MARGIN = 28
COLS = [("Data", 42), ("Giorno", 62), ("RESPO", 64), ("Settore 1", 84), ("Settore 2", 84), ("Pomeriggio", 84),
        ("Festivo", 160), ("Notte P1", 80), ("Notte P3", 80), ("Nota", 46)]
SLOT_COL = {"RESPO": 2, "R1": 3, "R2": 4, "P": 5, "PP": 5, "FG": 6, "FM": 6, "FP": 6, "N1": 7, "N3": 8}
WD = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]
MONTHS = ["Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", "Luglio", "Agosto",
          "Settembre", "Ottobre", "Novembre", "Dicembre"]


def _esc(s):
    b = str(s).encode("cp1252", "replace")
    return b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _text(x, y, s, size=8.5, bold=False, rgb=None):
    col = b"%.3f %.3f %.3f rg " % rgb if rgb else b""
    return b"BT %s/%s %.1f Tf %.1f %.1f Td (%s) Tj ET\n" % (col, b"F2" if bold else b"F1", size, x, y, _esc(s))


def _rgb(hexcolor, light=0.0):
    h = (hexcolor or "#888888").lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x + (1 - x) * light for x in c)


def _width(s, size):
    # stima prudente della larghezza in Helvetica (media 0,52 em)
    return len(str(s)) * size * 0.52


def _fit(s, width, size):
    s = str(s)
    while s and _width(s, size) > width - 4:
        s = s[:-2] + "…" if len(s) > 2 else s[:-1]
    return s


def month_sheet(month, team, me_surname, title="Turni Medicina D", festivi=None, colors=None):
    """month 'AAAA-MM'; team {iso: {"slots": [{"slot","who"}], "fest": bool}}; ritorna i byte del PDF."""
    y0, m0 = int(month[:4]), int(month[5:7])
    first = dt.date(y0, m0, 1)
    last = (first.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    festivi = festivi or set()
    colors = colors or {}
    ops = []
    ops.append(_text(MARGIN, H - MARGIN - 6, f"{title} — {MONTHS[m0 - 1]} {y0}", 15, True))
    ops.append(_text(MARGIN, H - MARGIN - 22, f"Copia per {me_surname} · generato il {dt.date.today().strftime('%d/%m/%Y')} · in grassetto e riquadrati i tuoi turni", 8.5))
    top = H - MARGIN - 40
    rows = (last - first).days + 1
    rh = min(15.0, (top - MARGIN - 14) / (rows + 1))
    xs = [MARGIN]
    for _, w in COLS:
        xs.append(xs[-1] + w)
    # intestazione
    ops.append(b"0.90 0.96 0.93 rg %.1f %.1f %.1f %.1f re f\n" % (MARGIN, top - rh, xs[-1] - MARGIN, rh))
    ops.append(b"0 0 0 rg\n")
    for i, (name, w) in enumerate(COLS):
        ops.append(_text(xs[i] + 3, top - rh + 4, name, 8, True))
    y = top - rh
    d = first
    while d <= last:
        iso = d.isoformat()
        info = team.get(iso) or {}
        fest = d.weekday() == 6 or iso in festivi or info.get("fest")
        if fest or d.weekday() == 5:
            ops.append(b"%s rg %.1f %.1f %.1f %.1f re f\n" % (b"0.99 0.94 0.90" if fest else b"0.96 0.96 0.96", MARGIN, y - rh, xs[-1] - MARGIN, rh))
            ops.append(b"0 0 0 rg\n")
        cells = [""] * len(COLS)
        cells[0] = d.strftime("%d/%m")
        cells[1] = WD[d.weekday()] + (" · fest." if iso in festivi else "")
        bold = [False] * len(COLS)
        tint = [None] * len(COLS)
        for s in info.get("slots", []):
            c = SLOT_COL.get(s["slot"])
            if c is None or not s.get("who"):
                continue
            who = s["who"]
            if s["slot"] in ("FM", "FP"):
                who = ("matt. " if s["slot"] == "FM" else "pom. ") + who
            cells[c] = (cells[c] + " / " + who) if cells[c] else who
            if s["who"] == me_surname:
                bold[c] = True
            if tint[c] is None and colors.get(s["who"]):
                tint[c] = colors[s["who"]]
        if info.get("note"):
            cells[9] = info["note"]
        for i, txt in enumerate(cells):
            if tint[i]:                                   # colore del medico, come in Pylo
                ops.append(b"%.3f %.3f %.3f rg %.1f %.1f %.1f %.1f re f\n" % (*_rgb(tint[i], 0.80), xs[i], y - rh, COLS[i][1], rh))
            if txt:
                ops.append(_text(xs[i] + 3, y - rh + 4, _fit(txt, COLS[i][1], 8.5), 8.5, bold[i],
                                 tuple(x * 0.72 for x in _rgb(tint[i])) if tint[i] else (0, 0, 0)))
            if bold[i]:                                   # i tuoi turni: grassetto e bordo
                ops.append(b"%.3f %.3f %.3f RG 1.4 w %.1f %.1f %.1f %.1f re S\n" % (*_rgb(tint[i] or "#00704a"), xs[i] + 1, y - rh + 1, COLS[i][1] - 2, rh - 2))
        y -= rh
        d += dt.timedelta(days=1)
    # griglia
    ops.append(b"0.75 0.82 0.78 RG 0.5 w\n")
    yy = top
    for _ in range(rows + 2):
        ops.append(b"%.1f %.1f m %.1f %.1f l S\n" % (MARGIN, yy, xs[-1], yy))
        yy -= rh
    for x in xs:
        ops.append(b"%.1f %.1f m %.1f %.1f l S\n" % (x, top, x, top - rh * (rows + 1)))
    stream = b"".join(ops)

    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>" % (W, H),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for o in offs:
        out += b"%010d 00000 n \n" % o
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)
