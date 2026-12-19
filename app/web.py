"""Pylo nel browser, sul server (NAS) accanto a Pylo Hub: lo stesso Pylo del computer, da usare anche dall'iPad.

    python3 web.py --data /percorso/dati-web --hub http://127.0.0.1:8810 --key-file chiave --port 8811
    python3 web.py --data /percorso/dati-web --set-password          # sceglie (o cambia) la password

- Si entra con una password sola, quella del responsabile dei turni (salvata qui solo come impronta PBKDF2).
  Non dipende da Pylo Mobile: i telefoni dei medici possono restare spenti.
- I dati sono l'archivio condiviso del Hub: quello che si fa qui lo vede Pylo sul computer, e viceversa.
- Excel e backup si scaricano dal browser. Niente chat con Pylo, niente cartelle locali, niente impostazioni dei telefoni.
- Pagina sotto /pylo/ (Tailscale Funnel: /pylo → questa porta, / → Pylo Hub).
"""
import argparse
import base64
import getpass
import hashlib
import hmac
import json
import os
import secrets
import sys
import threading
import time

PREFIX = "/pylo"
IDLE = 12 * 3600                  # sessione: scade dopo 12 ore senza usarla
REMEMBER = 30 * 86400             # con «Ricordami»: 30 giorni
PW_ITER = 300_000
FREE_TRIES = 5                    # tentativi sbagliati prima di dover aspettare
BLOCKED = {"/api/quit", "/api/open-data", "/api/chat", "/api/chat/reset", "/api/ollama/pull", "/api/ollama/setup",
           "/api/archive/connect", "/api/hub/setup", "/api/openai/test", "/api/claude/test"}
BLOCKED_PREFIX = ("/api/mobile/",)                 # i telefoni si gestiscono solo da Pylo sul computer
LOCAL_SETTINGS = {"apiKey", "engine", "model", "openaiKey", "openaiModel", "ollamaModel", "ollamaUrl", "ollamaAuto", "mobile", "hubSetup"}


def _h(tok):
    return hashlib.sha256(tok.encode()).hexdigest()


def _write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f)
    os.replace(tmp, path)


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def set_password(data_dir, pw):
    if len(pw) < 10:
        raise ValueError("La password deve avere almeno 10 caratteri")
    salt = secrets.token_bytes(16)
    rec = {"salt": salt.hex(), "iter": PW_ITER, "hash": hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, PW_ITER).hex(),
           "set": time.strftime("%Y-%m-%dT%H:%M:%S")}
    os.makedirs(data_dir, exist_ok=True)
    _write_json(os.path.join(data_dir, "web-accesso.json"), rec)
    try:
        os.remove(os.path.join(data_dir, "web-sessioni.json"))    # password nuova: tutte le sessioni aperte si chiudono
    except OSError:
        pass


class Web:
    prefix = PREFIX

    def __init__(self, data_dir, hub_url, admin_key, trust_proxy=True):
        self.dir = data_dir
        self.hub_url = hub_url.rstrip("/")
        self.admin_key = admin_key
        self.trust_proxy = trust_proxy
        self.lock = threading.Lock()
        self.pw_lock = threading.Lock()               # un tentativo di password alla volta
        self.app = None
        self.f_sessions = os.path.join(data_dir, "web-sessioni.json")
        self.f_fails = os.path.join(data_dir, "web-tentativi.json")
        self.sessions = _read_json(self.f_sessions, {})   # hash(cookie) -> {seen, maxAge}
        self._saved = 0

    # ------------------------------------------------------------ avvio
    def setup(self, app):
        self.app = app
        svc = app.svc
        with svc.store.lock:
            st = svc.data["settings"]
            c = st.setdefault("mobile", {})
            # serve solo all'archivio condiviso; i telefoni restano spenti (li gestisce Pylo sul computer)
            c.update({"enabled": False, "hubUrl": self.hub_url, "adminKey": self.admin_key})
            st["hubSetup"] = "fatto"
            st["guideSeen"] = True
            svc.store.save(quiet=True)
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
        return {"linked": self.app.archive.enabled if self.app else False}

    # ------------------------------------------------------------ sicurezza delle richieste
    def allowed(self, method, headers):
        origin = headers.get("Origin")
        host = headers.get("X-Forwarded-Host") or headers.get("Host") or ""
        if origin and origin.split("://", 1)[-1] != host:
            return False
        return method == "GET" or headers.get("X-Turni") == "1"

    def check(self, method, path, body):
        if path in BLOCKED or path.startswith(BLOCKED_PREFIX):
            if method == "POST" or path != "/api/chat":
                raise PermissionError("Dall'iPad questa funzione non c'è: usa Pylo sul computer")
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

    # ------------------------------------------------------------ password e tentativi
    def has_password(self):
        return os.path.isfile(os.path.join(self.dir, "web-accesso.json"))

    def _wait_left(self):
        f = _read_json(self.f_fails, {"n": 0, "last": 0})
        if f["n"] < FREE_TRIES:
            return 0
        wait = min(60 * 2 ** (f["n"] - FREE_TRIES), 3600)      # 1, 2, 4… minuti, al massimo un'ora
        return max(0, int(f["last"] + wait - time.time()))

    def _check_pw(self, pw):
        rec = _read_json(os.path.join(self.dir, "web-accesso.json"), None)
        if not rec:
            return False
        h = hashlib.pbkdf2_hmac("sha256", str(pw or "").encode(), bytes.fromhex(rec["salt"]), rec["iter"]).hex()
        return hmac.compare_digest(h, rec["hash"])

    # ------------------------------------------------------------ sessioni
    def _save_sessions(self, force=False):
        now = time.time()
        if not force and now - self._saved < 60:
            return
        self._saved = now
        with self.lock:
            alive = {k: s for k, s in self.sessions.items() if now - s["seen"] <= (s.get("maxAge") or IDLE)}
            self.sessions = alive
            _write_json(self.f_sessions, alive)

    def _cookie(self, handler):
        for part in (handler.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "pylo_web":
                return v
        return None

    def _set_cookie(self, value, max_age):
        attrs = f"pylo_web={value}; Path={PREFIX}/; HttpOnly; Secure; SameSite=Strict"
        if max_age is not None:
            attrs += f"; Max-Age={max_age}"
        return {"Set-Cookie": attrs}

    def _ip(self, handler):
        ip = handler.client_address[0]
        if self.trust_proxy:
            ip = (handler.headers.get("X-Forwarded-For") or "").split(",")[0].strip() or ip
        return ip

    def gate(self, handler, method, path, body):
        """Gestisce entrata/uscita; per le altre richieste controlla la sessione. Non None = risposta già mandata."""
        if path == "/api/web/login" and method == "POST":
            with self.pw_lock:
                left = self._wait_left()
                if left:
                    handler._send(429, {"error": f"Troppi tentativi sbagliati: riprova tra {left // 60 + 1} minuti", "login": True})
                    return True
                if not self.has_password():
                    handler._send(503, {"error": "La password per l'iPad non è ancora stata impostata sul server", "login": True})
                    return True
                ok = self._check_pw(body.get("password"))
                f = _read_json(self.f_fails, {"n": 0, "last": 0})
                _write_json(self.f_fails, {"n": 0, "last": 0} if ok else {"n": f["n"] + 1, "last": time.time()})
            print(time.strftime("%Y-%m-%d %H:%M:%S"), "accesso", "ok" if ok else "SBAGLIATO", self._ip(handler),
                  (handler.headers.get("User-Agent") or "")[:80], flush=True)
            if not ok:
                handler._send(401, {"error": "Password sbagliata", "login": True})
                return True
            sid = secrets.token_urlsafe(32)
            max_age = REMEMBER if body.get("remember") else None
            with self.lock:
                self.sessions[_h(sid)] = {"seen": time.time(), "maxAge": max_age}
            self._save_sessions(force=True)
            handler._send(200, {"ok": True}, extra=self._set_cookie(sid, max_age))
            return True
        sid = self._cookie(handler)
        key = _h(sid) if sid else None
        with self.lock:
            s = self.sessions.get(key) if key else None
        if path == "/api/web/logout" and method == "POST":
            if s:
                with self.lock:
                    self.sessions.pop(key, None)
                self._save_sessions(force=True)
            handler._send(200, {"ok": True}, extra=self._set_cookie("", 0))
            return True
        now = time.time()
        if s and now - s["seen"] > (s.get("maxAge") or IDLE):
            with self.lock:
                self.sessions.pop(key, None)
            s = None
        if not s:
            handler._send(401, {"error": "Scrivi la password", "login": True})
            return True
        s["seen"] = now
        self._save_sessions()
        return None


def main():
    ap = argparse.ArgumentParser(description="Pylo nel browser (server)")
    ap.add_argument("--port", type=int, default=8811)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--data", required=True, help="cartella dei dati di questo Pylo (copia dell'archivio condiviso)")
    ap.add_argument("--hub", default="http://127.0.0.1:8810")
    ap.add_argument("--key-file", help="file con la chiave admin di Pylo Hub")
    ap.add_argument("--no-trust-proxy", action="store_true", help="non dietro un tunnel: ignora X-Forwarded-For")
    ap.add_argument("--set-password", action="store_true", help="imposta la password (la chiede, o la legge da stdin)")
    a = ap.parse_args()
    if a.set_password:
        pw = getpass.getpass("Nuova password: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
        if sys.stdin.isatty() and getpass.getpass("Ripetila: ") != pw:
            sys.exit("Le due password non coincidono")
        set_password(a.data, pw)
        print("Password impostata: le sessioni aperte sono state chiuse.")
        return
    if not a.key_file:
        sys.exit("serve --key-file")
    with open(a.key_file, encoding="utf-8") as f:
        key = f.read().strip()
    os.environ["TURNI_DATA"] = a.data
    os.environ["PYLO_NO_OLLAMA"] = "1"
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import server
    server.WEB = Web(a.data, a.hub, key, trust_proxy=not a.no_trust_proxy)
    httpd = server.serve(a.port, a.host)
    print(f"Pylo web su http://{a.host}:{a.port}{PREFIX}/", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
