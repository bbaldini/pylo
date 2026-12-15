"""Installa, avvia e prepara Ollama da solo, senza che l'utente debba fare niente.

Al primo avvio (se l'assistente usa Ollama) Pylo:
1. controlla se Ollama risponde;
2. se è installato ma spento, lo avvia;
3. se non c'è, lo scarica dalla pagina ufficiale (github.com/ollama/ollama/releases) e lo installa
   per l'utente corrente, senza permessi di amministratore;
4. scarica il modello (qualche GB, una volta sola).
Lo stato si legge con status() ed è mostrato in Impostazioni → Assistente e nel pannello di Pylo.
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

RELEASE = "https://github.com/ollama/ollama/releases/latest/download/"
DEFAULT_URL = "http://127.0.0.1:11434"

_lock = threading.Lock()
_state = {"phase": "idle", "message": "", "progress": None, "error": None, "model": None}
_thread = None


def _set(**kw):
    _state.update(kw)


def status():
    return dict(_state)


def busy():
    return _thread is not None and _thread.is_alive()


# ------------------------------------------------------------------ dove sta Ollama
def _home(*p):
    return os.path.join(os.path.expanduser("~"), *p)


def _local_dir():
    """Cartella in cui Pylo mette Ollama su Linux (niente sudo)."""
    base = os.environ.get("XDG_DATA_HOME") or _home(".local", "share")
    return os.path.join(base, "Pylo", "ollama")


def find():
    """Percorso di Ollama già installato (app o eseguibile), oppure None."""
    if sys.platform == "win32":
        la = os.environ.get("LOCALAPPDATA") or _home("AppData", "Local")
        for p in (os.path.join(la, "Programs", "Ollama", "ollama app.exe"), os.path.join(la, "Programs", "Ollama", "ollama.exe"),
                  os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Ollama", "ollama.exe")):
            if os.path.exists(p):
                return p
    elif sys.platform == "darwin":
        for p in ("/Applications/Ollama.app", _home("Applications", "Ollama.app")):
            if os.path.isdir(p):
                return p
    else:
        p = os.path.join(_local_dir(), "bin", "ollama")
        if os.path.exists(p):
            return p
        for p in ("/usr/local/bin/ollama", "/usr/bin/ollama"):
            if os.path.exists(p):
                return p
    return shutil.which("ollama")


def running(base=DEFAULT_URL, timeout=3):
    try:
        with urllib.request.urlopen(base.rstrip("/") + "/api/version", timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def _is_local(base):
    return any(h in (base or DEFAULT_URL) for h in ("127.0.0.1", "localhost", "[::1]"))


# ------------------------------------------------------------------ avvio
def start(path):
    """Avvia Ollama in sottofondo (resta acceso anche quando Pylo si chiude)."""
    if sys.platform == "win32":
        flags = 0x00000008 | 0x00000200 | 0x08000000     # DETACHED_PROCESS | NEW_PROCESS_GROUP | CREATE_NO_WINDOW
        cmd = [path] if path.lower().endswith("ollama app.exe") else [path, "serve"]
        subprocess.Popen(cmd, creationflags=flags, close_fds=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    elif sys.platform == "darwin" and path.endswith(".app"):
        subprocess.Popen(["open", "-g", "-a", path])
    else:
        _serve(path)


def _serve(path):
    """Avvia direttamente «ollama serve» (senza finestre né domande)."""
    log = open(os.path.join(tempfile.gettempdir(), "pylo-ollama.log"), "ab")
    subprocess.Popen([path, "serve"], start_new_session=True, stdout=log, stderr=log, stdin=subprocess.DEVNULL)


def _wait_up(base, seconds=60):
    t0 = time.time()
    while time.time() - t0 < seconds:
        if running(base, timeout=2):
            return True
        time.sleep(1.5)
    return False


# ------------------------------------------------------------------ scaricamento e installazione
def _download(url, dest, label):
    req = urllib.request.Request(url, headers={"User-Agent": "Pylo"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            _set(message=f"{label}: {done / 1e6:.0f} di {total / 1e6:.0f} MB" if total else f"{label}: {done / 1e6:.0f} MB",
                 progress=round(done * 100 / total) if total else None)


def install():
    """Scarica e installa Ollama per l'utente corrente. Restituisce il percorso da avviare."""
    tmp = tempfile.mkdtemp(prefix="pylo-ollama-")
    try:
        if sys.platform == "win32":
            exe = os.path.join(tmp, "OllamaSetup.exe")
            _download(RELEASE + "OllamaSetup.exe", exe, "Scarico Ollama")
            _set(message="Installo Ollama (un minuto)…", progress=None)
            subprocess.run([exe, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"], check=True,
                           creationflags=0x08000000, timeout=900,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        elif sys.platform == "darwin":
            z = os.path.join(tmp, "Ollama-darwin.zip")
            _download(RELEASE + "Ollama-darwin.zip", z, "Scarico Ollama")
            _set(message="Installo Ollama in Applicazioni…", progress=None)
            dest = "/Applications" if os.access("/Applications", os.W_OK) else _home("Applications")
            os.makedirs(dest, exist_ok=True)
            subprocess.run(["ditto", "-x", "-k", z, dest], check=True, timeout=600)
            subprocess.run(["xattr", "-dr", "com.apple.quarantine", os.path.join(dest, "Ollama.app")], check=False)
        else:
            arch = "arm64" if os.uname().machine in ("aarch64", "arm64") else "amd64"
            t = os.path.join(tmp, "ollama.tar.zst")
            _download(RELEASE + f"ollama-linux-{arch}.tar.zst", t, "Scarico Ollama")
            _set(message="Estraggo Ollama…", progress=None)
            dest = _local_dir()
            shutil.rmtree(dest, ignore_errors=True)
            os.makedirs(dest, exist_ok=True)
            _extract_zst(t, dest)
        p = find()
        if not p:
            raise RuntimeError("installazione finita ma Ollama non si trova")
        return p
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _extract_zst(src, dest):
    try:                                    # Python 3.14+
        from compression import zstd       # type: ignore
        import tarfile
        with zstd.open(src) as fz, tarfile.open(fileobj=fz, mode="r|") as tf:
            tf.extractall(dest, filter="data")
        return
    except ImportError:
        pass
    for cmd in (["tar", "--zstd", "-xf", src, "-C", dest], ["tar", "-I", "zstd", "-xf", src, "-C", dest]):
        if subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            return
    raise RuntimeError("per estrarre Ollama serve il programma zstd (sudo apt install zstd), "
                       "oppure installalo con: curl -fsSL https://ollama.com/install.sh | sh")


# ------------------------------------------------------------------ modello
def has_model(base, model):
    try:
        with urllib.request.urlopen(base.rstrip("/") + "/api/tags", timeout=5) as r:
            names = [m.get("name") for m in json.loads(r.read() or b"{}").get("models", [])]
        return any(n == model or n == model + ":latest" or n.split(":")[0] == model for n in names)
    except Exception:  # noqa: BLE001
        return False


def pull(base, model):
    req = urllib.request.Request(base.rstrip("/") + "/api/pull", data=json.dumps({"model": model, "stream": True}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    parts = {}
    with urllib.request.urlopen(req, timeout=7200) as r:
        for line in r:
            if not line.strip():
                continue
            ev = json.loads(line)
            if ev.get("error"):
                raise RuntimeError(ev["error"])
            if ev.get("digest") and ev.get("total"):
                parts[ev["digest"]] = (ev.get("completed") or 0, ev["total"])
            tot = sum(t for _, t in parts.values())
            done = sum(c for c, _ in parts.values())
            if tot:
                _set(message=f"Scarico il modello {model}: {done / 1e9:.1f} di {tot / 1e9:.1f} GB", progress=round(done * 100 / tot))
            if ev.get("status") == "success":
                return


# ------------------------------------------------------------------ tutto insieme, in sottofondo
def ensure(settings, force=False):
    """Prepara Ollama in sottofondo. force=True: anche se l'utente aveva tolto la preparazione automatica."""
    global _thread
    with _lock:
        if busy():
            return status()
        base = settings.get("ollamaUrl") or DEFAULT_URL
        model = settings.get("ollamaModel") or "qwen3.5:9b"
        _set(phase="check", message="Controllo Ollama…", progress=None, error=None, model=model)

        def run():
            try:
                if not running(base):
                    if not _is_local(base):
                        raise RuntimeError(f"Ollama non risponde all'indirizzo {base}")
                    path = find()
                    if not path:
                        _set(phase="install", message="Scarico Ollama…")
                        path = install()
                    _set(phase="start", message="Avvio Ollama…", progress=None)
                    start(path)
                    up = _wait_up(base, 30)
                    if not up and sys.platform == "darwin" and path.endswith(".app"):
                        # L'app Ollama può fermarsi su una finestra di benvenuto o chiedere la password per il
                        # terminale: avvio direttamente il server che sta dentro l'app.
                        cli = os.path.join(path, "Contents", "Resources", "ollama")
                        if os.path.exists(cli):
                            _set(message="Avvio Ollama (seconda prova)…")
                            _serve(cli)
                    if not up and not _wait_up(base, 60):
                        raise RuntimeError("Ollama è installato ma non si avvia. Prova a riavviare il computer.")
                if not has_model(base, model):
                    _set(phase="pull", message=f"Scarico il modello {model} (una volta sola, alcuni GB)…", progress=0)
                    pull(base, model)
                _set(phase="ready", message=f"Ollama è pronto con il modello {model}", progress=100, error=None)
            except Exception as e:  # noqa: BLE001
                _set(phase="error", error=str(e), message="Non sono riuscito a preparare Ollama", progress=None)
                print("Ollama:", e, flush=True)

        _thread = threading.Thread(target=run, daemon=True)
        _thread.start()
        return status()


def wanted(settings):
    """Pylo userà Ollama? (motore scelto, oppure automatico senza chiave di Claude)"""
    eng = settings.get("engine") or "auto"
    return eng == "ollama" or (eng == "auto" and not settings.get("apiKey"))
