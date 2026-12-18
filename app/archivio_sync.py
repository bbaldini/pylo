"""Archivio condiviso: Pylo desktop tiene i dati su Pylo Hub (NAS), così ogni computer vede gli stessi turni.

- Sul server va solo ciò che serve a tutti: medici, turni, storico, griglie, assenze, desiderata, richieste, regole.
  Restano sul computer: annulla (copie complete dei turni), conversazione con Pylo, allegati, chiave API,
  impostazioni di Ollama e del collegamento.
- Copia locale sempre aggiornata (turni.json): senza rete Pylo funziona e manda le modifiche appena può.
- Ogni computer ricorda l'ultima versione vista (base). Se un altro computer ha salvato nel frattempo, le modifiche
  si uniscono campo per campo (giorno per giorno, medico per medico); solo se due computer hanno cambiato
  la stessa cosa vince il server, e la versione locale resta in una copia.
"""
import copy
import datetime as dt
import gzip
import json
import os
import shutil
import socket
import threading
import urllib.error
import urllib.request

import core

LOCAL_TOP = {"undo", "chat", "attachments", "mobileOutbox"}
LOCAL_SETTINGS = {"apiKey", "model", "engine", "openaiKey", "openaiModel", "ollamaModel", "ollamaUrl", "ollamaAuto", "guideSeen", "archive", "mobile", "hubSetup"}
SHARED_MOBILE = ("months", "responsabile")      # i mesi pubblicati e il responsabile valgono per tutti
MISSING = object()
DATA_VERSION = core.default_data()["version"]


class Conflict(ValueError):
    def __init__(self):
        super().__init__("Un altro computer ha appena salvato: riprovo tra un attimo")


def shared(data):
    """La parte dell'archivio che va sul server (copia indipendente)."""
    out = {k: v for k, v in data.items() if k not in LOCAL_TOP and k != "settings"}
    st = {k: v for k, v in data["settings"].items() if k not in LOCAL_SETTINGS}
    m = data["settings"].get("mobile") or {}
    st["mobile"] = {k: m.get(k) for k in SHARED_MOBILE}
    out["settings"] = st
    return json.loads(json.dumps(out, ensure_ascii=False))


def apply(data, sh):
    """Mette nei dati locali la parte condivisa, senza toccare ciò che resta sul computer."""
    for k in list(data):
        if k not in LOCAL_TOP and k != "settings" and k not in sh:
            del data[k]
    for k, v in sh.items():
        if k != "settings":
            data[k] = copy.deepcopy(v)
    st = data["settings"]
    for k in [k for k in st if k not in LOCAL_SETTINGS and k not in sh.get("settings", {})]:
        del st[k]
    for k, v in sh.get("settings", {}).items():
        if k == "mobile":
            st.setdefault("mobile", {}).update({x: v.get(x) for x in SHARED_MOBILE if x in v})
        elif k not in LOCAL_SETTINGS:
            st[k] = copy.deepcopy(v)
    core.migrate(data)


def _by_id(x):
    return isinstance(x, list) and all(isinstance(i, dict) and "id" in i for i in x) and len({i["id"] for i in x}) == len(x)


def merge3(base, local, server, conflicts, path=""):
    """Unione a tre vie: le modifiche locali e quelle del server si sommano; sulla stessa cosa vince il server."""
    if local == base:
        return server
    if server == base or server == local:
        return local
    if isinstance(local, dict) and isinstance(server, dict):
        b = base if isinstance(base, dict) else {}
        out = {}
        for k in list(server) + [k for k in local if k not in server]:
            v = merge3(b.get(k, MISSING), local.get(k, MISSING), server.get(k, MISSING), conflicts, path + "/" + str(k))
            if v is not MISSING:
                out[k] = v
        return out
    if _by_id(local) and _by_id(server) and (base is MISSING or _by_id(base)):
        b = {i["id"]: i for i in base} if base is not MISSING else {}
        lo = {i["id"]: i for i in local}
        sv = {i["id"]: i for i in server}
        out = []
        for iid in [i["id"] for i in server] + [i["id"] for i in local if i["id"] not in sv]:
            v = merge3(b.get(iid, MISSING), lo.get(iid, MISSING), sv.get(iid, MISSING), conflicts, path + "#" + str(iid))
            if v is not MISSING:
                out.append(v)
        return out
    conflicts.append(path or "/")
    return server if server is not MISSING else local


class ArchiveSync:
    def __init__(self, svc, mobile):
        self.svc = svc
        self.mobile = mobile
        self.state_path = os.path.join(svc.dir, "archivio-base.json.gz")
        self.base, self.rev, self.hub = None, 0, ""
        self.error = None
        self.notice = None
        self.last_sync = None
        self.changes = 0               # cresce quando arrivano dati da un altro computer: la pagina si ricarica
        self._kick = threading.Event()
        self._lock = threading.Lock()
        self._loop = None
        self._load_state()
        svc.store.on_save = self.kick
        if self.enabled:
            self.start()

    # ------------------------------------------------------------ impostazioni e stato
    @property
    def data(self):
        return self.svc.data

    @property
    def cfg(self):
        return self.data["settings"].setdefault("archive", {"enabled": False})

    @property
    def enabled(self):
        return bool(self.cfg.get("enabled")) and bool(self.mobile.cfg.get("hubUrl"))

    def _load_state(self):
        try:
            with gzip.open(self.state_path, "rt", encoding="utf-8") as f:
                st = json.load(f)
            self.base, self.rev, self.hub = st["data"], int(st["rev"]), st.get("hub", "")
        except (OSError, ValueError, KeyError):
            self.base, self.rev, self.hub = None, 0, ""

    def _save_state(self):
        tmp = self.state_path + ".tmp"
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            json.dump({"rev": self.rev, "hub": self.hub, "data": self.base}, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, self.state_path)

    def status(self):
        pending = False
        if self.enabled and self.base is not None:
            with self.svc.store.lock:
                pending = shared(self.data) != self.base
        return {"enabled": self.enabled, "hubConfigured": bool(self.mobile.cfg.get("hubUrl")), "hubUrl": self.mobile.cfg.get("hubUrl", ""),
                "rev": self.rev, "lastSync": self.last_sync, "error": self.error, "notice": self.notice, "pending": pending}

    # ------------------------------------------------------------ rete
    def _req(self, method, path, body=None, timeout=20):
        c = self.mobile.cfg
        url = c["hubUrl"].rstrip("/") + path
        headers = {"X-Pylo-Admin": c["adminKey"], "Accept-Encoding": "gzip"}
        data = None
        if body is not None:
            data = gzip.compress(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6)
            headers.update({"Content-Type": "application/json", "Content-Encoding": "gzip"})
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310 (indirizzo scelto da noi)
                raw = r.read()
                if (r.headers.get("Content-Encoding") or "").lower() == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw)
        except urllib.error.HTTPError as e:
            if e.code == 409:
                raise Conflict() from None
            if e.code == 404:
                raise ValueError("Pylo Hub sul server è di una versione vecchia: va aggiornato per l'archivio condiviso") from None
            try:
                msg = json.loads(e.read()).get("error")
            except Exception:  # noqa: BLE001
                msg = None
            raise ValueError(msg or f"Pylo Hub ha risposto {e.code}") from None
        except urllib.error.URLError as e:
            from mobile import net_error
            raise ValueError(net_error(e)) from None

    def info(self):
        """Cosa c'è sul server, per la scelta iniziale."""
        if not self.mobile.cfg.get("hubUrl"):
            raise ValueError("Prima scrivi l'indirizzo e la chiave di Pylo Hub (Impostazioni → Pylo Mobile → Server)")
        return self._req("GET", "/hub/api/archive/info")

    def _push(self, sh, base, force=False):
        res = self._req("POST", "/hub/api/archive", {"data": sh, "base": base, "by": socket.gethostname(), "force": force}, timeout=60)
        self.base, self.rev, self.hub = sh, int(res["rev"]), self.mobile.cfg["hubUrl"]
        self._save_state()

    # ------------------------------------------------------------ collegamento
    def connect(self, mode):
        """mode: server (prendo i dati del server), local (mando sul server i dati di questo computer), off."""
        with self._lock:
            if mode == "off":
                with self.svc.store.lock:
                    self.cfg["enabled"] = False
                    self.svc.store.save()
                return self.status()
            if mode == "server":
                res = self._req("GET", "/hub/api/archive", timeout=60)
                if not res.get("data"):
                    raise ValueError("Sul server non c'è ancora un archivio: carica quello di questo computer")
                self._check_version(res["data"])
                self._backup_local("prima-archivio-condiviso")
                with self.svc.store.lock:
                    apply(self.data, res["data"])
                    self.svc.store.save(quiet=True)
                self.base, self.rev, self.hub = shared(self.data), int(res["rev"]), self.mobile.cfg["hubUrl"]
                self._save_state()
                self.changes += 1
            elif mode == "local":
                info = self._req("GET", "/hub/api/archive/info")
                with self.svc.store.lock:
                    sh = shared(self.data)
                self._push(sh, info["rev"], force=True)
            else:
                raise ValueError("Scelta non valida")
            with self.svc.store.lock:
                self.cfg["enabled"] = True
                self.data["settings"]["hubSetup"] = "fatto"      # primo collegamento finito: i telefoni possono partire
                self.svc.store.save(quiet=True)
            self.error, self.notice = None, None
            self.last_sync = dt.datetime.now().isoformat(timespec="seconds")
        self.start()
        return self.status()

    def _backup_local(self, label):
        p = self.svc.store.path
        if os.path.exists(p):
            shutil.copy2(p, f"{p}.{label}-{dt.datetime.now():%Y%m%d-%H%M%S}")

    def _check_version(self, sh):
        if int(sh.get("version") or 0) > DATA_VERSION:
            raise ValueError("I dati sul server sono di una versione di Pylo più nuova: aggiorna Pylo su questo computer")

    # ------------------------------------------------------------ sincronizzazione
    def start(self):
        if not self._loop or not self._loop.is_alive():
            self._loop = threading.Thread(target=self._run, daemon=True)
            self._loop.start()
        self.kick()

    def kick(self):
        self._kick.set()

    def _run(self):
        while True:
            again = False
            if self.enabled:
                try:
                    again = self.sync()
                    self.error = None
                except Conflict:
                    again = True
                except Exception as e:  # noqa: BLE001
                    self.error = str(e)
            if again:
                continue
            if self._kick.wait(20):
                self._kick.clear()
                self._kick.wait(1.5)          # raccolgo le modifiche fatte di fila
                self._kick.clear()

    def sync(self):
        """Un giro: scarica se il server è cambiato, unisce, manda. True = c'è da fare un altro giro subito."""
        with self._lock:
            if not self.enabled:
                return False
            if self.base is None or self.hub != self.mobile.cfg["hubUrl"]:
                raise ValueError("Archivio condiviso da ricollegare: Impostazioni → Archivio condiviso")
            res = self._req("GET", f"/hub/api/archive?rev={self.rev}", timeout=60)
            now = dt.datetime.now().isoformat(timespec="seconds")
            if res.get("rev") == self.rev:
                with self.svc.store.lock:
                    sh = shared(self.data)
                if sh != self.base:
                    self._push(sh, self.rev)
                self.last_sync = now
                return False
            server = res.get("data")
            if not server:
                raise ValueError("L'archivio sul server è sparito: ricollegalo da Impostazioni → Archivio condiviso")
            self._check_version(server)
            conflicts = []
            with self.svc.store.lock:
                local = shared(self.data)
                merged = merge3(self.base, local, server, conflicts)
                if conflicts:
                    self._backup_local("prima-di-unire")
                if merged != local:
                    apply(self.data, merged)
                    self.svc.store.save(quiet=True)
                    self.changes += 1
                merged = shared(self.data)
            self.base, self.rev = server, int(res["rev"])
            self._save_state()
            if conflicts:
                self.notice = (f"{res.get('by') or 'Un altro computer'} ha cambiato le stesse cose ({len(conflicts)}): "
                               "ho tenuto la versione del server. La tua è salvata nella cartella dei dati.")
            if merged != server:
                self._push(merged, self.rev)
            self.last_sync = now
            return False
