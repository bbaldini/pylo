/* Pylo — turni della Medicina D — interfaccia */
"use strict";

// ------------------------------------------------------------------ utilità
const $ = (s, el = document) => el.querySelector(s);
// replaceChildren che accetta anche liste e ignora i valori vuoti (come h())
const _rc = Element.prototype.replaceChildren;
Element.prototype.replaceChildren = function (...k) { return _rc.apply(this, k.flat(Infinity).filter(x => x != null && x !== false)); };
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat(Infinity)) if (c != null && c !== false) el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return el;
}
async function call(p, opts) {
  for (let i = 0; ; i++) {
    const r = await fetch(p, opts);
    const j = await r.json();
    if (r.status === 401 && j.login && i < 3) { await webLogin(); continue; }   // Pylo sul server: prima la password
    if (!r.ok) throw new Error(j.error || r.statusText);
    return j;
  }
}
const api = {
  get: p => call(p),
  post: (p, b) => call(p, { method: "POST", headers: { "Content-Type": "application/json", "X-Turni": "1" }, body: JSON.stringify(b || {}) }),
};
// Pylo sul server (iPad): schermata della password, una sola anche se più richieste la chiedono insieme
let LOGIN = null;
function webLogin() {
  if (LOGIN) return LOGIN;
  LOGIN = new Promise(done => {
    const pw = h("input", { type: "password", autocomplete: "current-password", placeholder: "Password", enterkeyhint: "go" });
    const keep = h("input", { type: "checkbox", checked: true });
    const err = h("p", { class: "login-err" });
    const btn = h("button", { class: "btn primary big", type: "submit" }, "Entra");
    const form = h("form", { class: "login-card", onsubmit: async e => {
      e.preventDefault();
      btn.disabled = true; err.textContent = "";
      try {
        const r = await fetch("api/web/login", { method: "POST", headers: { "Content-Type": "application/json", "X-Turni": "1" },
          body: JSON.stringify({ password: pw.value, remember: keep.checked }) });
        const j = await r.json();
        if (!r.ok) throw new Error(j.error || r.statusText);
        back.remove(); LOGIN = null; done();
      } catch (ex) { err.textContent = ex.message; pw.select(); } finally { btn.disabled = false; }
    } },
      h("img", { src: "pylo.svg", alt: "", class: "login-logo" }),
      h("h1", {}, "Pylo"), h("p", { class: "muted" }, "Turni della Medicina D"),
      pw, h("label", { class: "switch" }, keep, h("span", {}, "Ricordami su questo iPad (30 giorni)")), err, btn);
    const back = h("div", { class: "login-back" }, form);
    document.body.append(back);
    setTimeout(() => pw.focus(), 50);
  });
  return LOGIN;
}
// file pronto: sul computer è già salvato (r.path); dal browser arriva qui e si scarica
function saveFile(r, what) {
  if (!r.b64) { toast(`${what} salvato in: ${r.path}`); return; }
  const bin = atob(r.b64), buf = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
  const url = URL.createObjectURL(new Blob([buf], { type: r.download.endsWith(".json") ? "application/json" : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
  const a = h("a", { href: url, download: r.download, style: { display: "none" } });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
  toast(`${what} scaricato: ${r.download}`);
}
const WEBMODE = () => !!(S && S.web);
function toast(msg, err) {
  const t = h("div", { class: "toast" + (err ? " err" : "") }, msg);
  $("#toast-root").append(t); setTimeout(() => t.remove(), err ? 6000 : 3500);
}
async function busy(label, fn) {
  const b = h("div", { class: "busy" }, h("div", { class: "card" }, h("span", { class: "spinner" }), label));
  document.body.append(b);
  try { return await fn(); } catch (e) { toast(e.message, true); throw e; } finally { b.remove(); }
}
function modal(title, body, buttons = [{ label: "Chiudi" }], opts = {}) {
  return new Promise(res => {
    const close = v => { back.remove(); document.removeEventListener("keydown", onKey); res(v); };
    const onKey = e => { if (e.key === "Escape") close(null); };
    const back = h("div", { class: "modal-back", onclick: e => { if (e.target === back) close(null); } },
      h("div", { class: "modal", style: opts.width ? { width: opts.width } : null },
        h("header", {}, opts.icon ? h("span", { style: { fontSize: "24px" } }, opts.icon) : null, h("h2", {}, title), h("div", { class: "spacer" }),
          h("button", { class: "icon-btn", onclick: () => close(null), title: "Chiudi" }, "✕")),
        h("div", { class: "body" }, body),
        buttons.length ? h("footer", {}, buttons.map(b => h("button", { class: "btn big " + (b.cls || ""), onclick: () => close(b.value === undefined ? b.label : b.value) }, b.label))) : null));
    document.addEventListener("keydown", onKey);
    $("#modal-root").append(back);
    const f = back.querySelector("input,textarea"); if (f) f.focus();
  });
}
const confirmBox = (title, text, ok = "Sì, procedi", cls = "primary") =>
  modal(title, h("p", {}, text), [{ label: "Annulla", value: false }, { label: ok, value: true, cls }]).then(v => !!v);
async function promptBox(title, label, value = "") {
  const inp = h("input", { type: "text", value, style: { width: "100%" } });
  const v = await modal(title, h("label", { class: "field" }, label, inp), [{ label: "Annulla", value: null }, { label: "Salva", value: "ok", cls: "primary" }]);
  return v === "ok" ? inp.value : null;
}
const pad = n => String(n).padStart(2, "0");
const iso = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const parseISO = s => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
const MONTHS = ["Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", "Luglio", "Agosto", "Settembre", "Ottobre", "Novembre", "Dicembre"];
const WD = ["Domenica", "Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato"];
let SL = { RESPO: "RESPO", R1: "Settore 1", R2: "Settore 2", P: "Pomeriggio", PP: "Pomeriggio prefestivo", FG: "Festivo giorno (12 h)", FM: "Festivo mattina", FP: "Festivo pomeriggio", N1: "Notte Punto 1", N3: "Notte Punto 3" };
const NIGHTS = ["N1", "N3"];
const DAY_FEST = ["FG", "FM", "FP"];
const POST = { N1: "P1", N3: "P3" };
const TIME = () => S.slotTime || {};
const XLABEL = { N: "notte", G: "giorno", M: "mattina" };
const XTYPES = [["N", "Notte (20-8, 12 h)", 12], ["G", "Giorno (8-20, 12 h)", 12], ["M", "Mattina (8-14, 6 h)", 6]];
const XHOURS = t => (XTYPES.find(x => x[0] === t) || XTYPES[0])[2];
const XSHORT = { N: "n ", G: "g ", M: "m " };
const XKIND = e => (e.kind === "alp" || (!e.kind && /alp/i.test((e.place || "").replace(/\s/g, "")))) ? "alp" : "ist";
const XTAG = e => XKIND(e) === "alp" ? h("span", { class: "xtag alp", title: "Similalp (a gettone): fuori dall'orario di servizio" }, "Similalp")
  : h("span", { class: "xtag ist", title: "Esterna istituzionale: orario di servizio, conta nelle ore" }, "Esterna");
const HOSPITALS = ["Loiano", "Vergato", "Porretta", "Budrio", "Bentivoglio", "Bazzano", "San Giovanni in Persiceto"];
const isExt = v => typeof v === "string" && v.startsWith("~");
const fmtDate = s => { const d = parseISO(s); return `${WD[d.getDay()].toLowerCase()} ${d.getDate()} ${MONTHS[d.getMonth()].toLowerCase()}`; };
const fmtShort = s => { const d = parseISO(s); return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()}`; };
const monthEnd = (y, m) => new Date(y, m + 1, 0);

// ------------------------------------------------------------------ stato
let S = null;
const HOL = {};
const STATS = {};
const now = new Date();
const UI = { year: now.getFullYear(), month: now.getMonth(), view: "giorno", doc: null, statsYear: now.getFullYear() };
try { Object.assign(UI, JSON.parse(localStorage.getItem("turni.ui") || "{}"), { year: UI.year, month: UI.month }); } catch (e) { /* niente */ }
const saveUI = () => { try { localStorage.setItem("turni.ui", JSON.stringify({ view: UI.view, doc: UI.doc })); } catch (e) { /* niente */ } };

async function load() {
  S = await api.get("api/state");
  SL = S.slotLabel || SL;
  for (const k of Object.keys(STATS)) delete STATS[k];
  for (const k of Object.keys(HOL)) delete HOL[k];
  $("#des-n").textContent = S.desiderata.filter(w => w.to >= iso(now)).length || "";
  $("#side-foot").textContent = `${S.doctors.filter(d => d.active).length} medici · ${WEBMODE() ? "Pylo sul server" : S.archive && S.archive.enabled ? "archivio condiviso" : "dati salvati sul PC"} · Pylo v${S.version || "?"}`;
  document.body.classList.toggle("web", WEBMODE());
}
async function hol(year) { if (!HOL[year]) HOL[year] = await api.get("api/holidays?year=" + year); return HOL[year]; }
async function stats(year) { if (!STATS[year]) STATS[year] = await api.get("api/stats?year=" + year); return STATS[year]; }
const docById = id => S.doctors.find(d => d.id === id);
const surname = d => (d ? d.name.trim().split(/\s+/).pop().toUpperCase() : "");   // come nel foglio del reparto: BALDINI
const nm = id => { const d = docById(id); return d ? surname(d) : id; };
function chip(id, extra) {
  if (!id) return h("span", { class: "empty-slot" }, "SCOPERTO");
  if (isExt(id)) return h("span", { class: "chip ext", title: "Collaboratore esterno / altro reparto: " + id.slice(1) }, id.slice(1, 12), extra || null);
  const d = docById(id);
  const c = d ? d.color : "#888";
  return h("span", { class: "chip", style: { background: c + "22", color: c, borderColor: c + "55" }, title: d ? d.name : id }, d ? surname(d) : id, extra || null);
}
function avatar(d, size = 30) { return h("span", { class: "avatar", style: { background: d.color, width: size + "px", height: size + "px" } }, d.initials); }
function isFest(dateStr, H) { const d = parseISO(dateStr); return d.getDay() === 0 || (S.settings.holidaysAsSunday && !!H[dateStr]); }
function dayType(ds, H) {
  if (isFest(ds, H)) return "festivo";
  const n = iso(addDays(parseISO(ds), 1));
  return isFest(n, H) || n.endsWith("-01-01") ? "prefestivo" : "feriale";
}
function slotsOf(ds, H) {
  const t = dayType(ds, H), g = (S.grid || {})[ds.slice(0, 7)] || {};
  let base;
  if (t === "festivo") base = (g.split || []).includes(ds) ? ["FM", "FP"] : ["FG"];
  else { base = ["R1", "R2", t === "prefestivo" ? "PP" : "P"]; const wd = parseISO(ds).getDay(); if (wd >= 1 && wd <= 5) base = ["RESPO", ...base]; }
  return base.concat(NIGHTS.filter(s => ((g.days || {})[ds] || []).includes(s)));
}

// ------------------------------------------------------------------ router
const PAGES = {
  turni: { title: "📅 Turni", render: renderTurni },
  griglia: { title: "🛡️ Griglia guardie", render: renderGriglia },
  medici: { title: "👩‍⚕️ Medici e statistiche", render: renderMedici },
  desiderata: { title: "📝 Desiderata e assenze", render: renderDesiderata },
  storico: { title: "📂 Storico Excel", render: renderStorico },
  impostazioni: { title: "⚙️ Impostazioni", render: renderImpostazioni },
};
function current() { return (location.hash.replace("#/", "") || "turni").split("?")[0]; }
async function route() {
  const qv = new URLSearchParams(location.hash.split("?")[1] || "");
  if (qv.get("vista")) UI.view = qv.get("vista");
  if (qv.get("mese")) { const [yy, mm] = qv.get("mese").split("-").map(Number); UI.year = yy; UI.month = mm - 1; }
  const p = PAGES[current()] || PAGES.turni;
  $$(".side-item").forEach(a => a.classList.toggle("active", a.dataset.nav === current()));
  $("#crumb").textContent = p.title;
  closePop();
  const view = $("#view");
  try { await p.render(view); } catch (e) { console.error(e); view.replaceChildren(h("div", { class: "card" }, "Errore: " + e.message)); }
}
window.addEventListener("hashchange", route);
async function refresh() { await load(); await route(); }

// ------------------------------------------------------------------ TURNI
function monthNav(onChange) {
  const go = n => { UI.month += n; if (UI.month < 0) { UI.month = 11; UI.year--; } if (UI.month > 11) { UI.month = 0; UI.year++; } onChange(); };
  return h("div", { class: "month-nav", id: "month-nav" },
    h("button", { onclick: () => go(-1), title: "Mese precedente" }, "◀"),
    h("div", { class: "title" }, UI.view === "anno" && current() === "turni" ? `Anno ${UI.year}` : `${MONTHS[UI.month]} ${UI.year}`),
    h("button", { onclick: () => go(1), title: "Mese successivo" }, "▶"));
}

async function renderTurni(view) {
  const y = UI.year, m = UI.month;
  const yearView = UI.view === "anno";
  const from = yearView ? `${y}-01-01` : iso(new Date(y, m, 1));
  const to = yearView ? `${y}-12-31` : iso(monthEnd(y, m));
  const H = { ...(await hol(y)), ...(await hol(y + 1)) };
  const [issues, rest] = await Promise.all([api.get(`api/validate?from=${from}&to=${to}`), api.get(`api/rest?from=${from}&to=${to}`)]);
  const issueMap = {};
  for (const i of issues) { const k = i.date + "|" + i.slot; if (!issueMap[k] || i.level === "error") issueMap[k] = i; }
  const periodName = yearView ? `l'anno ${y}` : `${MONTHS[m].toLowerCase()} ${y}`;
  const nav = monthNav(() => route());
  const seg = h("div", { class: "seg", id: "view-seg" },
    [["giorno", "Mese, per giorno"], ["medico", "Mese, per medico"], ["anno", "Anno intero"]].map(([k, l]) =>
      h("button", { class: UI.view === k ? "on" : "", onclick: () => { UI.view = k; saveUI(); route(); } }, l)));
  const gf = S.settings.generateFrom || "0000";
  const genBtn = h("button", { class: "btn primary big", id: "gen-btn", disabled: to < gf, title: to < gf ? `Questi turni vengono dal foglio del reparto: la generazione parte da ${fmtShort(gf)}` : "",
    onclick: () => generate(from < gf ? gf : from, to, periodName) }, to < gf ? "✔ Turni dal foglio del reparto" : "✨ Genera turni di " + (yearView ? `tutto il ${y}` : MONTHS[m].toLowerCase()));
  const undoBtn = h("button", { class: "btn big", id: "undo-btn", disabled: !S.undo.length, title: S.undo.length ? "Annulla: " + S.undo[S.undo.length - 1] : "Niente da annullare",
    onclick: async () => { const r = await api.post("api/undo"); toast(r.undone ? "Annullato: " + r.undone : "Niente da annullare"); refresh(); } }, "↶ Annulla");
  const exportBtn = h("button", { class: "btn big", id: "export-btn", onclick: () => busy("Preparo il file Excel…", async () => {
    saveFile(await api.post("api/export", { year: y, open: true }), "Excel");
  }) }, "📊 Apri in Excel");
  const more = h("button", { class: "btn", onclick: async () => {
    const v = await modal("Altre azioni", h("p", {}, `Periodo: ${periodName}.`), [
      { label: "🧹 Svuota (tieni i 🔒)", value: "clear" }, { label: "🧹 Svuota tutto", value: "clearall", cls: "danger" },
      { label: "✨ Rigenera tutto, anche i 🔒", value: "regen" }, { label: "Chiudi", value: null }]);
    if (v === "clear" || v === "clearall") {
      if (!(await confirmBox("Svuotare il periodo?", `Tolgo i turni di ${periodName}${v === "clear" ? ", tranne quelli bloccati 🔒" : ", compresi quelli bloccati"}. I collaboratori esterni restano. Puoi sempre annullare.`, "Svuota", "danger"))) return;
      await api.post("api/clear", { from, to, keepLocked: v === "clear" }); toast("Periodo svuotato"); refresh();
    }
    if (v === "regen") generate(from, to, periodName, false);
  } }, "⋯ Altro");

  const errs = issues.filter(i => i.level === "error"), warns = issues.filter(i => i.level !== "error");
  const assigned = Object.keys(S.assignments).some(k => k >= from && k <= to && Object.entries(S.assignments[k]).some(([s, v]) => !s.startsWith("_") && v));
  const issueBox = !assigned ? h("div", { class: "issues ok" }, "Questo periodo non è ancora pianificato: inserisci la griglia guardie, poi premi ", h("b", {}, "✨ Genera turni"), " e correggi a mano dove serve.")
    : issues.length ? h("details", { class: "issues", id: "issues", open: errs.length < 15 },
      h("summary", {}, `⚠️ ${errs.length} problemi da sistemare` + (warns.length ? ` · ${warns.length} avvisi` : "")),
      h("ul", {}, issues.slice(0, 200).map(i => h("li", { onclick: () => jumpTo(i.date) }, h("b", {}, fmtDate(i.date)), " — ", i.msg))))
      : h("div", { class: "issues ok", id: "issues" }, "✅ Tutte le regole sono rispettate in questo periodo.");
  const months = yearView ? [...Array(12).keys()].map(i => `${y}-${pad(i + 1)}`) : [`${y}-${pad(m + 1)}`];
  const missing = months.filter(ym => !(S.grid[ym] && S.grid[ym].set));
  const gridBox = missing.length ? h("div", { class: "issues warnbox" }, "🛡️ Griglia guardie non inserita per ",
    missing.map(ym => MONTHS[+ym.slice(5) - 1].toLowerCase()).join(", "), ": per ora il reparto non ha notti in quel periodo. ",
    h("a", { href: "#/griglia" }, "Inseriscila →"), WEBMODE() ? "." : " (oppure allega il file della griglia a Pylo).") : null;

  const legend = h("div", { class: "legend" }, S.doctors.filter(d => d.active).map(d => h("span", { class: "row", style: { gap: "6px" } }, chip(d.id), d.name)),
    h("span", { class: "row", style: { gap: "6px" } }, chip("~ESTERNO"), "collaboratore esterno / altro reparto"),
    h("span", {}, "🔒 = scelto a mano"));

  let table;
  if (UI.view === "medico") table = await gridByDoctor(y, m, H, issueMap, rest);
  else table = await sheetByDay(from, to, H, issueMap, yearView, rest);
  view.replaceChildren(
    h("div", { class: "toolbar" }, nav, h("button", { class: "btn", onclick: () => { UI.year = now.getFullYear(); UI.month = now.getMonth(); route(); } }, "Oggi"), seg,
      h("a", { class: "btn", href: "#/griglia" }, "🛡️ Griglia guardie")),
    h("div", { class: "toolbar" }, genBtn, undoBtn, exportBtn, more, mobileBtns(y, m, yearView)),
    gridBox, issueBox, legend, table);
  if (yearView && UI.jump) { const r = $(`tr[data-date="${UI.jump}"]`, view); if (r) r.scrollIntoView({ block: "center" }); UI.jump = null; }
}

function jumpTo(date) {
  const d = parseISO(date);
  if (UI.view === "anno") { const r = $(`tr[data-date="${date}"]`); if (r) { r.scrollIntoView({ block: "center" }); flash(r); } return; }
  if (d.getMonth() !== UI.month || d.getFullYear() !== UI.year) { UI.year = d.getFullYear(); UI.month = d.getMonth(); route().then(() => jumpTo(date)); return; }
  const r = $(`tr[data-date="${date}"]`) || $(`[data-col="${date}"]`); if (r) { r.scrollIntoView({ block: "center", inline: "center" }); flash(r); }
}
function flash(el) { el.style.transition = "background .3s"; el.style.outline = "3px solid #00a363"; setTimeout(() => (el.style.outline = ""), 1600); }

async function generate(from, to, name, keepLocked = true) {
  const ok = await confirmBox("Generare i turni?", keepLocked
    ? `Calcolo i turni di ${name} rispettando regole, riposi, esenzioni, ferie, desiderata e la griglia guardie. I turni bloccati 🔒 e i collaboratori esterni restano. Potrai annullare con «↶ Annulla».`
    : `Ricalcolo TUTTI i turni di ${name}, anche quelli bloccati 🔒 (i collaboratori esterni restano). Potrai annullare con «↶ Annulla».`, "✨ Genera");
  if (!ok) return;
  // controllo dei pomeriggi di Medicina A, mese per mese
  const yms = [...new Set([from.slice(0, 7), to.slice(0, 7)])];
  for (let d = parseISO(from); iso(d) <= to; d.setMonth(d.getMonth() + 1, 1)) yms.push(iso(d).slice(0, 7));
  const months = [...new Set(yms)].filter(ym => ym >= (S.settings.generateFrom || "").slice(0, 7));
  const nMea = months.reduce((a, ym) => a + ((S.grid[ym] || {}).mea || []).length, 0);
  const chk = await modal("Pomeriggi di Medicina A", h("div", {}, h("p", {}, nMea
      ? `Nella griglia risultano ${nMea} pomeriggi coperti da Medicina A (MeA) in questo periodo: restano a loro.`
      : "Nella griglia non risulta nessun pomeriggio coperto da Medicina A (MeA) in questo periodo."),
    h("p", { class: "muted" }, "Hai controllato quali pomeriggi feriali e prefestivi copre Medicina A?")),
    [{ label: "🛡️ Controlla nella griglia", value: "grid" }, { label: "Sì, ho controllato: genera", value: "ok", cls: "primary" }]);
  if (chk === "grid") { location.hash = "#/griglia"; return; }
  if (chk !== "ok") return;
  const iss = await busy("Sto calcolando i turni migliori…", () => api.post("api/generate", { from, to, keepLocked }));
  const errs = iss.filter(i => i.level === "error").length;
  toast(errs ? `Turni generati: restano ${errs} problemi (vedi il riquadro rosso)` : "Turni generati: tutte le regole rispettate ✅");
  refresh();
}

function slotCell(ds, slot, row, issueMap, opts = {}) {
  const iss = issueMap[ds + "|" + slot];
  const lk = (row._locked || []).includes(slot);
  return h(opts.tag || "td", { class: "slot" + (iss ? (iss.level === "error" ? " bad" : " warn") : "") + (opts.cls ? " " + opts.cls : ""), colspan: opts.colspan || null,
    title: iss ? iss.msg : `${SL[slot]} — clicca per scegliere`, onclick: e => { e.stopPropagation(); pickForSlot(e.currentTarget, ds, slot); } },
    opts.label ? h("span", { class: "mini-label" }, opts.label) : null,
    row[slot] ? chip(row[slot]) : (slot === "RESPO" ? h("span", { class: "muted small" }, "—") : chip(null)),
    lk && !isExt(row[slot]) ? h("span", { class: "lock", title: (row._ok || []).includes(slot) ? "Scelto a mano · eccezione concordata" : "Scelto a mano" }, (row._ok || []).includes(slot) ? "🔒✓" : "🔒") : null);
}

async function sheetByDay(from, to, H, issueMap, yearView, rest) {
  const absent = {};
  for (const a of S.absences) for (let d = parseISO(a.from); iso(d) <= (a.to || a.from); d = addDays(d, 1)) (absent[iso(d)] ||= []).push(a.doc);
  const rows = [];
  const today = iso(now);
  for (let d = parseISO(from); iso(d) <= to; d = addDays(d, 1)) {
    const ds = iso(d);
    if (yearView && d.getDate() === 1) rows.push(h("tr", { class: "month-sep" }, h("td", { colspan: 12 }, MONTHS[d.getMonth()].toUpperCase() + " " + d.getFullYear())));
    const row = S.assignments[ds] || {};
    const t = dayType(ds, H);
    const slots = slotsOf(ds, H);
    let mid;
    if (t === "festivo") {
      const inner = slots.filter(s => DAY_FEST.includes(s)).map(s => h("span", { class: "fest-item slot" + (issueMap[ds + "|" + s] ? " bad" : ""), title: issueMap[ds + "|" + s]?.msg || SL[s] + " — clicca per scegliere",
        onclick: e => { e.stopPropagation(); pickForSlot(e.currentTarget, ds, s); } }, h("span", { class: "muted small" }, { FG: "Festivo 8-20:", FM: "Mattina 8-14:", FP: "Pomeriggio 14-20:" }[s]), chip(row[s])));
      mid = [h("td", { class: "fest-cell", colspan: 4 }, h("span", { class: "row", style: { justifyContent: "center", gap: "14px" } }, inner))];
    } else {
      const pom = slots.includes("PP") ? "PP" : "P";
      mid = [slots.includes("RESPO") ? slotCell(ds, "RESPO", row, issueMap, { cls: "respo" }) : h("td", { class: "side" }),
        slotCell(ds, "R1", row, issueMap), slotCell(ds, "R2", row, issueMap),
        slotCell(ds, pom, row, issueMap, { label: pom === "PP" ? "prefestivo" : null })];
    }
    const nights = slots.filter(s => NIGHTS.includes(s));
    const extras = Object.entries(row._extra || {});
    const nightTd = h("td", { class: "nights", onclick: e => nightMenu(e.currentTarget, ds, H) , title: "Notti del reparto (griglia guardie): clicca per gestire" },
      nights.length ? nights.map(s => h("span", { class: "night-item slot" + (issueMap[ds + "|" + s] ? (issueMap[ds + "|" + s].level === "error" ? " bad" : " warn") : ""),
        title: issueMap[ds + "|" + s]?.msg || SL[s], onclick: e => { e.stopPropagation(); pickForSlot(e.currentTarget, ds, s); } },
        h("span", { class: "mini-label" }, POST[s]), chip(row[s]))) : h("span", { class: "muted tiny" }, "guardie"),
      extras.map(([k, e]) => h("span", { class: "extra-item", title: `${XKIND(e) === "alp" ? "Similalp" : "Esterna istituzionale"}: ${docById(k)?.name || k}, ${XLABEL[e.type] || ""} a ${e.place} (clicca per modificare)`,
        onclick: ev => { ev.stopPropagation(); askExtra(ds, H, k); } }, "⊕ ", nm(k), " ", h("small", {}, (XSHORT[e.type] || "n ") + (e.place || "")), " ", XTAG(e))));
    const att = Object.entries(row._att || {}).map(([k, v]) => `${nm(k)} ${v}`);
    rows.push(h("tr", { class: (t === "festivo" ? "fest " : t === "prefestivo" ? "pref " : "") + (ds === today ? "today" : ""), "data-date": ds },
      h("td", { class: "date" }, `${pad(d.getDate())}/${pad(d.getMonth() + 1)}`),
      h("td", { class: "wd" }, WD[d.getDay()] + (H[ds] ? ` · ${H[ds]}` : "")),
      mid, nightTd,
      h("td", { class: "inpiu" }, ((rest[ds] || {}).free || []).map(id => h("span", { class: "free-chip", title: `${docById(id)?.name || id} è in più: clicca per assegnargli un'attività`,
        onclick: e => { e.stopPropagation(); activityMenu(e.currentTarget, ds, id); } }, nm(id) + (row.RESPO === id ? " (R)" : "")))),
      h("td", { class: "side", title: "A casa per riposo dopo (o prima di) una notte, un festivo o un turno extra" }, ((rest[ds] || {}).rest || []).map(nm).join(", ")),
      h("td", { class: "side" }, (absent[ds] || []).map(nm).join(", ")),
      h("td", { class: "note", title: "Clicca per scrivere una nota", onclick: async () => {
        const v = await promptBox("Nota del " + fmtDate(ds), "Nota (es. riunione, sostituzione)", row._note || "");
        if (v !== null) { await api.post("api/note", { date: ds, note: v }); refresh(); }
      } }, [att.join(" · "), row._note].filter(Boolean).join(" — "))));
  }
  return h("div", { class: "sheet-wrap", id: "sheet" }, h("table", { class: "sheet" },
    h("thead", {}, h("tr", {}, [["Data"], ["Giorno"], ["R", "8-14"], ["Settore 1", "8-14"], ["Settore 2", "8-14"], ["Pomeriggio", "14-20"], ["Notte", "20-8 · guardie"], ["In più", "chi avanza"], ["A casa"], ["Assenti"], ["Attività e note"]]
      .map(([x, t]) => h("th", {}, x, t ? h("span", { class: "th-sub" }, t) : null)))),
    h("tbody", {}, rows)));
}

async function nightMenu(anchor, ds, H) {
  const g = (S.grid[ds.slice(0, 7)] || { days: {} });
  const cur = (g.days || {})[ds] || [];
  const tog = async s => { await api.post("api/grid", { month: ds.slice(0, 7), toggle: [ds, s] }); closePop(); refresh(); };
  const opts = NIGHTS.map(s => h("button", { class: "opt" + (cur.includes(s) ? " cur" : ""), onclick: () => tog(s) },
    cur.includes(s) ? "✅" : "⬜", h("span", {}, SL[s]), h("span", { class: "why", style: { color: "var(--dim)" } }, cur.includes(s) ? "tocca al reparto (clicca per togliere)" : "la copre il gruppo guardie")));
  const extra = isFest(ds, H) ? [h("hr"), h("button", { class: "opt", onclick: () => tog("SPLIT") }, ((g.split || []).includes(ds) ? "✅" : "⬜") + " Festivo diviso in mattina 8-14 + pomeriggio 14-20 (per chi non fa 12 h)")] : [];
  const row = S.assignments[ds] || {};
  const ex = Object.entries(row._extra || {}).map(([k, e]) => h("div", { class: "row", style: { gap: "4px" } },
    h("button", { class: "opt", style: { flex: "1" }, title: "Cambia medico, turno, ospedale o prestazione", onclick: () => { closePop(); askExtra(ds, H, k); } },
      "⊕", h("span", {}, `${docById(k)?.name || k}: ${XLABEL[e.type]} a ${e.place} · ${XKIND(e) === "alp" ? "Similalp" : "Esterna istituzionale"}`), h("span", { class: "why" }, "modifica")),
    h("button", { class: "opt", style: { flex: "0 0 auto" }, onclick: async () => { await api.post("api/extra", { doc: k, date: ds, remove: true }); closePop(); refresh(); } }, h("span", { class: "why" }, "togli"))));
  openPop(anchor, [h("h4", {}, `Notti · ${fmtDate(ds)}`), opts, extra, h("hr"), ex,
    h("button", { class: "opt", onclick: () => { closePop(); askExtra(ds, H); } }, "⊕ Aggiungi un turno in altro ospedale (esterna istituzionale o Similalp)…")]);
}
// chi fa turni in altri ospedali: si sceglie nel profilo del medico («Fa turni in altri ospedali»)
const extraDocs = () => S.doctors.filter(d => d.active && d.rules.faEsterne);
async function askExtra(ds, H, editDoc) {
  const cur = editDoc ? ((S.assignments[ds] || {})._extra || {})[editDoc] : null;
  const pool = extraDocs();
  const allDocs = h("input", { type: "checkbox" });
  const who = h("select", {});
  const fillWho = () => {
    const list = allDocs.checked || !pool.length ? S.doctors.filter(d => d.active || d.id === editDoc) : pool.concat(editDoc && !pool.some(d => d.id === editDoc) && docById(editDoc) ? [docById(editDoc)] : []);
    const sel = who.value || editDoc || (pool[0] || {}).id || UI.doc;
    who.replaceChildren(...list.map(d => h("option", { value: d.id, selected: d.id === sel }, `${d.initials} — ${d.name}`)));
  };
  allDocs.onchange = fillWho; fillWho();
  const t0 = cur ? cur.type : (isFest(ds, H) ? "G" : "N");
  const typ = h("select", {}, XTYPES.map(([v, l]) => h("option", { value: v, selected: v === t0 }, l)));
  const list = h("datalist", { id: "hospitals" }, HOSPITALS.map(p => h("option", { value: p })));
  const place = h("input", { type: "text", list: "hospitals", placeholder: "es. Loiano", value: cur ? cur.place : "Loiano" });
  const k0 = cur ? XKIND(cur) : "ist";
  const kind = h("select", {}, h("option", { value: "ist", selected: k0 === "ist" }, "Esterna istituzionale (orario di servizio)"), h("option", { value: "alp", selected: k0 === "alp" }, "Similalp (a gettone)"));
  const hint = h("p", { class: "muted small" });
  const upd = () => hint.textContent = kind.value === "ist"
    ? `Orario di servizio: le ${XHOURS(typ.value)} ore contano nelle ore lavorate e nella media settimanale, e nelle statistiche compare come «Esterna ${place.value || "…"}».`
    : "Similalp: resta registrata con il suo tag, ma NON entra nell'orario di servizio. Quel giorno la persona non è disponibile e dopo una notte fa il riposo.";
  kind.onchange = upd; place.oninput = upd; typ.onchange = upd; upd();
  const v = await modal(`${cur ? "Modifica turno" : "Turno"} in altro ospedale · ${fmtDate(ds)}`, h("div", {}, list, h("div", { class: "row" }, h("label", { class: "field" }, "Medico", who), h("label", { class: "field" }, "Turno", typ), h("label", { class: "field" }, "Ospedale", place)),
    h("label", { class: "switch small", style: { marginTop: "6px" } }, allDocs, pool.length ? "Mostra tutti i medici (non solo chi fa turni in altri ospedali)" : "Nessun medico ha «Fa turni in altri ospedali» nel profilo: li mostro tutti"),
    h("div", { class: "row", style: { marginTop: "8px" } }, h("label", { class: "field" }, "Prestazione", kind)), hint),
    [{ label: "Annulla", value: null }, { label: cur ? "Salva" : "Aggiungi", value: "ok", cls: "primary" }]);
  if (v !== "ok") return;
  if (!place.value.trim()) return toast("Scrivi l'ospedale", true);
  const iss = await api.post("api/extra", { doc: who.value, date: ds, type: typ.value, place: place.value.trim(), kind: kind.value, replace: editDoc || null });
  const bad = iss.filter(i => i.level === "error");
  const done = cur ? "Turno extra modificato" : "Turno extra aggiunto";
  toast(bad.length ? done + ": attenzione, " + bad[0].msg : done, !!bad.length); refresh();
}
const actList = () => S.settings.activities || (S.activities || []).map(n => ({ name: n, hours: 6, time: "8-14" }));
async function activityMenu(anchor, ds, id) {
  const row = S.assignments[ds] || {};
  const cur = (row._att || {})[id];
  const d = docById(id);
  const opts = actList().map(a => h("button", { class: "opt" + (cur === a.name ? " cur" : ""), onclick: async () => { await api.post("api/activity", { doc: id, date: ds, activity: a.name }); closePop(); refresh(); } }, "📋", a.name, h("span", { class: "why", style: { color: "var(--dim)" } }, `${a.time || "8-14"} · ${a.hours || 6} h`)));
  openPop(anchor, [h("h4", {}, `${d ? d.name : id} è in più · ${fmtDate(ds)}`), h("div", { class: "muted small", style: { padding: "0 8px 6px" } }, "Assegna un'attività (conta per le 38 h settimanali):"), opts,
    h("button", { class: "opt", onclick: async () => { closePop(); location.hash = "#/impostazioni"; setTimeout(() => $("#act-card")?.scrollIntoView({ block: "center" }), 400); } }, "✏️ Aggiungi o modifica le attività…"),
    cur ? h("button", { class: "opt", onclick: async () => { await api.post("api/activity", { doc: id, date: ds, activity: null }); closePop(); refresh(); } }, "⬜ Togli l'attività") : null]);
}

async function gridByDoctor(y, m, H, issueMap, rest) {
  const days = []; for (let d = new Date(y, m, 1); d.getMonth() === m; d = addDays(d, 1)) days.push(iso(d));
  const absent = {};
  for (const a of S.absences) for (let d = parseISO(a.from); iso(d) <= (a.to || a.from); d = addDays(d, 1)) absent[a.doc + "|" + iso(d)] = a.type;
  const head = h("tr", {}, h("th", {}, "Medico"), days.map(ds => { const d = parseISO(ds); return h("th", { class: isFest(ds, H) ? "fest" : "", "data-col": ds, title: H[ds] || "" }, d.getDate(), h("span", { class: "wd" }, WD[d.getDay()].slice(0, 2))); }),
    ["Notti", "Fest.", "Pom.", "Tot"].map(t => h("th", {}, t)));
  const body = S.doctors.filter(d => d.active).map(doc => {
    const c = { N: 0, F: 0, P: 0, T: 0 };
    const tds = days.map(ds => {
      const row = S.assignments[ds] || {};
      let slot = Object.keys(row).find(s => !s.startsWith("_") && row[s] === doc.id) || "";
      const bad = slot && issueMap[ds + "|" + slot];
      let code = slot ? (S.slotShort[slot] || slot) : "", cls = slot ? "c-" + slot : "";
      if (slot) { if (slot !== "RESPO") c.T++; if (NIGHTS.includes(slot)) c.N++; if (DAY_FEST.includes(slot)) c.F++; if (slot === "P" || slot === "PP") c.P++; }
      if (!slot && absent[doc.id + "|" + ds]) { code = absent[doc.id + "|" + ds] === "ferie" ? "FE" : "A"; cls = "c-A"; }
      else if (!slot && (row._extra || {})[doc.id]) { code = "X"; cls = "c-X"; }
      else if (!slot && ((rest[ds] || {}).rest || []).includes(doc.id)) { code = "r"; cls = "c-r"; }
      else if (!slot && ((rest[ds] || {}).free || []).includes(doc.id)) { code = "+"; cls = "c-free"; }
      else if (!slot && (row._att || {})[doc.id]) { code = row._att[doc.id].slice(0, 3).toUpperCase(); cls = "c-A"; }
      else if (!slot) { const imp = (doc.rules.impegniFissi || {})[String((parseISO(ds).getDay() + 6) % 7)]; if (imp) { code = imp.slice(0, 3).toUpperCase(); cls = "c-r"; } }
      return h("td", { class: "slot" + (bad ? (bad.level === "error" ? " bad" : " warn") : ""), title: bad ? bad.msg : `${doc.name} — ${fmtDate(ds)}${slot ? ": " + SL[slot] : ""}`, onclick: e => pickForDoctor(e.currentTarget, ds, doc.id) },
        code ? h("span", { class: "code " + cls }, code) : "");
    });
    return h("tr", {}, h("td", { class: "name" }, h("span", { class: "row", style: { gap: "8px" } }, avatar(doc, 26), doc.name)), tds,
      h("td", { class: "tot" }, c.N), h("td", { class: "tot" }, c.F), h("td", { class: "tot" }, c.P), h("td", { class: "tot" }, c.T));
  });
  const uncovered = h("tr", {}, h("td", { class: "name" }, h("span", { class: "muted" }, "Scoperti / esterni")), days.map(ds => {
    const row = S.assignments[ds] || {}; const sl = slotsOf(ds, H).filter(s => s !== "RESPO");
    const miss = sl.filter(s => !row[s]), ext = sl.filter(s => isExt(row[s]));
    const planned = sl.some(s => row[s]);
    return h("td", { title: [...miss.map(s => SL[s] + " scoperto"), ...ext.map(s => `${SL[s]}: ${row[s].slice(1)}`)].join("\n") },
      planned && miss.length ? h("span", { class: "empty-slot" }, miss.map(s => S.slotShort[s]).join(" ")) : ext.length ? h("span", { class: "muted tiny" }, "est.") : "");
  }), h("td", { colspan: 4 }));
  return h("div", {}, h("div", { class: "sheet-wrap", id: "sheet" }, h("table", { class: "sheet grid" }, h("thead", {}, head), h("tbody", {}, body, uncovered))),
    h("div", { class: "legend" }, [["RE", "RESPO", "RESPO"], ["S1", "Settore 1", "R1"], ["S2", "Settore 2", "R2"], ["P", "Pomeriggio", "P"], ["PP", "Pom. prefestivo", "PP"],
      ["N", "Notte 20-8", "N1"], ["FG", "Festivo 8-20", "FG"], ["FM", "Festivo 8-14", "FM"], ["FP", "Festivo 14-20", "FP"], ["+", "in più (libero)", "free"], ["X", "turno extra altro ospedale", "X"], ["r", "a casa per riposo", "r"], ["FE", "ferie", "A"]]
      .map(([k, l, c]) => h("span", {}, h("span", { class: "code c-" + c }, k), " " + l))));
}

// ------------------------------------------------------------------ popover di scelta
// pointerdown: vale per mouse e dita (sull'iPad un tocco su una parte vuota non manda mousedown)
function closePop() { $("#pop-root").replaceChildren(); document.removeEventListener("pointerdown", popOutside, true); document.removeEventListener("scroll", popScroll, true); }
function popOutside(e) { if (!e.target.closest(".pop")) closePop(); }
function popScroll(e) { if (!(e.target.closest && e.target.closest(".pop"))) closePop(); }   // la pagina scorre: il menu resterebbe staccato
function openPop(anchor, content) {
  closePop();
  const p = h("div", { class: "pop" }, content);
  $("#pop-root").append(p);
  const r = anchor.getBoundingClientRect();
  const pw = p.offsetWidth, ph = p.offsetHeight;
  let left = Math.min(r.left, innerWidth - pw - 12), top = r.bottom + 6;
  if (top + ph > innerHeight - 10) top = Math.max(10, r.top - ph - 6);
  p.style.left = Math.max(10, left) + "px"; p.style.top = top + "px";
  setTimeout(() => { document.addEventListener("pointerdown", popOutside, true); document.addEventListener("scroll", popScroll, true); }, 0);
}
async function doAssign(ds, slot, doc, force = false) {
  try { await api.post("api/assign", { date: ds, slot, doc, force }); closePop(); await refresh(); }
  catch (e) { toast(e.message, true); }
}
async function askExternal(ds, slot) {
  const known = [...new Set(Object.values(S.assignments).concat(Object.values(S.history)).flatMap(r => Object.entries(r).filter(([k, v]) => !k.startsWith("_") && isExt(v)).map(([k, v]) => v.slice(1))))].sort();
  const inp = h("input", { type: "text", list: "ext-list", placeholder: "es. DE TOMA, oppure MeA (Medicina A)", style: { width: "100%" } });
  const v = await modal(`${SL[slot]} · ${fmtDate(ds)}`, h("div", {}, h("label", { class: "field" }, "Collaboratore esterno o altro reparto", inp),
    h("datalist", { id: "ext-list" }, known.map(k => h("option", { value: k }))),
    h("p", { class: "muted small" }, "Il turno risulta coperto e non viene conteggiato ai medici del reparto.")), [{ label: "Annulla", value: null }, { label: "Assegna", value: "ok", cls: "primary" }]);
  if (v === "ok" && inp.value.trim()) doAssign(ds, slot, "~" + inp.value.trim());
}
async function pickForSlot(anchor, ds, slot) {
  const av = await api.get("api/availability?date=" + ds);
  const row = S.assignments[ds] || {};
  const cur = row[slot];
  const locked = (row._locked || []).includes(slot);
  const opts = S.doctors.filter(d => d.active).map(d => {
    const info = av.doctors[d.id] || {};
    const other = Object.keys(row).find(s => !s.startsWith("_") && s !== slot && row[s] === d.id);
    const why = info.unavailable || (info.blocked || {})[slot] || null;
    return h("button", { class: "opt" + (cur === d.id ? " cur" : ""), onclick: async () => {
      if (why && !(await confirmBox("Eccezione concordata?", `${d.name}: ${why}. Vuoi assegnare lo stesso il turno (${SL[slot]}, ${fmtDate(ds)})? Verrà segnato come eccezione concordata e non comparirà tra i problemi.`, "Sì, è concordato"))) return;
      doAssign(ds, slot, d.id, !!why);
    } }, chip(d.id), h("span", {}, d.name), h("span", { class: "why" }, why ? "⛔ " + why : other ? `ora in ${SL[other]} → verrà spostato` : ""));
  });
  openPop(anchor, [h("h4", {}, `${SL[slot]} ${TIME()[slot] ? "(" + TIME()[slot] + ")" : ""} · ${fmtDate(ds)}`), opts,
    h("button", { class: "opt", onclick: () => { closePop(); askExternal(ds, slot); } }, chip("~EST"), "Collaboratore esterno / altro reparto…", isExt(cur) ? h("span", { class: "why", style: { color: "var(--dim)" } }, "ora: " + cur.slice(1)) : null),
    h("hr"),
    h("button", { class: "opt", onclick: () => doAssign(ds, slot, null) }, slot === "RESPO" ? "⬜ Nessun RESPO" : "⬜ Lascia scoperto"),
    cur && !isExt(cur) ? h("button", { class: "opt", onclick: async () => { await api.post("api/lock", { date: ds, slot, locked: !locked }); closePop(); refresh(); } },
      locked ? "🔓 Sblocca (la generazione potrà cambiarlo)" : "🔒 Blocca (la generazione non lo cambierà)") : null,
    NIGHTS.includes(slot) ? h("button", { class: "opt", onclick: async () => { await api.post("api/grid", { month: ds.slice(0, 7), toggle: [ds, slot] }); closePop(); refresh(); } }, "🛡️ Togli dalla griglia (la copre il gruppo guardie)") : null,
    WEBMODE() ? null : h("button", { class: "opt", onclick: () => { closePop(); openChat(`Per ${fmtDate(ds)} (${SL[slot]}) `); } }, "💬 Chiedi a Pylo un cambio…")]);
}
async function pickForDoctor(anchor, ds, docId) {
  const H = { ...(await hol(parseISO(ds).getFullYear())), ...(await hol(parseISO(ds).getFullYear() + 1)) };
  const av = await api.get("api/availability?date=" + ds);
  const info = av.doctors[docId] || {};
  const row = S.assignments[ds] || {};
  const cur = Object.keys(row).find(s => !s.startsWith("_") && row[s] === docId);
  const d = docById(docId);
  const opts = slotsOf(ds, H).map(slot => {
    const why = info.unavailable || (info.blocked || {})[slot];
    return h("button", { class: "opt" + (cur === slot ? " cur" : ""), onclick: async () => {
      if (why && !(await confirmBox("Eccezione concordata?", `${d.name}: ${why}. Vuoi assegnare lo stesso? Verrà segnato come eccezione concordata.`, "Sì, è concordato"))) return;
      doAssign(ds, slot, docId, !!why);
    } }, h("span", { class: "code c-" + slot }, S.slotShort[slot]), h("span", {}, SL[slot]),
      h("span", { class: "why" }, why ? "⛔ " + why : row[slot] && row[slot] !== docId ? "ora: " + (isExt(row[slot]) ? row[slot].slice(1) : row[slot]) : ""));
  });
  const curAct = (row._att || {})[docId];
  const acts = dayType(ds, H) !== "festivo" ? [h("hr"), h("div", { class: "muted small", style: { padding: "2px 8px" } }, "Attività della mattina (8-14):"),
    actList().map(a => h("button", { class: "opt" + (curAct === a.name ? " cur" : ""), onclick: async () => { await api.post("api/activity", { doc: docId, date: ds, activity: a.name }); closePop(); refresh(); } },
      "📋", a.name, h("span", { class: "why", style: { color: "var(--dim)" } }, `${a.hours || 6} h`))),
    curAct ? h("button", { class: "opt", onclick: async () => { await api.post("api/activity", { doc: docId, date: ds, activity: null }); closePop(); refresh(); } }, "⬜ Togli l'attività «" + curAct + "»") : null] : [];
  openPop(anchor, [h("h4", {}, `${d.name} · ${fmtDate(ds)}`), opts, acts, h("hr"),
    cur ? h("button", { class: "opt", onclick: () => doAssign(ds, cur, null) }, "⬜ Nessun turno (lascia scoperto " + SL[cur] + ")") : h("div", { class: "muted small", style: { padding: "4px 8px" } }, "Oggi non ha turni.")]);
}

// ------------------------------------------------------------------ MEDICI
const STAT_SHOW = ["MEDIA", "ORE", "NFER", "NPF", "FEST", "SG", "PP", "P", "R1", "R2", "RESPO", "ATT", "INPIU", "EST", "ALP", "SAB", "RIP", "ASS", "TOT"];
const STAT_COLOR = { NFER: "#3d7cc9", NPF: "#1d4f8c", FEST: "#d4a72c", PP: "#c0672a", P: "#e08a3c", R1: "#00a363", R2: "#7fcfa6", RESPO: "#8aa0c8", ESTN: "#b0418f" };
const S_LABEL = k => ({ NFER: "Notti feriali", NPF: "Notti festive e prefestive", FEST: "Festivi giorno", SG: "Super festivi", PP: "Pomeriggi prefestivi", P: "Pomeriggi feriali",
  R1: "Settore 1", R2: "Settore 2", RESPO: "RESPO", SAB: "Sabati lavorati", RIP: "Giorni a casa per riposo", ASS: "Giorni di assenza", TOT: "Turni totali",
  ORE: "Ore lavorate", MEDIA: "Media ore/settimana", ATT: "Attività (6 h)", INPIU: "Giorni «in più»", EXTRA: "Turni in altri ospedali",
  EST: "Ore esterne istituzionali", ESTN: "Turni esterni istituzionali", ALP: "Turni Similalp" }[k] || k);
const lowH = (k, v) => k === "MEDIA" && v && v < (S.settings.minWeeklyHours || 38);
const ROT_CATS = [["FEST", "Festivi giorno"], ["NPF", "Notti festive e prefestive"], ["NFER", "Notti feriali"], ["PP", "Pomeriggi prefestivi"], ["SG", "Super festivi (Natale, Capodanno, Pasqua)"]];

// turni in altri ospedali dell'anno: «Esterna <ospedale>» (orario di servizio) e «Similalp <ospedale>» (solo traccia)
function externalCard(st, doc) {
  const ext = st.external || {};
  const ids = S.doctors.map(d => d.id).filter(id => Object.keys(ext[id] || {}).length);
  if (!ids.length) return h("div", { class: "card" }, h("h2", {}, `Turni in altri ospedali — ${UI.statsYear}`),
    h("p", { class: "muted small" }, "Nessuno quest'anno. Si aggiungono dalla colonna Notte della pagina Turni (⊕), scegliendo «Esterna istituzionale» o «Similalp»."));
  return h("div", { class: "card" }, h("h2", {}, `Turni in altri ospedali — ${UI.statsYear}`),
    h("p", { class: "muted small" }, "«Esterna» = orario di servizio: le ore sono già comprese in «Ore lavorate» e nella media. «Similalp» = a gettone: solo registrata, fuori dall'orario di servizio."),
    h("table", { class: "plain" }, h("thead", {}, h("tr", {}, ["Medico", "Prestazione", "Turni", "Ore"].map(x => h("th", {}, x)))),
      h("tbody", {}, ids.flatMap(id => Object.entries(ext[id]).sort(([a], [b]) => a.localeCompare(b)).map(([k, v]) => {
        const alp = k.startsWith("Similalp");
        return h("tr", { class: id === doc.id ? "hl" : "" }, h("td", {}, chip(id)),
          h("td", {}, h("span", { class: "xtag " + (alp ? "alp" : "ist") }, alp ? "Similalp" : "Esterna"), " ", k.replace(/^(Esterna|Similalp) /, "")),
          h("td", {}, v.turni), h("td", {}, alp ? h("span", { class: "muted" }, `${v.ore} (fuori servizio)`) : v.ore));
      })))));
}

async function renderMedici(view) {
  if (!UI.doc || !docById(UI.doc)) UI.doc = S.doctors[0] && S.doctors[0].id;
  const doc = docById(UI.doc);
  const tabs = h("div", { class: "doc-tabs", id: "doc-tabs" }, S.doctors.map(d => h("button", { class: "doc-tab" + (d.id === UI.doc ? " on" : ""), onclick: () => { UI.doc = d.id; saveUI(); route(); } },
    avatar(d), d.name, d.active ? null : h("span", { class: "pill warn" }, "non attivo"))),
  h("button", { class: "btn", onclick: addDoctor }, "＋ Aggiungi medico"),
  h("button", { class: "btn", onclick: manageDoctors }, "✏️ Modifica / elimina medici"));
  if (!doc) { view.replaceChildren(tabs, h("div", { class: "empty" }, "Nessun medico.")); return; }

  const months = [-1, 0, 1].map(k => { const d = new Date(UI.year, UI.month + k, 1); return { y: d.getFullYear(), m: d.getMonth(), k }; });
  const cards = [];
  for (const mm of months) {
    const st = await stats(mm.y);
    const c = (st.months[doc.id] || [])[mm.m] || {};
    cards.push(h("div", { class: "card stat-card" + (mm.k === 0 ? " cur" : "") },
      h("h3", {}, mm.k === -1 ? "◀ Mese prima" : mm.k === 1 ? "Mese dopo ▶" : "● Mese scelto"),
      h("div", { style: { fontSize: "18px", fontWeight: 700, marginBottom: "10px", color: "var(--green-deep)" } }, `${MONTHS[mm.m]} ${mm.y}`),
      h("div", { class: "stat-list" }, STAT_SHOW.map(k => [h("span", { class: "k" + (k === "MEDIA" ? " strong" : "") }, h("span", { class: "dot", style: { background: STAT_COLOR[k] || "transparent" } }), S_LABEL(k)),
        h("b", { class: lowH(k, c[k]) ? "low" : "", title: lowH(k, c[k]) ? `Sotto il minimo di ${S.settings.minWeeklyHours || 38} h/settimana` : "" }, c[k] || 0)]))));
  }
  const yearSel = h("select", { onchange: e => { UI.statsYear = +e.target.value; route(); } });
  const st = await stats(UI.statsYear);
  const yrs = [...new Set([...st.years, now.getFullYear(), now.getFullYear() + 1, UI.year])].sort();
  yrs.forEach(yy => yearSel.append(h("option", { value: yy, selected: yy === UI.statsYear }, yy)));
  const mrows = (st.months[doc.id] || []).map((c, i) => h("tr", { class: i === UI.month && UI.statsYear === UI.year ? "hl" : "" }, h("td", {}, MONTHS[i]), STAT_SHOW.map(k => h("td", { class: lowH(k, c[k]) ? "low" : "" }, c[k] || ""))));
  const tot = st.totals[doc.id] || {};
  const yearTable = h("div", { class: "table-scroll" }, h("table", { class: "plain" }, h("thead", {}, h("tr", {}, h("th", {}, "Mese"), STAT_SHOW.map(k => h("th", {}, S_LABEL(k))))),
    h("tbody", {}, mrows, h("tr", { class: "total" }, h("td", {}, "Totale " + UI.statsYear), STAT_SHOW.map(k => h("td", {}, tot[k] || 0))))));
  const compare = h("div", { class: "table-scroll" }, h("table", { class: "plain" }, h("thead", {}, h("tr", {}, h("th", {}, "Medico"), STAT_SHOW.map(k => h("th", {}, S_LABEL(k))))),
    h("tbody", {}, S.doctors.map(d => h("tr", { class: d.id === doc.id ? "hl" : "" }, h("td", {}, h("span", { class: "row", style: { gap: "6px" } }, chip(d.id), d.name)), STAT_SHOW.map(k => h("td", { class: lowH(k, (st.totals[d.id] || {})[k]) ? "low" : "" }, (st.totals[d.id] || {})[k] || 0)))))));
  // rotazione (come il foglio RULLO)
  const rot = st.rotation || {};
  const act = S.doctors.filter(d => d.active);
  const rotTable = h("div", { class: "table-scroll" }, h("table", { class: "plain" }, h("thead", {}, h("tr", {}, h("th", {}, "Categoria"), act.map(d => h("th", {}, surname(d))), h("th", {}, "Tocca a"))),
    h("tbody", {}, ROT_CATS.map(([cat, label]) => {
      const per = rot[cat] || {};
      const can = d => cat === "NFER" || cat === "NPF" ? !(d.rules.noNotti || d.rules.no12h) : cat === "FEST" ? !d.rules.noFestivi : cat === "PP" ? !d.rules.noPomeriggi : true;
      const elig = act.filter(can);
      const ref = id => (per[id] || {}).next || (per[id] || {}).last || "0000";
      const nextUp = elig.slice().sort((a, b) => ref(a.id).localeCompare(ref(b.id)))[0];
      return h("tr", {}, h("td", {}, label), act.map(d => { const e = per[d.id]; return h("td", { class: d.id === doc.id ? "hl-cell" : "", title: e ? `Totale registrato: ${e.total}${e.next ? " · prossimo: " + fmtShort(e.next) : ""}` : "" },
        e && e.last ? fmtShort(e.last).slice(0, 6) + e.last.slice(2, 4) : "—", e && e.next ? h("div", { class: "tiny", style: { color: "var(--green-dark)" } }, "▶ " + fmtShort(e.next).slice(0, 5)) : null); }),
        h("td", {}, nextUp ? chip(nextUp.id) : "—"));
    }))));
  view.replaceChildren(tabs,
    h("div", { class: "toolbar" }, monthNav(() => route()), h("span", { class: "muted" }, "Statistiche del mese scelto, del mese prima e del mese dopo.")),
    h("div", { class: "grid3", id: "month-cards" }, cards),
    h("div", { class: "card", style: { marginTop: "16px" }, id: "year-card" },
      h("div", { class: "row", style: { marginBottom: "10px" } }, h("h2", { style: { margin: 0 } }, `Anno di ${doc.name}`), yearSel, h("span", { class: "muted small" }, "(gli anni passati vengono dallo storico Excel)")),
      chartYear(st.months[doc.id] || []), yearTable),
    h("div", { class: "card" }, h("h2", {}, "Rotazione — ultima volta per categoria (come il RULLO)"),
      h("p", { class: "muted small" }, "Data dell'ultimo turno fatto (▶ = prossimo già pianificato). «Tocca a» = chi lo ha fatto meno di recente. La generazione automatica segue questa rotazione."), rotTable),
    h("div", { class: "card" }, h("h2", {}, `Confronto con i colleghi — ${UI.statsYear}`), compare),
    externalCard(st, doc),
    profileEditor(doc));
}

function chartYear(months) {
  const keys = ["R1", "R2", "RESPO", "P", "PP", "FEST", "NFER", "NPF", "ESTN"];   // ESTN: turni in altri ospedali istituzionali (non Similalp)
  const W = 900, Hh = 230, padL = 34, padB = 26, bw = 44;
  const max = Math.max(4, ...months.map(c => keys.reduce((a, k) => a + (c[k] || 0), 0)));
  const sc = v => (v / max) * (Hh - padB - 16);
  const svg = [`<svg class="chart" viewBox="0 0 ${W} ${Hh}" role="img" aria-label="Turni per mese">`];
  const step = Math.max(1, Math.ceil(max / 4));
  for (let t = 0; t <= max; t += step) { const yy = Hh - padB - sc(t); svg.push(`<line x1="${padL}" x2="${W}" y1="${yy}" y2="${yy}" stroke="#e3eee8"/><text x="${padL - 6}" y="${yy + 4}" text-anchor="end">${t}</text>`); }
  months.forEach((c, i) => {
    const x = padL + 14 + i * ((W - padL - 20) / 12);
    let yy = Hh - padB;
    keys.forEach(k => { const v = c[k] || 0; if (!v) return; const hh = sc(v); yy -= hh; svg.push(`<rect x="${x}" y="${yy}" width="${bw}" height="${Math.max(0, hh - 1.5)}" rx="3" fill="${STAT_COLOR[k]}"><title>${MONTHS[i]}: ${S_LABEL(k)} ${v}</title></rect>`); });
    const tot = keys.reduce((a, k) => a + (c[k] || 0), 0);
    if (tot) svg.push(`<text x="${x + bw / 2}" y="${yy - 4}" text-anchor="middle" style="font-weight:600;fill:#0b4d34">${tot}</text>`);
    svg.push(`<text x="${x + bw / 2}" y="${Hh - 8}" text-anchor="middle">${MONTHS[i].slice(0, 3)}</text>`);
  });
  svg.push("</svg>");
  return h("div", {}, h("div", { html: svg.join("") }),
    h("div", { class: "legend" }, keys.map(k => h("span", { class: "row", style: { gap: "6px" } }, h("span", { class: "dot", style: { background: STAT_COLOR[k] } }), S_LABEL(k)))));
}

const WEEK_COLS = [["settori", "Settori / RESPO", ["R1", "R2", "RESPO"]], ["pomeriggio", "Pomeriggio", ["P", "PP"]], ["notte", "Notte", ["N1", "N3"]], ["festivo", "Festivo giorno", ["FG", "FM", "FP"]]];
function profileEditor(doc) {
  const r = JSON.parse(JSON.stringify(doc.rules));
  r.esclusioniSettimanali ||= {}; r.impegniFissi ||= {};
  const ex = [...(doc.exemptions || [])];
  const name = h("input", { type: "text", value: doc.name });
  const color = h("input", { type: "color", value: doc.color, style: { width: "60px", height: "38px", padding: "2px" } });
  const active = h("input", { type: "checkbox", checked: doc.active });
  const toggles = [["noNotti", "Non fa le notti"], ["no12h", "Non fa turni di 12 ore (notti e festivo giorno intero)"], ["noFestivi", "Non fa nessun festivo"], ["noPomeriggi", "Non fa i pomeriggi"],
    ["noReparto1", "Non va in Settore 1"], ["noReparto2", "Non va in Settore 2"], ["faRespo", "Fa il RESPO (le mattine feriali in cui avanza)"],
    ["faEsterne", "Fa turni in altri ospedali (esterne istituzionali o Similalp: Vergato, Loiano, Porretta…)"]]
    .map(([k, l]) => h("label", { class: "switch" }, h("input", { type: "checkbox", checked: !!r[k], onchange: e => (r[k] = e.target.checked) }), l));
  const wdNames = ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"];
  const week = h("table", { class: "plain week" }, h("thead", {}, h("tr", {}, h("th", {}, "Giorno"), h("th", {}, "Tutto il giorno"), WEEK_COLS.map(([, l]) => h("th", {}, l)), h("th", {}, "Impegno fisso"))),
    h("tbody", {}, wdNames.map((wn, i) => {
      const k = String(i);
      const full = h("input", { type: "checkbox", checked: (r.giorniEsclusi || []).includes(i), onchange: e => { const s = new Set(r.giorniEsclusi || []); e.target.checked ? s.add(i) : s.delete(i); r.giorniEsclusi = [...s].sort(); } });
      const cols = WEEK_COLS.map(([, , slots]) => {
        const on = slots.every(s => (r.esclusioniSettimanali[k] || []).includes(s));
        return h("td", { style: { textAlign: "center" } }, h("input", { type: "checkbox", checked: on, title: "Spunta = NON fa questo turno di " + wn.toLowerCase(), onchange: e => {
          const s = new Set(r.esclusioniSettimanali[k] || []); slots.forEach(x => e.target.checked ? s.add(x) : s.delete(x));
          if (s.size) r.esclusioniSettimanali[k] = [...s]; else delete r.esclusioniSettimanali[k];
        } }));
      });
      const imp = h("input", { type: "text", value: r.impegniFissi[k] || "", placeholder: "es. Ambulatorio", style: { width: "140px" }, onchange: e => { if (e.target.value.trim()) r.impegniFissi[k] = e.target.value.trim(); else delete r.impegniFissi[k]; } });
      return h("tr", {}, h("td", { style: { textAlign: "left" } }, wn), h("td", { style: { textAlign: "center" } }, full), cols, h("td", {}, imp));
    })));
  const num = (k, l) => h("label", { class: "field" }, l, h("input", { type: "number", min: 0, max: 31, value: r[k] ?? "", placeholder: "nessun limite", onchange: e => (r[k] = e.target.value === "" ? null : +e.target.value) }));
  const exList = h("div", {});
  const drawEx = () => exList.replaceChildren(ex.length ? ex.map((e, i) => h("div", { class: "exempt" }, "🛡️", h("div", {}, h("b", {}, e.label), e.detail ? h("div", { class: "muted small" }, e.detail) : null), h("div", { class: "spacer" }),
    h("button", { class: "icon-btn", title: "Togli", onclick: () => { ex.splice(i, 1); drawEx(); } }, "✕"))) : h("div", { class: "muted small" }, "Nessuna esenzione."));
  drawEx();
  const exLabel = h("input", { type: "text", placeholder: "es. Esenzione over 60, legge 104…" });
  const exDetail = h("input", { type: "text", placeholder: "Dettagli (facoltativo)" });
  const note = h("textarea", { rows: 3, style: { width: "100%" }, placeholder: "Regole particolari da ricordare (Pylo le legge quando propone cambi)" }, doc.note || "");
  const save = async () => {
    await api.post("api/doctor", { id: doc.id, name: name.value.trim() || doc.name, color: color.value, active: active.checked, rules: r, exemptions: ex, note: note.value });
    toast("Profilo salvato"); refresh();
  };
  return h("div", { class: "card", id: "profile-card" },
    h("div", { class: "row", style: { marginBottom: "12px" } }, avatar(doc, 40), h("h2", { style: { margin: 0 } }, "Profilo, esenzioni e regole"), h("div", { class: "spacer" }),
      h("button", { class: "btn danger", onclick: async () => {
        if (await confirmBox("Eliminare il medico?", `Tolgo ${doc.name} dall'elenco. I turni già assegnati restano scritti con le sue iniziali. Se è solo un'assenza lunga, meglio togliere la spunta «In servizio».`, "Elimina", "danger")) {
          await api.post("api/doctor/delete", { id: doc.id }); UI.doc = null; refresh();
        }
      } }, "Elimina"), h("button", { class: "btn primary big", onclick: save }, "💾 Salva profilo")),
    h("div", { class: "grid2" },
      h("div", {},
        h("div", { class: "row" }, h("label", { class: "field", style: { flex: 1 } }, "Nome e cognome", name), h("label", { class: "field" }, "Colore", color)),
        h("label", { class: "switch" }, active, "In servizio (incluso nei turni)"),
        h("h3", { style: { marginTop: "14px" } }, "Regole"), h("div", {}, toggles)),
      h("div", {},
        h("h3", {}, "Esenzioni"), exList,
        h("div", { class: "row" }, exLabel, exDetail, h("button", { class: "btn", onclick: () => { if (!exLabel.value.trim()) return; ex.push({ id: Math.random().toString(36).slice(2, 9), label: exLabel.value.trim(), detail: exDetail.value.trim() }); exLabel.value = exDetail.value = ""; drawEx(); } }, "＋ Aggiungi")),
        h("div", { class: "muted small", style: { marginTop: "4px" } }, "Un'esenzione è un promemoria: per farla rispettare spunta anche la regola corrispondente."),
        h("h3", { style: { marginTop: "14px" } }, "Limiti al mese"), h("div", { class: "row" }, num("maxNottiMese", "Notti al massimo"), num("maxPomeriggiMese", "Pomeriggi al massimo"), num("maxFestiviMese", "Festivi al massimo")))),
    h("h3", { style: { marginTop: "18px" } }, "Settimana tipo — spunta i turni che NON fa"),
    h("div", { class: "table-scroll" }, week),
    h("h3", { style: { marginTop: "14px" } }, "Note e regole nuove"), note);
}

// elenco di tutti i medici: nome, colore, in servizio, elimina (il profilo completo resta in fondo alla pagina)
async function manageDoctors() {
  const rows = S.doctors.map(d => ({ d, name: h("input", { type: "text", value: d.name, style: { flex: 1, minWidth: "160px" } }),
    color: h("input", { type: "color", value: d.color, style: { width: "48px", height: "34px", padding: "2px" } }),
    active: h("input", { type: "checkbox", checked: d.active }), del: false }));
  const list = h("div", {});
  const draw = () => list.replaceChildren(...rows.filter(r => !r.del).map(r => h("div", { class: "list-item", style: { gap: "10px" } },
    avatar(r.d), h("b", { style: { width: "42px" } }, r.d.initials), r.name, r.color,
    h("label", { class: "switch", title: "Tolta la spunta, il medico resta nell'elenco ma non entra nei turni" }, r.active, "In servizio"),
    h("button", { class: "btn small", title: "Apri il profilo completo (regole, esenzioni, settimana tipo)", onclick: () => { back(); UI.doc = r.d.id; saveUI(); location.hash = "#/medici"; route().then(() => setTimeout(() => $("#profile-card") && $("#profile-card").scrollIntoView({ behavior: "smooth" }), 100)); } }, "Profilo"),
    h("button", { class: "btn small danger", onclick: async () => {
      if (await confirmBox("Eliminare il medico?", `Tolgo ${r.d.name} dall'elenco (diventa definitivo quando premi «Salva»). I turni già assegnati restano scritti con le sue iniziali. Se è solo un'assenza lunga, meglio togliere la spunta «In servizio».`, "Elimina", "danger")) { r.del = true; draw(); }
    } }, "Elimina"))));
  draw();
  let back = () => {};
  const p = modal("Modifica o elimina medici", h("div", {}, list,
    h("p", { class: "muted small", style: { marginTop: "8px" } }, "Le iniziali non si cambiano: sono il codice dei turni già scritti. Regole ed esenzioni sono nel «Profilo» di ciascuno.")),
    [{ label: "Annulla", value: null }, { label: "💾 Salva", value: "ok", cls: "primary" }], { width: "760px" });
  back = () => { const b = $("#modal-root .modal-back:last-child"); if (b) b.querySelector("header .icon-btn").click(); };
  if (await p !== "ok") return;
  try {
    for (const r of rows) {
      if (r.del) { await api.post("api/doctor/delete", { id: r.d.id }); if (UI.doc === r.d.id) UI.doc = null; continue; }
      const nm = r.name.value.trim() || r.d.name;
      if (nm !== r.d.name || r.color.value !== r.d.color || r.active.checked !== r.d.active)
        await api.post("api/doctor", { id: r.d.id, name: nm, color: r.color.value, active: r.active.checked });
    }
    toast("Medici aggiornati");
  } catch (e) { toast(e.message, true); }
  refresh();
}

async function addDoctor(prefill) {
  const name = h("input", { type: "text", placeholder: "Nome Cognome", value: typeof prefill === "string" ? prefill : "" });
  const ini = h("input", { type: "text", placeholder: "es. MR", maxlength: 4, style: { width: "90px" } });
  name.oninput = () => { if (!ini.dataset.touched) ini.value = name.value.split(/\s+/).filter(Boolean).map(p => p[0]).join("").toUpperCase(); };
  ini.oninput = () => (ini.dataset.touched = 1);
  if (name.value) name.oninput();
  setTimeout(() => name.focus(), 50);
  const v = await modal("Nuovo medico", h("div", { class: "row" }, h("label", { class: "field", style: { flex: 1 } }, "Nome e cognome", name), h("label", { class: "field" }, "Iniziali", ini)),
    [{ label: "Annulla", value: null }, { label: "Aggiungi", value: "ok", cls: "primary" }]);
  if (v !== "ok") return;
  try {
    const r = await api.post("api/doctor", { name: name.value, initials: ini.value });
    UI.doc = ini.value.toUpperCase();
    toast(r.moved ? `Medico aggiunto: ${r.moved} turni già nel foglio ora sono suoi` : "Medico aggiunto. Ora imposta regole ed esenzioni nel suo profilo.");
    if (typeof prefill === "string") await refresh(); else { location.hash = "#/medici"; refresh(); }
  } catch (e) { toast(e.message, true); }
}

// ------------------------------------------------------------------ DESIDERATA E ASSENZE
function docSelect(val) { return h("select", {}, S.doctors.map(d => h("option", { value: d.id, selected: d.id === val }, `${d.initials} — ${d.name}`))); }
// richieste arrivate dai telefoni e non ancora decise: si approvano o rifiutano anche da qui
function phoneRequestsCard(period) {
  const P = (S.mobile && S.mobile.pending) || [];
  if (!P.length) return document.createDocumentFragment();
  const decide = (r, d) => async () => {
    try {
      await busy(d === "approve" ? "Approvo…" : "Rifiuto…", () => api.post("api/mobile/decide", { id: r.id, decision: d }));
      toast(d === "approve" ? `Approvata. È nell'elenco qui sotto; i cambi in griglia li trovi in «👁 Prospetto suggerito» (pagina Turni).` : "Rifiutata: il medico lo vede sul telefono.");
    } finally { refresh(); }
  };
  const what = r => r.type === "desiderata" ? `desiderata: ${r.kind || ""}` + (r.slot && r.slot !== "any" && SL[r.slot] ? ` (${SL[r.slot].toLowerCase()})` : "") : r.typeLabel.toLowerCase();
  return h("div", { class: "card", style: { borderLeft: "4px solid #e07b00", marginBottom: "14px" } },
    h("h2", {}, `📱 Richieste dai telefoni da decidere (${P.length})`),
    P.map(r => h("div", { class: "list-item" }, chip(r.doc),
      h("div", { style: { flex: 1 } }, h("b", {}, period(r)), " — ", what(r), r.note ? h("div", { class: "muted small" }, `«${r.note}»`) : null),
      h("button", { class: "btn primary", onclick: decide(r, "approve") }, "Approva"),
      h("button", { class: "btn danger", onclick: decide(r, "reject") }, "Rifiuta"))),
    h("p", { class: "muted small" }, "Approvata, la richiesta entra nei desiderata o nelle assenze. La griglia non cambia da sola: i cambi suggeriti sono in «👁 Prospetto suggerito» nella pagina Turni."));
}

async function renderDesiderata(view) {
  const today = iso(now);
  // desiderata
  const dDoc = docSelect(UI.doc), dFrom = h("input", { type: "date", value: today }), dTo = h("input", { type: "date" });
  const dKind = h("select", {}, h("option", { value: "libero" }, "Vorrebbe il giorno libero"), h("option", { value: "vorrei" }, "Vorrebbe fare il turno…"), h("option", { value: "non_vorrei" }, "Preferirebbe NON fare il turno…"));
  const dSlot = h("select", {}, h("option", { value: "any" }, "qualsiasi"), Object.entries(SL).map(([k, l]) => h("option", { value: k }, l)));
  const dHard = h("input", { type: "checkbox" }), dNote = h("input", { type: "text", placeholder: "es. matrimonio della figlia", style: { flex: 1 } });
  const addDes = async () => {
    if (!dFrom.value) return toast("Scegli la data", true);
    await api.post("api/desiderata", { doc: dDoc.value, from: dFrom.value, to: dTo.value || dFrom.value, kind: dKind.value, slot: dSlot.value, hard: dHard.checked, note: dNote.value });
    toast("Desiderata registrato. Rigenera il mese (o chiedi a Pylo) per applicarlo."); refresh();
  };
  // assenze
  const aDoc = docSelect(UI.doc), aFrom = h("input", { type: "date", value: today }), aTo = h("input", { type: "date", value: today });
  const aType = h("select", {}, [["ferie", "Ferie"], ["corso/congresso", "Corso / congresso"], ["malattia", "Malattia"], ["L104", "Legge 104"], ["altro", "Altro"]].map(([t, l]) => h("option", { value: t }, l)));
  const aNote = h("input", { type: "text", placeholder: "Nota", style: { flex: 1 } });
  const addAbs = async () => {
    if (!aFrom.value) return toast("Scegli le date", true);
    await api.post("api/absence", { doc: aDoc.value, from: aFrom.value, to: aTo.value || aFrom.value, type: aType.value, note: aNote.value });
    toast("Assenza registrata. Controlla il riquadro dei problemi nella pagina Turni."); refresh();
  };
  const filt = h("select", { onchange: () => draw() }, h("option", { value: "" }, "Tutti i medici"), S.doctors.map(d => h("option", { value: d.id }, d.name)));
  const past = h("input", { type: "checkbox", onchange: () => draw() });
  const lists = h("div", { class: "grid2" });
  const kindLabel = w => w.kind === "libero" ? "giorno libero" : (w.kind === "vorrei" ? "vorrebbe " : "non vorrebbe ") + (w.slot && w.slot !== "any" ? SL[w.slot].toLowerCase() : "lavorare");
  const period = x => x.from === (x.to || x.from) ? fmtDate(x.from) : `dal ${fmtShort(x.from)} al ${fmtShort(x.to)}`;
  const draw = () => {
    const f = x => (!filt.value || x.doc === filt.value) && (past.checked || (x.to || x.from) >= today);
    const des = S.desiderata.filter(f).sort((a, b) => a.from.localeCompare(b.from));
    const abs = S.absences.filter(f).sort((a, b) => a.from.localeCompare(b.from));
    const del = (coll, id) => h("button", { class: "icon-btn", title: "Elimina", onclick: async () => { await api.post("api/remove", { coll, id }); refresh(); } }, "🗑️");
    lists.replaceChildren(
      h("div", { class: "card" }, h("h2", {}, `Desiderata (${des.length})`), des.length ? des.map(w => h("div", { class: "list-item" }, chip(w.doc),
        h("div", { style: { flex: 1 } }, h("b", {}, period(w)), " — ", kindLabel(w), " ", w.hard ? h("span", { class: "pill err" }, "vincolante") : h("span", { class: "pill" }, "preferenza"),
          w.source === "chat" ? h("span", { class: "pill blue", style: { marginLeft: "4px" } }, "da Pylo") : null, w.note ? h("div", { class: "muted small" }, w.note) : null), del("desiderata", w.id)))
        : h("div", { class: "empty" }, "Nessun desiderata.")),
      h("div", { class: "card" }, h("h2", {}, `Ferie e assenze (${abs.length})`), abs.length ? abs.map(a => h("div", { class: "list-item" }, chip(a.doc),
        h("div", { style: { flex: 1 } }, h("b", {}, period(a)), " — ", a.type, a.note ? h("div", { class: "muted small" }, a.note) : null), del("absences", a.id)))
        : h("div", { class: "empty" }, "Nessuna assenza.")));
  };
  draw();
  view.replaceChildren(
    phoneRequestsCard(period),
    h("div", { class: "grid2" },
      h("div", { class: "card", id: "des-form" }, h("h2", {}, "＋ Nuovo desiderata"),
        h("div", { class: "row" }, h("label", { class: "field" }, "Medico", dDoc), h("label", { class: "field" }, "Dal", dFrom), h("label", { class: "field" }, "Al (facoltativo)", dTo)),
        h("div", { class: "row", style: { marginTop: "8px" } }, h("label", { class: "field" }, "Richiesta", dKind), h("label", { class: "field" }, "Turno", dSlot)),
        h("label", { class: "switch" }, dHard, h("span", {}, h("b", {}, "Vincolante"), h("span", { class: "muted small" }, " — se spuntato è un obbligo, altrimenti una preferenza che si cerca di rispettare")),),
        h("div", { class: "row" }, dNote, h("button", { class: "btn primary", onclick: addDes }, "Aggiungi"))),
      h("div", { class: "card" }, h("h2", {}, "＋ Ferie o assenza"),
        h("div", { class: "row" }, h("label", { class: "field" }, "Medico", aDoc), h("label", { class: "field" }, "Dal", aFrom), h("label", { class: "field" }, "Al", aTo), h("label", { class: "field" }, "Tipo", aType)),
        h("div", { class: "row", style: { marginTop: "8px" } }, aNote, h("button", { class: "btn primary", onclick: addAbs }, "Aggiungi")),
        h("p", { class: "muted small" }, "💡 Puoi anche scriverlo a Pylo: «Andrea è in ferie dal 3 al 10 agosto»."))),
    h("div", { class: "toolbar", style: { marginTop: "16px" } }, filt, h("label", { class: "switch" }, past, "Mostra anche quelli passati")),
    lists);
}

// ------------------------------------------------------------------ STORICO
async function renderStorico(view) {
  const target = h("select", {}, h("option", { value: "auto" }, "Automatico: gli anni passati nello storico, l'anno in corso e i successivi nei turni"),
    h("option", { value: "storico" }, "Tutto nello storico (solo statistiche e rotazione)"), h("option", { value: "turni" }, "Tutto nei turni attuali"));
  const input = h("input", { type: "file", multiple: true, accept: ".xlsx,.xlsm,.xls,.csv", hidden: true, onchange: e => upload([...e.target.files]) });
  const drop = h("div", { class: "drop", id: "drop", onclick: () => input.click() }, h("div", { class: "big-ico" }, "📥"),
    h("div", { style: { fontSize: "17px", fontWeight: 600 } }, "Trascina qui gli Excel dei turni, oppure clicca per sceglierli"),
    h("div", { class: "muted" }, "Formati: .xlsx, .xls, .csv — anche più file insieme"), input);
  drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = e => { e.preventDefault(); drop.classList.remove("over"); upload([...e.dataTransfer.files]); };
  async function upload(files) {
    const newNames = [];
    for (const f of files) {
      const b64 = await fileB64(f);
      try {
        const r = await busy(`Leggo ${f.name}…`, () => api.post("api/history/upload", { name: f.name, b64, target: target.value }));
        toast(r.placed ? `${f.name}: ${r.placed} turni in ${r.days} giorni, ${r.absences || 0} assenze` + (r.rullo ? `, rotazione (RULLO) letta` : "") : `${f.name}: non ho riconosciuto i turni. Prova a darlo a Pylo 💬`, !r.placed);
        if (r.placed && r.external && r.external.length) newNames.push(...r.external);
      } catch (e) { /* già mostrato */ }
    }
    await refresh();
    const names = [...new Set(newNames)];
    if (names.length) {
      const pick = await modal("Ci sono medici nuovi?",
        h("div", {}, h("p", {}, "Nel file ci sono nomi che non sono tra i medici del reparto. Se qualcuno è un medico nuovo, cliccalo per aggiungerlo: i suoi turni del file diventano suoi. Gli altri restano collaboratori esterni."),
          h("div", { class: "muted small" }, "Puoi farlo anche dopo, qui sotto nell'elenco dei file. Dopo aver aggiunto i medici nuovi conviene ricaricare lo stesso file: così l'app legge anche le loro notti e assenze.")),
        [...names.slice(0, 12).map(n => ({ label: "＋ " + titleCase(n), value: n })), { label: "Nessuno, sono esterni", value: null }]);
      if (pick) addDoctor(titleCase(pick));
    }
  }
  const weight = h("input", { type: "range", min: 0, max: 3, step: 0.5, value: S.settings.historyWeight ?? 1, style: { width: "260px", accentColor: "#00a363" } });
  const wl = h("b", {}, "");
  const wtxt = v => (v == 0 ? "per niente" : v <= 1 ? "un po'" : v <= 2 ? "abbastanza" : "molto");
  wl.textContent = wtxt(weight.value);
  weight.oninput = () => (wl.textContent = wtxt(weight.value));
  weight.onchange = async () => { await api.post("api/settings", { historyWeight: +weight.value }); toast("Salvato"); };
  const years = {};
  for (const k of Object.keys(S.history)) years[k.slice(0, 4)] = (years[k.slice(0, 4)] || 0) + 1;
  const files = S.historyFiles.slice().reverse();
  view.replaceChildren(
    h("div", { class: "card" }, h("h2", {}, "Carica gli Excel dei turni (anni passati o il foglio del mese nuovo, es. gennaio)"),
      h("p", { class: "muted" }, "Va bene il foglio del reparto così com'è (colonne R, Settore 1, Settore 2, Pomeriggio, Punto 1, Punto 3, Vergato, Guardia, Assenze, Corsi, e la scheda RULLO). L'app legge turni, notti del reparto, assenze e rotazione. I codici degli altri reparti (A1, C8, «B2 EX D3»…) vengono ignorati; i nomi che non sono medici del reparto sono collaboratori esterni."),
      h("div", { class: "row", style: { marginBottom: "12px" } }, h("label", { class: "field" }, "Dove metto i turni letti", target)), drop),
    h("div", { class: "card" }, h("h2", {}, "Quanto ispirarsi allo storico"),
      h("div", { class: "row" }, weight, wl), h("p", { class: "muted small" }, "Le regole e l'equilibrio tra i medici vengono sempre prima: lo storico decide solo tra scelte ugualmente buone."),
      Object.keys(years).length ? h("div", { class: "row" }, "Nello storico:", Object.entries(years).sort().map(([y, n]) => h("span", { class: "pill" }, `${y}: ${n} giorni`)),
        h("a", { href: "#/medici", onclick: () => (UI.statsYear = +Object.keys(years).sort().pop()) }, "vedi le statistiche →")) : null),
    h("div", { class: "card" }, h("h2", {}, `File caricati (${files.length})`),
      files.length ? files.map(f => h("div", { class: "list-item" }, h("span", { style: { fontSize: "24px" } }, "📄"),
        h("div", { style: { flex: 1 } }, h("b", {}, f.name), " ", h("span", { class: "pill" + (f.placed ? "" : " err") }, f.placed ? `${f.placed} turni · ${f.days} giorni` : "nessun turno riconosciuto"),
          " ", h("span", { class: "pill blue" }, f.toCurrent != null ? `${f.toHistory} giorni nello storico · ${f.toCurrent} nei turni` : f.target === "turni" ? "nei turni attuali" : "storico"),
          f.absences ? h("span", { class: "pill", style: { marginLeft: "4px" } }, `${f.absences} assenze`) : null,
          f.rullo ? h("span", { class: "pill", style: { marginLeft: "4px" } }, `RULLO: ${f.rullo} date`) : null,
          h("div", { class: "muted small" }, (f.from ? `dal ${fmtShort(f.from)} al ${fmtShort(f.to)} · ` : "") + "caricato il " + (f.imported || "").replace("T", " alle ")),
          f.external && f.external.length ? h("div", { class: "small muted", style: { marginTop: "4px" } }, "Nomi che non sono medici del reparto (collaboratori esterni). Se uno è un medico nuovo, cliccalo per aggiungerlo: ",
            f.external.map(n => h("button", { class: "btn small", style: { margin: "2px" }, title: "Aggiungi " + n + " ai medici del reparto", onclick: () => addDoctor(titleCase(n)) }, "＋ " + titleCase(n)))) : null),
        h("button", { class: "btn danger", onclick: async () => { if (await confirmBox("Togliere il file?", `Tolgo dallo storico i turni e le assenze letti da ${f.name}. I turni finiti nei mesi correnti restano (si possono annullare con «↶ Annulla» o svuotare il mese).`, "Togli", "danger")) { await api.post("api/history/delete", { id: f.id }); refresh(); } } }, "Togli")))
        : h("div", { class: "empty" }, "Ancora nessun file. Se il formato è particolare, allega l'Excel a Pylo 💬 e chiedigli di importarlo.")));
}
function titleCase(n) { return String(n).toLowerCase().replace(/(^|[\s'-])\S/g, c => c.toUpperCase()); }
function fileB64(f) { return new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(",")[1]); r.onerror = rej; r.readAsDataURL(f); }); }

// ------------------------------------------------------------------ ELENCO ATTIVITÀ
function activitiesCard(st) {
  const rows = (st.activities || []).map(a => {
    const name = h("input", { type: "text", value: a.name, style: { flex: 1, minWidth: "200px" } });
    const hours = h("input", { type: "number", min: 1, max: 12, step: 0.5, value: a.hours || 6, style: { width: "80px" } });
    const time = h("input", { type: "text", value: a.time || "8-14", style: { width: "90px" } });
    return h("div", { class: "list-item" }, h("span", { style: { fontSize: "20px" } }, "📋"), name, h("label", { class: "field" }, "Orario", time), h("label", { class: "field" }, "Ore", hours),
      h("button", { class: "btn", onclick: async () => {
        try { await api.post("api/activity-type", { id: a.id, name: name.value, hours: +hours.value, time: time.value }); toast(name.value !== a.name ? `Rinominata in «${name.value}» (anche dove era già assegnata)` : "Salvata"); refresh(); } catch (e) { toast(e.message, true); }
      } }, "💾 Salva"),
      h("button", { class: "btn danger", onclick: async () => {
        if (!(await confirmBox("Eliminare l'attività?", `Tolgo «${a.name}» dall'elenco. Dove era già assegnata resta scritta, così i turni passati non cambiano.`, "Elimina", "danger"))) return;
        await api.post("api/activity-type/delete", { id: a.id }); toast("Eliminata"); refresh();
      } }, "Elimina"));
  });
  const nName = h("input", { type: "text", placeholder: "es. Consulenza", style: { flex: 1, minWidth: "200px" } });
  const nHours = h("input", { type: "number", min: 1, max: 12, step: 0.5, value: 6, style: { width: "80px" } });
  return h("div", { class: "card", id: "act-card" }, h("h2", {}, "📋 Attività della mattina (8-14)"),
    h("p", { class: "muted" }, "Sono i turni feriali di mattina oltre ai settori (es. consulenze, ambulatorio, day service). Si assegnano a chi è «in più» o dalla vista «per medico», e contano per le 38 ore settimanali."),
    rows.length ? rows : h("div", { class: "empty" }, "Nessuna attività."),
    h("div", { class: "row", style: { marginTop: "10px" } }, nName, h("label", { class: "field" }, "Ore", nHours),
      h("button", { class: "btn primary", onclick: async () => {
        try { await api.post("api/activity-type", { name: nName.value, hours: +nHours.value, time: "8-14" }); toast("Attività aggiunta"); refresh(); } catch (e) { toast(e.message, true); }
      } }, "＋ Aggiungi attività")));
}

// ------------------------------------------------------------------ ASSISTENTE: OpenAI o Claude
function aiCard(st, key, model) {
  const cur = ["openai", "claude"].includes(st.engine) ? st.engine : "auto";
  const eng = h("select", { onchange: async e => { await api.post("api/settings", { engine: e.target.value }); toast("Salvato"); refresh(); } },
    [["auto", "Automatico (OpenAI se c'è la sua chiave, altrimenti Claude)"], ["openai", "OpenAI (ChatGPT)"], ["claude", "Claude (Anthropic)"]]
      .map(([v, l]) => h("option", { value: v, selected: cur === v }, l)));
  const gKey = h("input", { type: "password", value: st.openaiKey || "", placeholder: "sk-…", style: { flex: 1, minWidth: "240px" } });
  const gModel = h("input", { type: "text", value: st.openaiModel || "gpt-5.6-terra", style: { width: "160px" }, title: "Modello OpenAI (es. gpt-5.6-terra)" });
  return h("div", { class: "card", id: "settings-ai" }, h("h2", {}, "💬 Assistente Pylo"),
    h("div", { class: "row" }, h("label", { class: "field", style: { flex: 1 } }, "Motore dell'assistente", eng)),
    h("p", { class: "muted small" }, "Pylo ora usa: ", h("b", {}, engineLabel())),
    h("div", { class: "grid2", style: { marginTop: "12px" } },
      h("div", { class: "subcard" }, h("h3", {}, "☁️ OpenAI (ChatGPT)"),
        h("p", { class: "muted small" }, "Via Internet, con una chiave API (platform.openai.com → API keys; il credito si ricarica in Billing). Legge anche foto e PDF. Ogni messaggio ha un piccolo costo."),
        h("div", { class: "row" }, gKey, h("label", { class: "field" }, "Modello", gModel),
          h("button", { class: "btn primary", onclick: async () => {
            await api.post("api/settings", { openaiKey: gKey.value.trim(), openaiModel: gModel.value.trim() || "gpt-5.6-terra" });
            const r = await busy("Provo la chiave con OpenAI…", () => api.post("api/openai/test", {}));
            await refresh();
            setTimeout(() => modal(r.ok ? "OpenAI funziona" : "OpenAI non funziona ancora", h("p", { style: { whiteSpace: "pre-wrap" } }, r.message)), 50);
          } }, "Salva e prova")),
        st.hasOpenaiKey ? h("p", { class: "small", style: { color: "var(--green-dark)" } }, "✅ Chiave impostata.") : h("p", { class: "small muted" }, "Nessuna chiave inserita.")),
      h("div", { class: "subcard" }, h("h3", {}, "☁️ Claude (Anthropic)"),
        h("p", { class: "muted small" }, "Via Internet, con una chiave API (platform.claude.com → API Keys). Legge anche foto e PDF. Ogni messaggio ha un piccolo costo."),
        h("div", { class: "row" }, key, model, h("button", { class: "btn primary", onclick: async () => { await api.post("api/settings", { apiKey: key.value.trim(), model: model.value }); toast("Salvato"); refresh(); } }, "Salva")),
        st.hasApiKey ? h("p", { class: "small", style: { color: "var(--green-dark)" } }, "✅ Chiave impostata.") : h("p", { class: "small muted" }, "Nessuna chiave inserita."))));
}

// ------------------------------------------------------------------ GRIGLIA GUARDIE
async function renderGriglia(view) {
  const y = UI.year, m = UI.month, ym = `${y}-${pad(m + 1)}`;
  const H = { ...(await hol(y)), ...(await hol(y + 1)) };
  const g = S.grid[ym] || { set: false, days: {}, split: [] };
  const tog = async (ds, s) => { await api.post("api/grid", { month: ym, toggle: [ds, s] }); await load(); route(); };
  const first = new Date(y, m, 1), lead = (first.getDay() + 6) % 7;
  const cells = [];
  for (let i = 0; i < lead; i++) cells.push(h("div", { class: "cal-cell empty" }));
  let nNights = 0;
  for (let d = first; d.getMonth() === m; d = addDays(d, 1)) {
    const ds = iso(d), t = dayType(ds, H);
    const on = (g.days || {})[ds] || [];
    nNights += on.length;
    const row = S.assignments[ds] || {};
    cells.push(h("div", { class: "cal-cell " + t },
      h("div", { class: "cal-day" }, h("b", {}, d.getDate()), " ", h("span", { class: "muted tiny" }, WD[d.getDay()].slice(0, 3) + (H[ds] ? " · " + H[ds] : t === "prefestivo" ? " · pref." : ""))),
      h("div", { class: "cal-toggles" }, NIGHTS.map(s => h("button", { class: "tog" + (on.includes(s) ? " on" : ""), title: SL[s] + (on.includes(s) ? ": tocca al reparto" : ": la copre il gruppo guardie"), onclick: () => tog(ds, s) },
        POST[s], on.includes(s) && row[s] ? h("span", { class: "tog-who" }, isExt(row[s]) ? row[s].slice(1, 6) : row[s]) : null)),
        t === "festivo" ? h("button", { class: "tog half" + ((g.split || []).includes(ds) ? " on" : ""), title: "Festivo diviso in mattina + pomeriggio", onclick: () => tog(ds, "SPLIT") }, "½")
          : h("button", { class: "tog mea" + ((g.mea || []).includes(ds) ? " on" : ""), title: "Pomeriggio coperto da Medicina A (MeA)", onclick: () => tog(ds, "MEA") }, "MeA", h("span", { class: "tog-who" }, "pom.")))));
  }
  // file Excel del reparto (lo stesso dello Storico): le notti del reparto si leggono dalle colonne Punto 1 / Punto 3, senza Pylo
  const gridFile = h("span", {}, h("input", { type: "file", accept: ".xlsx,.xlsm,.xls,.csv", hidden: true, onchange: async e => {
    const f = e.target.files[0]; e.target.value = "";
    if (!f) return;
    try {
      const b64 = await fileB64(f);
      const r = await busy(`Leggo ${f.name}…`, () => api.post("api/grid/upload", { name: f.name, b64 }));
      if (!r.months.length || !r.nights) toast(`${f.name}: non ho trovato le notti del reparto (colonne Punto 1 / Punto 3). Segnale qui sotto con un clic.`, true);
      else {
        const lbl = x => `${MONTHS[+x.month.slice(5) - 1].toLowerCase()} ${x.month.slice(0, 4)}`;
        const here = r.months.find(x => x.month === ym);
        const fm = here ? here.month : r.months[r.months.length - 1].month;          // resto sul mese aperto, se c'è nel file
        const cur = r.months.find(x => x.month === fm);
        toast(`Griglia guardie letta: ${lbl(cur)} ${cur.nights} notti al reparto` + (cur.mea ? `, ${cur.mea} pomeriggi MeA` : "")
          + (r.months.length > 1 ? ` (in tutto ${r.months.length} mesi, da ${lbl(r.months[0])} a ${lbl(r.months[r.months.length - 1])})` : "") + ". Turni e assenze non sono cambiati.");
        if (fm !== ym) { UI.year = +fm.slice(0, 4); UI.month = +fm.slice(5) - 1; }
      }
    } catch (err) { /* già mostrato */ }
    await load(); route();
  } }));
  const prevYm = iso(new Date(y, m - 1, 1)).slice(0, 7);
  const copyPrev = async () => {
    const pg = S.grid[prevYm];
    if (!pg || !Object.keys(pg.days || {}).length) return toast("Il mese precedente non ha una griglia da copiare", true);
    // stesso schema: per ogni giorno della settimana e posizione nel mese (1°, 2° … lunedì)
    const days = {};
    for (const [ds, sl] of Object.entries(pg.days)) {
      const d = parseISO(ds), nth = Math.floor((d.getDate() - 1) / 7);
      const c = new Date(y, m, 1); while (c.getDay() !== d.getDay()) c.setDate(c.getDate() + 1); c.setDate(c.getDate() + 7 * nth);
      if (c.getMonth() === m) days[iso(c)] = sl;
    }
    if (!(await confirmBox("Copiare lo schema?", `Metto le notti negli stessi giorni della settimana di ${MONTHS[(m + 11) % 12].toLowerCase()} (es. il 2° martedì → il 2° martedì). Controlla poi con la griglia vera.`, "Copia"))) return;
    await api.post("api/grid", { month: ym, days }); await load(); route();
  };
  view.replaceChildren(
    h("div", { class: "toolbar" }, monthNav(() => route()), h("span", { class: "pill" + (g.set ? "" : " warn") }, g.set ? `Inserita · ${nNights} notti al reparto` : "Non ancora inserita")),
    h("div", { class: "card" },
      h("p", { style: { marginTop: 0 } }, "Ogni mese il gruppo guardie manda la griglia delle notti. Clicca sulle notti che toccano a ", h("b", {}, S.settings.wardName || "il reparto"),
        " (quelle con il codice D, o con il nome di un vostro medico): ", h("b", {}, "P1"), " = Punto 1, ", h("b", {}, "P3"), " = Punto 3. ", h("b", {}, "MeA"), " = il pomeriggio di quel giorno lo copre Medicina A: controllalo sempre prima di generare. I turni in altri ospedali (esterna istituzionale o Similalp) si aggiungono dalla colonna Notte della pagina Turni. Nei festivi, ",
        h("b", {}, "½"), " divide la giornata in mattina e pomeriggio (per chi non fa 12 ore)."),
      h("div", { class: "row" },
        gridFile,
        h("button", { class: "btn", onclick: () => gridFile.querySelector("input").click() }, "📊 Carica il file Excel dei turni"),
        WEBMODE() ? null : h("button", { class: "btn", title: "Per una foto o un PDF della griglia", onclick: () => openChat(`Ecco la griglia guardie di ${MONTHS[m].toLowerCase()} ${y}: segna le notti di Medicina D. Non generare i turni. `) }, "📷 Foto o PDF: fallo leggere a Pylo"),
        h("button", { class: "btn", onclick: copyPrev }, "⧉ Copia lo schema del mese prima"),
        !g.set ? h("button", { class: "btn", onclick: async () => { await api.post("api/grid", { month: ym, days: g.days || {} }); await load(); route(); } }, "✔ Segna come inserita") : null,
        h("a", { class: "btn primary", href: "#/turni" }, "Vai ai turni →"))),
    h("div", { class: "cal", id: "grid-cal" }, ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"].map(x => h("div", { class: "cal-head" }, x)), cells));
}

// ------------------------------------------------------------------ IMPOSTAZIONI
async function renderImpostazioni(view) {
  const st = S.settings;
  const key = h("input", { type: "password", value: st.apiKey, placeholder: "sk-ant-…", style: { flex: 1, minWidth: "280px" } });
  const model = h("select", {}, [["claude-opus-5-5", "Claude Opus 5.5 (consigliato)"], ["claude-sonnet-5-5", "Claude Sonnet 5.5 (più economico)"], ["claude-haiku-5-5", "Claude Haiku 5.5 (il più economico)"]]
    .map(([v, l]) => h("option", { value: v, selected: st.model === v }, l)));
  const tog = (k, l, sub) => h("label", { class: "switch" }, h("input", { type: "checkbox", checked: !!st[k], onchange: async e => { await api.post("api/settings", { [k]: e.target.checked }); toast("Salvato"); refresh(); } }),
    h("span", {}, l, sub ? h("div", { class: "muted small" }, sub) : null));
  const patron = h("input", { type: "text", value: st.patronDay || "", placeholder: "MM-GG", style: { width: "90px" } });
  const extra = h("textarea", { rows: 3, style: { width: "100%" }, placeholder: "Una data per riga, formato AAAA-MM-GG" }, (st.extraHolidays || []).join("\n"));
  const cont = h("input", { type: "range", min: 0, max: 3, step: 0.5, value: st.reportoContinuity || 0, style: { accentColor: "#00a363" } });
  const respo = h("input", { type: "range", min: 0, max: 3, step: 0.5, value: st.respoPreference ?? 1, style: { accentColor: "#00a363" }, onchange: async e => { await api.post("api/settings", { respoPreference: +e.target.value }); toast("Salvato"); } });
  const ward = h("input", { type: "text", value: st.wardName || "" });
  const contDays = h("input", { type: "number", min: 1, max: 6, value: st.continuityDays || 3, style: { width: "60px" }, onchange: async e => { await api.post("api/settings", { continuityDays: +e.target.value || 3 }); toast("Salvato"); } });
  const numSet = (k, l, mn, mx) => h("label", { class: "field" }, l, h("input", { type: "number", min: mn, max: mx, value: st[k] ?? "", style: { width: "110px" }, onchange: async e => { await api.post("api/settings", { [k]: +e.target.value }); toast("Salvato"); refresh(); } }));
  const H = await hol(UI.year);
  const restore = h("input", { type: "file", accept: ".json", hidden: true, onchange: async e => {
    const f = e.target.files[0]; if (!f) return;
    if (!(await confirmBox("Ripristinare il backup?", "I dati attuali verranno sostituiti da quelli del backup.", "Ripristina", "danger"))) return;
    await busy("Ripristino…", async () => api.post("api/backup/import", { b64: await fileB64(f) })); toast("Backup ripristinato"); refresh();
  } });
  view.replaceChildren(
    WEBMODE() ? webCard() : [archiveCard(), mobileCard(), aiCard(st, key, model)],
    activitiesCard(st),
    h("div", { class: "card" }, h("h2", {}, "📏 Regole generali"),
      tog("holidaysAsSunday", "I festivi infrasettimanali valgono come la domenica", "Capodanno, Pasquetta, 25 aprile, 1 maggio, 2 giugno, Ferragosto, Natale…: festivo giorno al posto dei settori; il giorno prima è prefestivo."),
      h("h3", { style: { marginTop: "14px" } }, "Riposi (giorni a casa)"),
      restTable(st),
      h("div", { class: "row", style: { marginTop: "8px" } }, h("label", { class: "field" }, "Santo patrono (MM-GG)", patron), h("label", { class: "field", style: { flex: 1 } }, "Altri giorni festivi", extra)),
      h("div", { class: "row", style: { marginTop: "8px" } }, h("button", { class: "btn", onclick: async () => {
        await api.post("api/settings", { patronDay: patron.value.trim(), extraHolidays: extra.value.split(/\s+/).filter(x => /^\d{4}-\d{2}-\d{2}$/.test(x)) }); toast("Festivi salvati"); refresh();
      } }, "Salva festivi"), h("span", { class: "muted small" }, `Festivi ${UI.year}: ` + Object.entries(H).sort().map(([d, n]) => `${fmtShort(d).slice(0, 5)} ${n}`).join(" · "))),
      h("div", { class: "row", style: { marginTop: "14px" } }, h("span", {}, "Continuità delle mattine (stessa persona sullo stesso settore):"), cont, h("span", { class: "muted small" }, "per blocchi di"), contDays, h("span", { class: "muted small" }, "mattine · 0 = alternare")),
      h("div", { class: "row", style: { marginTop: "8px" } }, numSet("minWeeklyHours", "Ore minime a settimana (media)", 0, 60), numSet("activityHours", "Ore di un'attività", 1, 12),
        h("label", { class: "field" }, "La generazione parte da", h("input", { type: "date", value: st.generateFrom || "", onchange: async e => { await api.post("api/settings", { generateFrom: e.target.value }); toast("Salvato"); refresh(); } }))),
      h("div", { class: "row", style: { marginTop: "8px" } }, h("span", {}, "Quanto lasciare libero per il RESPO chi lo fa:"), respo, h("span", { class: "muted small" }, "0 = come gli altri")),
      h("div", { class: "row", style: { marginTop: "8px" } }, h("label", { class: "field", style: { flex: 1 } }, "Nome del reparto (sugli Excel)", ward), h("button", { class: "btn", onclick: async () => { await api.post("api/settings", { wardName: ward.value.trim() }); toast("Salvato"); refresh(); } }, "Salva")),
    ),
    h("div", { class: "card" }, h("h2", {}, "💾 Dati e backup"),
      WEBMODE() ? h("p", { class: "muted" }, "I dati sono quelli dell'archivio condiviso su Pylo Hub: li vedono anche i computer collegati.")
        : h("p", { class: "muted" }, (S.archive && S.archive.enabled ? "Copia locale dell'archivio condiviso, in: " : "Tutto è salvato su questo computer, in: "), h("code", {}, S.dataDir)),
      h("div", { class: "row" },
        h("button", { class: "btn", onclick: async () => saveFile(await api.post("api/backup/export"), "Backup") }, "⬇️ Salva un backup"),
        h("button", { class: "btn", onclick: () => restore.click() }, "⬆️ Ripristina un backup"), restore,
        WEBMODE() ? null : h("button", { class: "btn", onclick: () => api.post("api/open-data") }, "📁 Apri la cartella dei dati"),
        h("button", { class: "btn", onclick: () => startTour() }, "▶ Rivedi il giro guidato"))));
  cont.onchange = async () => { await api.post("api/settings", { reportoContinuity: +cont.value }); toast("Salvato"); };
}

function restTable(st) {
  const rest = JSON.parse(JSON.stringify(st.rest || {}));
  const rows = Object.entries(S.restLabel).map(([k, l]) => {
    const inp = i => h("input", { type: "number", min: 0, max: 3, value: (rest[k] || [0, 0])[i], style: { width: "64px" }, onchange: e => { rest[k] = rest[k] || [0, 0]; rest[k][i] = +e.target.value || 0; } });
    return h("tr", {}, h("td", {}, l), h("td", {}, inp(0)), h("td", {}, inp(1)));
  });
  return h("div", {}, h("table", { class: "plain", style: { maxWidth: "640px" } }, h("thead", {}, h("tr", {}, h("th", {}, "Dopo il turno…"), h("th", {}, "giorni a casa prima"), h("th", {}, "giorni a casa dopo"))), h("tbody", {}, rows)),
    h("div", { class: "row", style: { marginTop: "6px" } }, h("button", { class: "btn", onclick: async () => { await api.post("api/settings", { rest }); toast("Riposi salvati"); refresh(); } }, "Salva riposi"),
      h("span", { class: "muted small" }, "Es. notte del sabato: 2 giorni dopo = domenica e lunedì. Notte della domenica: 1 prima (sabato) e 1 dopo (lunedì).")));
}

// ------------------------------------------------------------------ PYLO MOBILE
const fmtRangeD = (a, b) => a === b ? fmtDate(a) : `${fmtDate(a)} – ${fmtDate(b)}`;
// se arrivano richieste dai telefoni, il pulsante arancione si aggiorna da solo
setInterval(async () => {
  if (!S || !S.mobile || !S.mobile.enabled || document.hidden || $("#modal-root").children.length) return;
  try {
    const M = await api.get("api/mobile");
    if (M.open !== S.mobile.open || (M.lastSync && !S.mobile.lastSync)) { S.mobile = M; route(); }
    else S.mobile = M;
  } catch (e) { /* niente */ }
}, 15000);
function mobileBtns(y, m, yearView) {
  const M = S.mobile || {};
  if (!M.enabled) return [];
  const out = [];
  if (M.open) out.push(h("button", { class: "btn big orange", id: "prospetto-btn", title: "Cambi suggeriti per le richieste dai telefoni: la griglia non cambia finché non li applichi",
    onclick: openProspetto }, "👁 Prospetto suggerito · " + M.open));
  if (!yearView) {
    const ym = `${y}-${pad(m + 1)}`;
    const pub = (M.months || []).includes(ym);
    const nome = `${MONTHS[m].toLowerCase()} ${y}`;
    out.push(h("button", { class: "btn big", title: pub ? "Già sui telefoni: i cambi arrivano da soli" : "Manda i turni del mese ai telefoni dei medici",
      onclick: async () => {
        if (pub) {
          const v = await modal("Turni sui telefoni", h("p", {}, `I turni di ${nome} sono già sui telefoni e si aggiornano da soli quando li cambi.`),
            [{ label: "Ritira dai telefoni", value: "un", cls: "danger" }, { label: "Avvisa di nuovo il reparto", value: "again" }, { label: "Chiudi", value: null }]);
          if (v === "un") { await api.post("api/mobile/unpublish", { month: ym }); toast("Ritirati dai telefoni"); refresh(); }
          if (v === "again") { await api.post("api/mobile/publish", { month: ym }); toast("Annuncio inviato"); }
          return;
        }
        if (!(await confirmBox(`Pubblicare i turni di ${nome}?`, "Ogni medico li vede sul telefono (con il PDF e il calendario) e riceve l'annuncio. Da qui in poi i cambi che fai arrivano da soli sui telefoni.", "📱 Pubblica"))) return;
        await api.post("api/mobile/publish", { month: ym }); toast(`Turni di ${nome} pubblicati sui telefoni`); refresh();
      } }, pub ? "📱 Sui telefoni ✔" : "📱 Pubblica sui telefoni"));
  }
  return out;
}

async function openProspetto() {
  const dec = {};
  const body = h("div", { class: "prosp" });
  let last = null;
  async function draw() {
    const p = last = await api.post("api/prospetto", { decisions: dec });
    const rows = p.items.flatMap(it => (it.decidable && dec[it.id] === "reject") ? [] : it.changes.map(c => h("tr", { class: !c.to && c.slot !== "RESPO" ? "hole" : "" },
      h("td", {}, fmtDate(c.date)), h("td", {}, c.label), h("td", {}, h("s", { class: "muted" }, c.fromName)),
      h("td", {}, c.to ? h("span", { class: "pill orange" }, c.toName) : c.slot === "RESPO" ? "—" : h("span", { class: "pill err" }, "scoperto")),
      h("td", { class: "muted small" }, `${it.surname}, ${it.typeLabel.toLowerCase()}: ${c.why}`))));
    const status = it => it.decidable ? (dec[it.id] === "approve" ? ["Approvata", ""] : dec[it.id] === "reject" ? ["Rifiutata", "err"] : [it.noFit ? "Da concordare" : "Da decidere", "warn"])
      : it.type === "malattia" ? ["Malattia", "err"] : it.type === "l104" ? ["Legge 104", "err"] : ["Approvata dal telefono", ""];
    const cards = p.items.map(it => {
      const [sl, sc] = status(it);
      const pick = v => async () => { dec[it.id] = dec[it.id] === v ? undefined : v; await draw(); };
      return h("div", { class: "prosp-req" + (it.noFit ? " flag" : "") + (it.type === "malattia" ? " sick" : "") },
        h("div", { class: "row" }, h("b", {}, `${it.surname} · ${it.typeLabel}` + (it.kind ? ` (${it.kind.replace("_", " ")})` : "")), h("span", { class: "spacer" }), h("span", { class: "pill " + sc }, sl)),
        h("div", { class: "small muted" }, fmtRangeD(it.from, it.to) + (it.note ? ` · «${it.note}»` : "")),
        h("div", { class: "small" }, it.text),
        it.type === "malattia" ? h("div", { class: "small muted" }, "Non si rifiuta. Pylo propone solo chi ha detto sì sul telefono: se manca qualcuno, chiedi al reparto dall'app o sistema a mano.") : null,
        it.type === "l104" ? h("div", { class: "small muted" }, "Permesso Legge 104: non si rifiuta. Esenta dai turni di quei giorni, notte inclusa; Pylo propone i sostituti con le regole di sempre.") : null,
        it.noFit && it.decidable ? h("div", { class: "small", style: { color: "#9a4a00" } }, `Nessuna soluzione con le regole: parlane con ${it.surname} prima di decidere.`) : null,
        it.decidable ? h("div", { class: "row" },
          h("button", { class: "btn" + (dec[it.id] === "approve" ? " primary" : ""), onclick: pick("approve") }, it.noFit ? "Approva comunque" : "Approva"),
          h("button", { class: "btn danger" + (dec[it.id] === "reject" ? " on" : ""), onclick: pick("reject") }, "Rifiuta")) : null);
    });
    body.replaceChildren(
      h("div", { class: "prosp-banner" }, h("div", {}, h("b", {}, "Prospetto temporaneo: la griglia definitiva non è ancora cambiata"),
        h("div", { class: "small" }, "Pylo suggerisce i cambi per le richieste arrivate dai telefoni, con le regole di sempre (riposi, esenzioni, turni bloccati). Diventano definitivi solo con «Applica alla griglia»; puoi anche chiudere e sistemare a mano.")),
        h("b", { class: "small", style: { whiteSpace: "nowrap" } }, `${p.changes} cambi` + (p.holes ? ` · ${p.holes} scoperti` : ""))),
      h("div", { class: "prosp-grid" },
        h("div", { class: "prosp-table" }, rows.length ? h("table", { class: "plain" }, h("thead", {}, h("tr", {}, ["Giorno", "Turno", "Ora", "Suggerito", "Perché"].map(x => h("th", {}, x)))), h("tbody", {}, rows))
          : h("p", { class: "muted" }, "Nessun turno della griglia da cambiare.")),
        h("div", { class: "prosp-side" }, cards)));
  }
  await busy("Preparo il prospetto…", draw);
  const v = await modal("Prospetto suggerito", body, [{ label: "Chiudi il prospetto", value: null }, { label: "✔ Applica alla griglia e avvisa i medici", value: "apply", cls: "primary" }], { width: "min(1240px, 100%)", icon: "👁" });
  if (v !== "apply") return;
  const undecided = last.items.filter(i => i.decidable && !dec[i.id]).length;
  if (undecided && !(await confirmBox("Alcune richieste non sono decise", `${undecided} richieste senza Approva/Rifiuta restano in attesa: applico solo le altre.`, "Applica"))) return;
  const r = await busy("Applico i cambi…", () => api.post("api/prospetto/apply", { decisions: dec }));
  toast(`Fatto: ${r.applied} richieste sistemate. I telefoni si aggiornano tra pochi secondi.`);
  refresh();
}

// ------------------------------------------------------------------ ARCHIVIO CONDIVISO (sul Hub)
function archiveCard() {
  const A = S.archive || {};
  const card = h("div", { class: "card" }, h("h2", {}, "☁️ Archivio condiviso"),
    h("p", {}, "Medici, turni, storico, griglie, assenze e desiderata stanno su Pylo Hub (il server) e ogni computer con Pylo vede gli stessi dati. ",
      h("span", { class: "muted small" }, "Restano solo su questo computer: la conversazione con Pylo, gli allegati, «Annulla», e le chiavi API.")));
  if (!A.hubConfigured) {
    card.append(h("p", { class: "muted" }, "Serve prima il server: in «📱 Pylo Mobile» → «Server per usarlo fuori casa» scrivi indirizzo e chiave di Pylo Hub."));
    return card;
  }
  if (A.enabled) {
    card.append(
      h("p", {}, h("span", { class: "pill" + (A.error ? " err" : A.pending ? " warn" : "") },
        A.error ? A.error : A.pending ? "Modifiche da mandare al server…" : "Sincronizzato"), " ",
        h("span", { class: "muted small" }, `versione ${A.rev}` + (A.lastSync ? " · ultimo controllo " + A.lastSync.replace("T", " alle ") : ""))),
      A.notice ? h("p", {}, h("span", { class: "pill warn" }, A.notice)) : null,
      h("div", { class: "row" },
        h("button", { class: "btn", onclick: async () => { try { await busy("Sincronizzo…", () => api.post("api/archive/sync")); toast("Sincronizzato"); } finally { refresh(); } } }, "⟳ Sincronizza ora"),
        h("button", { class: "btn", onclick: async () => {
          if (!(await confirmBox("Staccare questo computer?", "Da qui in poi i dati restano solo su questo computer; quelli sul server non vengono toccati.", "Stacca"))) return;
          await api.post("api/archive/connect", { mode: "off" }); refresh();
        } }, "Stacca questo computer")));
    return card;
  }
  card.append(h("div", { class: "row" }, h("button", { class: "btn primary", onclick: connectArchive }, "Collega questo computer all'archivio condiviso")));
  return card;
}
async function connectArchive() {
  const I = await busy("Guardo cosa c'è sul server…", () => api.get("api/archive/info"));
  const when = I.savedAt ? I.savedAt.replace("T", " alle ") : "";
  if (!I.rev) {
    if (!(await confirmBox("Il server è vuoto", "Carico sul server i dati di questo computer: da lì li vedranno tutti gli altri computer collegati.", "Carica i miei dati"))) return;
    await busy("Carico…", () => api.post("api/archive/connect", { mode: "local" }));
    toast("Archivio condiviso attivo"); return refresh();
  }
  const mode = await modal("Sul server c'è già un archivio", h("div", {},
    h("p", {}, `Salvato da ${I.by || "un altro computer"} il ${when} (versione ${I.rev}).`),
    h("p", {}, h("b", {}, "Usa i dati del server"), " (di solito è la scelta giusta): i dati di questo computer vengono sostituiti; prima ne faccio una copia nella cartella dei dati."),
    h("p", {}, h("b", {}, "Metti sul server i dati di questo computer"), ": sostituisce l'archivio del server (le sue versioni precedenti restano nelle copie di sicurezza sul server).")),
    [{ label: "Annulla", value: null }, { label: "Metti i miei sul server", value: "local", cls: "danger" }, { label: "Usa i dati del server", value: "server", cls: "primary" }]);
  if (!mode) return;
  if (mode === "local" && !(await confirmBox("Sostituire l'archivio del server?", "Gli altri computer collegati riceveranno i dati di questo computer.", "Sostituisci", "danger"))) return;
  await busy("Un attimo…", () => api.post("api/archive/connect", { mode }));
  toast("Archivio condiviso attivo"); refresh();
}

// primo avvio su un computer nuovo: collegamento a Pylo Hub con la sola chiave, poi i dati del server
async function hubSetup() {
  const M = S.mobile || {};
  if (M.hubSetup !== "da-fare" || !M.builtinHub) return;
  let err = "";
  for (;;) {
    const inp = h("input", { type: "password", autocomplete: "off", style: { width: "100%" } });
    const v = await modal("Collega Pylo a Pylo Hub", h("div", {},
      M.hasData
        ? h("p", {}, "Questo computer non è ancora collegato a Pylo Hub: i turni fatti qui non li vede nessun altro. Scrivi la chiave di Pylo Hub (quella del server): scarico turni, medici e storico dal server. ",
            h("b", {}, "I dati di questo computer vengono sostituiti da quelli del server"), " (ne tengo una copia nella cartella dei dati): i mesi pubblicati solo qui vanno ripubblicati dopo.")
        : h("p", {}, "Su questo computer Pylo non ha ancora i dati. Scrivi la chiave di Pylo Hub (quella del server): scarico turni, medici e storico dal server e i telefoni restano collegati."),
      h("label", { class: "field" }, "Chiave di Pylo Hub", inp),
      err ? h("p", {}, h("span", { class: "pill err" }, err)) : null),
      [{ label: "Usa solo su questo computer", value: "skip" }, { label: "Collega", value: "ok", cls: "primary" }], { icon: "☁️" });
    if (v === "skip") {
      if (!(await confirmBox("Usare Pylo senza server?", "I dati resteranno solo su questo computer e i telefoni non vedranno niente di quello che fai qui. Potrai collegarlo più tardi da Impostazioni.", "Sì, solo qui"))) continue;
      await api.post("api/hub/setup", { skip: true });
      return refresh();
    }
    if (v !== "ok") return;                      // chiusa: la richiesta torna al prossimo avvio
    try {
      const r = await busy("Scarico i dati dal server…", () => api.post("api/hub/setup", { key: inp.value }));
      if (r.empty) {
        await modal("Sul server non c'è ancora l'archivio", h("p", {}, "La chiave è giusta, ma l'archivio dei turni non è ancora stato caricato. Sul computer dove Pylo ha già i dati: Impostazioni → «☁️ Archivio condiviso» → «Collega questo computer». Poi riapri Pylo qui. Intanto da questo computer non mando niente al server."));
        return refresh();
      }
      toast("Collegato: dati scaricati dal server");
      return refresh();
    } catch (e) {
      err = (e && e.message) || String(e);
    }
  }
}

// Pylo sul server (iPad): stato dell'archivio condiviso e uscita
function webCard() {
  const A = S.archive || {};
  return h("div", { class: "card" }, h("h2", {}, "☁️ Pylo sul server"),
    h("p", {}, "Questo è Pylo che gira sul server di casa: lavora sull'archivio condiviso, quindi quello che fai qui lo trovi anche su Pylo nel computer, e viceversa. ",
      h("span", { class: "muted small" }, "Da qui non ci sono la chat con Pylo e le impostazioni dei telefoni: quelle restano sul computer.")),
    h("p", {}, h("span", { class: "pill" + (A.error ? " err" : A.pending || !A.enabled ? " warn" : "") },
      A.error ? A.error : !A.enabled ? "Collegamento all'archivio in corso…" : A.pending ? "Modifiche da mandare al server…" : "Sincronizzato"), " ",
      A.enabled ? h("span", { class: "muted small" }, `versione ${A.rev}` + (A.lastSync ? " · ultimo controllo " + A.lastSync.replace("T", " alle ") : "")) : null),
    A.notice ? h("p", {}, h("span", { class: "pill warn" }, A.notice)) : null,
    h("div", { class: "row" },
      A.enabled ? h("button", { class: "btn", onclick: async () => { try { await busy("Sincronizzo…", () => api.post("api/archive/sync")); toast("Sincronizzato"); } finally { refresh(); } } }, "⟳ Sincronizza ora") : null,
      h("button", { class: "btn", onclick: async () => {
        if (!(await confirmBox("Uscire?", "Per rientrare servirà di nuovo la password.", "Esci"))) return;
        await api.post("api/web/logout"); location.reload();
      } }, "🚪 Esci")));
}
function mobileCard() {
  const M = S.mobile || {};
  const set = async patch => { try { await busy("Un attimo…", () => api.post("api/mobile/settings", patch)); } finally { refresh(); } };
  const card = h("div", { class: "card" }, h("h2", {}, M.enabled && !M.local ? "📱 Pylo Mobile" : "📱 Pylo Mobile (prova in rete locale)"),
    h("label", { class: "switch" }, h("input", { type: "checkbox", checked: !!M.enabled, onchange: e => set({ enabled: e.target.checked }) }),
      h("span", {}, "Attiva la web app per i telefoni dei medici", h("div", { class: "muted small" }, "Turni, calendario, PDF, annunci e richieste (ferie, malattia, Legge 104, desiderata, corsi) sul telefono di ognuno."))));
  if (!M.enabled) return card;
  const resp = h("select", { onchange: e => set({ responsabile: e.target.value }) }, S.doctors.filter(d => d.active).map(d => h("option", { value: d.id, selected: d.id === M.responsabile }, d.name)));
  const invite = async d => {
    const r = await busy("Preparo il codice…", () => api.post("api/mobile/invite", { doc: d.id }));
    const box = h("div", { class: "qr", html: (() => { const q = qrcode(0, "M"); q.addData(r.url); q.make(); return q.createSvgTag({ cellSize: 6, margin: 2, scalable: true }); })() });
    await modal(`Collega il telefono di ${d.name}`, h("div", { class: "row", style: { alignItems: "flex-start", gap: "24px", flexWrap: "wrap" } }, box,
      h("div", { style: { flex: "1 1 280px" } },
        h("ol", { style: { paddingLeft: "18px", margin: 0, lineHeight: 1.7 } },
          M.local ? h("li", {}, "Il telefono deve essere sulla stessa rete Wi-Fi di questo computer.") : h("li", {}, "Va bene qualsiasi connessione: Wi-Fi o rete del telefono (4G/5G)."),
          h("li", {}, "Inquadra il QR con la fotocamera e apri il link, oppure apri ", h("b", {}, r.base), " e scrivi il codice:"),
          h("li", { style: { listStyle: "none", fontSize: "28px", fontWeight: 700, letterSpacing: ".2em", margin: "6px 0" } }, r.code),
          h("li", {}, "Su iPhone, in Safari: Condividi → «Aggiungi alla schermata Home»."),
        ),
        h("p", { class: "muted small" }, "Il codice vale 7 giorni e si usa una volta sola."))), [{ label: "Fatto" }], { width: "min(720px, 100%)" });
    refresh();
  };
  card.append(
    M.local
      ? h("p", {}, "I telefoni si collegano a ", h("b", {}, M.url), ". Così funziona solo con il telefono sulla stessa rete Wi-Fi di questo computer, e il computer acceso con Pylo aperto. La prima volta Windows può chiedere il permesso: rispondi «Consenti» per le reti private.")
      : h("p", {}, "I telefoni si collegano a ", h("b", {}, M.url), " (Pylo Hub sul server): funziona anche fuori casa, con la rete del telefono, e anche a computer spento. Le modifiche fatte qui arrivano ai telefoni quando Pylo è aperto."),
    hubBox(M, set),
    M.error ? h("p", {}, h("span", { class: "pill err" }, M.error)) : h("p", { class: "muted small" }, M.lastSync ? "Ultima sincronizzazione: " + M.lastSync.replace("T", " alle ") : "Sincronizzazione in corso…"),
    h("div", { class: "row" }, h("label", { class: "field" }, "Responsabile (approva le richieste e scrive gli annunci)", resp),
      h("button", { class: "btn", onclick: async () => { try { await busy("Sincronizzo…", () => api.post("api/mobile/sync")); toast("Sincronizzato"); } finally { refresh(); } } }, "⟳ Sincronizza ora")),
    h("h3", { style: { marginTop: "14px" } }, "Telefoni dei medici"),
    h("div", {}, S.doctors.filter(d => d.active).map(d => {
      const n = (M.linked || {})[d.id] || 0;
      return h("div", { class: "list-item" }, chip(d.id), h("span", { style: { flex: 1 } }, d.name),
        h("span", { class: "pill" + (n ? "" : " warn") }, n ? `${n} telefono${n > 1 ? "i" : ""} collegat${n > 1 ? "i" : "o"}` : "nessun telefono"),
        h("button", { class: "btn", onclick: () => invite(d) }, "📲 Collega un telefono"),
        n ? h("button", { class: "btn danger", onclick: async () => {
          if (!(await confirmBox(`Scollegare ${d.name}?`, "I suoi telefoni non vedranno più i turni finché non li ricolleghi con un nuovo codice.", "Scollega", "danger"))) return;
          await api.post("api/mobile/revoke", { doc: d.id }); toast("Scollegato"); refresh();
        } }, "Scollega") : null);
    })),
    h("p", { class: "muted small", style: { marginTop: "10px" } }, "Mesi sui telefoni: " + ((M.months || []).length ? M.months.map(x => MONTHS[+x.slice(5) - 1].toLowerCase() + " " + x.slice(0, 4)).join(", ") : "nessuno — pubblicali dalla pagina Turni con «📱 Pubblica sui telefoni».")));
  return card;
}

function hubBox(M, set) {
  const url = h("input", { type: "text", placeholder: "https://pylo.esempio.it", value: M.hubUrl || "", style: { width: "100%" } });
  const key = h("input", { type: "password", placeholder: M.local ? "chiave di Pylo Hub" : "lascia vuoto per non cambiarla", autocomplete: "off", style: { width: "100%" } });
  const save = async () => {
    const u = url.value.trim();
    if (u && !M.hubUrl && !key.value.trim()) { toast("Scrivi anche la chiave di Pylo Hub"); return; }
    if (M.hubUrl && u !== M.hubUrl && !(await confirmBox("Cambiare server?", "I telefoni già collegati andranno ricollegati con un nuovo codice.", "Cambia"))) return;
    await set({ hubUrl: u, adminKey: key.value.trim() });
  };
  return h("details", { open: !M.local && !!M.error, style: { margin: "8px 0" } },
    h("summary", {}, M.local ? "Server per usarlo fuori casa (NAS, server)…" : "Server: " + M.hubUrl),
    h("p", { class: "muted small" }, "Con Pylo Hub su un server raggiungibile da Internet i telefoni si sincronizzano anche con la rete mobile. Lascia vuoto l'indirizzo per tornare alla rete di casa."),
    h("div", { class: "row" }, h("label", { class: "field", style: { flex: "2 1 260px" } }, "Indirizzo di Pylo Hub", url),
      h("label", { class: "field", style: { flex: "1 1 200px" } }, "Chiave", key),
      h("button", { class: "btn", onclick: save }, "Salva")));
}

// ------------------------------------------------------------------ PYLO (chat)
let PYLO_SVG = "";
const pendingFiles = [];
async function initPylo() {
  if (WEBMODE()) { $("#pylo-fab").hidden = true; $("#side-chat").hidden = true; return; }   // dal server niente chat
  PYLO_SVG = await (await fetch("pylo.svg")).text();
  $$(".pylo-holder").forEach(el => (el.innerHTML = PYLO_SVG));
  $("#pylo-fab").onclick = () => openChat();
  $("#side-chat").onclick = () => openChat();
  $("#chat-close").onclick = () => { $("#chat").hidden = true; $("#pylo-fab").hidden = false; };
  $("#chat-new").onclick = async () => { if (await confirmBox("Nuova conversazione?", "Pylo dimentica questa conversazione (le modifiche ai turni restano).", "Nuova")) { await api.post("api/chat/reset"); drawChat(); } };
  $("#chat-file").onchange = e => { pendingFiles.push(...e.target.files); e.target.value = ""; drawFiles(); };
  const ta = $("#chat-input");
  ta.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#chat-form").requestSubmit(); } });
  $("#chat-form").onsubmit = e => { e.preventDefault(); sendChat(); };
  const chatEl = $("#chat");
  chatEl.ondragover = e => e.preventDefault();
  chatEl.ondrop = e => { e.preventDefault(); pendingFiles.push(...e.dataTransfer.files); drawFiles(); };
}
function drawFiles() {
  $("#chat-files").replaceChildren(...pendingFiles.map((f, i) => h("span", { class: "file-chip" }, "📎 " + f.name, h("button", { type: "button", onclick: () => { pendingFiles.splice(i, 1); drawFiles(); } }, "✕"))));
}
async function openChat(prefill) {
  $("#chat").hidden = false; $("#pylo-fab").hidden = true;
  await drawChat();
  if (prefill) { const ta = $("#chat-input"); ta.value = prefill; ta.focus(); ta.setSelectionRange(prefill.length, prefill.length); }
  else $("#chat-input").focus();
}
const TOOL_LABEL = { leggi_turni: "📖 ha letto i turni", disponibilita: "🔎 ha controllato le disponibilità", assegna_turno: "✏️ ha cambiato un turno", scambia_turni: "🔁 ha scambiato due turni",
  aggiungi_desiderata: "📝 ha registrato un desiderata", aggiungi_assenza: "🏖️ ha registrato un'assenza", elenca_desiderata_assenze: "📋 ha letto i desiderata", rimuovi_voce: "🗑️ ha tolto una voce",
  profili_medici: "👩‍⚕️ ha letto i profili", modifica_profilo: "🛡️ ha cambiato un profilo", aggiungi_medico: "👩‍⚕️ ha aggiunto un medico", genera_turni: "✨ ha generato i turni", controlla_regole: "✅ ha controllato le regole",
  statistiche: "📊 ha letto le statistiche", leggi_allegato: "📎 ha letto l'allegato", importa_storico_file: "📂 ha importato lo storico", importa_righe: "📂 ha importato dei turni", elenco_attivita: "📋 ha letto le attività", crea_attivita: "📋 ha aggiornato l'elenco delle attività", aggiungi_extra: "⊕ ha registrato un turno extra", segna_attivita: "📋 ha assegnato un'attività", chi_e_in_piu: "🔎 ha controllato chi è in più", leggi_griglia: "🛡️ ha letto la griglia guardie", imposta_griglia: "🛡️ ha salvato la griglia guardie" };
function msgEl(m) {
  const acts = (m.actions || []).filter(a => !["leggi_turni", "disponibilita", "controlla_regole", "profili_medici", "elenca_desiderata_assenze", "leggi_allegato", "statistiche"].includes(a.tool) || !a.ok);
  return h("div", { class: `msg ${m.role}` + (m.error ? " error" : "") }, m.text || (m.attachments && m.attachments.length ? "" : "…"),
    (m.attachments || []).map(a => h("span", { class: "att" }, "📎 " + a)),
    acts.length ? h("div", { class: "actions" }, acts.map(a => h("span", {}, (a.ok ? "" : "⚠️ ") + (TOOL_LABEL[a.tool] || a.tool)))) : null);
}
async function drawChat() {
  const msgs = await api.get("api/chat");
  const body = $("#chat-body");
  const sugg = ["Chi è di notte questo fine settimana?", "Filippa vorrebbe libero il 24 dicembre", "Ti allego la griglia guardie di gennaio", "Andrea è in ferie dal 3 al 10 agosto", "Come sono distribuite le notti quest'anno?"];
  body.replaceChildren(
    h("div", { class: "msg assistant" }, "Ciao! Sono Pylo 🦠 — ti aiuto con i turni.\n\nPuoi chiedermi di cambiare o scambiare un turno, segnare ferie e desiderata, controllare le regole, o allegarmi un file (Excel, PDF, una foto del foglio turni) con il 📎.",
      (engineName() === "claude" && !S.settings.hasApiKey) || (engineName() === "openai" && !S.settings.hasOpenaiKey)
        ? h("div", { class: "actions" }, "⚠️ Per usare " + (engineName() === "openai" ? "OpenAI" : "Claude") + " va inserita la chiave in ", h("a", { href: "#/impostazioni" }, "⚙️ Impostazioni"), ".")
        : h("div", { class: "actions" }, "Motore: ", engineLabel(), " · ", h("a", { href: "#/impostazioni" }, "cambia"))),
    msgs.length ? null : h("div", { class: "suggest" }, sugg.map(s => h("button", { type: "button", onclick: () => { $("#chat-input").value = s; $("#chat-input").focus(); } }, s))),
    msgs.map(msgEl));
  body.scrollTop = body.scrollHeight;
}
function engineName() {
  const e = S.settings.engine || "auto";
  if (e === "openai" || e === "claude") return e;
  return S.settings.hasApiKey && !S.settings.hasOpenaiKey ? "claude" : "openai";
}
function engineLabel() {
  return { openai: "OpenAI (ChatGPT)", claude: "Claude (Anthropic)" }[engineName()];
}
async function sendChat() {
  const ta = $("#chat-input");
  const text = ta.value.trim();
  if (!text && !pendingFiles.length) return;
  const files = pendingFiles.splice(0);
  drawFiles();
  ta.value = "";
  const body = $("#chat-body");
  body.querySelector(".suggest")?.remove();
  body.append(msgEl({ role: "user", text, attachments: files.map(f => f.name) }));
  const typing = h("div", { class: "typing" }, h("span", { class: "pylo-holder small", html: PYLO_SVG.replace('class="pylo"', 'class="pylo thinking"') }), "Pylo sta pensando…");
  body.append(typing); body.scrollTop = body.scrollHeight;
  $("#chat-send").disabled = true;
  try {
    const attachments = [];
    for (const f of files) attachments.push({ name: f.name, b64: await fileB64(f) });
    const r = await api.post("api/chat", { text, attachments });
    if (r.error && !r.reply) toast(r.error, true);
    if (r.changed) { await load(); await route(); toast("Pylo ha aggiornato i dati ✔"); }
  } catch (e) { toast(e.message, true); }
  finally { $("#chat-send").disabled = false; await drawChat(); }
}

// ------------------------------------------------------------------ GUIDA
const GUIDE = {
  "Primi passi": [
    ["Inserisci la griglia guardie", "Ogni mese, in 🛡️ Griglia guardie, segna le notti che il gruppo guardie ha dato al reparto (Punto 1, Punto 3) e i pomeriggi coperti da Medicina A (MeA): controllali sempre prima di generare. Oppure allega il file a Pylo e lascia fare a lui."],
    ["Premi ✨ Genera turni", "Nella pagina 📅 Turni scegli il mese e premi Genera: RESPO, Settore 1, Settore 2, Pomeriggio (o pomeriggio prefestivo), festivi e notti vengono riempiti rispettando riposi, esenzioni, ferie, desiderata e la rotazione."],
    ["Controlla il riquadro in alto", "Verde ✅: tutto a posto. Rosso: c'è qualcosa da sistemare (es. un turno scoperto per ferie). Clicca sulla riga per andare a quel giorno."],
    ["Correggi a mano", "Clicca su una casella: chi non può è segnato con ⛔ e il motivo. Puoi anche mettere un collaboratore esterno o un altro reparto (es. MeA). Le scelte fatte a mano restano bloccate 🔒 se rigeneri."],
    ["Apri in Excel", "«📊 Apri in Excel» crea il file dell'anno (foglio annuale con le colonne del reparto, un foglio per mese, riepilogo) in Documenti → Turni Medicina D."],
  ],
  "Regole e riposi": [
    ["Feriali", "Lunedì-venerdì: RESPO (solo il responsabile, quando avanza), Settore 1, Settore 2, Pomeriggio."],
    ["Prefestivi", "Sabato o vigilia di festa: Settore 1, Settore 2 e il Pomeriggio prefestivo (una persona, contato a parte nella rotazione)."],
    ["Festivi", "Domenica e festività: Festivo giorno 12 h. Con «½» nella griglia diventa Festivo mattina + Festivo pomeriggio (per chi non fa 12 ore)."],
    ["Ore settimanali", "Ogni medico deve fare almeno 38 ore a settimana di media: il riquadro dei problemi avvisa chi è sotto e le statistiche mostrano la media mese per mese."],
    ["Continuità", "Al mattino la stessa persona resta sullo stesso settore per blocchi di circa 3 mattine (regolabile in Impostazioni)."],
    ["Riposi dopo le notti", "Notte feriale: a casa il giorno dopo. Notte del sabato (prefestiva): a casa domenica e lunedì. Notte della domenica o di un festivo: a casa il giorno prima e il giorno dopo. Si cambiano in ⚙️ Impostazioni."],
    ["Regole personali", "In 👩‍⚕️ Medici: esenzioni, turni esclusi per giorno della settimana (es. Cenni: ambulatorio il martedì), niente notti o niente 12 ore (es. Ansaloni), limiti al mese."],
  ],
  "Turni": [
    ["Tre modi di vedere", "«Mese, per giorno»: come il foglio del reparto. «Mese, per medico»: codici RE, S1, S2, P, PP, N, NS, FG, FM, FP, r (a casa per riposo), FE (ferie). «Anno intero»: tutti i giorni."],
    ["Colonna Notte", "Mostra le notti del reparto con il punto (P1, P3, Spoke). «guardie» = quella notte non tocca al reparto. Cliccando puoi aggiungere o togliere una notte dalla griglia."],
    ["In più", "La colonna gialla «In più» mostra chi avanza quel giorno (libero, non a riposo, non assente). Cliccando sul nome gli assegni un'attività della mattina (8-14, es. consulenza) per arrivare alle 38 ore settimanali di media."],
    ["Attività", "Le attività della mattina (consulenze, ambulatorio, day service…) si aggiungono, rinominano ed eliminano in ⚙️ Impostazioni → Attività. Si assegnano dalla colonna «In più» o cliccando su una casella nella vista «per medico»."],
    ["Orari", "Mattina (RESPO e settori) 8-14, pomeriggio 14-20, notte 20-8, festivo 8-20 (oppure 8-14 / 14-20 per chi non fa 12 ore)."],
    ["Turni in altri ospedali", "Nella colonna Notte, «⊕» indica un turno in un altro ospedale (es. Vitale a Vergato): notte 20-8 o giorno 8-20 (12 h), oppure mattina 8-14 (6 h), con l'etichetta «Esterna» (istituzionale: conta nelle ore di servizio) o «Similalp» (a gettone: solo registrata). Si aggiunge cliccando sulla colonna Notte; cliccando su «⊕» lo si modifica (anche il medico). Chi fa questi turni si sceglie nel profilo del medico («Fa turni in altri ospedali»); in Medici e statistiche c'è il riepilogo per ospedale."],
    ["A casa e assenti", "Chi è a casa per riposo e chi è assente, giorno per giorno."],
    ["↶ Annulla", "Annulla l'ultima modifica (anche una generazione, un'importazione o una modifica fatta da Pylo)."],
  ],
  "Pylo e i cambi": [
    ["Apri Pylo", "Il batterio verde in basso a destra 🦠 è Pylo, l'assistente. Scrivigli come a un collega: «Lorenzo non può fare la notte del 12, chi lo sostituisce?»."],
    ["Cosa sa fare", "Leggere e cambiare i turni, scambiarli, segnare ferie e desiderata, leggere e salvare la griglia guardie, controllare le regole, dare le statistiche, cambiare le regole di un medico."],
    ["Allegare file", "Con la graffetta 📎: la griglia guardie (PDF, Excel o foto), il foglio turni, documenti. Es.: «questa è la griglia di gennaio, segna le notti di Medicina D»."],
    ["OpenAI o Claude", "Pylo usa OpenAI (ChatGPT) oppure Claude, via Internet con una chiave: leggono anche foto e PDF. Si sceglie in ⚙️ Impostazioni → Assistente."],
  ],
  "Medici e rotazione": [
    ["Statistiche", "In 👩‍⚕️ Medici: per il mese scelto, il precedente e il successivo, notti feriali, notti festive/prefestive, festivi, super festivi, pomeriggi, settori, RESPO, sabati, riposi e assenze; poi l'anno con il grafico e il confronto con i colleghi."],
    ["Rotazione (RULLO)", "La tabella «Rotazione» mostra per ogni categoria l'ultima volta di ciascuno e a chi tocca: la generazione automatica segue questo ordine."],
    ["Profilo", "In fondo alla pagina: esenzioni, regole, settimana tipo (turni esclusi per giorno), impegni fissi, limiti, note. «💾 Salva profilo»."],
    ["Modificare o eliminare un medico", "In alto, accanto a «＋ Aggiungi medico», il pulsante «✏️ Modifica / elimina medici» apre l'elenco di tutti: si cambiano nome, colore e «In servizio», si elimina chi non c'è più, poi «💾 Salva». I turni già scritti restano con le sue iniziali. Per un'assenza lunga meglio togliere «In servizio» che eliminare."],
  ],
  "Storico Excel": [
    ["Carica il foglio del reparto", "In 📂 Storico trascina l'Excel dei turni così com'è: legge turni, notti del reparto, assenze, corsi e la scheda RULLO."],
    ["Dove finiscono", "In automatico i mesi passati vanno nello storico (statistiche e rotazione) e quelli da questo mese in poi diventano i turni attuali, bloccati 🔒."],
    ["Esterni e altri reparti", "I codici degli altri reparti (A1, C8, «B2 EX D3»…) sono ignorati; i nomi che non sono medici del reparto vengono segnati come collaboratori esterni."],
  ],
};
async function openGuide(tab = "Primi passi") {
  const body = h("div", {});
  const draw = t => body.replaceChildren(
    h("div", { class: "guide-tabs" }, Object.keys(GUIDE).map(k => h("button", { class: "btn" + (k === t ? " primary" : ""), onclick: () => draw(k) }, k))),
    GUIDE[t].map(([a, b], i) => h("div", { class: "guide-step" }, h("span", { class: "n" }, i + 1), h("div", {}, h("b", {}, a), h("p", {}, b)))),
    h("p", { class: "muted small" }, "Suggerimento: premi ", h("kbd", {}, "F1"), " in qualsiasi momento per riaprire questa guida."));
  draw(tab);
  const v = await modal("Guida all'uso", body, [{ label: "▶ Fammi fare il giro guidato", value: "tour", cls: "primary" }, { label: "Chiudi", value: null }], { icon: "❓" });
  if (!S.settings.guideSeen) api.post("api/settings", { guideSeen: true }).then(load);
  if (v === "tour") startTour();
}
const TOUR = [
  { sel: "#sidebar nav", page: "turni", t: "Il menu", p: "Da qui passi tra le pagine: Turni, Griglia guardie, Medici e statistiche, Desiderata e assenze, Storico Excel e Impostazioni." },
  { sel: '[data-nav="griglia"]', page: "turni", t: "La griglia guardie", p: "Ogni mese, prima di tutto, si segnano qui le notti che il gruppo guardie ha dato al reparto." },
  { sel: "#month-nav", page: "turni", t: "Il mese", p: "Con le frecce scegli il mese da vedere o da preparare." },
  { sel: "#view-seg", page: "turni", t: "Come vederlo", p: "Per giorno (come il foglio Excel), per medico, oppure tutto l'anno." },
  { sel: "#gen-btn", page: "turni", t: "Genera i turni", p: "Un clic e il mese viene riempito rispettando tutte le regole. I turni che hai sistemato a mano (🔒) non vengono toccati. I mesi fino a dicembre 2026 vengono dal foglio del reparto." },
  { sel: "td.inpiu", page: "turni", t: "Chi è in più", p: "In giallo chi avanza quel giorno: clicca sul nome per assegnargli un'attività e arrivare alle 38 ore settimanali." },
  { sel: "#issues", page: "turni", t: "Il controllo delle regole", p: "Verde: tutto a posto. Rosso: c'è qualcosa da sistemare. Clicca sulle righe per andare al giorno." },
  { sel: "#sheet", page: "turni", t: "La tabella", p: "Clicca su una casella per cambiare il medico. Chi non può fare quel turno è segnato con ⛔ e il motivo." },
  { sel: "#undo-btn", page: "turni", t: "Annulla", p: "Hai sbagliato? «Annulla» torna indietro di un passo." },
  { sel: "#export-btn", page: "turni", t: "Excel", p: "Crea il file Excel dell'anno, pronto da stampare o inviare ai colleghi." },
  { sel: "#pylo-fab", page: "turni", t: "Pylo, l'assistente", p: "Scrivigli i cambi di turno e i desiderata come a un collega. Puoi anche allegargli file con la graffetta 📎." },
  { sel: "#help-btn", page: "turni", t: "La guida", p: "Qui (o con il tasto F1) ritrovi sempre la guida e questo giro. Buon lavoro!" },
];
async function startTour() {
  closePop();
  let i = 0;
  const root = $("#tour-root");
  const end = () => { root.replaceChildren(); document.removeEventListener("keydown", key); };
  const key = e => { if (e.key === "Escape") end(); if (e.key === "ArrowRight") show(i + 1); if (e.key === "ArrowLeft") show(i - 1); };
  document.addEventListener("keydown", key);
  async function show(n) {
    if (n < 0) return; if (n >= TOUR.length) return end();
    i = n; const s = TOUR[i];
    if (current() !== s.page) { location.hash = "#/" + s.page; await new Promise(r => setTimeout(r, 350)); }
    const el = $(s.sel);
    if (!el) return show(i + 1);
    el.scrollIntoView({ block: "nearest" });
    const r = el.getBoundingClientRect();
    const m = h("div", { class: "tour-mask", style: { left: r.left - 6 + "px", top: r.top - 6 + "px", width: Math.min(r.width, innerWidth) + 12 + "px", height: Math.min(r.height, innerHeight - 20) + 12 + "px" } });
    const box = h("div", { class: "tour-box" }, h("div", { class: "muted tiny" }, `${i + 1} di ${TOUR.length}`), h("h4", {}, s.t), h("p", {}, s.p),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: end }, "Esci"), h("div", { class: "row" },
        i ? h("button", { class: "btn", onclick: () => show(i - 1) }, "◀ Indietro") : null,
        h("button", { class: "btn primary", onclick: () => show(i + 1) }, i === TOUR.length - 1 ? "Fine ✓" : "Avanti ▶"))));
    root.replaceChildren(m, box);
    const bw = 360, bh = box.offsetHeight;
    let left = r.right + 18, top = r.top;
    if (left + bw > innerWidth - 10) { left = Math.max(10, Math.min(r.left, innerWidth - bw - 10)); top = r.bottom + 18; }
    if (top + bh > innerHeight - 10) top = Math.max(10, r.top - bh - 18);
    if (r.height > innerHeight * .6) { top = 30; left = innerWidth - bw - 30; }
    box.style.left = left + "px"; box.style.top = top + "px";
  }
  show(0);
}

// ------------------------------------------------------------------ avvio
document.addEventListener("keydown", e => { if (e.key === "F1") { e.preventDefault(); openGuide(); } });
$("#help-btn").onclick = () => openGuide();
// archivio condiviso: se un altro computer ha cambiato i dati, la pagina si ricarica (non mentre è aperta una finestra)
const ping = async () => {
  try {
    const r = await (await fetch("api/ping")).json();
    if (S && r.dataRev !== undefined && S.dataRev !== undefined && r.dataRev !== S.dataRev && !$("#modal-root").children.length) {
      await refresh(); toast("Turni aggiornati da un altro computer");
    }
  } catch (e) { /* niente */ }
};
setInterval(ping, 5000);
ping();
(async () => {
  await load();
  if (S.browserMode) $("#side-foot").after(h("button", { class: "btn", style: { margin: "6px" }, onclick: async () => {
    if (!(await confirmBox("Chiudere Pylo?", "Pylo si chiude; i dati sono già salvati.", "Chiudi"))) return;
    await api.post("api/quit"); document.body.innerHTML = "<p style='padding:40px;font:18px sans-serif'>Pylo è chiuso. Puoi chiudere questa pagina.</p>";
  } }, "⏻ Chiudi Pylo"));
  await initPylo();
  if (!location.hash) location.hash = "#/turni";
  await route();
  await hubSetup();
  const ap = new URLSearchParams(location.hash.split("?")[1] || "").get("apri");
  if (ap === "chat" && !WEBMODE()) openChat(); else if (ap === "guida") openGuide();
  else if (!S.settings.guideSeen) setTimeout(() => openGuide(), 500);
})();
