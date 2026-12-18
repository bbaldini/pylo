"""Avvio dell'app: server locale + finestra nativa (WebView2 su Windows)."""
import os
import sys
import threading
import webbrowser

if sys.platform == "darwin":
    _root = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
else:
    _root = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
_new = os.path.join(_root, "Pylo")
for _old in (os.path.join(_root, "TurniMedicinaD"), os.path.join(_root, "TurniMedicinaA")):
    if not os.environ.get("TURNI_DATA") and os.path.isdir(_old) and not os.path.exists(_new):
        try:
            os.rename(_old, _new)      # la cartella dati aveva un vecchio nome
        except OSError:
            pass

if sys.stdout is None or sys.stderr is None:   # app senza console: log su file
    base = os.environ.get("TURNI_DATA") or _new
    os.makedirs(base, exist_ok=True)
    sys.stdout = sys.stderr = open(os.path.join(base, "turni.log"), "a", encoding="utf-8", buffering=1)

if getattr(sys, "frozen", False) and sys.platform != "win32" and not os.environ.get("SSL_CERT_FILE"):
    # App impacchettata su Mac/Linux: il Python incluso non trova i certificati del sistema e i download HTTPS
    # (Ollama, Pylo Hub sul NAS) fallirebbero con CERTIFICATE_VERIFY_FAILED. Uso quelli di certifi, inclusi nell'app.
    try:
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()
    except Exception:  # noqa: BLE001
        pass

if sys.platform == "win32":
    # Le reti degli ospedali spesso ispezionano l'HTTPS con un certificato aziendale installato in Windows.
    # Python da solo non lo riconosce (CERTIFICATE_VERIFY_FAILED: self-signed certificate in certificate chain):
    # con truststore i controlli dei certificati li fa Windows, come Edge e Chrome.
    try:
        import truststore
        truststore.inject_into_ssl()
    except Exception:  # noqa: BLE001
        pass

import server  # noqa: E402


def main():
    httpd = server.serve(0)
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        import webview
    except ImportError:
        webview = None
    if webview is None or os.environ.get("PYLO_BROWSER"):
        # senza finestra nativa (es. Linux): si apre nel browser e si chiude quando la pagina resta chiusa
        server.BROWSER_MODE = True
        print(f"Pylo è aperto su {url}  (chiudi la pagina o premi «Chiudi Pylo» per uscire)", flush=True)
        webbrowser.open(url)
        import time
        while not server.QUIT.wait(5):
            if server.LAST_PING and time.time() - server.LAST_PING > 90:
                break
        httpd.shutdown()
        return
    webview.create_window("Pylo · Turni Medicina D · 10° piano Ala Lunga", url, width=1440, height=920, min_size=(1000, 680),
                          maximized=True, text_select=True)
    webview.start(private_mode=False)
    httpd.shutdown()


if __name__ == "__main__":
    main()
