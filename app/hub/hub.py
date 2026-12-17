"""Pylo Hub: il server a cui si collegano i telefoni (web app Pylo Mobile) e Pylo desktop.

Per ora lo avvia Pylo desktop sul computer del reparto (rete locale). Lo stesso file può girare da solo su un
server in cloud:  python -m hub.hub --port 8810 --data /percorso/dati --admin-key CHIAVE

Cosa contiene (solo il minimo che serve ai telefoni):
- i medici (sigla, nome, cognome, chi è il responsabile);
- i turni dei mesi pubblicati: per ogni medico i suoi, e il calendario del team (senza il motivo delle assenze);
- annunci, richieste (ferie, malattia, Legge 104, desiderata, corsi/congressi) e le disponibilità chieste per coprire i turni.
I telefoni entrano con un codice monouso generato da Pylo desktop; il codice diventa un gettone personale.
"""
import argparse
import datetime as dt
import gzip
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import sys
import threading
import time
import uuid
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

try:
    from . import archivio, pdf
except ImportError:              # avviato come script
    import archivio  # type: ignore
    import pdf  # type: ignore

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(getattr(sys, "_MEIPASS", ""), "hub", "static") if getattr(sys, "_MEIPASS", None) else os.path.join(HERE, "static")

TYPES = {"ferie": "Ferie", "malattia": "Malattia", "l104": "Legge 104", "desiderata": "Desiderata", "corso": "Corso / congresso"}
NO_REJECT = {"malattia", "l104"}        # registrate subito: non si approvano né si rifiutano
L104_MAX = 3                            # giorni di permesso Legge 104 al mese
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]
KINDS = {"libero": "libero", "vorrei": "vorrei il turno", "non_vorrei": "non vorrei il turno"}
CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
PW_ITER = 200_000


def _now():
    return dt.datetime.now().isoformat(timespec="seconds")


def _hash(tok):
    return hashlib.sha256(tok.encode()).hexdigest()


def _pdate(s):
    return dt.date.fromisoformat(str(s)[:10])


class Hub:
    def __init__(self, data_dir, admin_key):
        os.makedirs(data_dir, exist_ok=True)
        self.path = os.path.join(data_dir, "hub.json")
        self.admin_key = admin_key
        self.lock = threading.RLock()
        self.fails = {}
        self.st = self._load()
        self.archive = archivio.Archive(data_dir)       # l'archivio completo di Pylo, condiviso tra i computer

    def log_access(self, line):
        p = os.path.join(os.path.dirname(self.path), "accessi.log")
        try:
            with self.lock:
                if os.path.exists(p) and os.path.getsize(p) > 2_000_000:
                    os.replace(p, p + ".1")              # tengo solo l'ultimo pezzo
                with open(p, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
        except OSError:
            pass

    # ------------------------------------------------------------ archivio
    def _load(self):
        base = {"doctors": {}, "invites": {}, "tokens": {}, "cal": {}, "shifts": {}, "team": {}, "months": [],
                "festivi": [], "ward": "Medicina D", "announcements": [], "requests": [], "polls": [], "syncedAt": None}
        if os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    base.update(json.load(f))
            except (OSError, ValueError):
                os.replace(self.path, self.path + ".rotto-" + dt.datetime.now().strftime("%Y%m%d%H%M%S"))
        return base

    def save(self):
        with self.lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.st, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)

    def surname(self, doc):
        d = self.st["doctors"].get(doc)
        return d["surname"] if d else doc

    # ------------------------------------------------------------ Pylo desktop
    def sync(self, body):
        """Pylo desktop manda medici, turni pubblicati, decisioni e anteprime; riceve richieste, disponibilità e annunci."""
        with self.lock:
            st = self.st
            if "doctors" in body:
                st["doctors"] = body["doctors"]
            for k in ("shifts", "team", "months", "festivi", "ward"):
                if k in body:
                    st[k] = body[k]
            st["caps"] = list(body.get("caps") or [])     # cosa sa gestire Pylo desktop (es. «l104»)
            byid = {r["id"]: r for r in st["requests"]}
            for d in body.get("decisions", []):
                r = byid.get(d["id"])
                if not r:
                    continue
                for k in ("status", "outcome", "applied", "decidedBy", "decidedAt", "statusNote"):
                    if k in d:
                        r[k] = d[k]
            for rid, pv in (body.get("previews") or {}).items():
                if rid in byid:
                    byid[rid]["preview"] = pv
            closed = set(body.get("closePolls") or [])
            for p in st["polls"]:
                if p["request"] in closed:
                    p["open"] = False
            have = {a["id"] for a in st["announcements"]}
            for a in body.get("announcements", []):
                if a["id"] not in have:
                    st["announcements"].append(a)
            st["syncedAt"] = _now()
            self.save()
            linked = {}
            for v in st["tokens"].values():
                linked[v["doc"]] = linked.get(v["doc"], 0) + 1
            return {"requests": st["requests"], "polls": st["polls"], "announcements": st["announcements"][-50:], "linked": linked}

    def invite(self, doc):
        with self.lock:
            if doc not in self.st["doctors"]:
                raise ValueError("Medico sconosciuto: sincronizza prima")
            now = time.time()
            self.st["invites"] = {c: v for c, v in self.st["invites"].items() if v["exp"] > now and v["doc"] != doc}
            code = "".join(secrets.choice(CODE_CHARS) for _ in range(6))
            self.st["invites"][code] = {"doc": doc, "exp": now + 7 * 86400}
            self.save()
            return code

    def revoke(self, doc):
        with self.lock:
            self.st.setdefault("pw", {}).pop(doc, None)          # scollegato: anche la password non vale più
            self.st["tokens"] = {k: v for k, v in self.st["tokens"].items() if v["doc"] != doc}
            self.st["cal"] = {k: v for k, v in self.st["cal"].items() if v != doc}
            self.st["invites"] = {k: v for k, v in self.st["invites"].items() if v["doc"] != doc}
            self.save()

    # ------------------------------------------------------------ telefono
    def join(self, code, ip):
        n, t0 = self.fails.get(ip, (0, time.time()))
        if time.time() - t0 > 600:
            n, t0 = 0, time.time()
        if n >= 20:
            raise PermissionError("Troppi tentativi: riprova tra qualche minuto")
        code = (code or "").strip().upper().replace(" ", "")
        with self.lock:
            inv = self.st["invites"].get(code)
            if not inv or inv["exp"] < time.time():
                self.fails[ip] = (n + 1, t0)
                raise ValueError("Codice non valido o scaduto: chiedi un nuovo codice al responsabile")
            del self.st["invites"][code]
            tok = secrets.token_urlsafe(32)
            self.st["tokens"][_hash(tok)] = {"doc": inv["doc"], "at": _now()}
            if inv["doc"] not in self.st["cal"].values():
                self.st["cal"][secrets.token_urlsafe(18)] = inv["doc"]
            self.save()
            return tok

    # ------------------------------------------------------------ password (per entrare da un computer o un iPad senza QR)
    def _ip_check(self, ip):
        n, t0 = self.fails.get(ip, (0, time.time()))
        if time.time() - t0 > 600:
            n, t0 = 0, time.time()
        if n >= 20:
            raise PermissionError("Troppi tentativi: riprova tra qualche minuto")
        return n, t0

    def set_password(self, doc, pw):
        pw = pw or ""
        if len(pw) < 8:
            raise ValueError("La password deve avere almeno 8 caratteri")
        if len(pw) > 200:
            raise ValueError("Password troppo lunga")
        salt = secrets.token_bytes(16)
        h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, PW_ITER).hex()
        with self.lock:
            self.st.setdefault("pw", {})[doc] = {"salt": salt.hex(), "hash": h, "iter": PW_ITER, "at": _now()}
            self.save()

    def remove_password(self, doc):
        with self.lock:
            self.st.setdefault("pw", {}).pop(doc, None)
            self.save()

    def login(self, surname, pw, ip):
        n, t0 = self._ip_check(ip)
        key = (surname or "").strip().upper()
        doc = next((k for k, v in self.st["doctors"].items() if (v.get("surname") or "").upper() == key), None)
        rec = self.st.get("pw", {}).get(doc) if doc else None
        locks = self.st.setdefault("pwFails", {})
        if doc and locks.get(doc, {}).get("until", 0) > time.time():
            raise PermissionError("Troppi tentativi per questo utente: riprova tra un quarto d'ora")
        ok = False
        if rec:
            h = hashlib.pbkdf2_hmac("sha256", (pw or "").encode(), bytes.fromhex(rec["salt"]), rec.get("iter", PW_ITER)).hex()
            ok = hmac.compare_digest(h, rec["hash"])
        else:
            hashlib.pbkdf2_hmac("sha256", b"x", b"pylo-salt-finto", PW_ITER)   # stessa attesa: non si capisce chi ha la password
        if not ok:
            self.fails[ip] = (n + 1, t0)
            if doc:
                f = locks.setdefault(doc, {"n": 0, "until": 0})
                f["n"] += 1
                if f["n"] >= 10:
                    f.update(n=0, until=time.time() + 900)
            raise ValueError("Cognome o password non corretti")
        with self.lock:
            locks.pop(doc, None)
            tok = secrets.token_urlsafe(32)
            self.st["tokens"][_hash(tok)] = {"doc": doc, "at": _now(), "via": "password"}
            if doc not in self.st["cal"].values():
                self.st["cal"][secrets.token_urlsafe(18)] = doc
            self.save()
            return tok

    def logout(self, tok):
        with self.lock:
            if self.st["tokens"].pop(_hash(tok or ""), None) is not None:
                self.save()

    def auth(self, tok):
        if not tok:
            return None
        v = self.st["tokens"].get(_hash(tok))
        # la chiave resta valida anche se il medico manca per un momento dall'elenco (per esempio un Pylo desktop
        # con dati diversi): così il telefono non va ricollegato. Solo «Scollega» o «Esci» la annullano.
        return v["doc"] if v else None

    def is_resp(self, doc):
        return bool(self.st["doctors"].get(doc, {}).get("responsabile"))

    def cal_token(self, doc):
        return next((k for k, v in self.st["cal"].items() if v == doc), None)

    def me(self, doc):
        st = self.st
        d = st["doctors"][doc]
        polls = []
        for p in st["polls"]:
            if doc in p["asked"] and p.get("open", True):
                polls.append({"id": p["id"], "date": p["date"], "slot": p["slot"], "label": p["label"], "time": p["time"],
                              "answer": p["answers"].get(doc)})
        out = {"doc": {"id": doc, "name": d["name"], "surname": d["surname"], "responsabile": bool(d.get("responsabile"))},
               "ward": st["ward"], "months": st["months"], "festivi": st["festivi"],
               "shifts": st["shifts"].get(doc, []), "team": st["team"],
               "announcements": sorted(st["announcements"], key=lambda a: a["at"], reverse=True)[:30],
               "requests": sorted([r for r in st["requests"] if r["doc"] == doc], key=lambda r: r["created"], reverse=True),
               "polls": polls, "syncedAt": st["syncedAt"], "caps": st.get("caps", []), "hasPassword": doc in st.get("pw", {}), "calToken": self.cal_token(doc),
               "doctors": {k: v["surname"] for k, v in st["doctors"].items()},
               "colors": {v["surname"]: v.get("color") for v in st["doctors"].values() if v.get("color")}}
        if d.get("responsabile"):
            reqs = sorted(st["requests"], key=lambda r: r["created"], reverse=True)
            out["admin"] = {
                "requests": [dict(r, surname=self.surname(r["doc"])) for r in reqs
                             if r["status"] == "in_attesa" or (r["type"] in NO_REJECT and not r.get("applied"))],
                "polls": [dict(p, answers={self.surname(k): v for k, v in p["answers"].items()},
                               asked=[self.surname(x) for x in p["asked"]]) for p in st["polls"]],
            }
        return out

    def add_request(self, doc, b):
        typ = b.get("type")
        if typ not in TYPES or (typ == "l104" and "l104" not in self.st.get("caps", [])):
            raise ValueError("Tipo di richiesta non valido")
        f, t = _pdate(b["from"]), _pdate(b.get("to") or b["from"])
        if t < f:
            raise ValueError("La data di fine è prima di quella di inizio")
        if (t - f).days > 120:
            raise ValueError("Periodo troppo lungo (massimo 4 mesi)")
        if typ == "l104":
            self._check_104(doc, f, t)
        kind = b.get("kind") if typ == "desiderata" else None
        if typ == "desiderata" and kind not in KINDS:
            raise ValueError("Scegli cosa desideri")
        r = {"id": uuid.uuid4().hex[:12], "doc": doc, "type": typ, "from": f.isoformat(), "to": t.isoformat(),
             "kind": kind, "slot": b.get("slot") or "any", "note": (b.get("note") or "")[:500], "created": _now(),
             "status": "registrata" if typ in NO_REJECT else "in_attesa", "applied": False}
        with self.lock:
            self.st["requests"].append(r)
            self.save()
        return r

    def _check_104(self, doc, f, t):
        """Legge 104: al massimo L104_MAX giorni nello stesso mese (contando quelli già comunicati)."""
        days = {}
        for r in self.st["requests"]:
            if r["doc"] == doc and r["type"] == "l104" and r["status"] not in ("ritirata", "rifiutata"):
                d = _pdate(r["from"])
                while d <= _pdate(r["to"]):
                    days.setdefault(d.strftime("%Y-%m"), set()).add(d)
                    d += dt.timedelta(days=1)
        d = f
        while d <= t:
            days.setdefault(d.strftime("%Y-%m"), set()).add(d)
            d += dt.timedelta(days=1)
        for ym, ds in sorted(days.items()):
            if len(ds) > L104_MAX:
                y, m = ym.split("-")
                raise ValueError(f"Legge 104: al massimo {L104_MAX} giorni al mese; a {MESI[int(m) - 1]} {y} sarebbero {len(ds)}")

    def cancel_request(self, doc, rid):
        with self.lock:
            r = next((x for x in self.st["requests"] if x["id"] == rid and x["doc"] == doc), None)
            if not r or r["status"] != "in_attesa":
                raise ValueError("Si possono ritirare solo le richieste ancora in attesa")
            r["status"] = "ritirata"
            r["decidedAt"] = _now()
            self.save()

    def answer_poll(self, doc, pid, answer):
        with self.lock:
            p = next((x for x in self.st["polls"] if x["id"] == pid), None)
            if not p or doc not in p["asked"]:
                raise ValueError("Richiesta di disponibilità non trovata")
            p["answers"][doc] = "si" if answer in ("si", "sì", True, "yes") else "no"
            self.save()

    # ------------------------------------------------------------ responsabile dal telefono
    def decide(self, doc, rid, decision, note=""):
        with self.lock:
            r = next((x for x in self.st["requests"] if x["id"] == rid), None)
            if not r:
                raise ValueError("Richiesta non trovata")
            if r["type"] in NO_REJECT:
                raise ValueError(("La malattia" if r["type"] == "malattia" else "La Legge 104") + " non si può rifiutare")
            if r["status"] != "in_attesa":
                raise ValueError("Richiesta già decisa")
            r["status"] = "approvata" if decision == "approve" else "rifiutata"
            r["decidedBy"] = "telefono"
            r["decidedAt"] = _now()
            r["statusNote"] = (note or "")[:300]
            self.save()
            return r

    def ask_cover(self, doc, rid):
        """Per una malattia: chiede a tutti gli altri chi può coprire i turni pubblicati di quei giorni."""
        with self.lock:
            r = next((x for x in self.st["requests"] if x["id"] == rid), None)
            if not r or r["type"] != "malattia":
                raise ValueError("Richiesta non trovata")
            mine = [s for s in self.st["shifts"].get(r["doc"], [])
                    if s.get("kind") == "turno" and r["from"] <= s["date"] <= r["to"] and s["slot"] != "RESPO"]
            if not mine:
                raise ValueError("In quei giorni non ci sono turni pubblicati da coprire")
            others = [k for k in self.st["doctors"] if k != r["doc"]]
            n = 0
            for s in mine:
                if any(p["request"] == rid and p["date"] == s["date"] and p["slot"] == s["slot"] for p in self.st["polls"]):
                    continue
                self.st["polls"].append({"id": uuid.uuid4().hex[:12], "request": rid, "date": s["date"], "slot": s["slot"],
                                         "label": s["label"], "time": s.get("time", ""), "asked": others, "answers": {},
                                         "created": _now(), "open": True})
                n += 1
            self.save()
            return n

    def announce(self, doc, title, body=""):
        title = (title or "").strip()
        if not title:
            raise ValueError("Scrivi il testo dell'annuncio")
        a = {"id": uuid.uuid4().hex[:12], "title": title[:140], "body": (body or "")[:1000], "at": _now(),
             "author": self.st["doctors"].get(doc, {}).get("name", "Pylo")}
        with self.lock:
            self.st["announcements"].append(a)
            self.save()
        return a

    # ------------------------------------------------------------ calendario e PDF
    def ics(self, cal_tok):
        doc = self.st["cal"].get(cal_tok)
        if not doc or doc not in self.st["doctors"]:
            return None
        lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Pylo//Turni//IT", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
                 f"X-WR-CALNAME:Turni {self.st['ward']}", "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H"]
        stamp = dt.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
        for s in self.st["shifts"].get(doc, []):
            d = _pdate(s["date"])
            uid = f"{s['date']}-{s.get('slot') or s.get('kind')}-{doc}@pylo"
            if s.get("kind") == "turno" and "-" in (s.get("time") or ""):
                a, b = [int(x) for x in s["time"].split("-")]
                start = dt.datetime.combine(d, dt.time(a))
                end = dt.datetime.combine(d + dt.timedelta(days=1 if b <= a else 0), dt.time(b % 24))
                lines += ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp}", f"DTSTART:{start:%Y%m%dT%H%M%S}",
                          f"DTEND:{end:%Y%m%dT%H%M%S}", f"SUMMARY:{s['label']} ({s['time']})", "END:VEVENT"]
            elif s.get("kind") == "assenza":
                lines += ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{d:%Y%m%d}",
                          f"DTEND;VALUE=DATE:{d + dt.timedelta(days=1):%Y%m%d}", f"SUMMARY:{s['label']}", "TRANSP:TRANSPARENT", "END:VEVENT"]
        lines.append("END:VCALENDAR")
        return ("\r\n".join(lines) + "\r\n").encode("utf-8")

    def month_pdf(self, doc, month):
        if month not in self.st["months"]:
            raise ValueError("Mese non pubblicato")
        team = {k: v for k, v in self.st["team"].items() if k.startswith(month)}
        colors = {v["surname"]: v.get("color") for v in self.st["doctors"].values() if v.get("color")}
        return pdf.month_sheet(month, team, self.surname(doc), f"Turni {self.st['ward']}", set(self.st["festivi"]), colors)


# ---------------------------------------------------------------- HTTP

def make_handler(hub):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def log_request(self, code="-", size="-"):
            # registro dei collegamenti (per capire chi arriva al server): niente chiavi, niente parametri
            path = urlparse(self.path).path
            if self.command == "GET" and not path.startswith(("/m/api/", "/hub/api/")) and path not in ("/", "/index.html"):
                return                                 # file della pagina (icone, script…): non interessano
            ua = self.headers.get("User-Agent") or ""
            who = "Pylo computer" if ua.startswith("Python-urllib") else "iPhone" if "iPhone" in ua else \
                "Android" if "Android" in ua else "Windows" if "Windows" in ua else "Mac" if "Macintosh" in ua else "altro"
            hub.log_access(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {self._ip()} {who} {self.command} {path} {code}")

        def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
            if isinstance(body, (dict, list)) or body is None:
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > 8_000_000:
                raise ValueError("Richiesta troppo grande")
            raw = self.rfile.read(n) or b"{}"
            if (self.headers.get("Content-Encoding") or "").lower() == "gzip":
                d = zlib.decompressobj(16 + zlib.MAX_WBITS)
                raw = d.decompress(raw, 80_000_000)
                if d.unconsumed_tail:
                    raise ValueError("Richiesta troppo grande")
            return json.loads(raw)

        def _archive_get(self, q):
            meta, blob = hub.archive.raw()
            if not blob or q.get("rev") == str(meta["rev"]):
                return self._send(200, {**meta, "same": bool(blob)})
            head = json.dumps({k: v for k, v in meta.items()}, ensure_ascii=False)[:-1].encode("utf-8") + b',"data":'
            body = head + gzip.decompress(blob) + b"}"
            if "gzip" in (self.headers.get("Accept-Encoding") or ""):
                return self._send(200, gzip.compress(body, 6), extra={"Content-Encoding": "gzip"})
            return self._send(200, body)

        def _admin(self):
            k = self.headers.get("X-Pylo-Admin") or ""
            return bool(hub.admin_key) and hmac.compare_digest(k, hub.admin_key)

        def _token(self):
            a = self.headers.get("Authorization") or ""
            return a[7:] if a.startswith("Bearer ") else ""

        def _ip(self):
            ip = self.client_address[0]
            if TRUST_PROXY:
                ip = (self.headers.get("CF-Connecting-IP") or (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
                      or self.headers.get("X-Real-IP") or ip)
            return ip

        def _who(self, q=None):
            a = self.headers.get("Authorization") or ""
            tok = a[7:] if a.startswith("Bearer ") else (q or {}).get("t")
            return hub.auth(tok)

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path == "/m/api/me":
                    doc = self._who()
                    if not doc:
                        return self._send(401, {"error": "Collega di nuovo il telefono"})
                    if doc not in hub.st["doctors"]:
                        return self._send(403, {"error": "Il tuo nome non è tra i medici dei turni in questo momento: riprova più tardi o chiedi al responsabile", "inactive": True})
                    return self._send(200, hub.me(doc))
                if u.path == "/m/pdf":
                    doc = self._who(q)
                    if not doc:
                        return self._send(401, b"Non autorizzato", "text/plain; charset=utf-8")
                    m = q.get("month", "")
                    return self._send(200, hub.month_pdf(doc, m), "application/pdf",
                                      {"Content-Disposition": f'inline; filename="Turni {m}.pdf"'})
                if u.path.startswith("/cal/") and u.path.endswith(".ics"):
                    data = hub.ics(u.path[5:-4])
                    return self._send(200, data, "text/calendar; charset=utf-8") if data else self._send(404, b"", "text/plain")
                if u.path == "/hub/api/ping":
                    return self._send(200, {"ok": True})
                if u.path.startswith("/hub/api/archive"):
                    if not self._admin():
                        return self._send(403, {"error": "chiave non valida"})
                    if u.path == "/hub/api/archive/info":
                        return self._send(200, hub.archive.info())
                    if u.path == "/hub/api/archive":
                        return self._archive_get(q)
                    return self._send(404, {"error": "non trovato"})
                k = q.get("k", "")
                if k and TOKEN_RE.fullmatch(k) and hub.auth(k):
                    # iPhone: l'app sulla schermata Home non vede i dati di Safari. La chiave del telefono va
                    # nell'indirizzo di partenza, così l'icona nasce già collegata (senza chiedere di nuovo il codice).
                    if u.path in ("/", "", "/index.html"):
                        with open(os.path.join(STATIC, "index.html"), "rb") as f:
                            html = f.read().replace(b'href="/manifest.webmanifest"', f'href="/manifest.webmanifest?k={k}"'.encode())
                        return self._send(200, html, "text/html; charset=utf-8")
                    if u.path == "/manifest.webmanifest":
                        with open(os.path.join(STATIC, "manifest.webmanifest"), encoding="utf-8") as f:
                            man = json.load(f)
                        man["start_url"] = f"/?k={k}"
                        return self._send(200, json.dumps(man, ensure_ascii=False).encode(), "application/manifest+json; charset=utf-8")
                rel = "index.html" if u.path in ("/", "") else u.path.lstrip("/")
                p = os.path.normpath(os.path.join(STATIC, rel))
                if not p.startswith(os.path.normpath(STATIC)) or not os.path.isfile(p):
                    return self._send(404, b"non trovato", "text/plain; charset=utf-8")
                ctype = mimetypes.guess_type(p)[0] or "application/octet-stream"
                if p.endswith(".webmanifest"):
                    ctype = "application/manifest+json"
                if ctype.startswith("text/") or ctype in ("application/javascript", "application/manifest+json", "image/svg+xml"):
                    ctype += "; charset=utf-8"
                with open(p, "rb") as f:
                    self._send(200, f.read(), ctype)
            except ValueError as e:
                self._send(400, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                print("hub GET", e, flush=True)
                self._send(500, {"error": "Errore interno"})

        def do_POST(self):
            u = urlparse(self.path)
            try:
                b = self._body()
                if u.path.startswith("/hub/api/"):
                    if not self._admin():
                        return self._send(403, {"error": "chiave non valida"})
                    if u.path == "/hub/api/sync":
                        return self._send(200, hub.sync(b))
                    if u.path == "/hub/api/invite":
                        return self._send(200, {"code": hub.invite(b["doc"])})
                    if u.path == "/hub/api/revoke":
                        hub.revoke(b["doc"]); return self._send(200, {"ok": True})
                    if u.path == "/hub/api/archive":
                        try:
                            return self._send(200, hub.archive.save(b.get("data"), b.get("base"), b.get("by"), bool(b.get("force"))))
                        except archivio.Conflict as e:
                            return self._send(409, {"error": str(e), "rev": e.rev})
                    return self._send(404, {"error": "non trovato"})
                if u.path == "/m/api/login":
                    return self._send(200, {"token": hub.login(b.get("surname"), b.get("password"), self._ip())})
                if u.path == "/m/api/join":
                    ip = self.client_address[0]
                    if TRUST_PROXY:                 # dietro un proxy/tunnel: l'IP vero del telefono
                        ip = (self.headers.get("CF-Connecting-IP") or (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
                              or self.headers.get("X-Real-IP") or ip)
                    return self._send(200, {"token": hub.join(b.get("code"), ip)})
                doc = self._who()
                if not doc:
                    return self._send(401, {"error": "Collega di nuovo il telefono"})
                if u.path == "/m/api/logout":
                    hub.logout(self._token()); return self._send(200, {"ok": True})
                if u.path == "/m/api/password":
                    if b.get("remove"):
                        hub.remove_password(doc)
                    else:
                        hub.set_password(doc, b.get("password"))
                    return self._send(200, {"ok": True})
                if u.path == "/m/api/request":
                    return self._send(200, hub.add_request(doc, b))
                if u.path == "/m/api/request/cancel":
                    hub.cancel_request(doc, b["id"]); return self._send(200, {"ok": True})
                if u.path == "/m/api/poll":
                    hub.answer_poll(doc, b["id"], b.get("answer")); return self._send(200, {"ok": True})
                if u.path.startswith("/m/api/admin/"):
                    if not hub.is_resp(doc):
                        return self._send(403, {"error": "Solo per il responsabile"})
                    if u.path == "/m/api/admin/decide":
                        return self._send(200, hub.decide(doc, b["id"], b.get("decision"), b.get("note", "")))
                    if u.path == "/m/api/admin/ask-cover":
                        return self._send(200, {"polls": hub.ask_cover(doc, b["id"])})
                    if u.path == "/m/api/admin/announce":
                        return self._send(200, hub.announce(doc, b.get("title"), b.get("body", "")))
                self._send(404, {"error": "non trovato"})
            except PermissionError as e:
                self._send(429, {"error": str(e)})
            except (ValueError, KeyError) as e:
                self._send(400, {"error": str(e) if isinstance(e, ValueError) else f"Dato mancante: {e}"})
            except Exception as e:  # noqa: BLE001
                print("hub POST", e, flush=True)
                self._send(500, {"error": "Errore interno"})

    return H


TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{20,100}")
TRUST_PROXY = os.environ.get("PYLO_TRUST_PROXY", "") not in ("", "0", "no")


def serve(data_dir, admin_key, host="0.0.0.0", port=8810):
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("application/manifest+json", ".webmanifest")
    hub = Hub(data_dir, admin_key)
    httpd = ThreadingHTTPServer((host, port), make_handler(hub))
    httpd.daemon_threads = True
    httpd.hub = hub
    return httpd


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Pylo Hub")
    ap.add_argument("--port", type=int, default=8810)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--data", default=os.environ.get("PYLO_HUB_DATA") or os.path.join(os.getcwd(), "hub-dati"))
    ap.add_argument("--admin-key", default=os.environ.get("PYLO_HUB_KEY", ""))
    ap.add_argument("--trust-proxy", action="store_true", help="dietro un proxy o un tunnel: usa X-Forwarded-For per l'IP")
    a = ap.parse_args()
    if a.trust_proxy:
        TRUST_PROXY = True
    if not a.admin_key:
        sys.exit("Serve --admin-key (o la variabile PYLO_HUB_KEY): la stessa chiave va messa in Pylo desktop.")
    h = serve(a.data, a.admin_key, a.host, a.port)
    print(f"Pylo Hub su http://{a.host}:{a.port}", flush=True)
    h.serve_forever()
