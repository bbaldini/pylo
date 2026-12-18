"""Pylo Mobile, lato desktop: collegamento con Pylo Hub e prospetto suggerito.

- Pylo desktop avvia l'hub (per ora sul computer, in rete locale) e ogni 20 secondi si sincronizza: manda medici e turni
  dei mesi pubblicati, riceve richieste dai telefoni e disponibilità dei colleghi.
- Malattia e Legge 104: registrate subito (assenza, notte inclusa), non si rifiutano; i turni NON si spostano da soli.
- Ferie, desiderata, corsi/congressi: il responsabile approva o rifiuta (dal telefono o dal prospetto).
- La griglia definitiva cambia solo da «Prospetto suggerito» → «Applica alla griglia».
"""
import copy
import datetime as dt
import json
import os
import secrets
import socket
import threading
import urllib.error
import urllib.request
import sys
import uuid

import core

TYPE_LABEL = {"ferie": "Ferie", "malattia": "Malattia", "l104": "Legge 104", "desiderata": "Desiderata", "corso": "Corso / congresso"}
ABS_TYPE = {"ferie": "ferie", "malattia": "malattia", "l104": "L104", "corso": "corso/congresso"}
KIND_LABEL = {"libero": "libero", "vorrei": "vorrei il turno", "non_vorrei": "non vorrei il turno"}
MORNING = {"RESPO", "R1", "R2", "FG", "FM"}
WD = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]
MON = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"]


def surname_of(data, doc):
    d = next((x for x in data["doctors"] if x["id"] == doc), None)
    return d["name"].strip().split()[-1].upper() if d else str(doc)


def ext_name(v):
    return "Medicina A" if v == core.MEA else v[1:]


def fmt_day(iso):
    d = core.parse_date(iso)
    return f"{WD[d.weekday()]} {d.day} {MON[d.month - 1]}"


def cfg_of(data):
    c = data["settings"].setdefault("mobile", {})
    c.setdefault("enabled", False)
    c.setdefault("port", 8810)
    if c["port"] == 8790:                     # vecchia porta: era la stessa di Passaporta
        c["port"] = 8810
    c.setdefault("hubUrl", "")
    c.setdefault("months", [])
    if not c.get("adminKey"):
        c["adminKey"] = secrets.token_urlsafe(24)
    if "responsabile" not in c:
        c["responsabile"] = next((d["id"] for d in data["doctors"] if d["rules"].get("faRespo")), None)
    data.setdefault("requests", [])
    data.setdefault("mobileOutbox", [])
    data.setdefault("mobilePolls", [])
    return c


def builtin_hub():
    """Indirizzo di Pylo Hub scritto nell'app al momento della compilazione (static/hub-url.txt), oppure PYLO_HUB_URL."""
    u = os.environ.get("PYLO_HUB_URL", "").strip()
    if not u:
        here = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
        try:
            with open(os.path.join(here, "static", "hub-url.txt"), encoding="utf-8") as f:
                u = f.read().strip()
        except OSError:
            u = ""
    return u.rstrip("/") if u.startswith(("http://", "https://")) else ""


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))          # nessun pacchetto parte: serve solo a sapere l'indirizzo in rete
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class Mobile:
    def __init__(self, svc):
        self.svc = svc
        self.httpd = None
        self.error = None
        self.linked = {}
        self.last_sync = None
        self._kick = threading.Event()
        self._stop = threading.Event()
        self._sync_lock = threading.Lock()
        self._loop = None
        with svc.store.lock:
            cfg_of(svc.data)
            st = svc.data["settings"]
            if builtin_hub() and not self.cfg["hubUrl"] and not st.get("hubSetup"):
                # computer non ancora collegato a Pylo Hub (nuovo, o con dati di una versione vecchia): prima va
                # collegato e va scaricato l'archivio, altrimenti i suoi dati finirebbero sul server e sui telefoni
                st["hubSetup"] = "da-fare"
                svc.store.save(quiet=True)
        if self.cfg["enabled"]:
            self.start()

    @property
    def data(self):
        return self.svc.data

    @property
    def cfg(self):
        return cfg_of(self.svc.data)

    # ------------------------------------------------------------ avvio / arresto
    def base(self):
        return self.cfg["hubUrl"].rstrip("/") or f"http://127.0.0.1:{self.cfg['port']}"

    def public_url(self):
        return self.cfg["hubUrl"].rstrip("/") or f"http://{lan_ip()}:{self.cfg['port']}"

    def start(self):
        c = self.cfg
        self.error = None
        if not c["hubUrl"] and self.httpd is None:
            try:
                from hub import hub as hubmod
                self.httpd = hubmod.serve(os.path.join(self.svc.dir, "hub"), c["adminKey"], "0.0.0.0", int(c["port"]))
                threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
            except OSError as e:
                self.httpd = None
                self.error = f"Non riesco ad aprire la porta {c['port']}: {e}"
                return
        self._stop.clear()
        if not self._loop or not self._loop.is_alive():
            self._loop = threading.Thread(target=self._run, daemon=True)
            self._loop.start()
        self.kick()

    def stop(self):
        self._stop.set()
        self._kick.set()
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None

    def kick(self):
        self._kick.set()

    def _run(self):
        while not self._stop.is_set():
            try:
                self.sync()
            except Exception as e:  # noqa: BLE001
                self.error = f"Sincronizzazione non riuscita: {e}"
            self._kick.wait(20)
            self._kick.clear()

    def _call(self, path, body):
        req = urllib.request.Request(self.base() + path, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                     headers={"Content-Type": "application/json", "X-Pylo-Admin": self.cfg["adminKey"]})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:   # noqa: S310 (indirizzo scelto da noi)
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read()).get("error")
            except Exception:  # noqa: BLE001
                msg = None
            raise ValueError(msg or f"Pylo Hub ha risposto {e.code}") from None
        except urllib.error.URLError as e:
            raise ValueError(net_error(e)) from None

    # ------------------------------------------------------------ cosa vedono i telefoni
    def doctors_payload(self):
        resp = self.cfg.get("responsabile")
        return {d["id"]: {"name": d["name"], "surname": surname_of(self.data, d["id"]), "responsabile": d["id"] == resp,
                          "color": d.get("color") or "#5f7a2f"}
                for d in self.data["doctors"] if d.get("active", True)}

    def visible_months(self):
        """Mesi che i telefoni vedono: quelli pubblicati più tutti i mesi passati con dei turni (lo storico).
        I mesi da adesso in poi arrivano ai telefoni solo quando il responsabile li pubblica."""
        cur = dt.date.today().strftime("%Y-%m")
        past = {k[:7] for k, row in self.data["assignments"].items()
                if k[:7] < cur and isinstance(row, dict) and any(v for x, v in row.items() if not x.startswith("_"))}
        return sorted(set(self.cfg["months"]) | past)

    def publish_payload(self):
        data = self.data
        st = data["settings"]
        R = core.Rules(data)
        amap = data["assignments"]
        docs = {d["id"] for d in R.doctors}
        shifts = {d: [] for d in docs}
        team, festivi = {}, []
        months = self.visible_months()
        for ym in months:
            first = core.parse_date(ym + "-01")
            first, last = core.month_bounds(first)
            for d in core.daterange(first, last):
                iso = d.isoformat()
                row = amap.get(iso) or {}
                t = core.day_type(d, st)
                if t == "festivo" and d.weekday() != 6:
                    festivi.append(iso)
                tslots = []
                for s in core.day_slots(d, data):
                    who = row.get(s)
                    if not who:
                        continue
                    name = ext_name(who) if core.is_ext(who) else surname_of(data, who)
                    tslots.append({"slot": s, "label": core.SLOT_LABEL[s], "time": core.SLOT_TIME[s], "who": name})
                    if who in shifts:
                        shifts[who].append({"date": iso, "slot": s, "label": core.SLOT_LABEL[s], "time": core.SLOT_TIME[s],
                                            "hours": core.HOURS[s], "kind": "turno"})
                for doc, e in (row.get("_extra") or {}).items():
                    if doc in shifts:
                        t = e.get("type") if e.get("type") in core.EXTRA_TYPES else "N"
                        lab, tm, hh = core.EXTRA_TYPES[t]
                        alp = core.extra_kind(e) == "alp"
                        shifts[doc].append({"date": iso, "slot": "X" + t, "kind": "turno", "hours": hh,
                                            "label": f"{lab} a {e.get('place') or 'altro ospedale'} · {'Similalp' if alp else 'Esterna'}",
                                            "time": tm, "alp": alp})
                busy = {x for _, x in core._row_busy(row)}
                absent, rest = [], []
                for doc in sorted(docs):
                    if doc in busy:
                        continue
                    if (doc, iso) in R.absent:
                        absent.append(surname_of(data, doc))
                        shifts[doc].append({"date": iso, "kind": "assenza", "label": R.absent[(doc, iso)].capitalize()})
                    elif R.rest_reason(doc, d, amap):
                        rest.append(surname_of(data, doc))
                        shifts[doc].append({"date": iso, "kind": "riposo", "label": "A casa (riposo)"})
                    elif t != "festivo" and any(_ for _ in core._row_slots(row)):
                        act = core.fixed_activity(R, doc, d, row)
                        if act:
                            shifts[doc].append({"date": iso, "kind": "attivita", "label": act, "time": "8-14"})
                team[iso] = {"slots": tslots, "absent": absent, "rest": rest, "fest": t == "festivo", "note": row.get("_note", "")}
        for v in shifts.values():
            v.sort(key=lambda s: s["date"])
        return {"shifts": shifts, "team": team, "months": months, "festivi": festivi,
                "ward": st.get("wardName") or "Medicina D"}

    # ------------------------------------------------------------ sincronizzazione
    def sync(self):
        if self.cfg["hubUrl"] and self.data["settings"].get("hubSetup") == "da-fare":
            raise ValueError("prima va scaricato l'archivio condiviso dal server (Impostazioni → Archivio condiviso)")
        with self._sync_lock:
            with self.svc.store.lock:
                reqs = self.data["requests"]
                decisions = [{k: r.get(k) for k in ("id", "status", "outcome", "applied", "decidedBy", "decidedAt", "statusNote")}
                             for r in reqs if r.get("_dirty")]
                body = {"doctors": self.doctors_payload(), **self.publish_payload(), "decisions": decisions, "caps": ["l104"],
                        "announcements": list(self.data["mobileOutbox"]),
                        "closePolls": [r["id"] for r in reqs if r.get("applied")]}
                try:
                    body["previews"] = self.previews()
                except Exception as e:  # noqa: BLE001
                    print("anteprime", e, flush=True)
            res = self._call("/hub/api/sync", body)
            with self.svc.store.lock:
                sent = {d["id"]: d for d in decisions}
                for r in self.data["requests"]:
                    d = sent.get(r["id"])
                    if d and all(r.get(k) == v for k, v in d.items()):      # se nel frattempo è cambiata, la rimando
                        r.pop("_dirty", None)
                sent_a = {a["id"] for a in body["announcements"]}
                self.data["mobileOutbox"] = [a for a in self.data["mobileOutbox"] if a["id"] not in sent_a]
                local = {r["id"]: r for r in self.data["requests"]}
                for hr in res.get("requests", []):
                    lr = local.get(hr["id"])
                    if lr is None:
                        lr = {k: v for k, v in hr.items() if k != "preview"}
                        self.data["requests"].append(lr)
                    elif not lr.get("_dirty") and not lr.get("applied"):
                        for k in ("status", "decidedBy", "decidedAt", "statusNote"):
                            if hr.get(k) != lr.get(k):
                                lr[k] = hr.get(k)
                    if lr["status"] in ("registrata", "approvata") and not lr.get("effect"):
                        self.add_effect(lr)
                    if lr["status"] in ("rifiutata", "ritirata") and lr.get("effect") and not lr.get("applied"):
                        self.remove_effect(lr)
                if res.get("polls", []) != self.data["mobilePolls"]:
                    self._kick.set()                      # nuove disponibilità: ricalcolo subito le anteprime
                self.data["mobilePolls"] = res.get("polls", [])
                self.linked = res.get("linked", {})
                self.svc.store.save()
            self.last_sync = dt.datetime.now().isoformat(timespec="seconds")
            self.error = None
            return res

    # ------------------------------------------------------------ effetti di una richiesta su Pylo
    def _effect(self, r):
        if r["type"] in ABS_TYPE:
            return "absences", {"id": core.new_id(), "doc": r["doc"], "from": r["from"], "to": r["to"],
                                "type": ABS_TYPE[r["type"]], "note": ("Pylo Mobile. " + (r.get("note") or "")).strip(), "source": "req:" + r["id"]}
        kind = r.get("kind") or "libero"
        return "desiderata", {"id": core.new_id(), "doc": r["doc"], "from": r["from"], "to": r["to"], "kind": kind,
                              "slot": r.get("slot") or "any", "hard": kind == "libero", "note": r.get("note") or "",
                              "source": "telefono", "created": dt.datetime.now().isoformat(timespec="minutes"), "req": r["id"]}

    def add_effect(self, r, data=None):
        data = data if data is not None else self.data
        coll, item = self._effect(r)
        data[coll] = list(data[coll]) + [item]
        if data is self.data:
            r["effect"] = {"coll": coll, "id": item["id"]}

    def remove_effect(self, r):
        e = r.pop("effect", None)
        if e:
            self.data[e["coll"]] = [x for x in self.data[e["coll"]] if x["id"] != e["id"]]

    # ------------------------------------------------------------ prospetto suggerito
    def open_requests(self):
        return [r for r in self.data.get("requests", []) if not r.get("applied") and r["status"] in ("in_attesa", "approvata", "registrata")]

    def prospetto(self, decisions=None):
        """Cambi suggeriti per le richieste aperte, senza toccare la griglia.
        decisions {id: approve|reject|skip} per le richieste in attesa (reject/skip = non considerarla)."""
        decisions = decisions or {}
        data = self.data
        tmp = dict(data)
        tmp["absences"] = list(data["absences"])
        tmp["desiderata"] = list(data["desiderata"])
        tmp["assignments"] = copy.deepcopy(data["assignments"])
        items, affected = [], []
        for r in sorted(self.open_requests(), key=lambda r: (r["from"], r["created"])):
            dec = decisions.get(r["id"])
            active = not (r["status"] == "in_attesa" and dec in ("reject", "skip"))
            if r["status"] == "in_attesa" and active:
                self.add_effect(r, tmp)
            it = {"id": r["id"], "doc": r["doc"], "surname": surname_of(data, r["doc"]), "type": r["type"],
                  "typeLabel": TYPE_LABEL[r["type"]], "from": r["from"], "to": r["to"], "kind": r.get("kind"),
                  "note": r.get("note") or "", "status": r["status"], "decidable": r["status"] == "in_attesa",
                  "decision": dec if r["status"] == "in_attesa" else "approve", "changes": [], "noFit": False}
            items.append(it)
            if active and (r["type"] != "desiderata" or (r.get("kind") or "libero") == "libero"):
                for d in core.daterange(r["from"], r["to"]):
                    row = tmp["assignments"].get(d.isoformat()) or {}
                    for s in core.day_slots(d, tmp):
                        if row.get(s) == r["doc"]:
                            affected.append((d, s, r, it))
        R = core.Rules(tmp)
        amap = tmp["assignments"]
        polls = data.get("mobilePolls") or []
        affected.sort(key=lambda x: (x[0], core.ORDER.index(x[1])))
        for d, s, r, it in affected:
            iso = d.isoformat()
            row = amap.setdefault(iso, {})
            row[s] = None
            ch = {"date": iso, "day": fmt_day(iso), "slot": s, "label": core.SLOT_LABEL[s], "from": r["doc"],
                  "fromName": surname_of(data, r["doc"]), "to": None, "toName": "", "why": ""}
            if s in core.OPTIONAL:
                ch["why"] = "il RESPO non va sostituito"
            else:
                only = None
                if r["type"] == "malattia":
                    p = next((p for p in polls if p.get("request") == r["id"] and p["date"] == iso and p["slot"] == s), None)
                    only = {k for k, v in (p or {}).get("answers", {}).items() if v == "si"}
                best = self._pick(R, tmp, amap, d, s, only)
                if best:
                    if row.get("RESPO") == best and s != "RESPO":
                        row["RESPO"] = None
                        it["changes"].append({"date": iso, "day": fmt_day(iso), "slot": "RESPO", "label": "RESPO", "from": best,
                                              "fromName": surname_of(data, best), "to": None, "toName": "",
                                              "why": f"passa al {core.SLOT_LABEL[s]}"})
                    row[s] = best
                    ch["to"], ch["toName"] = best, surname_of(data, best)
                    ch["why"] = "ha dato disponibilità" if only else "libero, rispetta riposi e regole"
                else:
                    it["noFit"] = True
                    ch["why"] = ("nessuno ha ancora dato disponibilità: chiedi al reparto" if only is not None and not only
                                 else "nessun collega disponibile rispetta riposi e regole")
            it["changes"].append(ch)
        for it in items:
            it["text"] = self._text(it)
        return {"items": items, "changes": sum(len(i["changes"]) for i in items),
                "holes": sum(1 for i in items for c in i["changes"] if not c["to"] and c["slot"] not in core.OPTIONAL)}

    def _pick(self, R, tmp, amap, d, s, only=None):
        iso = d.isoformat()
        row = amap.get(iso) or {}
        busy = {x for k2, x in core._row_busy(row) if k2 != "RESPO"}     # chi fa il RESPO può passare a coprire
        first, last = core.month_bounds(d)
        cands = []
        for doc in R.doctors:
            k = doc["id"]
            if k in busy or (only is not None and k not in only):
                continue
            if not R.can_ever(k, s) or R.unavailable(k, d, amap):
                continue
            counts = {}
            for e in core.daterange(first, d - dt.timedelta(days=1)):
                for s2, x in core._row_slots(amap.get(e.isoformat()) or {}):
                    if x == k:
                        counts[s2] = counts.get(s2, 0) + 1
            if R.slot_block(k, s, d, counts, amap):
                continue
            if s in MORNING and core.fixed_activity(R, k, d, row):
                continue
            hours = core.hours_of(tmp, k, first, last, R, amap)[0]
            cands.append((R.soft_score(k, s, d) + (5 if row.get("RESPO") == k else 0), hours, k))
        cands.sort()
        return cands[0][2] if cands else None

    def _text(self, it):
        if it["type"] == "desiderata" and (it.get("kind") or "libero") != "libero":
            return "Preferenza per la generazione dei turni: nessun cambio ora"
        if not it["changes"]:
            return "Nessun turno da cambiare in quei giorni"
        if it["type"] == "malattia":
            return "Turni da coprire: " + "; ".join(f"{c['day']} {c['label']}" + (f" → {c['toName']} (ha detto sì)" if c["to"] else "")
                                                     for c in it["changes"] if c["slot"] not in core.OPTIONAL or c["to"])
        parts = [f"{c['day']} {c['label']} → {c['toName'] or ('nessuno' if c['slot'] in core.OPTIONAL else 'SCOPERTO')}" for c in it["changes"]]
        return ("Nessuna soluzione completa: " if it["noFit"] else "Prospetto: ") + "; ".join(parts)

    def previews(self):
        p = self.prospetto()
        return {i["id"]: {"text": i["text"], "noFit": i["noFit"]} for i in p["items"]}

    def apply(self, decisions):
        decisions = dict(decisions or {})
        for r in self.open_requests():                        # le richieste non decise restano fuori
            if r["status"] == "in_attesa" and decisions.get(r["id"]) not in ("approve", "reject"):
                decisions[r["id"]] = "skip"
        p = self.prospetto(decisions)
        now = dt.datetime.now().isoformat(timespec="seconds")
        n = 0
        with self.svc.store.lock:
            self.svc.store.snapshot("Prospetto suggerito")
            byid = {r["id"]: r for r in self.data["requests"]}
            for it in p["items"]:
                r = byid[it["id"]]
                dec = decisions.get(r["id"])
                if r["status"] == "in_attesa":
                    if dec == "skip":
                        continue
                    r["decidedBy"], r["decidedAt"] = "Pylo desktop", now
                    if dec == "reject":
                        r.update(status="rifiutata", applied=True, outcome="", _dirty=True)
                        n += 1
                        continue
                    r["status"] = "approvata"
                    self.add_effect(r)
                for c in it["changes"]:
                    row = self.data["assignments"].setdefault(c["date"], {})
                    row[c["slot"]] = c["to"]
                    lk = set(row.get("_locked", []))
                    (lk.add if c["to"] else lk.discard)(c["slot"])
                    row["_locked"] = sorted(lk)
                done = [f"{c['day']} {c['label']}: {c['toName']}" for c in it["changes"] if c["to"]]
                holes = [f"{c['day']} {c['label']}" for c in it["changes"] if not c["to"] and c["slot"] not in core.OPTIONAL]
                parts = []
                if done:
                    parts.append("Ti sostituiscono: " + "; ".join(done) + ".")
                if holes:
                    parts.append(("Il responsabile sta trovando chi copre: " if r["type"] == "malattia" else "Da concordare con il responsabile: ")
                                 + "; ".join(holes) + ".")
                r["outcome"] = " ".join(parts) or "Nessun turno da cambiare."
                r["applied"] = True
                r["_dirty"] = True
                n += 1
            self.svc.store.save()
        self.kick()
        return {"applied": n}

    def pending(self):
        """Richieste dai telefoni ancora da approvare o rifiutare (per la pagina Desiderata e assenze)."""
        return [{"id": r["id"], "doc": r["doc"], "surname": surname_of(self.data, r["doc"]), "type": r["type"],
                 "typeLabel": TYPE_LABEL.get(r["type"], r["type"]), "kind": KIND_LABEL.get(r.get("kind")) if r.get("kind") else None,
                 "slot": r.get("slot"), "from": r["from"], "to": r["to"], "note": r.get("note") or "", "created": r.get("created")}
                for r in self.data.get("requests", []) if r["status"] == "in_attesa"]

    def decide(self, rid, decision):
        """Approva o rifiuta dal computer. Approvata: entra in desiderata/assenze; la griglia cambia solo dal prospetto."""
        if decision not in ("approve", "reject"):
            raise ValueError("Scegli Approva o Rifiuta")
        with self.svc.store.lock:
            r = next((x for x in self.data["requests"] if x["id"] == rid), None)
            if not r or r["status"] != "in_attesa":
                raise ValueError("Richiesta già decisa o non trovata")
            r["decidedBy"], r["decidedAt"] = "Pylo desktop", dt.datetime.now().isoformat(timespec="seconds")
            if decision == "reject":
                r.update(status="rifiutata", applied=True, outcome="", _dirty=True)
            else:
                r.update(status="approvata", _dirty=True)
                self.add_effect(r)
            self.svc.store.save()
        self.kick()
        return {"ok": True}

    # ------------------------------------------------------------ azioni dal desktop
    def publish(self, month, announce=True):
        with self.svc.store.lock:
            c = self.cfg
            first_time = month not in c["months"]
            if first_time:
                c["months"] = sorted(set(c["months"]) | {month})
            if announce:
                m = core.MONTHS[int(month[5:7]) - 1].lower()
                self.data["mobileOutbox"].append({"id": uuid.uuid4().hex[:12], "title": f"Turni di {m} {month[:4]} pubblicati",
                                                  "body": "Li trovi in «I miei turni», anche in PDF e nel calendario del telefono.",
                                                  "at": dt.datetime.now().isoformat(timespec="seconds"),
                                                  "author": next((d["name"] for d in self.data["doctors"] if d["id"] == c.get("responsabile")), "Pylo"),
                                                  "kind": "turni", "month": month})
            self.svc.store.save()
        self.kick()
        return {"months": self.cfg["months"]}

    def unpublish(self, month):
        with self.svc.store.lock:
            self.cfg["months"] = [m for m in self.cfg["months"] if m != month]
            self.svc.store.save()
        self.kick()

    def invite(self, doc):
        self.sync()
        code = self._call("/hub/api/invite", {"doc": doc})["code"]
        return {"code": code, "url": f"{self.public_url()}/#join={code}", "base": self.public_url()}

    def revoke(self, doc):
        self._call("/hub/api/revoke", {"doc": doc})
        self.linked.pop(doc, None)

    def set(self, patch):
        with self.svc.store.lock:
            c = self.cfg
            was = c["enabled"]
            if "hubUrl" in patch:
                u = (patch["hubUrl"] or "").strip().rstrip("/")
                if u and not u.startswith(("http://", "https://")):
                    u = "https://" + u
                patch["hubUrl"] = u
            if "adminKey" in patch:
                patch["adminKey"] = (patch["adminKey"] or "").strip()
                if not patch["adminKey"]:
                    del patch["adminKey"]
            moved = any(k in patch and patch[k] != c.get(k) for k in ("port", "hubUrl", "adminKey"))
            for k in ("enabled", "responsabile", "port", "hubUrl", "adminKey"):
                if k in patch:
                    c[k] = patch[k]
            if moved:
                self.linked = {}
                self.error = None
            self.svc.store.save()
        if c["enabled"] and was and moved:                  # porta o indirizzo cambiati: riavvio l'hub
            self.stop()
            self.start()
        elif c["enabled"] and not was:
            self.start()
        elif was and not c["enabled"]:
            self.stop()
        else:
            self.kick()

    # ------------------------------------------------------------ primo avvio su un computer nuovo
    def hub_setup(self, archive, key=None, skip=False):
        """Collega questo computer a Pylo Hub con la chiave, scarica l'archivio e solo dopo accende i telefoni."""
        st = self.data["settings"]
        if skip:
            with self.svc.store.lock:
                st["hubSetup"] = "no"
                self.svc.store.save(quiet=True)
            return {"done": True}
        url = builtin_hub()
        if not url:
            raise ValueError("In questa versione di Pylo non c'è l'indirizzo di Pylo Hub")
        key = (key or "").strip()
        if not key:
            raise ValueError("Scrivi la chiave di Pylo Hub")
        old = {"hubUrl": self.cfg["hubUrl"], "adminKey": self.cfg["adminKey"]}
        self.set({"hubUrl": url, "adminKey": key})
        try:
            info = archive.info()
        except ValueError as e:
            self.set(old)
            if "chiave" in str(e):
                raise ValueError("Chiave sbagliata: controlla di averla copiata tutta") from None
            raise ValueError(f"Non riesco a raggiungere Pylo Hub: {e}") from None
        if not info.get("rev"):
            # chiave giusta ma archivio ancora vuoto: non mando niente, i dati restano quelli del server
            return {"done": False, "empty": True}
        archive.connect("server")                 # copia di sicurezza locale, poi i dati del server
        self.set({"enabled": True})               # adesso i telefoni ricevono i dati veri
        return {"done": True}

    def status(self):
        c = self.cfg
        open_n = len(self.open_requests())
        return {"enabled": c["enabled"], "url": self.public_url() if c["enabled"] else "", "error": self.error,
                "lastSync": self.last_sync, "linked": self.linked, "months": c["months"], "responsabile": c.get("responsabile"),
                "open": open_n, "pending": self.pending() if c["enabled"] else [], "port": c["port"], "local": not c["hubUrl"], "hubUrl": c["hubUrl"],
                "hubSetup": self.data["settings"].get("hubSetup"), "builtinHub": bool(builtin_hub()),
                "hasData": bool(self.data["assignments"])}


def net_error(e):
    """Messaggio comprensibile per un errore di rete verso Pylo Hub."""
    reason = getattr(e, "reason", e)
    if "CERTIFICATE_VERIFY_FAILED" in str(reason):
        return ("La rete di questo computer controlla le connessioni sicure con un proprio certificato "
                "e Pylo non riesce a verificarlo. Chiedi all'informatica se il certificato della rete è "
                f"installato in Windows ({reason})")
    return f"Server non raggiungibile ({reason})"
