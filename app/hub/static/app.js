/* Pylo Mobile — web app per i medici della Medicina D */
"use strict";

// ------------------------------------------------------------------ utilità
const $ = (s, el = document) => el.querySelector(s);
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat(Infinity)) if (c != null && c !== false) el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return el;
}
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* niente */ } },
  del(k) { try { localStorage.removeItem(k); } catch (e) { /* niente */ } },
};
const pad = n => String(n).padStart(2, "0");
const iso = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const parseISO = s => { const [y, m, d] = s.slice(0, 10).split("-").map(Number); return new Date(y, m - 1, d); };
const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
const MONTHS = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"];
const MON = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"];
const WD = ["domenica", "lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato"];
const WDS = ["dom", "lun", "mar", "mer", "gio", "ven", "sab"];
const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
const fmtDay = s => { const d = parseISO(s); return `${WDS[d.getDay()]} ${d.getDate()} ${MON[d.getMonth()]}`; };
const fmtRange = (a, b) => a === b ? fmtDay(a) : `${fmtDay(a)} – ${fmtDay(b)}`;
const today = () => iso(new Date());
const timeTxt = t => (t || "").replace("-", "–");

const ICONS = {
  home: '<path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
  cal: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
  calplus: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18M12 13v5M9.5 15.5h5"/>',
  team: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.5 3-5.5 6.5-5.5s6.5 2 6.5 5.5"/><circle cx="17" cy="9" r="2.5"/><path d="M17 14c2.5 0 4.5 1.5 4.5 4.5"/>',
  plus: '<path d="M12 5v14M5 12h14"/><rect x="3" y="3" width="18" height="18" rx="4"/>',
  shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
  down: '<path d="M12 3v12M7 10l5 5 5-5M4 20h16"/>',
  left: '<path d="M15 18l-6-6 6-6"/>', right: '<path d="M9 18l6-6-6-6"/>',
  send: '<path d="M3 11l18-7-7 18-2-8-9-3z"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>',
  person: '<circle cx="9" cy="8" r="4"/><path d="M2 21c0-4 3-6 7-6s7 2 7 6"/><path d="M19 8v6M16 11h6"/>',
};
const ico = (name, size = 20) => h("span", { "aria-hidden": "true", style: "display:inline-flex",
  html: `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</svg>` });

function toast(msg, err) {
  const t = h("div", { class: "toast" + (err ? " err" : ""), role: "status" }, msg);
  $("#toast-root").append(t); setTimeout(() => t.remove(), err ? 5000 : 3000);
}

// ------------------------------------------------------------------ dati
let TOKEN = store.get("pylo.token", null) || (() => { try { return sessionStorage.getItem("pylo.token"); } catch (e) { return null; } })();
const IOS = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
// iPhone: l'app sulla schermata Home ha una memoria separata da Safari. La chiave arriva nell'indirizzo (?k=…):
// la uso solo se questo telefono non ne ha già una (e non è una chiave già scollegata).
const URL_K = new URLSearchParams(location.search).get("k");
// (se il server non la riconosce compare la schermata del codice, senza giri a vuoto; niente lista nera: un intoppo
// passeggero del server non deve costringere a cancellare e rifare l'icona)
if (!TOKEN && URL_K) { TOKEN = URL_K; store.set("pylo.token", TOKEN); }
function keyInUrl() {
  // solo su iPhone/iPad, in Safari: con la chiave nell'indirizzo «Aggiungi alla schermata Home» crea un'icona già collegata.
  // Mai sui computer (la cronologia di un PC condiviso la conserverebbe) e mai per chi entra con la password.
  if (!IOS || store.get("pylo.via", "") === "password" || !store.get("pylo.token", null)) return;
  if (TOKEN && URL_K !== TOKEN) location.replace("/?k=" + encodeURIComponent(TOKEN) + (location.hash.startsWith("#join=") ? "#home" : location.hash));
}
let ME = store.get("pylo.cache", null);
let OFFLINE = false;
const UI = { tab: "home", month: null, teamDate: today(), reqType: "ferie" };

async function api(path, body) {
  const opt = { headers: { Authorization: "Bearer " + TOKEN } };
  if (body !== undefined) { opt.method = "POST"; opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  const r = await fetch(path, opt);
  let j = null;
  try { j = await r.json(); } catch (e) { /* niente */ }
  if (r.status === 401) { logout(); throw new Error("Collega di nuovo il telefono"); }
  if (!r.ok) throw new Error((j && j.error) || "Errore " + r.status);
  return j;
}
async function load(quiet) {
  try {
    ME = await api("/m/api/me");
    LAST_LOAD = Date.now();
    OFFLINE = false;
    if (store.get("pylo.token", null)) store.set("pylo.cache", ME);
  } catch (e) {
    if (!TOKEN) return;
    OFFLINE = true;
    if (!quiet) toast("Pylo non è raggiungibile: vedi i dati dell'ultima apertura", true);
  }
  render();
}
function logout() {
  TOKEN = null; ME = null; store.del("pylo.token"); store.del("pylo.cache"); store.del("pylo.via");
  try { sessionStorage.removeItem("pylo.token"); } catch (e) { /* niente */ }
  if (URL_K) history.replaceState(null, "", "/");
  render();
}
async function signOut() {
  if (!confirm("Uscire da Pylo su questo dispositivo? Per rientrare servirà la password o un nuovo codice.")) return;
  try { await api("/m/api/logout", {}); } catch (e) { /* esco comunque */ }
  logout();
}

// ------------------------------------------------------------------ navigazione
function tabs() {
  const nav = $("#tabs");
  if (!ME) { nav.hidden = true; return; }
  nav.hidden = false;
  const unanswered = (ME.polls || []).filter(p => !p.answer).length;
  const adminN = ME.admin ? ME.admin.requests.length : 0;
  const t = [["home", "Home", "home", unanswered], ["turni", "I miei turni", "cal"], ["team", "Team", "team"], ["richieste", "Richieste", "plus"]];
  if (ME.doc.responsabile) t.push(["gestione", "Gestione", "shield", adminN]);
  nav.replaceChildren(...t.map(([k, l, i, n]) => h("a", { href: "#" + k, class: UI.tab === k ? "on" : "", "aria-current": UI.tab === k ? "page" : null },
    ico(i, 22), l, n ? h("span", { class: "badge", "aria-label": n + " da vedere" }, n) : null)));
}
let LAST_LOAD = 0;
window.addEventListener("hashchange", () => { route(); window.scrollTo(0, 0); if (TOKEN && Date.now() - LAST_LOAD > 15000) load(true); });
function route() {
  const k = location.hash.slice(1);
  if (k.startsWith("join=")) { TOKEN = null; ME = null; return render(); }
  UI.tab = ["home", "turni", "team", "richieste", "gestione"].includes(k) ? k : "home";
  render();
}
function render() {
  const v = $("#view");
  if (!TOKEN || !ME) { tabs(); return renderJoin(v); }
  tabs();
  const pages = { home: renderHome, turni: renderTurni, team: renderTeam, richieste: renderRichieste, gestione: renderGestione };
  v.replaceChildren(...[OFFLINE ? h("div", { class: "offline" }, "Senza collegamento: dati dell'ultima apertura.") : null, ...pages[UI.tab](v)].filter(Boolean));
}

// ------------------------------------------------------------------ ingresso
function renderJoin(v) {
  const code = h("input", { class: "inp code", id: "code", autocomplete: "one-time-code", autocapitalize: "characters", maxlength: "8", placeholder: "CODICE", "aria-label": "Codice di accesso" });
  const go = async () => {
    try {
      const r = await fetch("/m/api/join", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code: code.value }) });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error);
      TOKEN = j.token; store.set("pylo.token", TOKEN);
      UI.tab = "home";
      await load();
      keyInUrl();
    } catch (e) { toast(e.message, true); }
  };
  // accesso con cognome e password (computer dell'ospedale, iPad…): la password si imposta da un dispositivo già collegato
  const sur = h("input", { class: "inp", autocomplete: "username", autocapitalize: "characters", placeholder: "Es. BALDINI", "aria-label": "Cognome" });
  const pw = h("input", { class: "inp", type: "password", autocomplete: "current-password", "aria-label": "Password" });
  const keep = h("input", { type: "checkbox" });
  const goPw = async btn => {
    btn.disabled = true;
    try {
      const r = await fetch("/m/api/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ surname: sur.value, password: pw.value }) });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error);
      TOKEN = j.token;
      if (keep.checked) { store.set("pylo.token", TOKEN); store.set("pylo.via", "password"); }
      else { try { sessionStorage.setItem("pylo.token", TOKEN); } catch (e) { /* niente */ } }
      UI.tab = "home";
      await load();
    } catch (e) { toast(e.message, true); } finally { btn.disabled = false; }
  };
  pw.addEventListener("keydown", e => { if (e.key === "Enter") goPw(e.target); });
  const withCode = !!location.hash.match(/join=/);
  v.replaceChildren(h("div", { class: "col join", style: "gap:16px" },
    h("img", { src: "/logo-ausl.svg", alt: "AUSL di Bologna", class: "ausl", style: "align-self:center;width:240px;max-width:80%;margin-bottom:12px" }),
    h("img", { src: "/icon-192.png", alt: "", class: "logo" }),
    h("h1", { style: "text-align:center" }, "Pylo"),
    h("p", { class: "sub", style: "text-align:center;margin:0" }, "I turni della Medicina D"),
    h("label", { class: "f" }, "Codice che ti ha dato il responsabile", code),
    h("button", { class: "btn primary block", onclick: go }, "Entra con il codice"),
    h("p", { class: "tiny muted", style: "text-align:center" }, "Il codice si usa una volta sola: dopo, il dispositivo resta collegato."),
    withCode ? null : h("details", { class: "card pad", open: !IOS },
      h("summary", { style: "font-weight:700;cursor:pointer" }, "Oppure entra con cognome e password"),
      h("div", { class: "col", style: "gap:10px;margin-top:10px" },
        h("label", { class: "f" }, "Cognome", sur),
        h("label", { class: "f" }, "Password", pw),
        h("label", { class: "row small", style: "gap:8px" }, keep, "Ricordami su questo dispositivo (non spuntarlo sui computer condivisi)"),
        h("button", { class: "btn block", onclick: e => goPw(e.currentTarget) }, "Entra"),
        h("span", { class: "tiny muted" }, "La password si sceglie dal telefono già collegato: Home → Accesso da altri dispositivi.")))));
  code.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
  const m = location.hash.match(/join=([A-Za-z0-9]+)/);
  if (m) { code.value = m[1]; go(); }
}

// ------------------------------------------------------------------ helpers comuni
const STATUS = {
  in_attesa: ["In attesa", "wait"], approvata: ["Approvata", "ok"], rifiutata: ["Non accolta", "no"],
  registrata: ["Registrata", "grey"], ritirata: ["Ritirata", "grey"],
};
const TYPE = { ferie: "Ferie", malattia: "Malattia", l104: "Legge 104", desiderata: "Desiderata", corso: "Corso / congresso" };
const NO_REJECT = ["malattia", "l104"];
const KIND = { libero: "libero", vorrei: "vorrei il turno", non_vorrei: "non vorrei il turno" };
function reqStatus(r) {
  if (r.status === "in_attesa" && r.preview && r.preview.noFit) return ["Da concordare", "wait"];
  return STATUS[r.status] || [r.status, "grey"];
}
function reqTitle(r) { return `${TYPE[r.type]}${r.type === "desiderata" ? " · " + (KIND[r.kind] || "") : ""} · ${fmtRange(r.from, r.to)}`; }
function reqSub(r) {
  if (r.applied && r.outcome) return r.outcome;
  if (r.status === "in_attesa" && r.preview && r.preview.noFit) return "Il responsabile vuole parlarne con te";
  if (r.status === "in_attesa") return "Inviata il " + fmtDay(r.created);
  if (r.statusNote) return r.statusNote;
  if (r.type === "malattia") return "Il responsabile riorganizza i turni sentendo i colleghi";
  if (r.type === "l104") return "Il responsabile riorganizza i turni di quei giorni";
  return r.decidedAt ? "Decisa il " + fmtDay(r.decidedAt) : "";
}
function reqRow(r, withCancel) {
  const [l, c] = reqStatus(r);
  return h("div", { class: "item" }, h("div", { class: "grow" }, h("b", {}, reqTitle(r)), h("span", { class: "s" }, reqSub(r))),
    h("div", { class: "col", style: "align-items:flex-end;gap:6px" }, h("span", { class: "pill " + c }, l),
      withCancel && r.status === "in_attesa" ? h("button", { class: "btn", style: "min-height:34px;font-size:12px", onclick: async () => {
        if (!confirm("Ritirare la richiesta?")) return;
        try { await api("/m/api/request/cancel", { id: r.id }); toast("Richiesta ritirata"); load(true); } catch (e) { toast(e.message, true); }
      } }, "Ritira") : null));
}
const myShifts = () => (ME.shifts || []);
const isNight = s => s.slot === "N1" || s.slot === "N3" || s.slot === "XN";
const isFest = s => ["FG", "FM", "FP", "XG"].includes(s.slot);

// ------------------------------------------------------------------ HOME
function renderHome() {
  const t = today();
  const next = myShifts().filter(s => s.kind === "turno" && s.date >= t);
  const n0 = next[0], n1 = next[1];
  const tomorrow = iso(addDays(new Date(), 1));
  const when = d => d === t ? "Oggi" : d === tomorrow ? "Domani" : cap(fmtDay(d));
  const seen = store.get("pylo.seen", "");
  const anns = (ME.announcements || []).slice(0, 5);
  setTimeout(() => store.set("pylo.seen", anns[0] ? anns[0].at : seen), 1500);
  const isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent);
  const standalone = window.navigator.standalone || matchMedia("(display-mode: standalone)").matches;
  const out = [
    h("img", { src: "/logo-ausl.svg", alt: "AUSL di Bologna", style: "width:200px;max-width:60%;margin-bottom:-4px" }),
    h("div", { class: "between" },
      h("div", { class: "col" }, h("span", { class: "sub" }, cap(WD[new Date().getDay()]) + " " + new Date().getDate() + " " + MONTHS[new Date().getMonth()]),
        h("h1", {}, "Ciao, " + ME.doc.name.split(" ")[0])),
      h("button", { class: "icon-btn", "aria-label": "Aggiorna", onclick: () => load() }, ico("refresh"))),
  ];
  if (isIOS && !standalone && !store.get("pylo.noInstall", false))
    out.push(h("div", { class: "note blue" }, h("span", { style: "flex:1" }, "Per averla come un'app: tocca ", h("b", {}, "Condividi"), " in Safari e poi ", h("b", {}, "«Aggiungi alla schermata Home»"), "."),
      h("button", { class: "btn", style: "min-height:32px;padding:0 10px", onclick: () => { store.set("pylo.noInstall", true); render(); } }, "Ok")));
  out.push(n0 ? h("div", { class: "hero" }, h("span", { class: "k" }, "Prossimo turno"),
    h("div", { class: "between", style: "align-items:flex-end" },
      h("div", { class: "col" }, h("span", { class: "big" }, when(n0.date)), h("span", { class: "s" }, `${n0.label} · ${timeTxt(n0.time)}`)),
      n1 ? h("span", { class: "small", style: "color:#cdeee0;text-align:right" }, `poi ${fmtDay(n1.date)} · ${n1.label}`) : null),
    h("a", { href: "#turni", class: "btn white", style: "align-self:flex-start" }, "Tutti i miei turni"))
    : h("div", { class: "hero" }, h("span", { class: "k" }, "Prossimo turno"), h("span", { class: "s" }, ME.months.length ? "Nessun turno nei mesi pubblicati." : "I turni non sono ancora stati pubblicati.")));

  const polls = (ME.polls || []).filter(p => p.date >= t);
  if (polls.length) {
    out.push(h("h2", {}, "Puoi coprire?"));
    out.push(h("div", { class: "card list" }, polls.map(p => h("div", { class: "item", style: "flex-wrap:wrap" },
      h("div", { class: "grow" }, h("b", {}, `${cap(fmtDay(p.date))} · ${p.label}`), h("span", { class: "s" }, `${timeTxt(p.time)} · serve una sostituzione`)),
      p.answer ? h("span", { class: "pill " + (p.answer === "si" ? "ok" : "grey") }, p.answer === "si" ? "Hai detto sì" : "Hai detto no") : null,
      h("div", { class: "btns", style: "width:100%" },
        h("button", { class: "btn" + (p.answer === "si" ? " primary" : ""), onclick: () => answer(p, "si") }, "Sì, posso"),
        h("button", { class: "btn", onclick: () => answer(p, "no") }, "No"))))));
  }
  out.push(h("h2", {}, "Annunci"));
  out.push(anns.length ? h("div", { class: "card list" }, anns.map(a => h("div", { class: "ann" },
    h("span", { class: "ico", style: "color:var(--green)" }, ico(a.kind === "turni" ? "cal" : "send", 18)),
    h("div", { class: "grow col", style: "flex:1;gap:2px" },
      h("div", { class: "between", style: "align-items:flex-start" }, h("b", {}, a.title), a.at > seen ? h("span", { class: "dot", "aria-label": "nuovo" }) : null),
      a.body ? h("span", { class: "small", style: "color:var(--dim)" }, a.body) : null,
      h("span", { class: "tiny muted" }, `${a.author} · ${fmtDay(a.at)}`),
      a.kind === "turni" ? h("div", { class: "btns", style: "margin-top:6px" }, h("a", { class: "btn soft", href: "#turni", onclick: () => (UI.month = a.month) }, "I miei turni"),
        h("button", { class: "btn", onclick: () => openPdf(a.month) }, "PDF")) : null))))
    : h("div", { class: "card empty" }, "Nessun annuncio."));
  const reqs = (ME.requests || []).slice(0, 3);
  if (reqs.length) {
    out.push(h("div", { class: "between" }, h("h2", {}, "Le tue richieste"), h("a", { href: "#richieste", class: "small", style: "font-weight:600;text-decoration:none" }, "Tutte")));
    out.push(h("div", { class: "card list" }, reqs.map(r => reqRow(r))));
  }
  out.push(accessCard());
  return out;
}
function accessCard() {
  const p1 = h("input", { class: "inp", type: "password", autocomplete: "new-password", placeholder: "Almeno 8 caratteri", "aria-label": "Nuova password" });
  const p2 = h("input", { class: "inp", type: "password", autocomplete: "new-password", placeholder: "Ripeti", "aria-label": "Ripeti la password" });
  const save = async btn => {
    if (p1.value !== p2.value) return toast("Le due password non coincidono", true);
    btn.disabled = true;
    try { await api("/m/api/password", { password: p1.value }); toast("Password salvata: ora puoi entrare anche da un computer o un iPad"); load(true); }
    catch (e) { toast(e.message, true); } finally { btn.disabled = false; }
  };
  return h("details", { class: "card pad" },
    h("summary", { style: "font-weight:700;cursor:pointer" }, "🔑 Accesso da altri dispositivi"),
    h("div", { class: "col", style: "gap:10px;margin-top:10px" },
      h("span", { class: "small" }, ME.hasPassword
        ? `Hai una password: da qualsiasi computer o iPad apri ${location.host} ed entra con il cognome ${ME.doc.surname} e la password.`
        : `Scegli una password per entrare da qualsiasi computer o iPad (anche quello dell'ospedale): apri ${location.host} ed entra con il cognome ${ME.doc.surname}.`),
      h("label", { class: "f" }, ME.hasPassword ? "Nuova password" : "Password", p1), h("label", { class: "f" }, "Ripeti", p2),
      h("div", { class: "btns" },
        h("button", { class: "btn primary", onclick: e => save(e.currentTarget) }, ME.hasPassword ? "Cambia password" : "Salva password"),
        ME.hasPassword ? h("button", { class: "btn", onclick: async () => {
          if (!confirm("Togliere la password? Potrai entrare solo dai dispositivi già collegati.")) return;
          try { await api("/m/api/password", { remove: true }); toast("Password tolta"); load(true); } catch (e) { toast(e.message, true); }
        } }, "Togli password") : null),
      h("button", { class: "btn", onclick: signOut }, "Esci da questo dispositivo")));
}
async function answer(p, a) {
  try { await api("/m/api/poll", { id: p.id, answer: a }); toast(a === "si" ? "Grazie! Il responsabile lo vede subito." : "Risposta inviata"); load(true); }
  catch (e) { toast(e.message, true); }
}

// ------------------------------------------------------------------ I MIEI TURNI
const pdfUrl = m => `/m/pdf?month=${m}&t=${encodeURIComponent(TOKEN)}`;
// PDF dentro l'app, con «Indietro»: nell'app installata su iPhone un link normale non avrebbe modo di tornare
function openPdf(month) {
  closePdf(true);
  const [y, m] = month.split("-").map(Number);
  const name = `Turni ${MONTHS[m - 1]} ${y}.pdf`;
  const save = async () => {
    try {
      const blob = await (await fetch(pdfUrl(month))).blob();
      const file = new File([blob], name, { type: "application/pdf" });
      if (navigator.canShare && navigator.canShare({ files: [file] })) return await navigator.share({ files: [file], title: name });
      const a = h("a", { href: URL.createObjectURL(blob), download: name }); document.body.append(a); a.click(); a.remove();
    } catch (e) { if (e.name !== "AbortError") toast("Non riesco a salvare il PDF", true); }
  };
  const ov = h("div", { class: "pdfview", id: "pdfview", role: "dialog", "aria-label": name },
    h("div", { class: "pdfbar" },
      h("button", { class: "btn", onclick: () => history.back() }, ico("left", 18), "Indietro"),
      h("b", { class: "small", style: "flex:1;text-align:center" }, `${cap(MONTHS[m - 1])} ${y}`),
      h("button", { class: "btn primary", onclick: save }, ico("down", 18), "Salva")),
    h("div", { class: "sheetwrap" }, monthSheet(month)));
  document.body.append(ov);
  history.pushState({ pdf: true }, "", location.href);
}
// il foglio del mese come nel PDF: colori dei medici, i propri turni riquadrati
const SHEET_COLS = [["RESPO", ["RESPO"]], ["Settore 1", ["R1"]], ["Settore 2", ["R2"]], ["Pomeriggio", ["P", "PP"]], ["Festivo", ["FG", "FM", "FP"]], ["Notte P1", ["N1"]], ["Notte P3", ["N3"]]];
function monthSheet(month) {
  const [y, m] = month.split("-").map(Number);
  const last = new Date(y, m, 0).getDate();
  const fest = new Set(ME.festivi || []);
  const me = ME.doc.surname;
  const rows = [];
  for (let d = 1; d <= last; d++) {
    const k = `${month}-${pad(d)}`;
    const dt = new Date(y, m - 1, d);
    const info = ME.team[k] || { slots: [] };
    const isF = dt.getDay() === 0 || fest.has(k) || info.fest;
    rows.push(h("tr", { class: isF ? "f" : dt.getDay() === 6 ? "s" : "" },
      h("td", {}, pad(d)), h("td", {}, WDS[dt.getDay()]),
      SHEET_COLS.map(([, slots]) => {
        const ss = info.slots.filter(s => slots.includes(s.slot));
        if (!ss.length) return h("td", {});
        const who = ss[0].who;
        const c = (ME.colors || {})[who];
        const mine = ss.some(s => s.who === me);
        const txt = ss.map(s => (s.slot === "FM" ? "m. " : s.slot === "FP" ? "p. " : "") + s.who).join(" / ");
        return h("td", { class: mine ? "mine" : "", style: c ? `background:${c}26;color:${darkHex(c)};${mine ? `outline:2px solid ${c};outline-offset:-2px` : ""}` : "" }, txt);
      })));
  }
  return h("table", { class: "sheet" }, h("thead", {}, h("tr", {}, ["", ""].concat(SHEET_COLS.map(c => c[0])).map(x => h("th", {}, x)))), h("tbody", {}, rows));
}
function closePdf(silent) { const o = $("#pdfview"); if (o) o.remove(); }
window.addEventListener("popstate", () => closePdf());
// mesi tra cui si scorre: dal primo che il telefono ha fino al più lontano tra l'ultimo pubblicato e il mese prossimo
const ymAdd = (ym, n) => { const [y, m] = ym.split("-").map(Number); const d = new Date(y, m - 1 + n, 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`; };
function monthRange(months) {
  const cur = today().slice(0, 7);
  const last = [months[months.length - 1], ymAdd(cur, 1)].sort()[1];
  const out = [];
  for (let m = [months[0], cur].sort()[0]; m <= last && out.length < 240; m = ymAdd(m, 1)) out.push(m);
  return out;
}
const notYet = ym => { const [y, m] = ym.split("-").map(Number); return h("div", { class: "card empty" }, `I turni di ${MONTHS[m - 1]} ${y} non sono ancora stati pubblicati dal responsabile.`); };
function renderTurni() {
  const months = ME.months || [];
  if (!months.length) return [h("h1", {}, "I miei turni"), h("div", { class: "card empty" }, "Il responsabile non ha ancora pubblicato i turni.")];
  const cur = today().slice(0, 7);
  const range = monthRange(months);
  if (!UI.month || !range.includes(UI.month)) UI.month = months.includes(cur) ? cur : months.find(m => m > cur) || months[months.length - 1];
  const i = range.indexOf(UI.month);
  const published = months.includes(UI.month);
  const [y, m] = UI.month.split("-").map(Number);
  const list = myShifts().filter(s => s.date.startsWith(UI.month));
  const tt = list.filter(s => s.kind === "turno");
  const hours = tt.reduce((a, s) => a + (s.alp ? 0 : s.hours || 0), 0);     // Similalp: fuori dall'orario di servizio
  const calUrl = `webcal://${location.host}/cal/${ME.calToken}.ics`;
  const t = today();
  const navBtn = (dir, dis) => h("button", { class: "icon-btn", "aria-label": dir < 0 ? "Mese precedente" : "Mese successivo", disabled: dis,
    onclick: () => { UI.month = range[i + dir]; render(); } }, ico(dir < 0 ? "left" : "right", 18));
  const kindTag = s => s.kind === "turno" ? h("span", { class: "tag" + (isNight(s) ? " night" : isFest(s) ? " fest" : "") }, (s.hours || 6) + " h")
    : h("span", { class: "tag grey" }, s.kind === "assenza" ? "Assenza" : s.kind === "riposo" ? "Riposo" : "Attività");
  return [
    h("div", { class: "between" }, navBtn(-1, i <= 0), h("h1", { style: "font-size:22px" }, cap(MONTHS[m - 1]) + " " + y), navBtn(1, i >= range.length - 1)),
    ...(published ? [] : [notYet(UI.month)]),
  ].concat(!published ? [] : [
    h("div", { class: "stats" },
      h("div", { class: "stat" }, h("b", {}, tt.length), h("span", {}, "turni")),
      h("div", { class: "stat" }, h("b", {}, hours + " h"), h("span", {}, "ore")),
      h("div", { class: "stat" }, h("b", {}, tt.filter(isNight).length), h("span", {}, "notti")),
      h("div", { class: "stat" }, h("b", {}, tt.filter(isFest).length), h("span", {}, "festivi"))),
    h("div", { class: "btns" },
      h("a", { class: "btn primary", href: calUrl }, ico("calplus", 18), "Nel calendario"),
      h("button", { class: "btn", onclick: () => openPdf(UI.month) }, ico("down", 18), "PDF")),
    h("span", { class: "tiny muted", style: "margin-top:-8px" }, "«Nel calendario» aggiunge i tuoi turni al calendario del telefono, che si aggiorna da solo se cambiano."),
    list.length ? h("div", { class: "card list", style: "overflow:hidden" }, list.map(s => {
      const d = parseISO(s.date);
      const cls = "item day" + (s.kind === "turno" && isNight(s) ? " night" : s.kind === "turno" && isFest(s) ? " fest" : s.kind !== "turno" ? " abs" : "") + (s.date === t ? " today" : "");
      return h("div", { class: cls },
        h("div", { class: "dnum" }, h("b", {}, d.getDate()), h("span", {}, WDS[d.getDay()])),
        h("div", { class: "grow" }, h("b", {}, s.label), h("span", { class: "s" }, s.time ? timeTxt(s.time) : s.kind === "riposo" ? "dopo la notte" : "")),
        kindTag(s));
    })) : h("div", { class: "card empty" }, "Nessun turno questo mese."),
  ]);
}

// ------------------------------------------------------------------ TEAM
const WIDE = () => matchMedia("(min-width: 900px)").matches;
function teamModeBtns() {
  const mode = UI.teamMode || (WIDE() ? "mese" : "giorno");
  return h("div", { class: "seg", role: "group", "aria-label": "Vista" }, [["giorno", "Giorno"], ["mese", "Mese"]].map(([k, l]) =>
    h("button", { class: k === mode ? "on" : "", "aria-pressed": k === mode ? "true" : "false", onclick: () => { UI.teamMode = k; render(); } }, l)));
}
function renderTeamMonth() {
  const months = ME.months || [];
  if (!months.length) return [h("div", { class: "between" }, h("h1", {}, "Team"), teamModeBtns()), h("div", { class: "card empty" }, "Il responsabile non ha ancora pubblicato i turni.")];
  const cur = today().slice(0, 7);
  const range = monthRange(months);
  if (!UI.teamMonth || !range.includes(UI.teamMonth)) UI.teamMonth = months.includes(cur) ? cur : months.find(m => m > cur) || months[months.length - 1];
  const i = range.indexOf(UI.teamMonth);
  const published = months.includes(UI.teamMonth);
  const [y, m] = UI.teamMonth.split("-").map(Number);
  const nav = (dir, dis) => h("button", { class: "icon-btn", "aria-label": dir < 0 ? "Mese precedente" : "Mese successivo", disabled: dis,
    onclick: () => { UI.teamMonth = range[i + dir]; render(); } }, ico(dir < 0 ? "left" : "right", 18));
  return [
    h("div", { class: "between" }, h("h1", {}, "Team"), teamModeBtns()),
    h("div", { class: "between" }, nav(-1, i <= 0), h("h2", { style: "margin:0" }, cap(MONTHS[m - 1]) + " " + y),
      h("div", { class: "row" }, published ? h("button", { class: "btn", style: "min-height:36px", onclick: () => openPdf(UI.teamMonth) }, ico("down", 16), "PDF") : null, nav(1, i >= range.length - 1))),
    published ? h("div", { class: "card", style: "overflow:auto" }, monthSheet(UI.teamMonth)) : notYet(UI.teamMonth),
    h("span", { class: "tiny muted" }, "In evidenza i tuoi turni. Delle assenze dei colleghi vedi solo i giorni, non il motivo."),
  ];
}
function renderTeam() {
  if ((UI.teamMode || (WIDE() ? "mese" : "giorno")) === "mese") return renderTeamMonth();
  const sel = parseISO(UI.teamDate);
  const monday = addDays(sel, -((sel.getDay() + 6) % 7));
  const days = [...Array(7).keys()].map(k => addDays(monday, k));
  const fest = new Set(ME.festivi || []);
  const info = ME.team[UI.teamDate];
  const me = ME.doc.surname;
  return [
    h("div", { class: "between" }, h("h1", {}, "Team"), teamModeBtns()),
    h("div", { class: "between" }, h("span", {}),
      h("div", { class: "row" },
        h("button", { class: "icon-btn", "aria-label": "Settimana precedente", onclick: () => { UI.teamDate = iso(addDays(sel, -7)); render(); } }, ico("left", 18)),
        h("button", { class: "icon-btn", "aria-label": "Settimana successiva", onclick: () => { UI.teamDate = iso(addDays(sel, 7)); render(); } }, ico("right", 18)))),
    h("span", { class: "sub", style: "margin-top:-10px" }, `${days[0].getDate()} ${MON[days[0].getMonth()]} – ${days[6].getDate()} ${MON[days[6].getMonth()]} ${days[6].getFullYear()}`),
    h("div", { class: "strip" }, days.map(d => {
      const k = iso(d);
      return h("button", { class: "dbtn" + (k === UI.teamDate ? " on" : "") + (d.getDay() === 0 || fest.has(k) ? " fest" : ""), "aria-pressed": k === UI.teamDate ? "true" : "false",
        onclick: () => { UI.teamDate = k; render(); } }, WDS[d.getDay()], h("b", {}, d.getDate()));
    })),
    h("h2", {}, cap(WD[sel.getDay()]) + " " + sel.getDate() + " " + MONTHS[sel.getMonth()]),
    info && info.slots.length ? h("div", { class: "card list", style: "overflow:hidden" }, info.slots.map(s => h("div", { class: "item", style: s.who === me ? "background:var(--green-tint)" : "" },
      h("div", { class: "grow" }, h("b", {}, s.label), h("span", { class: "s" }, timeTxt(s.time))),
      whoChip(s.who, s.who === me))))
      : h("div", { class: "card empty" }, "Turni non ancora pubblicati per questo giorno."),
    info && (info.absent.length || info.rest.length) ? h("h2", {}, "Fuori reparto") : null,
    info && (info.absent.length || info.rest.length) ? h("div", { class: "card list" },
      info.absent.map(n => h("div", { class: "item" }, h("div", { class: "grow" }, h("b", {}, n)), h("span", { class: "small muted", style: "font-weight:600" }, "assente"))),
      info.rest.map(n => h("div", { class: "item" }, h("div", { class: "grow" }, h("b", {}, n)), h("span", { class: "small muted", style: "font-weight:600" }, "riposo")))) : null,
    h("span", { class: "tiny muted" }, "Delle assenze dei colleghi vedi solo i giorni, non il motivo."),
  ];
}

const darkHex = c => c ? "#" + [1, 3, 5].map(i => Math.round(parseInt(c.slice(i, i + 2), 16) * 0.72).toString(16).padStart(2, "0")).join("") : "";
function whoChip(name, mine) {
  const c = (ME.colors || {})[name];
  const dark = darkHex(c);
  const st = c ? `background:${c}22;color:${dark};border:${mine ? 2 : 1}px solid ${c}${mine ? "" : "55"}` : "";
  return h("span", { class: "who", style: st }, name + (mine ? " · tu" : ""));
}

// ------------------------------------------------------------------ RICHIESTE
const HINT = {
  ferie: "Il responsabile la approva o la rifiuta. Pylo gli prepara un prospetto dei cambi; i tuoi turni cambiano solo dopo l'approvazione.",
  malattia: "Viene registrata subito, non serve approvazione. Il responsabile riorganizza i tuoi turni dopo aver sentito i colleghi.",
  l104: "Permesso Legge 104: viene registrato subito, non serve approvazione. Ogni giorno ti esenta dai turni di quella giornata, notte inclusa. Al massimo 3 giorni al mese.",
  desiderata: "Il responsabile la approva o la rifiuta. Se non c'è modo di accontentarti, ne parlate prima che decida.",
  corso: "Il responsabile la approva o la rifiuta. Pylo gli prepara un prospetto dei cambi; i tuoi turni cambiano solo dopo l'approvazione.",
};
const PH = { ferie: "Facoltativa", malattia: "Numero di protocollo del certificato (facoltativo)", l104: "Facoltativa", desiderata: "Es. matrimonio di mio fratello", corso: "Nome del corso o congresso, città" };
function renderRichieste() {
  const t = UI.reqType;
  const from = h("input", { class: "inp", type: "date", value: today() });
  const to = h("input", { class: "inp", type: "date", value: today() });
  from.addEventListener("change", () => { if (to.value < from.value) to.value = from.value; });
  const kind = h("select", { class: "inp" }, Object.entries({ libero: "Libero tutto il giorno", vorrei: "Vorrei lavorare", non_vorrei: "Non vorrei lavorare" }).map(([k, l]) => h("option", { value: k }, l)));
  const slot = h("select", { class: "inp" }, [["any", "qualsiasi turno"], ["P", "il pomeriggio"], ["N", "la notte"], ["F", "il festivo"]].map(([k, l]) => h("option", { value: k }, l)));
  const note = h("textarea", { class: "inp", rows: "3", placeholder: PH[t] });
  const send = async btn => {
    btn.disabled = true;
    try {
      await api("/m/api/request", { type: t, from: from.value, to: to.value || from.value, kind: t === "desiderata" ? kind.value : null,
        slot: t === "desiderata" && kind.value !== "libero" ? slot.value : "any", note: note.value });
      toast(t === "malattia" ? "Malattia comunicata. Guarisci presto!" : t === "l104" ? "Permesso 104 comunicato al responsabile" : "Richiesta inviata al responsabile");
      note.value = ""; load(true);
    } catch (e) { toast(e.message, true); } finally { btn.disabled = false; }
  };
  const sendBtn = h("button", { class: "btn primary block", onclick: e => send(e.currentTarget) }, t === "malattia" ? "Comunica la malattia" : t === "l104" ? "Comunica il permesso 104" : "Invia al responsabile");
  const reqs = ME.requests || [];
  return [
    h("h1", {}, "Nuova richiesta"),
    h("div", { class: "types", role: "group", "aria-label": "Tipo di richiesta" }, Object.entries(TYPE).filter(([k]) => k !== "l104" || (ME.caps || []).includes("l104")).map(([k, l]) =>
      h("button", { class: k === t ? "on" : "", "aria-pressed": k === t ? "true" : "false", onclick: () => { UI.reqType = k; render(); } }, l))),
    h("div", { class: "card pad col", style: "gap:12px" },
      h("div", { class: "row", style: "gap:10px" }, h("label", { class: "f" }, "Dal", from), h("label", { class: "f" }, "Al", to)),
      t === "desiderata" ? h("div", { class: "row", style: "gap:10px" }, h("label", { class: "f" }, "Cosa desideri", kind), h("label", { class: "f" }, "Quale turno", slot)) : null,
      h("label", { class: "f" }, NO_REJECT.includes(t) ? "Nota" : "Nota per il responsabile", note),
      h("div", { class: "hint" }, HINT[t])),
    sendBtn,
    h("h2", {}, "Inviate"),
    reqs.length ? h("div", { class: "card list" }, reqs.map(r => reqRow(r, true))) : h("div", { class: "card empty" }, "Nessuna richiesta inviata."),
  ];
}

// ------------------------------------------------------------------ GESTIONE (responsabile)
function renderGestione() {
  if (!ME.admin) return [h("h1", {}, "Gestione"), h("div", { class: "card empty" }, "Solo per il responsabile.")];
  const reqs = ME.admin.requests;
  const sick = reqs.filter(r => NO_REJECT.includes(r.type));
  const pend = reqs.filter(r => r.status === "in_attesa");
  const polls = ME.admin.polls || [];
  const ann = h("textarea", { class: "inp", rows: "2", placeholder: "Es. riunione di reparto giovedì alle 14:30" });
  const decide = async (r, d) => {
    if (d === "reject" && !confirm(`Rifiutare la richiesta di ${r.surname}?`)) return;
    try { await api("/m/api/admin/decide", { id: r.id, decision: d }); toast(d === "approve" ? "Approvata: applica i cambi da Pylo sul computer" : "Rifiutata"); load(true); }
    catch (e) { toast(e.message, true); }
  };
  return [
    h("div", { class: "col" }, h("span", { class: "tiny", style: "font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--blue-text)" }, "Solo per il responsabile"),
      h("h1", {}, "Gestione reparto")),
    ...sick.map(r => {
      const ps = polls.filter(p => p.request === r.id);
      return h("div", { class: "card pad col alarm", style: "gap:9px" },
        h("div", { class: "between" }, h("b", {}, `${r.surname} · ${TYPE[r.type]} ${fmtRange(r.from, r.to)}`), h("span", { class: "pill no" }, "non rifiutabile")),
        h("span", { class: "small", style: "color:var(--dim)" }, r.preview ? r.preview.text : "In attesa di Pylo sul computer…"),
        ps.length ? h("div", { class: "hint col", style: "gap:4px" }, h("b", { class: "small" }, "Disponibilità chieste al reparto"),
          ps.map(p => {
            const si = Object.entries(p.answers).filter(([, v]) => v === "si").map(([k]) => k);
            const no = Object.entries(p.answers).filter(([, v]) => v === "no").map(([k]) => k);
            const wait = p.asked.filter(x => !(x in p.answers));
            return h("span", { class: "small" }, h("b", {}, `${fmtDay(p.date)} ${p.label}: `), si.length ? "sì " + si.join(", ") : "nessun sì", no.length ? " · no " + no.join(", ") : "", wait.length ? " · da rispondere " + wait.join(", ") : "");
          })) : null,
        r.type !== "malattia" ? null : h("button", { class: "btn", onclick: async () => {
          try { const x = await api("/m/api/admin/ask-cover", { id: r.id }); toast(x.polls ? "Richiesta inviata ai colleghi" : "Già chiesto per tutti i turni"); load(true); } catch (e) { toast(e.message, true); }
        } }, ps.length ? "Chiedi anche per i turni nuovi" : "Chiedi chi può coprire"));
    }),
    h("h2", {}, `Richieste da decidere · ${pend.length}`),
    pend.length ? h("div", { class: "card list", style: "overflow:hidden" }, pend.map(r => {
      const noFit = r.preview && r.preview.noFit;
      return h("div", { class: "item col", style: "align-items:stretch;gap:8px" + (noFit ? ";background:#fff8ef" : "") },
        h("div", { class: "col" }, h("b", { class: "small" }, `${r.surname} · ${reqTitle(r)}`),
          r.note ? h("span", { class: "tiny", style: "color:var(--dim)" }, "«" + r.note + "»") : null,
          h("span", { class: "tiny", style: "color:" + (noFit ? "var(--orange-text)" : "var(--muted)") },
            r.preview ? r.preview.text + (noFit ? ". Parlane con " + r.surname + " prima di decidere." : "") : "Prospetto in preparazione…")),
        h("div", { class: "btns" },
          h("button", { class: "btn " + (noFit ? "" : "primary"), onclick: () => decide(r, "approve") }, noFit ? "Approva comunque" : "Approva"),
          h("button", { class: "btn danger", onclick: () => decide(r, "reject") }, "Rifiuta")));
    })) : h("div", { class: "card empty" }, "Nessuna richiesta in attesa."),
    h("div", { class: "note orange" }, h("span", { style: "width:12px;height:12px;border-radius:3px;background:var(--orange);flex-shrink:0;margin-top:3px" }),
      h("span", {}, "La griglia cambia solo da Pylo sul computer, dal pulsante arancione «Prospetto suggerito».")),
    h("h2", {}, "Nuovo annuncio"),
    h("div", { class: "card pad col", style: "gap:10px" }, h("label", { class: "f" }, "Testo", ann),
      h("button", { class: "btn primary", onclick: async () => {
        try { await api("/m/api/admin/announce", { title: ann.value }); ann.value = ""; toast("Annuncio inviato al reparto"); load(true); } catch (e) { toast(e.message, true); }
      } }, ico("send", 18), "Invia a tutti")),
  ];
}

// ------------------------------------------------------------------ avvio
if ("serviceWorker" in navigator && window.isSecureContext) navigator.serviceWorker.register("/sw.js").catch(() => {});
route();
if (TOKEN) { load(true); keyInUrl(); }
setInterval(() => { if (TOKEN && document.visibilityState === "visible") load(true); }, 60000);
document.addEventListener("visibilitychange", () => { if (TOKEN && document.visibilityState === "visible") load(true); });
