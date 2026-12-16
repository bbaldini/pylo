"""Archivio condiviso di Pylo sul Hub: lo stesso turni.json per tutti i computer.

Solo libreria standard, compatibile con Python 3.8 (gira sul NAS).

- L'archivio è un unico JSON compresso (gzip): archivio.json.gz. Ogni salvataggio aumenta il numero di versione (rev).
- Chi salva dice da quale versione è partito (base): se nel frattempo un altro computer ha salvato, il server risponde
  «conflitto» e il computer prima si aggiorna, unisce le modifiche e poi riprova. Così nessuno cancella il lavoro altrui.
- Copie di sicurezza compresse in archivio-copie/: una per ora negli ultimi 2 giorni, una al giorno fino a 90 giorni,
  poi una al mese. Pesano pochi KB l'una.
"""
import datetime as dt
import gzip
import json
import os
import re
import threading

COPY_RE = re.compile(r"^archivio-(\d{8})-(\d{2})\.json\.gz$")


class Conflict(Exception):
    def __init__(self, rev):
        super().__init__("Nel frattempo un altro computer ha salvato: aggiorno e riprovo")
        self.rev = rev


def pack(obj):
    return gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)


def unpack(raw):
    return json.loads(gzip.decompress(raw).decode("utf-8"))


class Archive:
    def __init__(self, data_dir):
        self.dir = data_dir
        self.path = os.path.join(data_dir, "archivio.json.gz")
        self.meta_path = os.path.join(data_dir, "archivio-info.json")
        self.copies = os.path.join(data_dir, "archivio-copie")
        self.lock = threading.RLock()
        self.meta = {"rev": 0, "savedAt": None, "by": None, "size": 0, "dataVersion": None}
        if os.path.exists(self.meta_path):
            try:
                with open(self.meta_path, encoding="utf-8") as f:
                    self.meta.update(json.load(f))
            except (OSError, ValueError):
                pass
        if self.meta["rev"] and not os.path.exists(self.path):
            self.meta["rev"] = 0

    def info(self):
        with self.lock:
            out = dict(self.meta)
            out["copies"] = len([n for n in os.listdir(self.copies) if COPY_RE.match(n)]) if os.path.isdir(self.copies) else 0
            return out

    def raw(self):
        """(meta, byte compressi) della versione attuale; byte None se l'archivio è vuoto."""
        with self.lock:
            if not self.meta["rev"]:
                return dict(self.meta), None
            with open(self.path, "rb") as f:
                return dict(self.meta), f.read()

    def save(self, data, base, by="", force=False):
        if not isinstance(data, dict) or "doctors" not in data or "assignments" not in data:
            raise ValueError("Archivio non valido")
        with self.lock:
            if not force and int(base or 0) != self.meta["rev"]:
                raise Conflict(self.meta["rev"])
            blob = pack(data)
            tmp = self.path + ".tmp"
            with open(tmp, "wb") as f:
                f.write(blob)
            os.replace(tmp, self.path)
            now = dt.datetime.now()
            self.meta = {"rev": self.meta["rev"] + 1, "savedAt": now.isoformat(timespec="seconds"), "by": str(by or "")[:80],
                         "size": len(blob), "dataVersion": data.get("version")}
            tmp = self.meta_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.meta, f)
            os.replace(tmp, self.meta_path)
            self._copy(blob, now)
            return dict(self.meta)

    # ------------------------------------------------------------ copie di sicurezza
    def _copy(self, blob, now):
        try:
            os.makedirs(self.copies, exist_ok=True)
            p = os.path.join(self.copies, "archivio-%s.json.gz" % now.strftime("%Y%m%d-%H"))
            with open(p + ".tmp", "wb") as f:
                f.write(blob)
            os.replace(p + ".tmp", p)          # l'ultima versione di ogni ora
            self.prune(now)
        except OSError as e:
            print("archivio: copia non riuscita", e, flush=True)

    def prune(self, now=None):
        """Tiene: tutte le copie orarie delle ultime 48 ore, poi l'ultima di ogni giorno fino a 90 giorni, poi l'ultima di ogni mese."""
        now = now or dt.datetime.now()
        files = []
        for n in os.listdir(self.copies):
            m = COPY_RE.match(n)
            if m:
                files.append((dt.datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H"), n))
        keep, seen = set(), set()
        for t, n in sorted(files, reverse=True):          # dalla più recente
            age = now - t
            if age <= dt.timedelta(hours=48):
                keep.add(n)
                continue
            group = ("d", t.date()) if age <= dt.timedelta(days=90) else ("m", t.year, t.month)
            if group not in seen:
                seen.add(group)
                keep.add(n)
        for _, n in files:
            if n not in keep:
                try:
                    os.remove(os.path.join(self.copies, n))
                except OSError:
                    pass
