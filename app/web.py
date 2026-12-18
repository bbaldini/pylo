"""Pylo nel browser, sul server (NAS) accanto a Pylo Hub: lo stesso Pylo del computer, raggiungibile da ovunque.

    python3 web.py --data /percorso/dati-web --hub http://127.0.0.1:8810 --key-file chiave \
                   --public https://pylo-hub.esempio.ts.net --port 8811

- Entra solo il responsabile, con cognome e password della web app (le stesse di Pylo Hub). «Scollega» da Pylo
  desktop o «Esci» chiudono anche questa sessione.
- I dati sono l'archivio condiviso del Hub: quello che si fa qui lo vede Pylo sul computer, e viceversa.
- Excel e backup si scaricano dal browser. Niente chat con Pylo e niente cartelle locali.
- Pagina sotto /pylo/ (Tailscale Funnel: /pylo → questa porta, / → Pylo Hub).
"""
import argparse
import base64
import hashlib
import json
import os
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request

PREFIX = "/pylo"
IDLE = 12 * 3600                  # sessione: scade dopo 12 ore senza usarla
REMEMBER = 30 * 86400             # con «Ricordami»: 30 giorni
RECHECK = 300                     # ogni 5 minuti controllo sul Hub che l'accesso sia ancora valido
BLOCKED = {"/api/quit", "/api/open-data", "/api/chat", "/api/chat/reset", "/api/ollama/pull", "/api/ollama/setup",
           "/api/archive/connect"}
LOCAL_SETTINGS = {"apiKey", "engine", "model", "openaiKey", "openaiModel", "ollamaModel", "ollamaUrl", "ollamaAuto"}


def _h(tok):
    return hashlib.sha256(tok.encode()).hexdigest()


class Web:
    prefix = PREFIX

    def __init__(self, hub_url, admin_key, public_url):
        self.hub_url = hub_url.rstrip("/")
        self.admin_key = admin_key
        self.public_url = public_url.rstrip("/")
        self.sessions = {}            # hash(cookie) -> {doc, name, hubTok, seen, checked, maxAge}
        self.lock = threading.Lock()
        self.local = threading.local()
        self.app = None

    # ------------------------------------------------------------ avvio
    def setup(self, app):
        self.app = app
        svc = app.svc
        with svc.store.lock:
            c = svc.data["settings"].setdefault("mobile", {})
            c.update({"enabled": True, "hubUrl": self.hub_url, "adminKey": self.admin_key, "publicUrl": self.public_url})
            svc.store.save(quiet=True)
        app.mobile.start()
        threading.Thread(target=self._link_archive, daemon=True).start()

    def _link_archive(self):
        """Il Pylo del server usa sempre l'archivio condiviso: appena sul Hub c'è un archivio, lo prende."""
        arc = self.app.archive
        while not arc.enabled:
            try:
                if arc.info().get("rev"):
                    arc.connect("server")
                    print("archivio condiviso collegato", flush=True)
                    return
                arc.error = "Sul server non c'è ancora l'archivio: collegalo prima da Pylo sul computer"
            except Exception as e:  # noqa: BLE001
                arc.error = str(e)
            time.sleep(30)

    def info(self):
        who = getattr(self.local, "who", None)
        return {"user": who["name"] if who else None, "linked": self.app.archive.enabled if self.app else False}

    # ------------------------------------------------------------ hub
    def _hub(self, method, path, body=None, token=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        req = urllib.request.Request(self.hub_url + path, method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:   # noqa: S310 (hub locale)
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except ValueError:
                return e.code, {}

    # ------------------------------------------------------------ sicurezza delle richieste
    def allowed(self, method, headers):
        origin = headers.get("Origin")
        host = headers.get("X-Forwarded-Host") or headers.get("Host") or ""
        if origin and origin.split("://", 1)[-1] != host:
            return False
        return method == "GET" or headers.get("X-Turni") == "1"

    def check(self, method, path, body):
        if path in BLOCKED and (method == "POST" or path != "/api/chat"):
            raise PermissionError("Dal browser questa funzione non c'è: usa Pylo sul computer")
        if path == "/api/mobile/settings":
            for k in list(body):
                if k != "responsabile":
                    del body[k]
        if path == "/api/settings":
            for k in LOCAL_SETTINGS & set(body):
                del body[k]

    def download(self, path):
        with open(path, "rb") as f:
            raw = f.read()
        try:
            os.remove(path)               # sul server non resta niente: il file va solo al browser
        except OSError:
            pass
        return {"download": os.path.basename(path), "b64": base64.b64encode(raw).decode()}

    # ------------------------------------------------------------ accesso
    def _cookie(self, handler):
        for part in (handler.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "pylo_web":
                return v
        return None

    def _set_cookie(self, value, max_age):
        attrs = f"pylo_web={value}; Path=/; HttpOnly; Secure; SameSite=Strict"
        if max_age is not None:
            attrs += f"; Max-Age={max_age}"
        return {"Set-Cookie": attrs}

    def gate(self, handler, method, path, body):
        """Gestisce login/uscita; per le altre richieste controlla la sessione. Non None = risposta già mandata."""
        if path == "/api/web/login" and method == "POST":
            code, res = self._hub("POST", "/m/api/login", {"surname": body.get("surname"), "password": body.get("password")})
            if code != 200:
                handler._send(code if code in (400, 429) else 502, {"error": res.get("error") or "Pylo Hub non risponde"})
                return True
            tok = res["token"]
            code, me = self._hub("GET", "/m/api/me", token=tok)
            if code != 200 or not me.get("doc", {}).get("responsabile"):
                self._hub("POST", "/m/api/logout", {}, token=tok)
                handler._send(403, {"error": "Pylo completo è solo per il responsabile dei turni. Gli altri usano la web app."})
                return True
            sid = secrets.token_urlsafe(32)
            max_age = REMEMBER if body.get("remember") else None
            now = time.time()
            with self.lock:
                self.sessions[_h(sid)] = {"doc": me["doc"]["id"], "name": me["doc"]["name"], "hubTok": tok,
                                          "seen": now, "checked": now, "maxAge": max_age}
            handler._send(200, {"ok": True, "name": me["doc"]["name"]}, extra=self._set_cookie(sid, max_age))
            return True
        sid = self._cookie(handler)
        key = _h(sid) if sid else None
        with self.lock:
            s = self.sessions.get(key) if key else None
        if path == "/api/web/logout" and method == "POST":
            if s:
                with self.lock:
                    self.sessions.pop(key, None)
                self._hub("POST", "/m/api/logout", {}, token=s["hubTok"])
            handler._send(200, {"ok": True}, extra=self._set_cookie("", 0))
            return True
        now = time.time()
        if s and now - s["seen"] > (s["maxAge"] or IDLE):
            s = None
        if s and now - s["checked"] > RECHECK:
            code, me = self._hub("GET", "/m/api/me", token=s["hubTok"])
            if code == 401 or (code == 200 and not me.get("doc", {}).get("responsabile")):
                s = None
            elif code == 200:
                s["checked"] = now
        if not s:
            if key:
                with self.lock:
                    self.sessions.pop(key, None)
            handler._send(401, {"error": "Entra con cognome e password", "login": True})
            return True
        s["seen"] = now
        self.local.who = s
        return None


def main():
    ap = argparse.ArgumentParser(description="Pylo nel browser (server)")
    ap.add_argument("--port", type=int, default=8811)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--data", required=True, help="cartella dei dati di questo Pylo (copia dell'archivio condiviso)")
    ap.add_argument("--hub", default="http://127.0.0.1:8810")
    ap.add_argument("--key-file", required=True, help="file con la chiave admin di Pylo Hub")
    ap.add_argument("--public", required=True, help="indirizzo pubblico del Hub (per i QR dei telefoni)")
    a = ap.parse_args()
    with open(a.key_file, encoding="utf-8") as f:
        key = f.read().strip()
    os.environ["TURNI_DATA"] = a.data
    os.environ["PYLO_NO_OLLAMA"] = "1"
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import server
    server.WEB = Web(a.hub, key, a.public)
    httpd = server.serve(a.port, a.host)
    print(f"Pylo web su http://{a.host}:{a.port}{PREFIX}/", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
