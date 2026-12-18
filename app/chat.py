"""Pylo, l'assistente dei turni (Claude API con strumenti che agiscono sui dati locali)."""
import base64
import datetime as dt
import json
import os
import re
import urllib.error
import urllib.request

import core

MODEL_DEFAULT = "claude-opus-5-5"
OPENAI_URL = "https://api.openai.com/v1/chat/completions"
OPENAI_MODEL = "gpt-5.6-terra"
MAX_ROUNDS = 14
MAX_HISTORY = 40          # messaggi di storico mandati a Claude (la conversazione intera cresceva senza limite)


def _api_message(e):
    try:
        return (e.body or {}).get("error", {}).get("message") or str(e)
    except AttributeError:
        return str(e)


def _after_fallback(blocks):
    """I blocchi dopo l'ultimo «fallback» (il cambio di modello): quelli prima, tranne il testo, non valgono più."""
    t = [getattr(b, "type", None) if not isinstance(b, dict) else b.get("type") for b in blocks]
    last = max((i for i, x in enumerate(t) if x == "fallback"), default=-1)
    return blocks[last + 1:]


def _echo_blocks(blocks):
    """Il turno dell'assistente da rimandare: niente blocchi «fallback» né strumenti/ragionamenti prima del cambio di modello
    (così la richiesta dopo è valida anche senza la beta del ripiego)."""
    last = max((i for i, b in enumerate(blocks) if b.get("type") == "fallback"), default=-1)
    out = [b for i, b in enumerate(blocks) if i > last or b.get("type") == "text"]
    out = [b for b in out if b.get("type") != "fallback"]
    return out or [{"type": "text", "text": "(nessuna risposta)"}]


def clean_key(k):
    """La chiave senza spazi, a capo o caratteri invisibili presi copiandola."""
    return "".join(ch for ch in (k or "") if ch.isascii() and not ch.isspace() and ch.isprintable())


def explain_openai_auth(detail):
    d = (detail or "").lower()
    if "scope" in d or "permission" in d:
        return ("La chiave ha permessi limitati: su platform.openai.com → API keys creane una nuova con permessi «All» "
                "(oppure dai a questa il permesso «Model capabilities / Write»).")
    if "incorrect api key" in d or "invalid" in d:
        return "La chiave è sbagliata o è stata cancellata: copiala di nuovo intera (inizia con sk-) oppure creane una nuova."
    if "organization" in d or "project" in d:
        return "La chiave non è collegata a un progetto attivo: controlla il progetto su platform.openai.com."
    return "Controlla la chiave in ⚙️ Impostazioni → Assistente."


def test_openai_key(key, model=None):
    """Prova la chiave con una richiesta minima. Restituisce {"ok": bool, "message": testo per l'utente}."""
    key = clean_key(key)
    if not key:
        return {"ok": False, "message": "Nessuna chiave inserita."}
    try:
        _openai_req(key, {"model": model or OPENAI_MODEL, "messages": [{"role": "user", "content": "Rispondi solo: ok"}],
                          "max_completion_tokens": 16}, timeout=60)
        return {"ok": True, "message": f"✅ La chiave funziona con il modello {model or OPENAI_MODEL}."}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "ignore")
        try:
            err = json.loads(raw).get("error") or {}
        except ValueError:
            err = {"message": raw[:300]}
        code, detail = err.get("code") or err.get("type") or "", err.get("message") or raw[:300]
        if e.code in (401, 403):
            msg = explain_openai_auth(detail)
        elif code == "insufficient_quota" or "quota" in detail.lower():
            msg = "La chiave è giusta ma non c'è credito: caricalo su platform.openai.com → Billing (a volte serve qualche minuto)."
        elif code == "model_not_found" or "model" in detail.lower():
            msg = f"La chiave è giusta ma il modello «{model or OPENAI_MODEL}» non è disponibile: prova a cambiarlo."
        elif "max_completion_tokens" in detail or "max_tokens" in detail:
            return {"ok": True, "message": "✅ La chiave funziona."}
        else:
            msg = f"Errore {e.code}."
        return {"ok": False, "message": f"⚠️ {msg}\n\nRisposta di OpenAI: {detail}"}
    except (urllib.error.URLError, OSError) as e:
        return {"ok": False, "message": f"⚠️ Non riesco a collegarmi a OpenAI: {e}"}


def _openai_req(key, body, timeout=300):
    req = urllib.request.Request(OPENAI_URL, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8") or "{}")


def _clean_openai(messages):
    """Storico per OpenAI: limitato, parte da una domanda dell'utente, e ogni strumento chiamato ha il suo risultato."""
    msgs = [m for m in messages if m.get("role") in ("user", "assistant", "tool")][-MAX_HISTORY:]
    while msgs and msgs[0]["role"] != "user":
        msgs = msgs[1:]
    while msgs and (msgs[-1]["role"] != "assistant" or msgs[-1].get("tool_calls")):
        msgs.pop()
    return msgs


def _clean_history(messages):
    """Storico valido per l'API: senza blocchi vuoti o «fallback», limitato, e che parte da una domanda dell'utente."""
    msgs = []
    for m in messages or []:
        c = m.get("content")
        if isinstance(c, list):
            c = [b for b in c if isinstance(b, dict) and b.get("type") != "fallback"
                 and not (b.get("type") == "text" and not (b.get("text") or "").strip())]
            if not c:
                continue
        elif not c:
            continue
        msgs.append({"role": m["role"], "content": c})
    msgs = msgs[-MAX_HISTORY:]

    def plain_user(m):
        c = m["content"]
        return m["role"] == "user" and (isinstance(c, str) or not any(b.get("type") == "tool_result" for b in c))
    while msgs and not plain_user(msgs[0]):
        msgs = msgs[1:]
    # l'ultimo turno salvato deve finire con l'assistente, e ogni strumento chiamato deve avere il suo risultato
    while msgs and (msgs[-1]["role"] != "assistant" or (isinstance(msgs[-1]["content"], list)
                                                         and any(b.get("type") == "tool_use" for b in msgs[-1]["content"]))):
        msgs.pop()
    return msgs

SYSTEM = """Sei Pylo, l'assistente dell'app Pylo per i turni della Medicina D (10° piano Ala Lunga, Ospedale Maggiore, AUSL di Bologna).
Aiuti il medico responsabile che organizza i turni (non è un esperto di computer): rispondi in italiano, con frasi brevi, chiare e cordiali.

Turni di un giorno (codici tra parentesi):
- feriali (lun-ven): RESPO (RESPO, solo il responsabile e solo se avanza), Settore 1 (R1), Settore 2 (R2), Pomeriggio (P);
- prefestivi (sabato o vigilia di un festivo): Settore 1, Settore 2, Pomeriggio prefestivo (PP, una persona);
- festivi (domenica e festività): Festivo giorno 12 h (FG), oppure, se il giorno è "diviso", Festivo mattina (FM) + Festivo pomeriggio (FP);
- notti: solo quelle che il gruppo guardie assegna ogni mese al reparto (griglia guardie): Notte Punto 1 (N1), Notte Punto 3 (N3).
Orari: mattina (RESPO, settori) 8-14 = 6 h; pomeriggio 14-20 = 6 h; notte 20-8 = 12 h; festivo giorno 8-20 = 12 h; Ansaloni nei festivi fa solo 8-14 (FM) o 14-20 (FP).
Ogni medico deve fare in media almeno 38 ore a settimana: nei giorni in cui un medico è «in più» (non serve nei turni) gli si assegna un'attività della mattina (8-14, di solito 6 h: per esempio Altre attività, Ambulatorio, Day service, Consulenza; l'elenco completo è in elenco_attivita e si può ampliare con crea_attivita) con segna_attivita. Le assenze contano come ore riconosciute.
Turni in altri ospedali: Filippa Vitale (e in generale chiunque) può fare turni in altri ospedali (Vergato, Loiano, Porretta, Budrio, Bentivoglio…): notte 20-8 o giorno 8-20 (12 ore), oppure mattina 8-14 (6 ore). Nel profilo, «faEsterne» dice chi fa questi turni. Sono di due tipi: «Esterna» istituzionale (orario di servizio: conta nelle ore e nella media) oppure «Similalp» (a gettone: fuori dall'orario di servizio, si tiene solo traccia). Se l'utente non dice il tipo, chiediglielo. In entrambi i casi quel giorno la persona non è disponibile e dopo una notte valgono i riposi delle notti. Si registrano con aggiungi_extra.
Pomeriggi feriali e prefestivi: alcuni sono coperti da Medicina A (MeA) al posto del reparto. Prima di generare o modificare i pomeriggi di un mese controlla SEMPRE quali sono (leggi_griglia, campo "mea") e, se non risultano segnati, chiedilo all'utente o leggili dal file che ti manda; salvali con imposta_griglia (pomeriggi_mea).
Al mattino è preferibile la continuità: la stessa persona sullo stesso settore per circa 3 mattine di fila.
I turni fino a dicembre 2026 vengono dal foglio del reparto; la generazione automatica parte da gennaio 2027.
Riposi: notte feriale -> a casa il giorno dopo; notte prefestiva (es. sabato) -> a casa domenica e lunedì; notte festiva (domenica o festività) -> a casa il giorno prima e il giorno dopo. I valori possono essere cambiati in Impostazioni.
Ogni medico ha regole personali ed esenzioni (vedi profili_medici): per esempio chi non fa notti o turni di 12 ore, giorni della settimana con turni esclusi, impegni fissi come l'ambulatorio.
Un turno può essere coperto da un collaboratore esterno o da un altro reparto: si scrive con la tilde, es. "~DE TOMA" o "~MeA" (Medicina A).
Nei festivi, se nel foglio ci sono due nomi "A/B" nel Settore 1, A fa la mattina 8-14 e B il pomeriggio 14-20 (così fa Ansaloni, che copre solo la sua metà).
I turni presi dal foglio del reparto sono già concordati (per esempio Cenni lavora qualche martedì quando l'ambulatorio è chiuso): non vanno segnalati come errori.
Nei vecchi fogli Excel: colonna R = RESPO, Settore 1/2, Pomeriggio, Punto 1 / Punto 3 / Vergato = notti (i codici tipo A1, C8, "B2 EX D3" sono altri reparti: "X EX Y" vuol dire che X copre il turno che era di Y; i codici con D sono del nostro reparto), Vergato/Loiano/Porretta = turni extra di Vitale in altri ospedali, Guardia 1-3 = assenze per turni di guardia (riposi legati alle notti), Assenze = assenze generiche o di altra natura, Corsi = corsi e congressi.

Come lavori:
- Usa gli strumenti per leggere e modificare i dati: non inventare assegnazioni, leggile.
- Quando arriva la griglia del gruppo guardie (anche come file o foto), individua le notti che toccano al reparto (codici D o nomi dei nostri medici) e salvala con imposta_griglia; poi proponi di generare i turni del mese.
- Prima di uno scambio o di una modifica controlla la disponibilità (disponibilita) e dopo verifica le regole (controlla_regole) sui giorni toccati e su quelli vicini.
- Desiderata e assenze comunicati in chat vanno registrati con lo strumento giusto; se il periodo è già pianificato proponi la modifica dei turni.
- Per le operazioni che cambiano molti turni (rigenerare un mese, svuotare un periodo) chiedi prima conferma in una riga, a meno che sia già stato chiesto esplicitamente.
- Dopo ogni modifica di' cosa hai cambiato (data, turno, chi prima, chi dopo). Ricorda che c'è il pulsante "Annulla" nella pagina Turni.
- Date come "lunedì 12 gennaio". Non dare consigli medici: sei un assistente per l'organizzazione dei turni.
Non generare mai i turni (genera_turni) se l'utente non lo chiede esplicitamente: dopo aver letto o salvato la griglia guardie fermati e aspetta il suo comando."""


def _tools():
    D = {"type": "string", "description": "Data in formato AAAA-MM-GG"}
    SLOT = {"type": "string", "enum": core.ORDER, "description": "RESPO, R1 Settore 1, R2 Settore 2, P Pomeriggio, PP Pomeriggio prefestivo, FG Festivo 12 h, FM/FP Festivo mattina/pomeriggio, N1/N3 Notte Punto 1/3"}
    DOC = {"type": "string", "description": "Iniziali o cognome del medico"}
    return [
        {"name": "leggi_turni", "description": "Legge i turni assegnati in un periodo (massimo 62 giorni), con smonti e assenze.",
         "input_schema": {"type": "object", "properties": {"dal": D, "al": D}, "required": ["dal", "al"]}},
        {"name": "disponibilita", "description": "Per un giorno: chi può lavorare, chi no e perché, e quali turni ognuno può fare.",
         "input_schema": {"type": "object", "properties": {"data": D}, "required": ["data"]}},
        {"name": "assegna_turno", "description": "Assegna (o libera, con medico vuoto) un turno in un giorno. Il turno viene bloccato, così la rigenerazione automatica non lo cambia.",
         "input_schema": {"type": "object", "properties": {"data": D, "turno": SLOT, "medico": {"type": "string", "description": "Iniziali o cognome; ~NOME per un collaboratore esterno o un altro reparto; stringa vuota per lasciare scoperto"}}, "required": ["data", "turno", "medico"]}},
        {"name": "scambia_turni", "description": "Scambia le persone di due turni (anche in giorni diversi).",
         "input_schema": {"type": "object", "properties": {"data1": D, "turno1": SLOT, "data2": D, "turno2": SLOT}, "required": ["data1", "turno1", "data2", "turno2"]}},
        {"name": "aggiungi_desiderata", "description": "Registra un desiderata di un medico.",
         "input_schema": {"type": "object", "properties": {
             "medico": DOC, "dal": D, "al": D,
             "tipo": {"type": "string", "enum": ["libero", "vorrei", "non_vorrei"], "description": "libero = vuole il giorno libero; vorrei / non_vorrei = un certo turno"},
             "turno": {"type": "string", "enum": core.ORDER + ["N", "F", "any"], "description": "N = qualsiasi notte, F = qualsiasi festivo, P = qualsiasi pomeriggio"},
             "vincolante": {"type": "boolean", "description": "true se è un vincolo, false se è una preferenza"},
             "nota": {"type": "string"}}, "required": ["medico", "dal", "tipo"]}},
        {"name": "aggiungi_assenza", "description": "Registra ferie, malattia, congresso o altra assenza.",
         "input_schema": {"type": "object", "properties": {"medico": DOC, "dal": D, "al": D,
                          "tipo": {"type": "string", "enum": ["ferie", "malattia", "corso/congresso", "L104", "altro"]}, "nota": {"type": "string"}},
                          "required": ["medico", "dal", "al", "tipo"]}},
        {"name": "elenca_desiderata_assenze", "description": "Elenca desiderata e assenze registrati (con il loro id).",
         "input_schema": {"type": "object", "properties": {}}},
        {"name": "rimuovi_voce", "description": "Rimuove un desiderata o un'assenza dato il suo id.",
         "input_schema": {"type": "object", "properties": {"tipo": {"type": "string", "enum": ["desiderata", "assenza"]}, "id": {"type": "string"}}, "required": ["tipo", "id"]}},
        {"name": "profili_medici", "description": "Mostra i medici con regole personali ed esenzioni.",
         "input_schema": {"type": "object", "properties": {}}},
        {"name": "aggiungi_medico", "description": "Aggiunge un medico nuovo al reparto (nome e cognome; iniziali facoltative, di solito le iniziali di nome e cognome). I turni già importati dove compariva come esterno diventano suoi. Dopo, chiedi all'utente le sue regole (notti, festivi, esenzioni) e salvale con modifica_profilo.",
         "input_schema": {"type": "object", "properties": {"nome": {"type": "string"}, "iniziali": {"type": "string"}}, "required": ["nome"]}},
        {"name": "modifica_profilo", "description": "Cambia le regole personali di un medico o aggiunge un'esenzione. Regole: noNotti, noFestivi, noPomeriggi, noReparto1, noReparto2, faEsterne (fa turni in altri ospedali) (vero/falso), giorniEsclusi (lista 0=lunedì..6=domenica), maxNottiMese, maxPomeriggiMese, maxFestiviMese (numero o null).",
         "input_schema": {"type": "object", "properties": {
             "medico": DOC, "regole": {"type": "object"},
             "nuova_esenzione": {"type": "object", "properties": {"label": {"type": "string"}, "detail": {"type": "string"}}},
             "nota": {"type": "string", "description": "Nota libera sul profilo (sostituisce quella esistente)"}}, "required": ["medico"]}},
        {"name": "aggiungi_extra", "description": "Registra (o toglie) un turno in un altro ospedale (es. Vitale notte a Loiano), esterno istituzionale o Similalp.",
         "input_schema": {"type": "object", "properties": {"medico": DOC, "data": D, "tipo": {"type": "string", "enum": ["N", "G", "M"], "description": "N notte 20-8, G giorno 8-20 (12 h), M mattina 8-14 (6 h)"},
                          "luogo": {"type": "string", "description": "Ospedale, es. Loiano, Vergato, Porretta, Budrio, Bentivoglio"},
                          "prestazione": {"type": "string", "enum": ["istituzionale", "similalp"], "description": "istituzionale = orario di servizio; similalp = a gettone"},
                          "togli": {"type": "boolean"}}, "required": ["medico", "data"]}},
        {"name": "segna_attivita", "description": "Assegna (o toglie, con attivita vuota) un'attività di 6 ore a un medico che quel giorno è «in più».",
         "input_schema": {"type": "object", "properties": {"medico": DOC, "data": D, "attivita": {"type": "string", "description": "Altre attività, Ambulatorio, Day service… vuoto per togliere"}}, "required": ["medico", "data", "attivita"]}},
        {"name": "elenco_attivita", "description": "Elenco delle attività della mattina (8-14) che si possono assegnare, con le ore.",
         "input_schema": {"type": "object", "properties": {}}},
        {"name": "crea_attivita", "description": "Aggiunge (o rinomina, se c'è vecchio_nome) un tipo di attività della mattina, es. Consulenza.",
         "input_schema": {"type": "object", "properties": {"nome": {"type": "string"}, "ore": {"type": "number"}, "vecchio_nome": {"type": "string"}}, "required": ["nome"]}},
        {"name": "chi_e_in_piu", "description": "Per ogni giorno di un periodo: chi è «in più» (libero, non a riposo, non assente) e le ore medie settimanali di ciascun medico nel mese.",
         "input_schema": {"type": "object", "properties": {"dal": D, "al": D}, "required": ["dal", "al"]}},
        {"name": "leggi_griglia", "description": "Legge la griglia di un mese: notti che toccano al reparto, festivi divisi, pomeriggi coperti da Medicina A (mea).",
         "input_schema": {"type": "object", "properties": {"mese": {"type": "string", "description": "AAAA-MM"}}, "required": ["mese"]}},
        {"name": "imposta_griglia", "description": "Salva la griglia guardie di un mese (sostituisce quella esistente): le notti assegnate al reparto e i festivi divisi.",
         "input_schema": {"type": "object", "properties": {
             "mese": {"type": "string", "description": "AAAA-MM"},
             "notti": {"type": "array", "items": {"type": "object", "properties": {"data": D, "turni": {"type": "array", "items": {"type": "string", "enum": list(core.GRID_NIGHTS)}}}, "required": ["data", "turni"]}},
             "festivi_divisi": {"type": "array", "items": D},
             "pomeriggi_mea": {"type": "array", "items": D, "description": "Giorni in cui il pomeriggio (feriale o prefestivo) lo copre Medicina A"}}, "required": ["mese", "notti"]}},
        {"name": "genera_turni", "description": "Genera automaticamente i turni di un periodo rispettando regole, assenze e desiderata. I turni bloccati restano.",
         "input_schema": {"type": "object", "properties": {"dal": D, "al": D, "mantieni_bloccati": {"type": "boolean"}}, "required": ["dal", "al"]}},
        {"name": "controlla_regole", "description": "Controlla un periodo e restituisce le violazioni (turni scoperti, smonti non rispettati, esenzioni, desiderata).",
         "input_schema": {"type": "object", "properties": {"dal": D, "al": D}, "required": ["dal", "al"]}},
        {"name": "statistiche", "description": "Statistiche dei turni per medico, mese per mese e totale annuo.",
         "input_schema": {"type": "object", "properties": {"anno": {"type": "integer"}, "medico": DOC}, "required": ["anno"]}},
        {"name": "leggi_allegato", "description": "Legge il testo di un file allegato (Excel, Word, CSV, testo) dato il suo id.",
         "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
        {"name": "importa_storico_file", "description": "Importa un Excel allegato come storico (turni degli anni passati), con il riconoscimento automatico.",
         "input_schema": {"type": "object", "properties": {"id": {"type": "string"}, "destinazione": {"type": "string", "enum": ["storico", "turni"]}}, "required": ["id"]}},
        {"name": "importa_righe", "description": "Importa turni che hai interpretato tu da un file (una riga per giorno).",
         "input_schema": {"type": "object", "properties": {
             "righe": {"type": "array", "items": {"type": "object", "properties": {"data": D, **{k: {"type": "string"} for k in core.ORDER}}, "required": ["data"]}},
             "destinazione": {"type": "string", "enum": ["storico", "turni"]}, "etichetta": {"type": "string"}}, "required": ["righe", "destinazione"]}},
    ]


def _calls_in_text(text):
    """Alcuni modelli locali scrivono la chiamata come testo ({"name": ..., "arguments": ...}): la recupero."""
    import re
    out = []
    for mm in re.finditer(r'\{\s*"name"\s*:\s*"([a-z_]+)"\s*,\s*"arguments"\s*:\s*(\{.*?\})\s*\}', text, re.S):
        try:
            out.append({"function": {"name": mm.group(1), "arguments": json.loads(mm.group(2))}})
        except ValueError:
            pass
    return out


def _fmt_day(d):
    return f"{core.WEEKDAYS[d.weekday()].lower()} {d.day} {core.MONTHS[d.month - 1].lower()} {d.year}"


# la generazione dei turni parte solo se è l'utente a chiederla nel suo messaggio
_ASK_GEN = re.compile(r"\b(ri)?genera(re|mi|li)?\b|\b(crea|creare|calcola|calcolare|fai|fare|prepara|preparare)\s+(i|tutti i)?\s*turni", re.I)
_NO_GEN = re.compile(r"\b(non|senza|niente)\s+(\w+\s+){0,2}(ri)?genera|\b(non|senza)\s+(\w+\s+){0,2}(creare|calcolare|fare|preparare)\s+(i\s+)?turni", re.I)


class _AskedToGenerate:
    """La generazione parte solo se l'utente la chiede, e non se scrive «non generare»."""
    @staticmethod
    def search(text):
        return bool(_ASK_GEN.search(text or "")) and not _NO_GEN.search(text or "")


ASKED_TO_GENERATE = _AskedToGenerate()


class Chat:
    def __init__(self, svc):
        self.svc = svc
        self.changed = False

    # ------------------------------------------------------------ strumenti
    def run_tool(self, name, a):
        s = self.svc
        data = s.data
        if name == "leggi_turni":
            a0, a1 = core.parse_date(a["dal"]), core.parse_date(a["al"])
            if (a1 - a0).days > 62:
                raise ValueError("Periodo troppo lungo: massimo 62 giorni")
            R = core.Rules(data)
            out = []
            for d in core.daterange(a0, a1):
                row = data["assignments"].get(d.isoformat()) or {}
                prev = data["assignments"].get((d - dt.timedelta(days=1)).isoformat()) or {}
                cells = ", ".join(f"{core.SLOT_LABEL[x]}={row.get(x) or ('-' if x == 'RESPO' else 'SCOPERTO')}{' (bloccato)' if x in row.get('_locked', []) else ''}"
                                  for x in core.day_slots(d, data))
                extra = [core.day_type(d, data["settings"])]
                sm = [doc["id"] for doc in R.doctors if not any(v == doc["id"] for _, v in core._row_slots(row)) and R.rest_reason(doc["id"], d, data["assignments"])]
                if sm:
                    extra.append("a casa per riposo: " + ",".join(sm))
                if row.get("_att"):
                    extra.append("attività: " + ", ".join(f"{k} {v}" for k, v in row["_att"].items()))
                if row.get("_extra"):
                    extra.append("turni extra: " + ", ".join(f"{k} {core.EXTRA_LABEL.get(e.get('type'))} a {e.get('place')}" for k, e in row["_extra"].items()))
                fr = core.free_doctors(data, d, None, R) if core._row_slots(row) else []
                if fr:
                    extra.append("in più: " + ",".join(fr))
                ab = [doc for (doc, iso) in R.absent if iso == d.isoformat()]
                if ab:
                    extra.append("assenti: " + ",".join(ab))
                if not any(row.get(x) for x in core.day_slots(d, data)):
                    cells = "(non ancora pianificato)"
                out.append(f"{d.isoformat()} {_fmt_day(d)}: {cells}" + (f" [{'; '.join(extra)}]" if extra else ""))
            return "\n".join(out)
        if name == "disponibilita":
            return json.dumps(s.availability(a["data"]), ensure_ascii=False)
        if name == "assegna_turno":
            acts = {x["name"].lower(): x["name"] for x in (data["settings"].get("activities") or core.DEFAULT_ACTIVITIES)}
            want = a.get("attivita") or (a.get("turno") if str(a.get("turno", "")).lower() in acts else None)
            if want and a.get("turno") not in core.ORDER:      # chiesto un'attività come se fosse un turno: la segno come attività
                s.set_activity(a.get("medico"), a["data"], acts.get(str(want).lower(), want))
                self.changed = True
                return f"Attività «{want}» segnata (le attività si assegnano con segna_attivita)."
            issues = s.assign(a["data"], a["turno"], a.get("medico") or None)
            self.changed = True
            d = core.parse_date(a["data"])
            near = [i for i in issues if abs((core.parse_date(i["date"]) - d).days) <= 1]
            return "Fatto." + (" Attenzione: " + "; ".join(f'{i["date"]} {i["msg"]}' for i in near) if near else " Nessun problema di regole.")
        if name == "scambia_turni":
            issues = s.swap(a["data1"], a["turno1"], a["data2"], a["turno2"])
            self.changed = True
            return "Scambio fatto." + (" Problemi: " + "; ".join(f'{i["date"]} {i["msg"]}' for i in issues) if issues else " Nessun problema di regole.")
        if name == "aggiungi_desiderata":
            w = s.add_desiderata(a["medico"], a["dal"], a.get("al") or a["dal"], a["tipo"], a.get("turno", "any"),
                                 a.get("vincolante", False), a.get("nota", ""), source="chat")
            self.changed = True
            return "Desiderata registrato: " + json.dumps(w, ensure_ascii=False)
        if name == "aggiungi_assenza":
            w = s.add_absence(a["medico"], a["dal"], a["al"], a.get("tipo", "ferie"), a.get("nota", ""))
            self.changed = True
            iss = core.validate(data, w["from"], (core.parse_date(w["to"]) + dt.timedelta(days=1)).isoformat())
            return "Assenza registrata: " + json.dumps(w, ensure_ascii=False) + (
                "\nConflitti con i turni già assegnati: " + "; ".join(f'{i["date"]} {i["msg"]}' for i in iss) if iss else "")
        if name == "elenca_desiderata_assenze":
            return json.dumps({"desiderata": data["desiderata"], "assenze": data["absences"]}, ensure_ascii=False)
        if name == "rimuovi_voce":
            ok = s.remove("desiderata" if a["tipo"] == "desiderata" else "absences", a["id"])
            self.changed = self.changed or ok
            return "Rimosso." if ok else "Non trovato."
        if name == "profili_medici":
            return json.dumps([{k: d[k] for k in ("initials", "name", "active", "rules", "exemptions", "note")} for d in data["doctors"]], ensure_ascii=False)
        if name == "aggiungi_medico":
            nome = a["nome"].strip()
            ini = (a.get("iniziali") or "".join(p[0] for p in nome.split() if p)).strip().upper()
            r = s.upsert_doctor({"name": nome, "initials": ini})
            self.changed = True
            return f"Aggiunto {nome} con iniziali {ini}." + (f" {r['moved']} turni già importati ora sono suoi." if r.get("moved") else "")
        if name == "modifica_profilo":
            did = s.doc_id(a["medico"])
            doc = next(d for d in data["doctors"] if d["id"] == did)
            patch = {"id": did}
            if a.get("regole"):
                bad = [k for k in a["regole"] if k not in core.DEFAULT_RULES]
                if bad:
                    raise ValueError("Regole sconosciute: " + ", ".join(bad))
                patch["rules"] = a["regole"]
            if a.get("nuova_esenzione"):
                patch["exemptions"] = doc["exemptions"] + [{"id": core.new_id(), **a["nuova_esenzione"]}]
            if a.get("nota") is not None:
                patch["note"] = a["nota"]
            s.upsert_doctor(patch)
            self.changed = True
            return "Profilo aggiornato: " + json.dumps(next(d for d in data["doctors"] if d["id"] == did), ensure_ascii=False)
        if name == "aggiungi_extra":
            iss = s.set_extra(a["medico"], a["data"], a.get("tipo", "N"), a.get("luogo", ""), a.get("togli", False),
                              "alp" if str(a.get("prestazione", "")).lower().startswith("simil") else "ist")
            self.changed = True
            return "Fatto." + (" Conflitti: " + "; ".join(f'{i["date"]} {i["msg"]}' for i in iss if i.get("slot") != "ORE") if any(i.get("slot") != "ORE" for i in iss) else "")
        if name == "segna_attivita":
            s.set_activity(a["medico"], a["data"], a.get("attivita") or None)
            self.changed = True
            return "Fatto."
        if name == "elenco_attivita":
            return json.dumps(data["settings"].get("activities") or core.DEFAULT_ACTIVITIES, ensure_ascii=False)
        if name == "crea_attivita":
            lst = data["settings"].get("activities") or []
            ex = next((x for x in lst if a.get("vecchio_nome") and x["name"].lower() == a["vecchio_nome"].lower()), None)
            r = s.upsert_activity_type({"id": ex["id"] if ex else None, "name": a["nome"], "hours": a.get("ore") or 6})
            self.changed = True
            return "Fatto: " + json.dumps(r, ensure_ascii=False)
        if name == "chi_e_in_piu":
            a0, a1 = core.parse_date(a["dal"]), core.parse_date(a["al"])
            R = core.Rules(data)
            lines = [f"{d.isoformat()}: in più " + (", ".join(core.free_doctors(data, d, None, R)) or "nessuno") for d in core.daterange(a0, a1)
                     if core._row_slots(data["assignments"].get(d.isoformat()) or {})]
            f, l = core.month_bounds(a0)
            weeks = ((l - f).days + 1) / 7
            h = {doc["id"]: round(sum(core.hours_of(data, doc["id"], f, l, R)) / weeks, 1) for doc in R.doctors}
            return "\n".join(lines) + f"\nMedia ore/settimana nel mese di {core.MONTHS[f.month - 1].lower()}: " + json.dumps(h)
        if name == "leggi_griglia":
            a["mese"] = str(a.get("mese", ""))[:7]
            g = data["grid"].get(a["mese"])
            if not g:
                return "Griglia non ancora inserita per questo mese: per ora il reparto non ha notti."
            return json.dumps(g, ensure_ascii=False)
        if name == "imposta_griglia":
            days = {}
            for n in a.get("notti") or []:
                iso = core.parse_date(n["data"]).isoformat()
                if iso[:7] != a["mese"]:
                    raise ValueError(f"{iso} non è nel mese {a['mese']}")
                days.setdefault(iso, []).extend(n["turni"])
            mea = [core.parse_date(x).isoformat() for x in a["pomeriggi_mea"]] if a.get("pomeriggi_mea") is not None else None
            s.set_grid(a["mese"], days=days, split=[core.parse_date(x).isoformat() for x in a.get("festivi_divisi") or []], mea=mea)
            self.changed = True
            return f"Griglia salvata: {sum(len(v) for v in days.values())} notti in {len(days)} giorni" + (f", {len(mea)} pomeriggi a Medicina A." if mea is not None else " (pomeriggi di Medicina A non cambiati).")
        if name == "genera_turni":
            if not ASKED_TO_GENERATE.search(getattr(self, "user_text", "") or ""):
                # l'utente ha chiesto altro (es. leggere la griglia): i turni si generano solo su suo comando
                return ("NON generato: l'utente non ha chiesto di generare i turni. Non riprovare. Digli che è pronto e che, "
                        "quando vuole, può premere «✨ Genera turni» nella pagina Turni oppure scriverti «genera i turni di <mese>».")
            iss = s.generate(a["dal"], a["al"], a.get("mantieni_bloccati", True))
            self.changed = True
            return f"Turni generati. Problemi rimasti: {len(iss)}" + ("\n" + "\n".join(f'{i["date"]} {i["msg"]}' for i in iss[:40]) if iss else "")
        if name == "controlla_regole":
            iss = core.validate(data, a["dal"], a["al"])
            return "Nessun problema." if not iss else "\n".join(f'{i["date"]} [{i["level"]}] {i["msg"]}' for i in iss[:80])
        if name == "statistiche":
            st = core.stats(data, int(a["anno"]))
            docs = [s.doc_id(a["medico"])] if a.get("medico") else list(st["totals"])
            out = {}
            for doc in docs:
                out[doc] = {"totale_anno": st["totals"][doc],
                            "mesi": {core.MONTHS[i]: m for i, m in enumerate(st["months"][doc]) if m["TOT"] or m["ASS"]}}
            return json.dumps({"legenda": st["labels"], "dati": out}, ensure_ascii=False)
        if name == "leggi_allegato":
            t = s.attachment_text(a["id"])
            if t is None:
                raise ValueError("Allegato non trovato o non leggibile come testo")
            return t[:60000] + ("\n…(troncato: il file è più lungo)" if len(t) > 60000 else "")
        if name == "importa_storico_file":
            meta = s.attachment(a["id"])
            if not meta:
                raise ValueError("Allegato non trovato")
            if not os.path.exists(meta["path"]):
                raise ValueError("Il file originale è stato tolto dopo 30 giorni (resta solo il testo): chiedi di allegarlo di nuovo")
            with open(meta["path"], "rb") as f:
                raw = f.read()
            rep = s.import_history(meta["name"], raw, a.get("destinazione", "storico"))
            self.changed = True
            return json.dumps(rep, ensure_ascii=False, default=str)
        if name == "importa_righe":
            n = s.import_rows(a["righe"], a.get("destinazione", "storico"), a.get("etichetta") or "Importazione dall'assistente")
            self.changed = True
            return f"Importati {n} turni su {len(a['righe'])} giorni."
        raise ValueError(f"Strumento sconosciuto: {name}")

    # ------------------------------------------------------------ messaggi
    def _content_for_attachment(self, meta, raw, text):
        ext = meta["ext"]
        mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}.get(ext)
        if mime and len(raw) > 3_700_000:      # oltre ~5 MB in base64 Claude rifiuta l'immagine
            return [{"type": "text", "text": f"(Allegata l'immagine {meta['name']}, id {meta['id']}, ma è troppo grande per leggerla: "
                                             "chiedi all'utente di mandarla più piccola, come screenshot, o come Excel/PDF.)"}]
        if mime:
            return [{"type": "image", "source": {"type": "base64", "media_type": mime, "data": base64.b64encode(raw).decode()}},
                    {"type": "text", "text": f"(Allegato immagine: {meta['name']}, id {meta['id']})"}]
        if ext == ".pdf" and len(raw) <= 24_000_000:
            return [{"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": base64.b64encode(raw).decode()}},
                    {"type": "text", "text": f"(Allegato PDF: {meta['name']}, id {meta['id']})"}]
        if text is not None:
            preview = text[:4000]
            return [{"type": "text", "text": f"(Allegato: {meta['name']}, id {meta['id']}. Anteprima del contenuto; per leggerlo tutto usa leggi_allegato.)\n{preview}"}]
        return [{"type": "text", "text": f"(Allegato {meta['name']} di tipo non leggibile, id {meta['id']})"}]

    def engine(self):
        st = self.svc.data["settings"]
        e = st.get("engine") or "auto"
        if e not in ("openai", "claude"):        # «auto», oppure «ollama» delle versioni vecchie
            return "claude" if st.get("apiKey") and not st.get("openaiKey") else "openai"
        return e

    def send(self, text, attachments):
        self.user_text = text or ""             # serve a capire se la generazione l'ha chiesta davvero l'utente
        if self.engine() == "openai":
            return self.send_openai(text, attachments)
        import anthropic

        s = self.svc
        key = s.data["settings"].get("apiKey")
        if not key:
            return {"error": "Per usare Claude serve la chiave: aprila in ⚙️ Impostazioni → Assistente (oppure scegli OpenAI)."}
        self.changed = False
        chat = s.data["chat"]
        content, names = [], []
        for att in attachments or []:
            meta, raw, txt = s.save_attachment(att["name"], att["b64"])
            content.extend(self._content_for_attachment(meta, raw, txt))
            names.append(meta["name"])
        today = dt.date.today()
        content.append({"type": "text", "text": f"[Oggi è {_fmt_day(today)} ({today.isoformat()}).]\n{text or '(vedi allegati)'}"})
        msgs = _clean_history(chat["messages"]) + [{"role": "user", "content": content}]
        chat["display"].append({"role": "user", "text": text, "attachments": names, "at": dt.datetime.now().isoformat(timespec="minutes")})
        client = anthropic.Anthropic(api_key=key, max_retries=3)
        model = s.data["settings"].get("model") or MODEL_DEFAULT
        actions, final = [], ""
        try:
            for _ in range(MAX_ROUNDS):
                resp = self._call(client, model, msgs)
                blocks = _echo_blocks([b.model_dump(mode="json", by_alias=True, exclude_none=True) for b in resp.content])
                msgs.append({"role": "assistant", "content": blocks})
                if resp.stop_reason == "refusal":
                    final = "Mi dispiace, non posso aiutare con questa richiesta."
                    break
                if resp.stop_reason == "pause_turn":
                    continue
                uses = [b for b in _after_fallback(resp.content) if b.type == "tool_use"]
                texts = [b.text for b in resp.content if b.type == "text" and b.text.strip()]
                if not uses:
                    final = "\n\n".join(texts)
                    break
                results = []
                for u in uses:
                    try:
                        out = self.run_tool(u.name, u.input or {})
                        results.append({"type": "tool_result", "tool_use_id": u.id, "content": out})
                        actions.append({"tool": u.name, "input": u.input, "ok": True})
                    except Exception as e:  # noqa: BLE001
                        results.append({"type": "tool_result", "tool_use_id": u.id, "content": f"Errore: {e}", "is_error": True})
                        actions.append({"tool": u.name, "input": u.input, "ok": False, "error": str(e)})
                msgs.append({"role": "user", "content": results})
            else:
                final = "Ho fatto molti passaggi e mi sono fermato: dimmi se devo continuare."
        except anthropic.AuthenticationError:
            return self._fail(chat, "La chiave dell'assistente non è valida. Controllala in ⚙️ Impostazioni.")
        except anthropic.RateLimitError:
            return self._fail(chat, "Troppe richieste in poco tempo: riprova tra un minuto.")
        except anthropic.APIConnectionError:
            return self._fail(chat, "Non riesco a collegarmi a Internet. Controlla la connessione e riprova.")
        except anthropic.BadRequestError as e:
            detail = _api_message(e)
            if chat["messages"] and not getattr(self, "_retrying", False):
                # la richiesta non andava: di solito è lo storico della conversazione; si riparte puliti e si riprova una volta
                chat["messages"] = []
                chat["display"].pop()
                self._retrying = True
                try:
                    return self.send(text, attachments)
                finally:
                    self._retrying = False
            return self._fail(chat, "Claude non ha accettato la richiesta (errore 400). Se hai allegato un file molto grande, "
                                    f"prova con uno più piccolo o con un Excel/PDF.\n\nDettaglio: {detail}")
        except anthropic.APIStatusError as e:
            return self._fail(chat, f"Errore del servizio ({e.status_code}): {_api_message(e)}. Riprova tra poco.")
        chat["messages"] = msgs
        chat["display"].append({"role": "assistant", "text": final, "actions": actions,
                                "at": dt.datetime.now().isoformat(timespec="minutes")})
        s.store.save()
        return {"reply": final, "actions": actions, "changed": self.changed}

    def _fail(self, chat, msg):
        chat["display"].append({"role": "assistant", "text": msg, "error": True, "at": dt.datetime.now().isoformat(timespec="minutes")})
        self.svc.store.save()
        return {"reply": msg, "error": msg, "changed": self.changed}

    def _call(self, client, model, msgs):
        import anthropic
        kw = dict(model=model, max_tokens=16000, system=SYSTEM, tools=_tools(), messages=msgs,
                  output_config={"effort": "medium"}, cache_control={"type": "ephemeral"})
        try:
            # ripiego automatico su un altro modello se la richiesta viene rifiutata per errore
            return client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)
        except (TypeError, anthropic.BadRequestError) as e:
            if isinstance(e, anthropic.BadRequestError) and "fallback" not in str(e).lower():
                raise
            return client.messages.create(**kw)

    # ------------------------------------------------------------ OpenAI (via Internet, chiave dell'utente)
    def send_openai(self, text, attachments):
        s = self.svc
        st = s.data["settings"]
        key = clean_key(st.get("openaiKey"))
        chat = s.data["chat"]
        if not key:
            return {"error": "Per usare OpenAI serve la chiave: inseriscila in ⚙️ Impostazioni → Assistente."}
        model = st.get("openaiModel") or OPENAI_MODEL
        self.changed = False
        parts, names, notes = [], [], []
        for att in attachments or []:
            meta, raw, txt = s.save_attachment(att["name"], att["b64"])
            names.append(meta["name"])
            ext = meta["ext"]
            mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}.get(ext)
            if mime and len(raw) <= 15_000_000:
                parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(raw).decode()}"}})
                notes.append(f"(Allegato immagine: {meta['name']}, id {meta['id']})")
            elif ext == ".pdf" and len(raw) <= 24_000_000:
                parts.append({"type": "file", "file": {"filename": meta["name"],
                                                       "file_data": "data:application/pdf;base64," + base64.b64encode(raw).decode()}})
                notes.append(f"(Allegato PDF: {meta['name']}, id {meta['id']})")
            elif txt is not None:
                notes.append(f"(Allegato: {meta['name']}, id {meta['id']}. Anteprima del contenuto; per leggerlo tutto usa leggi_allegato.)\n{txt[:4000]}")
            else:
                notes.append(f"(Allegato {meta['name']} non leggibile o troppo grande, id {meta['id']})")
        today = dt.date.today()
        body_text = "\n\n".join(notes + [f"[Oggi è {_fmt_day(today)} ({today.isoformat()}).]\n{text or '(vedi allegati)'}"])
        user = {"role": "user", "content": parts + [{"type": "text", "text": body_text}] if parts else body_text}
        # nello storico si tiene solo il testo (le foto e i PDF costerebbero a ogni messaggio)
        user_hist = {"role": "user", "content": body_text}
        chat["display"].append({"role": "user", "text": text, "attachments": names, "at": dt.datetime.now().isoformat(timespec="minutes")})
        hist = _clean_openai(chat.get("openai") or [])
        msgs = hist + [user]
        tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}}
                 for t in _tools()]
        actions, final = [], ""
        try:
            for _ in range(MAX_ROUNDS):
                r = _openai_req(key, {"model": model, "messages": [{"role": "developer", "content": SYSTEM}] + msgs,
                                      "tools": tools, "max_completion_tokens": 16000,
                                      "reasoning_effort": "none"})   # con gli strumenti, su /chat/completions OpenAI vuole il ragionamento spento
                choice = (r.get("choices") or [{}])[0]
                m = choice.get("message") or {}
                calls = m.get("tool_calls") or []
                msgs.append({"role": "assistant", "content": m.get("content") or "", **({"tool_calls": calls} if calls else {})})
                if m.get("refusal"):
                    final = m["refusal"]
                    break
                if not calls:
                    final = (m.get("content") or "").strip()
                    break
                for c in calls:
                    fn = c.get("function") or {}
                    name = fn.get("name")
                    try:
                        args = json.loads(fn.get("arguments") or "{}")
                    except ValueError:
                        args = {}
                    try:
                        out = str(self.run_tool(name, args))
                        actions.append({"tool": name, "input": args, "ok": True})
                    except Exception as e:  # noqa: BLE001
                        out = f"Errore: {e}"
                        actions.append({"tool": name, "input": args, "ok": False, "error": str(e)})
                    msgs.append({"role": "tool", "tool_call_id": c.get("id"), "content": out})
            else:
                final = "Ho fatto molti passaggi e mi sono fermato: dimmi se devo continuare."
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "ignore")
            try:
                err = json.loads(raw).get("error") or {}
            except ValueError:
                err = {"message": raw[:300]}
            code, detail = err.get("code") or err.get("type") or "", err.get("message") or raw[:300]
            if e.code in (401, 403):
                return self._fail(chat, "OpenAI non accetta la chiave. " + explain_openai_auth(detail) + f"\n\nRisposta di OpenAI: {detail}")
            if code == "insufficient_quota" or "quota" in detail.lower() or "billing" in detail.lower():
                return self._fail(chat, "Sulla chiave di OpenAI non c'è più credito: va ricaricato su platform.openai.com → Billing.")
            if e.code == 429:
                return self._fail(chat, "Troppe richieste in poco tempo: riprova tra un minuto.")
            if code == "model_not_found" or (e.code in (400, 404) and "model" in detail.lower()):
                return self._fail(chat, f"Il modello «{model}» non è disponibile con questa chiave: cambialo in ⚙️ Impostazioni → Assistente.\n\nDettaglio: {detail}")
            if e.code == 400 and hist and not getattr(self, "_retrying", False):
                chat["openai"] = []            # lo storico non andava: si riparte puliti e si riprova una volta
                chat["display"].pop()
                self._retrying = True
                try:
                    return self.send_openai(text, attachments)
                finally:
                    self._retrying = False
            return self._fail(chat, f"OpenAI ha risposto con un errore ({e.code}): {detail}")
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
            return self._fail(chat, "Non riesco a collegarmi a Internet. Controlla la connessione e riprova.")
        chat["openai"] = (hist + [user_hist] + msgs[len(hist) + 1:])[-80:]
        chat["display"].append({"role": "assistant", "text": final or "Fatto.", "actions": actions,
                                "at": dt.datetime.now().isoformat(timespec="minutes")})
        s.store.save()
        return {"reply": final, "actions": actions, "changed": self.changed}

    def reset(self):
        self.svc.data["chat"] = {"messages": [], "display": [], "openai": []}
        self.svc.store.save()
