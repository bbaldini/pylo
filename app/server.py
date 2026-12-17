"""Server locale (solo 127.0.0.1): pagine dell'app e API JSON."""
import base64
import datetime as dt
import json
import mimetypes
import os
import subprocess
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import core
import excel_io
import ollama_setup
from chat import Chat
from archivio_sync import ArchiveSync
from mobile import Mobile
from service import Service

VERSION = "1.4.2"          # da tenere uguale al tag della release (vX.Y.Z)
BROWSER_MODE = False
WEB = None                 # Pylo nel browser sul server (NAS): web.Web, con accesso e sessioni
LAST_PING = 0.0
QUIT = threading.Event()
HERE = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")


def data_dir():
    if os.environ.get("TURNI_DATA"):
        return os.environ["TURNI_DATA"]
    if sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    else:
        base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    new = os.path.join(base, "Pylo")
    for old in (os.path.join(base, "TurniMedicinaD"), os.path.join(base, "TurniMedicinaA")):   # vecchi nomi della cartella dati
        if not os.path.exists(new) and os.path.exists(old):
            try:
                os.rename(old, new)
            except OSError:
                return old
    return new


def documents_dir():
    home = os.path.expanduser("~")
    for name in ("Documents", "Documenti"):
        p = os.path.join(home, name)
        if os.path.isdir(p):
            out = os.path.join(p, "Turni Medicina D")
            os.makedirs(out, exist_ok=True)
            return out
    out = os.path.join(home, "Turni Medicina D")
    os.makedirs(out, exist_ok=True)
    return out


def reveal(path):
    try:
        if sys.platform.startswith("win"):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])
    except Exception:  # noqa: BLE001
        pass


def open_file(path):
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:  # noqa: BLE001
        pass


class App:
    def __init__(self):
        self.svc = Service(data_dir())
        self.chat = Chat(self.svc)
        self.chat_lock = threading.Lock()
        self.mobile = Mobile(self.svc)
        self.archive = ArchiveSync(self.svc, self.mobile)
        self.svc.prune_attachments()
        st = self.svc.data["settings"]
        if WEB:
            WEB.setup(self)
        elif ollama_setup.wanted(st) and st.get("ollamaAuto", True) and not os.environ.get("PYLO_NO_OLLAMA"):
            ollama_setup.ensure(st)          # installa/avvia Ollama e scarica il modello, in sottofondo

    def route(self, method, path, q, body):
        s = self.svc
        if WEB:
            WEB.check(method, path, body)           # cose che dal browser non si fanno (chat, chiudere, cartelle…)
        if method == "GET":
            if path == "/api/ping":
                global LAST_PING
                import time
                LAST_PING = time.time()
                return {"ok": True, "browser": BROWSER_MODE, "dataRev": self.archive.changes}
            if path == "/api/state":
                return {**s.public_state(), "browserMode": BROWSER_MODE, "version": VERSION, "mobile": self.mobile.status(),
                        "web": WEB.info() if WEB else None,
                        "archive": self.archive.status(), "dataRev": self.archive.changes}
            if path == "/api/archive":
                return self.archive.status()
            if path == "/api/archive/info":
                return self.archive.info()
            if path == "/api/holidays":
                return s.holidays(q.get("year", dt.date.today().year))
            if path == "/api/validate":
                return core.validate(s.data, q["from"], q["to"])
            if path == "/api/stats":
                return core.stats(s.data, int(q["year"]))
            if path == "/api/availability":
                return s.availability(q["date"])
            if path == "/api/chat":
                return s.data["chat"]["display"]
            if path == "/api/ollama":
                import chat as chatmod
                return {**chatmod.ollama_status(s.data["settings"]), "engine": self.chat.engine(), "setup": ollama_setup.status()}
            if path == "/api/mobile":
                return self.mobile.status()
            if path == "/api/rest":
                R = core.Rules(s.data)
                amap = s.data["assignments"]
                out = {}
                for d in core.daterange(q["from"], q["to"]):
                    row = amap.get(d.isoformat()) or {}
                    busy = {x for _, x in core._row_busy(row)}
                    who = [doc["id"] for doc in R.doctors if doc["id"] not in busy and R.rest_reason(doc["id"], d, amap)]
                    free = core.free_doctors(s.data, d, amap, R) if core._row_slots(row) else []
                    if who or free:
                        out[d.isoformat()] = {"rest": who, "free": free}
                return out
        if method == "POST":
            b = body
            if path == "/api/assign":
                return s.assign(b["date"], b["slot"], b.get("doc"), b.get("lock", True), force=b.get("force", False))
            if path == "/api/lock":
                s.set_lock(b["date"], b["slot"], b["locked"]); return {"ok": True}
            if path == "/api/note":
                s.set_note(b["date"], b.get("note", "")); return {"ok": True}
            if path == "/api/swap":
                return s.swap(b["d1"], b["s1"], b["d2"], b["s2"])
            if path == "/api/generate":
                return s.generate(b["from"], b["to"], b.get("keepLocked", True))
            if path == "/api/clear":
                s.clear(b["from"], b["to"], b.get("keepLocked", True)); return {"ok": True}
            if path == "/api/undo":
                return {"undone": s.store.undo()}
            if path == "/api/doctor":
                return {"ok": True, **(s.upsert_doctor(b) or {})}
            if path == "/api/doctor/delete":
                s.delete_doctor(b["id"]); return {"ok": True}
            if path == "/api/absence":
                return s.add_absence(b["doc"], b["from"], b.get("to"), b.get("type", "ferie"), b.get("note", ""))
            if path == "/api/desiderata":
                return s.add_desiderata(b["doc"], b["from"], b.get("to"), b["kind"], b.get("slot", "any"), b.get("hard", False), b.get("note", ""))
            if path == "/api/remove":
                return {"ok": s.remove(b["coll"], b["id"])}
            if path == "/api/settings":
                s.set_settings(b)
                if ({"engine", "ollamaModel", "apiKey"} & set(b)) and ollama_setup.wanted(s.data["settings"]):
                    ollama_setup.ensure(s.data["settings"])
                return {"ok": True}
            if path == "/api/grid/upload":
                return s.import_grid(b["name"], base64.b64decode(b["b64"]))
            if path == "/api/history/upload":
                return s.import_history(b["name"], base64.b64decode(b["b64"]), b.get("target", "turni"))
            if path == "/api/extra":
                return s.set_extra(b["doc"], b["date"], b.get("type", "N"), b.get("place", ""), b.get("remove", False), b.get("kind", "ist"), b.get("replace"))
            if path == "/api/activity-type":
                return s.upsert_activity_type(b)
            if path == "/api/activity-type/delete":
                s.delete_activity_type(b["id"]); return {"ok": True}
            if path == "/api/activity":
                s.set_activity(b["doc"], b["date"], b.get("activity")); return {"ok": True}
            if path == "/api/grid":
                return s.set_grid(b["month"], days=b.get("days"), split=b.get("split"), toggle=b.get("toggle"), mea=b.get("mea"))
            if path == "/api/history/delete":
                s.delete_history_file(b["id"]); return {"ok": True}
            if path == "/api/export":
                year = int(b["year"])
                p = os.path.join(documents_dir(), f"Turni Medicina D {year}.xlsx")
                try:
                    excel_io.export_year(s.data, year, p)
                except PermissionError:
                    p = os.path.join(documents_dir(), f"Turni Medicina D {year} ({dt.datetime.now():%H%M%S}).xlsx")
                    excel_io.export_year(s.data, year, p)
                if WEB:
                    return WEB.download(p)
                if b.get("open"):
                    open_file(p)
                else:
                    reveal(p)
                return {"path": p}
            if path == "/api/backup/export":
                p = os.path.join(documents_dir(), f"Backup turni {dt.datetime.now():%Y-%m-%d %H%M}.json")
                with open(p, "w", encoding="utf-8") as f:
                    json.dump(s.backup_json(), f, ensure_ascii=False, indent=1)
                if WEB:
                    return WEB.download(p)
                reveal(p)
                return {"path": p}
            if path == "/api/backup/import":
                s.restore_json(json.loads(base64.b64decode(b["b64"]).decode("utf-8"))); return {"ok": True}
            if path == "/api/chat":
                with self.chat_lock:
                    return self.chat.send(b.get("text", ""), b.get("attachments", []))
            if path in ("/api/ollama/pull", "/api/ollama/setup"):
                return ollama_setup.ensure(s.data["settings"], force=True)
            if path == "/api/chat/reset":
                self.chat.reset(); return {"ok": True}
            if path == "/api/mobile/settings":
                self.mobile.set(b); self.archive.kick(); return self.mobile.status()
            if path == "/api/hub/setup":
                return self.mobile.hub_setup(self.archive, b.get("key"), bool(b.get("skip")))
            if path == "/api/archive/connect":
                return self.archive.connect(b.get("mode"))
            if path == "/api/archive/sync":
                self.archive.sync(); return self.archive.status()
            if path == "/api/mobile/invite":
                return self.mobile.invite(b["doc"])
            if path == "/api/mobile/revoke":
                self.mobile.revoke(b["doc"]); return {"ok": True}
            if path == "/api/mobile/publish":
                return self.mobile.publish(b["month"], b.get("announce", True))
            if path == "/api/mobile/unpublish":
                self.mobile.unpublish(b["month"]); return {"ok": True}
            if path == "/api/mobile/decide":
                return self.mobile.decide(b.get("id"), b.get("decision"))
            if path == "/api/mobile/sync":
                self.mobile.sync(); return self.mobile.status()
            if path == "/api/prospetto":
                return self.mobile.prospetto(b.get("decisions") or {})
            if path == "/api/prospetto/apply":
                return self.mobile.apply(b.get("decisions") or {})
            if path == "/api/quit":
                QUIT.set(); return {"ok": True}
            if path == "/api/open-data":
                reveal(s.store.path); return {"ok": True}
        raise KeyError(path)


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
            if isinstance(body, (dict, list)) or body is None:
                body = json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if WEB:
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _path(self):
            """Sul server Pylo sta sotto /pylo/ (lo stesso indirizzo del Hub): tolgo il prefisso."""
            u = urlparse(self.path)
            p = u.path
            if WEB and (p == WEB.prefix or p.startswith(WEB.prefix + "/")):
                p = p[len(WEB.prefix):] or "/"
            return u, p

        def _allowed(self, method):
            """Solo la nostra pagina: niente richieste da altri siti o da nomi diversi da 127.0.0.1."""
            if WEB:
                return WEB.allowed(method, self.headers)
            host = (self.headers.get("Host") or "").split(":")[0]
            if host not in ("127.0.0.1", "localhost"):
                return False
            origin = self.headers.get("Origin")
            if origin and urlparse(origin).hostname not in ("127.0.0.1", "localhost"):
                return False
            return method == "GET" or self.headers.get("X-Turni") == "1"

        def _api(self, method):
            u, path = self._path()
            if not self._allowed(method):
                return self._send(403, {"error": "richiesta non ammessa"})
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            body = {}
            if method == "POST":
                n = int(self.headers.get("Content-Length") or 0)
                if WEB and n > 40_000_000:
                    return self._send(413, {"error": "File troppo grande"})
                body = json.loads(self.rfile.read(n) or b"{}")
            try:
                if WEB:
                    res = WEB.gate(self, method, path, body)      # accesso: login, uscita, sessione
                    if res is not None:
                        return
                self._send(200, app.route(method, path, q, body))
            except PermissionError as e:
                self._send(403, {"error": str(e)})
            except KeyError as e:
                if path.startswith("/api/") and str(e).strip("'") == path:
                    self._send(404, {"error": "non trovato"})
                else:
                    traceback.print_exc()
                    self._send(400, {"error": f"Dato mancante: {e}"})
            except ValueError as e:
                self._send(400, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                self._send(500, {"error": f"Errore interno: {e}"})

        def do_GET(self):
            u, path = self._path()
            if WEB and u.path == WEB.prefix:
                return self._send(302, b"", "text/plain", {"Location": WEB.prefix + "/"})
            if path.startswith("/api/"):
                return self._api("GET")
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            p = os.path.normpath(os.path.join(STATIC, rel))
            if not p.startswith(os.path.normpath(STATIC)) or not os.path.isfile(p):
                return self._send(404, b"not found", "text/plain")
            ctype = mimetypes.guess_type(p)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
                ctype += "; charset=utf-8"
            with open(p, "rb") as f:
                self._send(200, f.read(), ctype)

        def do_POST(self):
            self._api("POST")

    return H


def serve(port=0, host="127.0.0.1"):
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("image/svg+xml", ".svg")
    app = App()
    httpd = ThreadingHTTPServer((host, port), make_handler(app))
    httpd.daemon_threads = True
    return httpd


if __name__ == "__main__":
    h = serve(int(os.environ.get("PORT", "8805")))
    print(f"http://127.0.0.1:{h.server_address[1]}")
    h.serve_forever()
