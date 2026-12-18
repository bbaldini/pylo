"""Operazioni sui dati usate sia dall'interfaccia sia dall'assistente (Pylo)."""
import base64
import datetime as dt
import json
import os
import re
import zipfile
import io

import core
import excel_io


class Service:
    def __init__(self, data_dir):
        self.dir = data_dir
        self.att_dir = os.path.join(data_dir, "allegati")
        os.makedirs(self.att_dir, exist_ok=True)
        self.store = core.Store(os.path.join(data_dir, "turni.json"))

    @property
    def data(self):
        return self.store.data

    def doc_id(self, x):
        """Accetta iniziali, cognome o nome completo."""
        if x in (None, "", "-", "nessuno"):
            return None
        al = excel_io.doctor_aliases(self.data)
        ids = excel_io.match_doctors(x, al)
        if len(ids) != 1:
            raise ValueError(f"Medico non riconosciuto: {x}. Medici: " + ", ".join(f'{d["initials"]} ({d["name"]})' for d in self.data["doctors"]))
        return ids[0]

    # ------------------------------------------------------------ turni
    def assign(self, date, slot, doc, lock=True, snapshot=True, force=False):
        d = core.parse_date(date)
        slots = core.day_slots(d, self.data)
        if slot not in slots:
            if slot in core.NIGHTS:
                raise ValueError(f"La notte {core.SLOT_LABEL[slot]} del {d.strftime('%d/%m/%Y')} non è nella griglia guardie del reparto: aggiungila prima alla griglia.")
            raise ValueError(f"Il {d.strftime('%d/%m/%Y')} i turni sono: {', '.join(core.SLOT_LABEL[s] for s in slots)}")
        if doc and str(doc).startswith("~"):
            doc = "~" + str(doc)[1:].strip().upper()
            if doc in ("~MEA", "~MEDICINA A"):
                doc = core.MEA
        else:
            doc = self.doc_id(doc) if doc else None
        with self.store.lock:
            if snapshot:
                self.store.snapshot(f"Modifica {d.strftime('%d/%m')} {core.SLOT_LABEL[slot]}")
            row = self.data["assignments"].setdefault(d.isoformat(), {s: None for s in slots})
            # se la persona era già in un altro turno quel giorno, lo libera
            if doc and not core.is_ext(doc):
                for s in slots:
                    if s != slot and row.get(s) == doc:
                        row[s] = None
            row[slot] = doc
            ok = set(row.get("_ok", []))
            (ok.add if (force and doc) else ok.discard)(slot)      # eccezione concordata: le regole personali non vengono segnalate
            if ok:
                row["_ok"] = sorted(ok)
            else:
                row.pop("_ok", None)
            lk = set(row.get("_locked", []))
            (lk.add if (lock and doc) else lk.discard)(slot)
            row["_locked"] = sorted(lk)
            self.store.save()
        return self.month_issues(d)

    def set_lock(self, date, slot, locked):
        with self.store.lock:
            row = self.data["assignments"].setdefault(core.parse_date(date).isoformat(), {})
            lk = set(row.get("_locked", []))
            (lk.add if locked else lk.discard)(slot)
            row["_locked"] = sorted(lk)
            self.store.save()

    def set_note(self, date, note):
        with self.store.lock:
            row = self.data["assignments"].setdefault(core.parse_date(date).isoformat(), {})
            row["_note"] = note
            self.store.save()

    def swap(self, d1, s1, d2, s2):
        d1, d2 = core.parse_date(d1).isoformat(), core.parse_date(d2).isoformat()
        with self.store.lock:
            self.store.snapshot(f"Scambio {d1} {s1} ⇄ {d2} {s2}")
            a = self.data["assignments"].setdefault(d1, {})
            b = self.data["assignments"].setdefault(d2, {})
            a[s1], b[s2] = b.get(s2), a.get(s1)
            for row, s in ((a, s1), (b, s2)):
                row["_locked"] = sorted(set(row.get("_locked", [])) | {s})
            self.store.save()
        return core.validate(self.data, min(d1, d2), max(d1, d2)) + core.validate(
            self.data, core.parse_date(max(d1, d2)) + dt.timedelta(days=1), core.parse_date(max(d1, d2)) + dt.timedelta(days=1))

    def generate(self, start, end, keep_locked=True):
        start, end = core.parse_date(start), core.parse_date(end)
        gf = self.data["settings"].get("generateFrom")
        if gf:
            gf = core.parse_date(gf)
            if end < gf:
                raise ValueError(f"I turni prima del {gf.strftime('%d/%m/%Y')} vengono dal foglio del reparto e non si rigenerano: "
                                 f"la generazione automatica parte da {core.MONTHS[gf.month - 1].lower()} {gf.year}. Puoi sempre correggerli a mano.")
            start = max(start, gf)
        with self.store.lock:
            self.store.snapshot(f"Generazione {start.strftime('%d/%m/%Y')} – {end.strftime('%d/%m/%Y')}")
            if not keep_locked:
                for d in core.daterange(start, end):
                    row = self.data["assignments"].get(d.isoformat())
                    if row:
                        row["_locked"] = []
            g = core.Generator(self.data)
            if (end - start).days > 40:
                g.generate_by_month(start, end)
            else:
                self.data["assignments"].update(g.generate(start, end))
            self.store.save()
        return core.validate(self.data, start, end)

    def clear(self, start, end, keep_locked=True):
        with self.store.lock:
            self.store.snapshot("Svuota periodo")
            for d in core.daterange(start, end):
                iso = d.isoformat()
                row = self.data["assignments"].get(iso)
                if not row:
                    continue
                if keep_locked and row.get("_locked"):
                    self.data["assignments"][iso] = {k: v for k, v in row.items() if k in row["_locked"] or k.startswith("_")}
                else:
                    self.data["assignments"].pop(iso, None)
            self.store.save()

    def month_issues(self, d):
        d = core.parse_date(d)
        first = d.replace(day=1)
        last = (first.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        return core.validate(self.data, first, last)

    def availability(self, date):
        d = core.parse_date(date)
        R = core.Rules(self.data)
        out = {}
        for doc in R.doctors:
            why = R.unavailable(doc["id"], d, self.data["assignments"])
            out[doc["id"]] = {"name": doc["name"], "unavailable": why,
                              "blocked": {s: R.slot_block(doc["id"], s, d, None, self.data["assignments"]) for s in core.day_slots(d, self.data)}}
        nxt = self.data["assignments"].get((d + dt.timedelta(days=1)).isoformat()) or {}
        return {"date": d.isoformat(), "tipo_giorno": core.day_type(d, self.data["settings"]), "slots": core.day_slots(d, self.data), "doctors": out,
                "nota": "Riposi: notte feriale -> a casa il giorno dopo; notte prefestiva -> i due giorni dopo; notte festiva -> il giorno prima e il giorno dopo.",
                "domani": {k: v for k, v in nxt.items() if not k.startswith("_")}}

    # ------------------------------------------------------------ turni extra e attività
    def set_extra(self, doc, date, typ="N", place="", remove=False, kind="ist", replace=None):
        """Turno in altro ospedale. `replace` = medico del turno che si sta modificando (si toglie a lui e va a `doc`)."""
        d = core.parse_date(date)
        did = self.doc_id(doc)
        with self.store.lock:
            self.store.snapshot(f"Turno extra {did} {d.strftime('%d/%m')}")
            row = self.data["assignments"].setdefault(d.isoformat(), {})
            ex = row.setdefault("_extra", {})
            if remove:
                ex.pop(did, None)
            else:
                if typ not in core.EXTRA_TYPES:
                    raise ValueError("tipo: N (notte 20-8), G (giorno 8-20) o M (mattina 8-14)")
                if kind not in ("ist", "alp"):
                    raise ValueError("prestazione: ist (esterna istituzionale) o alp (Similalp)")
                if replace and self.doc_id(replace) != did:
                    ex.pop(self.doc_id(replace), None)
                ex[did] = {"type": typ, "place": (place or "").strip() or "altro ospedale", "kind": kind}
                for s, x in list(row.items()):
                    if not s.startswith("_") and x == did:
                        row[s] = None
            if not ex:
                row.pop("_extra", None)
            self.store.save()
        return core.validate(self.data, d - dt.timedelta(days=2), d + dt.timedelta(days=2))

    def set_activity(self, doc, date, activity):
        d = core.parse_date(date)
        did = self.doc_id(doc)
        with self.store.lock:
            self.store.snapshot(f"Attività {did} {d.strftime('%d/%m')}")
            row = self.data["assignments"].setdefault(d.isoformat(), {})
            att = row.setdefault("_att", {})
            if activity:
                att[did] = activity
            else:
                att.pop(did, None)
            if not att:
                row.pop("_att", None)
            self.store.save()

    # ------------------------------------------------------------ elenco delle attività (mattine 8-14)
    def upsert_activity_type(self, item):
        name = (item.get("name") or "").strip()
        if not name:
            raise ValueError("Serve il nome dell'attività")
        with self.store.lock:
            lst = self.data["settings"].setdefault("activities", [])
            ex = next((a for a in lst if a["id"] == item.get("id")), None)
            if any(a["name"].lower() == name.lower() and a is not ex for a in lst):
                raise ValueError("Esiste già un'attività con questo nome")
            if ex:
                old = ex["name"]
                ex.update(name=name, hours=float(item.get("hours") or ex.get("hours") or 6), time=item.get("time") or ex.get("time") or "8-14")
                if old != name:                       # rinomina anche dove era già assegnata
                    for row in self.data["assignments"].values():
                        for k, v_ in list((row.get("_att") or {}).items()):
                            if v_ == old:
                                row["_att"][k] = name
                    for doc in self.data["doctors"]:
                        imp = doc["rules"].get("impegniFissi") or {}
                        for k, v_ in list(imp.items()):
                            if v_ == old:
                                imp[k] = name
            else:
                ex = {"id": core.new_id(), "name": name, "time": item.get("time") or "8-14", "hours": float(item.get("hours") or 6)}
                lst.append(ex)
            self.store.save()
            return ex

    def delete_activity_type(self, aid):
        with self.store.lock:
            lst = self.data["settings"].setdefault("activities", [])
            self.data["settings"]["activities"] = [a for a in lst if a["id"] != aid]
            self.store.save()

    # ------------------------------------------------------------ medici
    def upsert_doctor(self, doc):
        with self.store.lock:
            docs = self.data["doctors"]
            ex = next((d for d in docs if d["id"] == doc.get("id")), None)
            if ex:
                for k in ("name", "initials", "color", "active", "note", "exemptions"):
                    if k in doc:
                        ex[k] = doc[k]
                ex["rules"].update(doc.get("rules") or {})
            else:
                ini = (doc.get("initials") or "").strip().upper()
                if not ini or not doc.get("name"):
                    raise ValueError("Servono nome e iniziali")
                if any(d["id"] == ini for d in docs):
                    raise ValueError("Iniziali già usate da un altro medico")
                r = dict(core.DEFAULT_RULES)
                r.update(doc.get("rules") or {})
                new = {"id": ini, "initials": ini, "name": doc["name"].strip(),
                       "color": doc.get("color") or core.PALETTE[len(docs) % len(core.PALETTE)],
                       "active": True, "rules": r, "exemptions": doc.get("exemptions", []), "note": doc.get("note", "")}
                docs.append(new)
                moved = self._claim_external(new)
                self.store.save()
                return {"id": ini, "moved": moved}
            self.store.save()
        return {"id": doc.get("id")}

    def _claim_external(self, doc):
        """Un medico nuovo era già nei turni importati come esterno («~ROSSI»): da ora quei turni sono suoi."""
        al = excel_io.doctor_aliases({"doctors": [doc]})
        moved = 0
        for coll in ("assignments", "history"):
            for row in self.data[coll].values():
                for k, v in list(row.items()):
                    if not k.startswith("_") and core.is_ext(v) and v[1:].upper() not in ("MEA", "MEDICINA A") \
                            and excel_io.match_doctors(v[1:], al):
                        row[k] = doc["id"]
                        moved += 1
                ex = row.get("_extra")
                if isinstance(ex, dict):
                    for name in [n for n in ex if n not in (doc["id"],) and excel_io.match_doctors(n, al)]:
                        ex[doc["id"]] = ex.pop(name)
        for f in self.data.get("historyFiles", []):
            if f.get("external"):
                f["external"] = [n for n in f["external"] if not excel_io.match_doctors(n, al)]
        return moved

    def delete_doctor(self, doc_id):
        with self.store.lock:
            self.data["doctors"] = [d for d in self.data["doctors"] if d["id"] != doc_id]
            self.store.save()

    # ------------------------------------------------------------ desiderata e assenze
    def add_absence(self, doc, start, end, kind="ferie", note=""):
        with self.store.lock:
            a = {"id": core.new_id(), "doc": self.doc_id(doc), "from": core.parse_date(start).isoformat(),
                 "to": core.parse_date(end or start).isoformat(), "type": kind or "ferie", "note": note or ""}
            self.data["absences"].append(a)
            self.store.save()
        return a

    def add_desiderata(self, doc, start, end, kind, slot="any", hard=False, note="", source="manuale"):
        if kind not in ("libero", "vorrei", "non_vorrei"):
            raise ValueError("tipo deve essere libero, vorrei o non_vorrei")
        with self.store.lock:
            w = {"id": core.new_id(), "doc": self.doc_id(doc), "from": core.parse_date(start).isoformat(),
                 "to": core.parse_date(end or start).isoformat(), "kind": kind, "slot": slot or "any",
                 "hard": bool(hard), "note": note or "", "source": source,
                 "created": dt.datetime.now().isoformat(timespec="minutes")}
            self.data["desiderata"].append(w)
            self.store.save()
        return w

    def remove(self, coll, item_id):
        with self.store.lock:
            before = len(self.data[coll])
            self.data[coll] = [x for x in self.data[coll] if x["id"] != item_id]
            self.store.save()
            return before != len(self.data[coll])

    # ------------------------------------------------------------ storico
    def import_history(self, name, raw, target="turni"):
        """target: auto (mesi passati nello storico, da questo mese in poi nei turni), storico, turni."""
        out, absences, grid, rullo, rep, grids = excel_io.parse_history(name, raw, self.data)
        fid = core.new_id()
        with open(os.path.join(self.att_dir, fid + ".txt"), "w", encoding="utf-8") as f:
            f.write(excel_io.grids_to_text(grids))
        cut = dt.date.today().replace(month=1, day=1).isoformat()      # auto: dall'anno in corso in poi nei turni, gli anni prima nello storico
        n_hist = n_cur = 0
        with self.store.lock:
            self.store.snapshot(f"Importazione {name}")
            for iso, row in out.items():
                to_cur = target == "turni" or (target == "auto" and iso >= cut)
                if to_cur:
                    row = dict(row)
                    row["_locked"] = [k for k in row if not k.startswith("_") and row[k]]
                    row["_ok"] = list(row["_locked"])                  # turni reali: già concordati
                    row["_file"] = fid
                    self.data["assignments"][iso] = row
                    n_cur += 1
                else:
                    row = dict(row)
                    row["_file"] = fid
                    self.data["history"][iso] = row
                    n_hist += 1
            core._fix_vitale_luglio_2026(self.data)          # l'Excel ha «notte Spoke» tutti i giorni: restano i turni veri
            # griglia guardie dei mesi importati (le notti che toccavano al reparto)
            months = sorted({iso[:7] for iso in out})
            for ym in months:
                g = self.data["grid"].setdefault(ym, {"set": False, "days": {}, "split": []})
                if sum(1 for iso in out if iso[:7] == ym) >= 25:      # mese completo nel file
                    g["set"] = True
                for iso, sl in grid.items():
                    if iso[:7] == ym:
                        g["days"][iso] = sorted(set(g["days"].get(iso, []) + sl))
                for iso, row in out.items():
                    if iso[:7] == ym and row.get("FM"):
                        g.setdefault("split", []).append(iso)
                    for s in ("P", "PP"):
                        if iso[:7] == ym and str(row.get(s) or "").upper() in ("~MEA", "~MEDICINA A"):
                            row[s] = core.MEA
                            g["mea"] = sorted(set(g.get("mea", [])) | {iso})
            # assenze: giorni consecutivi uniti
            absences.sort(key=lambda a: (a["doc"], a["type"], a["date"]))
            merged = []
            for a in absences:
                if merged and merged[-1]["doc"] == a["doc"] and merged[-1]["type"] == a["type"] and \
                        core.parse_date(a["date"]) - core.parse_date(merged[-1]["to"]) <= dt.timedelta(days=1):
                    merged[-1]["to"] = max(merged[-1]["to"], a["date"])
                else:
                    merged.append({"id": core.new_id(), "doc": a["doc"], "from": a["date"], "to": a["date"],
                                   "type": a["type"], "note": "da " + name, "source": fid})
            existing = {(a["doc"], a["from"], a["to"]) for a in self.data["absences"]}
            self.data["absences"] += [a for a in merged if (a["doc"], a["from"], a["to"]) not in existing]
            for cat, per in rullo.items():
                for doc, dates in per.items():
                    cur = self.data["rullo"].setdefault(cat, {}).setdefault(doc, [])
                    self.data["rullo"][cat][doc] = sorted(set(cur + dates))
            self.data["historyFiles"].append({"id": fid, "name": name, "target": target, "days": rep["days"],
                                              "placed": rep["placed"], "from": rep.get("from"), "to": rep.get("to"),
                                              "toHistory": n_hist, "toCurrent": n_cur, "absences": len(merged), "rullo": rep["rullo"],
                                              "sheets": rep["sheets"], "external": rep["external"], "unknown": [],
                                              "imported": dt.datetime.now().isoformat(timespec="minutes")})
            self.store.save()
        return {"id": fid, **rep, "toHistory": n_hist, "toCurrent": n_cur}

    # ------------------------------------------------------------ griglia guardie
    def import_grid(self, name, raw):
        """Solo griglia guardie: legge dal foglio del reparto (colonne Punto 1 / Punto 3) le notti che toccano al reparto
        (codice D o nome di un nostro medico) e i pomeriggi di Medicina A. Turni e assenze non vengono toccati."""
        out, _abs, grid, _rullo, rep, _grids = excel_io.parse_history(name, raw, self.data)
        months = sorted({iso[:7] for iso in out} | {iso[:7] for iso in grid})
        if not months:
            return {"months": [], "nights": 0}
        res = []
        with self.store.lock:
            self.store.snapshot(f"Griglia guardie da {name}")
            for ym in months:
                n_days = sum(1 for iso in out if iso[:7] == ym)
                days = {iso: sorted(set(sl)) for iso, sl in grid.items() if iso[:7] == ym}
                mea = sorted(iso for iso, row in out.items() if iso[:7] == ym and
                             any(str(row.get(x) or "").upper() in ("~MEA", "~MEDICINA A", core.MEA.upper()) for x in ("P", "PP")))
                split = sorted(iso for iso, row in out.items() if iso[:7] == ym and row.get("FM"))
                g = self.data["grid"].setdefault(ym, {"set": False, "days": {}, "split": []})
                if n_days >= 25:                      # mese completo nel file: la griglia del file sostituisce quella vecchia
                    g["days"], g["set"] = days, True
                    if mea:
                        g["mea"] = mea
                    if split:
                        g["split"] = split
                else:                                 # solo qualche giorno: aggiungo
                    for iso, sl in days.items():
                        g["days"][iso] = sorted(set(g["days"].get(iso, []) + sl))
                    g["mea"] = sorted(set(g.get("mea", [])) | set(mea))
                res.append({"month": ym, "nights": sum(len(v) for v in days.values()), "full": n_days >= 25, "mea": len(mea)})
            self.store.save()
        return {"months": res, "nights": sum(r["nights"] for r in res)}

    def set_grid(self, month, days=None, split=None, mark_set=True, toggle=None, mea=None):
        """month 'AAAA-MM'; days {iso: [N1,N3,NS]}; toggle (iso, slot) aggiunge/toglie una notte o il festivo diviso ('SPLIT')."""
        with self.store.lock:
            self.store.snapshot(f"Griglia guardie {month}")
            g = self.data["grid"].setdefault(month, {"set": True, "days": {}, "split": []})
            g["set"] = bool(mark_set)
            if days is not None:
                g["days"] = {k: sorted(set(v) & set(core.GRID_NIGHTS)) for k, v in days.items() if v}
            if split is not None:
                g["split"] = sorted(set(split))
            if mea is not None:
                g["mea"] = sorted(set(mea))
                for iso in g["mea"]:
                    row = self.data["assignments"].setdefault(iso, {})
                    for s in ("P", "PP"):
                        if s in core.day_slots(iso, self.data):
                            row[s] = core.MEA
                            row["_locked"] = sorted(set(row.get("_locked", [])) | {s})
            if toggle:
                iso, slot = toggle
                if slot == "SPLIT":
                    sp = set(g.get("split", []))
                    sp ^= {iso}
                    g["split"] = sorted(sp)
                elif slot == "MEA":
                    mea = set(g.get("mea", []))
                    mea ^= {iso}
                    g["mea"] = sorted(mea)
                    row = self.data["assignments"].setdefault(iso, {})
                    for s in ("P", "PP"):
                        if s in core.day_slots(iso, self.data):
                            if iso in mea:
                                row[s] = core.MEA
                                row["_locked"] = sorted(set(row.get("_locked", [])) | {s})
                            elif row.get(s) == core.MEA:
                                row[s] = None
                else:
                    cur = set(g["days"].get(iso, []))
                    cur ^= {slot}
                    if cur:
                        g["days"][iso] = sorted(cur)
                    else:
                        g["days"].pop(iso, None)
                        row = self.data["assignments"].get(iso)
                        if row and row.get(slot):
                            row[slot] = None
            self.store.save()
            return g

    def import_rows(self, rows, target="storico", label="Importazione dall'assistente"):
        n = 0
        with self.store.lock:
            dest = self.data["history"] if target == "storico" else self.data["assignments"]
            if target != "storico":
                self.store.snapshot(label)
            for r in rows:
                d = core.parse_date(r["data"])
                row = {}
                for s in core.ORDER:
                    if r.get(s):
                        v = str(r[s])
                        row[s] = ("~" + v[1:].strip().upper()) if v.startswith("~") else self.doc_id(v)
                        n += 1
                if target != "storico":
                    row["_locked"] = [k for k in row]
                dest[d.isoformat()] = row
            self.data["historyFiles"].append({"id": core.new_id(), "name": label, "target": target, "days": len(rows),
                                              "placed": n, "imported": dt.datetime.now().isoformat(timespec="minutes"),
                                              "sheets": [], "unknown": []})
            self.store.save()
        return n

    def delete_history_file(self, fid):
        with self.store.lock:
            self.data["history"] = {k: v for k, v in self.data["history"].items() if v.get("_file") != fid}
            self.data["absences"] = [a for a in self.data["absences"] if a.get("source") != fid]
            self.data["historyFiles"] = [f for f in self.data["historyFiles"] if f["id"] != fid]
            self.store.save()

    # ------------------------------------------------------------ allegati della chat
    def save_attachment(self, name, b64):
        raw = base64.b64decode(b64)
        aid = core.new_id()
        ext = os.path.splitext(name)[1].lower()
        path = os.path.join(self.att_dir, aid + ext)
        with open(path, "wb") as f:
            f.write(raw)
        text = None
        try:
            if ext in (".xlsx", ".xlsm", ".xls", ".csv"):
                text = excel_io.grids_to_text(excel_io.read_grids(name, raw))
            elif ext == ".docx":
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    xml = z.read("word/document.xml").decode("utf-8", "ignore")
                xml = re.sub(r"</w:p>", "\n", xml)
                text = re.sub(r"<[^>]+>", "", xml)
            elif ext in (".txt", ".md", ".json"):
                text = raw.decode("utf-8", "replace")
            elif ext == ".pdf":
                try:
                    from pypdf import PdfReader
                    text = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(raw)).pages)
                except ImportError:
                    text = None
        except Exception as e:  # noqa: BLE001
            text = f"(Non sono riuscito a leggere il file: {e})"
        if text is not None:
            with open(path + ".txt", "w", encoding="utf-8") as f:
                f.write(text)
        meta = {"id": aid, "name": name, "ext": ext, "path": path, "size": len(raw),
                "at": dt.datetime.now().isoformat(timespec="minutes")}
        with self.store.lock:
            self.data["attachments"].append(meta)
            self.store.save()
        return meta, raw, text

    def prune_attachments(self, days=30):
        """Gli allegati della chat: dopo 30 giorni resta solo il testo estratto (.txt), il file originale si butta."""
        cut = (dt.datetime.now() - dt.timedelta(days=days)).isoformat(timespec="minutes")
        n = 0
        with self.store.lock:
            for a in self.data.get("attachments", []):
                if a.get("at", "") < cut and a.get("path") and not a.get("pruned"):
                    try:
                        if os.path.exists(a["path"]):
                            os.remove(a["path"])
                    except OSError:
                        continue
                    a["pruned"] = True
                    n += 1
            if n:
                self.store.save(quiet=True)
        return n

    def attachment(self, aid):
        return next((a for a in self.data["attachments"] if a["id"] == aid), None)

    def attachment_text(self, aid):
        for p in (os.path.join(self.att_dir, aid + ".txt"),):
            if os.path.exists(p):
                return open(p, encoding="utf-8").read()
        a = self.attachment(aid)
        if a and os.path.exists(a["path"] + ".txt"):
            return open(a["path"] + ".txt", encoding="utf-8").read()
        return None

    # ------------------------------------------------------------ vista pubblica
    def public_state(self):
        d = self.data
        s = dict(d["settings"])
        s["hasApiKey"] = bool(s.get("apiKey"))
        s["apiKey"] = ("•••• " + s["apiKey"][-4:]) if s.get("apiKey") else ""
        s["hasOpenaiKey"] = bool(s.get("openaiKey"))
        s["openaiKey"] = ("•••• " + s["openaiKey"][-4:]) if s.get("openaiKey") else ""
        return {"doctors": d["doctors"], "assignments": d["assignments"], "history": d["history"],
                "historyFiles": d["historyFiles"], "absences": d["absences"], "desiderata": d["desiderata"],
                "settings": s, "undo": [u["label"] for u in d["undo"]][-5:], "grid": d["grid"],
                "slotLabel": core.SLOT_LABEL, "slotShort": core.SLOT_SHORT, "slotTime": core.SLOT_TIME, "restLabel": core.REST_LABEL,
                "activities": [a["name"] for a in d["settings"].get("activities") or core.DEFAULT_ACTIVITIES],
                "rulloCount": {c: {doc: len(v) for doc, v in per.items()} for c, per in d.get("rullo", {}).items()},
                "dataDir": self.dir}

    def holidays(self, year):
        return core.holidays(int(year), self.data["settings"]) if self.data["settings"].get("holidaysAsSunday", True) else {}

    def set_settings(self, patch):
        with self.store.lock:
            for k, v in patch.items():
                if k in ("apiKey", "openaiKey") and (not v or "••••" in v):
                    if v == "":
                        self.data["settings"][k] = ""
                    continue
                if k in ("apiKey", "openaiKey"):
                    v = "".join(ch for ch in v if ch.isascii() and not ch.isspace() and ch.isprintable())
                self.data["settings"][k] = v
            core._hol_cache.clear()
            self.store.save()

    def backup_json(self):
        d = {k: v for k, v in self.data.items() if k not in ("undo",)}
        d = json.loads(json.dumps(d))
        d["settings"]["apiKey"] = ""
        d["settings"]["openaiKey"] = ""
        return d

    def restore_json(self, d):
        if "doctors" not in d or "assignments" not in d:
            raise ValueError("Il file non sembra un backup dei turni")
        with self.store.lock:
            key = self.data["settings"].get("apiKey", "")
            okey = self.data["settings"].get("openaiKey", "")
            base = core.default_data()
            base.update(d)
            base["settings"]["apiKey"] = key
            base["settings"]["openaiKey"] = okey
            self.store.data = base
            self.store.save()
