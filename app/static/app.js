"use strict";
/* Underhåll – gränssnitt */

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const view = $("#view");
const MONTHS = ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"];
const UNITS = { day: ["dag", "dagar"], week: ["vecka", "veckor"], month: ["månad", "månader"], year: ["år", "år"] };
const STATUS = { ny: "Ny", planerad: "Planerad", pagaende: "Pågående", vantar: "Väntar", klar: "Klar", makulerad: "Makulerad" };
const PRIO = { 1: "Hög", 2: "Normal", 3: "Låg" };
const TYPE = { FU: "Förebyggande", AU: "Avhjälpande", PR: "Projekt" };
let cache = { assets: [], parts: [] };

async function api(method, path, body) {
  const opt = { method, headers: {} };
  if (body instanceof FormData) opt.body = body;
  else if (body !== undefined) { opt.body = JSON.stringify(body); opt.headers["Content-Type"] = "application/json"; }
  const r = await fetch(path, opt);
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch (e) { /* */ }
    toast(typeof msg === "string" ? msg : JSON.stringify(msg), true);
    throw new Error(msg);
  }
  return r.json();
}
const GET = p => api("GET", p), POST = (p, b) => api("POST", p, b ?? {}), PUT = (p, b) => api("PUT", p, b), DEL = p => api("DELETE", p);

function esc(s) { return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
function toast(msg, err) {
  const t = $("#toast"); t.textContent = msg; t.className = "toast" + (err ? " err" : "");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.className = "toast hidden", 3200);
}
function todayISO() { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); }
function days(iso) { if (!iso) return null; return Math.round((new Date(iso + "T00:00") - new Date(todayISO() + "T00:00")) / 864e5); }
function fmtDate(iso) {
  if (!iso) return "–";
  const d = new Date(iso.slice(0, 10) + "T00:00");
  return `${d.getDate()} ${MONTHS[d.getMonth()]}${d.getFullYear() !== new Date().getFullYear() ? " " + d.getFullYear() : ""}`;
}
function dueText(iso) {
  const n = days(iso);
  if (n === null) return "";
  if (n < 0) return `${-n} d sen`;
  if (n === 0) return "idag";
  if (n === 1) return "imorgon";
  if (n < 60) return `om ${n} d`;
  return fmtDate(iso);
}
function duePill(iso, status) {
  if (!iso) return "";
  if (status === "klar") return `<span class="pill green">${fmtDate(iso)}</span>`;
  const n = days(iso);
  const cls = n < 0 ? "red" : n <= 14 ? "amber" : "";
  return `<span class="pill ${cls}" title="${fmtDate(iso)}">${dueText(iso)}</span>`;
}
function intervalText(p) {
  if (p.trigger_type === "meter") return `Var ${fmtNum(p.meter_interval)} ${esc(p.meter_unit || "enheter")}`;
  const n = +p.interval_value, u = UNITS[p.interval_unit] || ["", ""];
  if (n === 1) return `Varje ${u[0]}`;
  return `Var ${n}:${n === 2 ? "a" : "e"} ${u[0]}`;
}
function seasonText(s) {
  if (!s) return "";
  return s.split(",").map(x => MONTHS[+x - 1]).filter(Boolean).join(", ");
}
function fmtNum(n) { return n == null || n === "" ? "–" : (+n).toLocaleString("sv-SE", { maximumFractionDigits: 1 }); }
function fmtMin(m) { if (!m) return "–"; return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60 ? (m % 60) + " min" : ""}` : `${m} min`; }
function statusPill(s) {
  const cls = { klar: "green", pagaende: "accent", vantar: "amber", makulerad: "" }[s] || "";
  return `<span class="pill ${cls}">${STATUS[s] || s}</span>`;
}
function prioPill(p) { return +p === 1 ? `<span class="pill red">Hög</span>` : ""; }

/* ---------- Modal och formulär ---------- */
function openModal(html, mount) {
  $("#modal-body").innerHTML = html;
  $("#modal").classList.remove("hidden");
  if (mount) mount($("#modal-body"));
  const f = $("#modal-body input:not([type=hidden]), #modal-body textarea, #modal-body select");
  if (f && window.innerWidth > 700) f.focus();
}
function closeModal() { $("#modal").classList.add("hidden"); $("#modal-body").innerHTML = ""; }
$("#modal").addEventListener("mousedown", e => { if (e.target.id === "modal") closeModal(); });
document.addEventListener("keydown", e => {
  if ($("#lightbox")) {
    if (e.key === "Escape") closeLightbox();
    else if (e.key === "ArrowRight") lightboxStep(1);
    else if (e.key === "ArrowLeft") lightboxStep(-1);
    return;
  }
  if (e.key === "Escape") closeModal();
});

/* ---------- Bilder och filer ---------- */
const IMG_RE = /\.(jpe?g|png|gif|webp)$/i;
const isTouch = matchMedia("(pointer: coarse)").matches;
function isImage(d) { return /^image\/(jpeg|png|gif|webp)$/.test(d.content_type || "") || (!d.content_type && IMG_RE.test(d.filename)); }
function fmtSize(b) { if (!b) return ""; return b > 1048576 ? (b / 1048576).toFixed(1).replace(".", ",") + " MB" : Math.max(1, Math.round(b / 1024)) + " kB"; }
function fileIcon(name) {
  const ext = (name.split(".").pop() || "").toLowerCase();
  return { pdf: "📄", doc: "📝", docx: "📝", xls: "📊", xlsx: "📊", csv: "📊", zip: "🗜", txt: "📄" }[ext] || "📎";
}

/** Krymper stora foton i webbläsaren innan uppladdning (max 2000 px, JPEG). */
async function shrinkImage(file, max = 2000, quality = 0.85) {
  if (!/^image\/(jpeg|png|webp)$/.test(file.type) || file.size < 500 * 1024) return file;
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: "from-image" });
    const scale = Math.min(1, max / Math.max(bmp.width, bmp.height));
    if (scale === 1 && file.size < 1.5 * 1048576) return file;
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * scale); c.height = Math.round(bmp.height * scale);
    const ctx = c.getContext("2d");
    ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, c.width, c.height); // genomskinlig PNG -> vit bakgrund
    ctx.drawImage(bmp, 0, 0, c.width, c.height);
    const blob = await new Promise(r => c.toBlob(r, "image/jpeg", quality));
    if (!blob || blob.size >= file.size) return file;
    return new File([blob], file.name.replace(/\.[^.]+$/, "") + ".jpg", { type: "image/jpeg" });
  } catch (e) { return file; }
}

async function uploadFiles(files, url) {
  files = [...files];
  let i = 0;
  for (const f of files) {
    i++;
    toast(files.length > 1 ? `Laddar upp ${i} av ${files.length}…` : "Laddar upp…");
    const fd = new FormData();
    fd.append("file", await shrinkImage(f));
    await api("POST", url, fd);
  }
  if (files.length) toast(files.length > 1 ? `${files.length} filer uppladdade` : "Uppladdat");
}

/** Galleri: bilder som miniatyrer, övriga filer som lista. */
function gallery(docs, { deletable = true, caption = null, empty = "" } = {}) {
  const imgs = docs.filter(isImage), files = docs.filter(d => !isImage(d));
  if (!docs.length) return empty ? `<div class="empty">${empty}</div>` : "";
  return `${imgs.length ? `<div class="gallery">${imgs.map(d => `<figure class="thumb" data-img="${d.id}" title="${esc(d.filename)}">
      <img loading="lazy" src="/api/documents/${d.id}" alt="${esc(d.filename)}">
      ${caption ? `<figcaption>${esc(caption(d))}</figcaption>` : ""}
      ${deletable ? `<button type="button" class="del" data-deldoc="${d.id}" title="Ta bort">✕</button>` : ""}</figure>`).join("")}</div>` : ""}
    ${files.length ? `<div class="list">${files.map(d => `<div class="row file"><span class="ficon">${fileIcon(d.filename)}</span>
      <div class="main"><a href="/api/documents/${d.id}" target="_blank" rel="noopener">${esc(d.filename)}</a>
      <div class="s">${caption ? esc(caption(d)) + " · " : ""}${fmtDate(d.uploaded)}${d.size ? " · " + fmtSize(d.size) : ""}</div></div>
      ${deletable ? `<button type="button" class="small danger" data-deldoc="${d.id}">✕</button>` : ""}</div>`).join("")}</div>` : ""}`;
}
function bindGallery(el, docs, onChange) {
  const imgs = docs.filter(isImage);
  $$("[data-img]", el).forEach(t => t.onclick = e => {
    if (e.target.closest("[data-deldoc]")) return;
    openLightbox(imgs, imgs.findIndex(d => d.id === +t.dataset.img));
  });
  $$("[data-deldoc]", el).forEach(b => b.onclick = async e => {
    e.stopPropagation();
    const d = docs.find(x => x.id === +b.dataset.deldoc);
    if (!confirm(`Ta bort ${d ? d.filename : "filen"}?`)) return;
    await DEL(`/api/documents/${b.dataset.deldoc}`);
    toast("Borttagen"); onChange && onChange();
  });
}

/** Knappar för att bifoga filer/ta foto + dra-och-släpp. onFiles(fileList) anropas vid val. */
function attachButtons(id) {
  return `<div class="attach">
    ${isTouch ? `<label class="btn">📷 Ta foto<input type="file" accept="image/*" capture="environment" data-pick="${id}" hidden></label>` : ""}
    <label class="btn">📎 ${isTouch ? "Välj filer" : "Bifoga filer"}<input type="file" multiple data-pick="${id}" hidden></label>
    ${isTouch ? "" : `<span class="hint">eller dra filer hit</span>`}</div>`;
}
function bindAttach(el, id, dropTarget, onFiles) {
  $$(`[data-pick="${id}"]`, el).forEach(i => i.onchange = () => { if (i.files.length) onFiles([...i.files]); i.value = ""; });
  if (!dropTarget) return;
  dropTarget.addEventListener("dragover", e => { e.preventDefault(); dropTarget.classList.add("drop"); });
  dropTarget.addEventListener("dragleave", e => { if (!dropTarget.contains(e.relatedTarget)) dropTarget.classList.remove("drop"); });
  dropTarget.addEventListener("drop", e => {
    e.preventDefault(); dropTarget.classList.remove("drop");
    if (e.dataTransfer.files.length) onFiles([...e.dataTransfer.files]);
  });
}

/** Filer som väljs innan posten finns (ny AO, felanmälan, klarmarkering). */
function pendingPicker(container, id) {
  const files = [];
  const draw = () => {
    $(".pending", container).innerHTML = files.map((f, i) => `<div class="pend">
      ${f.type.startsWith("image/") ? `<img src="${URL.createObjectURL(f)}" alt="">` : `<span class="ficon">${fileIcon(f.name)}</span>`}
      <span class="n">${esc(f.name)}</span><button type="button" class="small" data-rm="${i}">✕</button></div>`).join("");
    $$("[data-rm]", container).forEach(b => b.onclick = () => { files.splice(+b.dataset.rm, 1); draw(); });
  };
  container.innerHTML = `${attachButtons(id)}<div class="pending"></div>`;
  bindAttach(container, id, container.closest(".modal-box, .card"), list => { files.push(...list); draw(); });
  return { files: () => files };
}

let lb = { imgs: [], i: 0 };
function openLightbox(imgs, i) {
  lb = { imgs, i: Math.max(0, i) };
  const el = document.createElement("div");
  el.id = "lightbox";
  el.innerHTML = `<button class="lb-x" title="Stäng">✕</button>
    ${imgs.length > 1 ? `<button class="lb-nav prev" title="Föregående">‹</button><button class="lb-nav next" title="Nästa">›</button>` : ""}
    <img alt=""><div class="lb-cap"></div>`;
  document.body.appendChild(el);
  el.onclick = e => { if (e.target === el || e.target.classList.contains("lb-x")) closeLightbox(); };
  if (imgs.length > 1) { $(".prev", el).onclick = () => lightboxStep(-1); $(".next", el).onclick = () => lightboxStep(1); }
  let x0 = null;
  el.addEventListener("touchstart", e => { x0 = e.touches[0].clientX; }, { passive: true });
  el.addEventListener("touchend", e => { if (x0 === null) return; const dx = e.changedTouches[0].clientX - x0; if (Math.abs(dx) > 50) lightboxStep(dx < 0 ? 1 : -1); x0 = null; });
  lightboxStep(0);
}
function lightboxStep(n) {
  const el = $("#lightbox"); if (!el) return;
  lb.i = (lb.i + n + lb.imgs.length) % lb.imgs.length;
  const d = lb.imgs[lb.i];
  $("img", el).src = `/api/documents/${d.id}`;
  $(".lb-cap", el).innerHTML = `${esc(d.filename)}${d.wo_number ? " · " + esc(d.wo_number) : ""} · ${fmtDate(d.uploaded)}${lb.imgs.length > 1 ? ` · ${lb.i + 1}/${lb.imgs.length}` : ""}
    · <a href="/api/documents/${d.id}" target="_blank" rel="noopener">Öppna original</a>`;
}
function closeLightbox() { const el = $("#lightbox"); if (el) el.remove(); }

function field(f, v) {
  v = v ?? f.value ?? "";
  const cls = f.full ? "full" : "";
  const hint = f.hint ? `<span class="hint">${f.hint}</span>` : "";
  const attrs = `name="${f.name}" ${f.required ? "required" : ""} ${f.step ? `step="${f.step}"` : ""} ${f.placeholder ? `placeholder="${esc(f.placeholder)}"` : ""} ${f.list ? `list="${f.list}"` : ""}`;
  if (f.type === "check") return `<label class="check ${cls}"><input type="checkbox" name="${f.name}" ${+v ? "checked" : ""}> ${f.label}</label>`;
  if (f.type === "textarea") return `<label class="${cls}">${f.label}<textarea ${attrs}>${esc(v)}</textarea>${hint}</label>`;
  if (f.type === "select") {
    const opts = f.options.map(o => `<option value="${esc(o[0])}" ${String(o[0]) === String(v ?? "") ? "selected" : ""}>${esc(o[1])}</option>`).join("");
    return `<label class="${cls}">${f.label}<select ${attrs}>${opts}</select>${hint}</label>`;
  }
  if (f.type === "html") return `<div class="${cls}">${f.html}</div>`;
  return `<label class="${cls}">${f.label}<input type="${f.type || "text"}" ${attrs} value="${esc(v)}">${hint}</label>`;
}
function formHTML(fields, values = {}) { return `<form class="form" onsubmit="return false">${fields.map(f => field(f, values[f.name])).join("")}</form>`; }
function readForm(el) {
  const out = {};
  $$("input, select, textarea", el).forEach(i => {
    if (!i.name) return;
    if (i.type === "checkbox") out[i.name] = i.checked ? 1 : 0;
    else if (i.type === "number") out[i.name] = i.value === "" ? "" : +i.value;
    else out[i.name] = i.value.trim();
  });
  return out;
}
function assetOptions(empty = "– Inget –") {
  const byParent = {};
  cache.assets.forEach(a => (byParent[a.parent_id || 0] ||= []).push(a));
  const out = [["", empty]];
  const walk = (pid, depth) => (byParent[pid] || []).forEach(a => { out.push([a.id, "  ".repeat(depth * 2) + a.name]); walk(a.id, depth + 1); });
  walk(0, 0);
  return out;
}
async function loadAssets() { cache.assets = await GET("/api/assets"); return cache.assets; }
async function loadParts() { cache.parts = await GET("/api/parts"); return cache.parts; }

/* ---------- Router ---------- */
const routes = {
  "": renderOverview, ao: renderWOs, objekt: renderAssets, planer: renderPlans, lager: renderParts,
  felanmalan: renderFault, installningar: renderSettings,
};
let setupInfo = null;
async function route() {
  if (!setupInfo || setupInfo.needs_setup) {
    try { setupInfo = await GET("/api/setup"); } catch (e) { /* */ }
    if (setupInfo && setupInfo.needs_setup) { closeModal(); return renderSetup(setupInfo); }
  }
  const [, name = "", arg] = location.hash.replace(/^#/, "").split("/");
  $$(".side a").forEach(a => a.classList.toggle("active", a.dataset.nav === (name || "oversikt")));
  closeModal();
  try { await (routes[name] || renderOverview)(arg); } catch (e) { console.error(e); }
  refreshBadge();
}
async function refreshBadge() {
  try {
    const o = await GET("/api/overview");
    $("#nav-ao").textContent = o.overdue.length || "";
  } catch (e) { /* */ }
}
window.addEventListener("hashchange", route);

/* ---------- Översikt ---------- */
function woRow(w) {
  return `<div class="row" data-wo="${w.id}">
    <div class="main"><div class="t">${prioPill(w.priority)} ${esc(w.title)}</div>
    <div class="s">${esc(w.number)} · ${esc(w.asset_name || "Inget objekt")} · ${TYPE[w.type] || ""}</div></div>
    ${duePill(w.due_date, w.status)}</div>`;
}
function bindWoRows(el, after) { $$("[data-wo]", el).forEach(r => r.onclick = () => openWO(+r.dataset.wo, after)); }

async function renderOverview() {
  const o = await GET("/api/overview");
  const soonIds = new Set(o.due_soon.map(w => w.id));
  const later = o.upcoming.filter(w => !soonIds.has(w.id));
  view.innerHTML = `
    <h1>Översikt <span class="actions"><button onclick="location.hash='#/felanmalan'">Felanmälan</button>
      <button class="primary" id="new-wo">+ Arbetsorder</button></span></h1>
    <div class="grid cols-4">
      <div class="card kpi ${o.overdue.length ? "red" : "green"}" data-go="#/ao"><div class="n">${o.overdue.length}</div><div class="l">Försenade</div></div>
      <div class="card kpi ${o.due_soon.length ? "amber" : ""}" data-go="#/ao"><div class="n">${o.due_soon.length}</div><div class="l">Inom 14 dagar</div></div>
      <div class="card kpi ${o.faults.length ? "red" : ""}" data-go="#/ao"><div class="n">${o.faults.length}</div><div class="l">Öppna felanmälningar</div></div>
      <div class="card kpi ${o.low_stock.length ? "amber" : ""}" data-go="#/lager"><div class="n">${o.low_stock.length}</div><div class="l">Reservdelar att köpa</div></div>
    </div>
    <div class="grid cols-2" style="margin-top:16px">
      <div class="card"><h2>Att göra</h2><div class="list" id="todo">
        ${o.overdue.map(woRow).join("")}${o.due_soon.map(woRow).join("")}${later.slice(0, 6).map(woRow).join("")}
        ${!o.overdue.length && !o.upcoming.length ? `<div class="empty">Inga öppna arbetsordrar. Snyggt!</div>` : ""}
      </div></div>
      <div class="grid" style="align-content:start">
        <div class="card"><h2>Kommande underhåll</h2><div class="list">
          ${o.next_plans.map(p => `<div class="row" data-plan="${p.id}"><div class="main"><div class="t">${esc(p.title)}</div>
            <div class="s">${esc(p.asset_name)}</div></div><span class="date">${fmtDate(p.next_due)}</span></div>`).join("") || `<div class="empty">Inga planer.</div>`}
        </div></div>
        <div class="card"><h2>Utfört ${new Date().getFullYear()}</h2>
          <div class="kv"><dt>Arbetsordrar</dt><dd>${o.year_stats.done}</dd>
          <dt>Tid</dt><dd>${fmtMin(o.year_stats.minutes)}</dd>
          <dt>Kostnad</dt><dd>${fmtNum(o.year_stats.cost)} kr</dd>
          <dt>Objekt / planer</dt><dd>${o.counts.assets} / ${o.counts.plans}</dd></div></div>
        ${o.low_stock.length ? `<div class="card"><h2>Köp in</h2>${o.low_stock.map(p => `<div class="row" onclick="location.hash='#/lager'"><div class="main"><div class="t">${esc(p.name)}</div></div><span class="pill amber">${fmtNum(p.qty)} / min ${fmtNum(p.min_qty)} ${esc(p.unit)}</span></div>`).join("")}</div>` : ""}
      </div>
    </div>`;
  $$("[data-go]").forEach(k => k.onclick = () => location.hash = k.dataset.go);
  bindWoRows(view, renderOverview);
  $$("[data-plan]").forEach(r => r.onclick = async () => openPlanForm((await GET("/api/plans")).find(p => p.id === +r.dataset.plan), null, renderOverview));
  $("#new-wo").onclick = () => openNewWO({}, renderOverview);
}

/* ---------- Arbetsordrar ---------- */
let woTab = "open", woSearch = "";
async function renderWOs() {
  const rows = await GET(`/api/workorders?status=${woTab}`);
  view.innerHTML = `
    <h1>Arbetsordrar <span class="actions"><button class="primary" id="new-wo">+ Arbetsorder</button></span></h1>
    <div class="tabs">
      <button data-tab="open" class="${woTab === "open" ? "on" : ""}">Öppna</button>
      <button data-tab="closed" class="${woTab === "closed" ? "on" : ""}">Avslutade</button>
      <button data-tab="all" class="${woTab === "all" ? "on" : ""}">Alla</button>
      <input class="search" id="wo-search" placeholder="Sök…" value="${esc(woSearch)}">
    </div>
    <div class="card" style="padding:4px 8px"><table><thead><tr>
      <th>AO</th><th>Rubrik</th><th class="hide-m">Objekt</th><th class="hide-m">Typ</th><th>Status</th><th>${woTab === "closed" ? "Klar" : "Förfaller"}</th>
    </tr></thead><tbody id="wo-body"></tbody></table></div>`;
  const body = $("#wo-body");
  const draw = () => {
    const s = woSearch.toLowerCase();
    const f = rows.filter(w => !s || `${w.number} ${w.title} ${w.asset_name} ${w.description}`.toLowerCase().includes(s));
    body.innerHTML = f.map(w => `<tr class="click" data-wo="${w.id}">
      <td class="hide-m" style="white-space:nowrap">${esc(w.number)}</td>
      <td>${prioPill(w.priority)} ${esc(w.title)}${w.doc_count ? ` <span class="clip" title="${w.doc_count} bilagor">📎${w.doc_count}</span>` : ""}</td>
      <td class="hide-m">${esc(w.asset_name || "–")}</td><td class="hide-m">${TYPE[w.type] || ""}</td>
      <td>${statusPill(w.status)}</td>
      <td>${woTab === "closed" ? fmtDate(w.completed) : duePill(w.due_date, w.status)}</td></tr>`).join("")
      || `<tr><td colspan="6" class="empty">Inga arbetsordrar.</td></tr>`;
    bindWoRows(body, renderWOs);
  };
  draw();
  $$("[data-tab]").forEach(b => b.onclick = () => { woTab = b.dataset.tab; renderWOs(); });
  $("#wo-search").oninput = e => { woSearch = e.target.value; draw(); };
  $("#new-wo").onclick = () => openNewWO({}, renderWOs);
}

async function openWO(id, after) {
  const w = await GET(`/api/workorders/${id}`);
  const checklist = JSON.parse(w.checklist || "[]");
  const open = !["klar", "makulerad"].includes(w.status);
  openModal(`
    <h2>${esc(w.title)} ${statusPill(w.status)} ${prioPill(w.priority)}</h2>
    <dl class="kv">
      <dt>Nummer</dt><dd>${esc(w.number)} · ${TYPE[w.type] || ""}${w.source === "ha" ? " · från Home Assistant" : ""}</dd>
      <dt>Objekt</dt><dd>${w.asset_id ? `<a href="#/objekt/${w.asset_id}">${esc(w.asset_name)}</a>` : "–"}${w.asset_location ? " · " + esc(w.asset_location) : ""}</dd>
      <dt>Förfaller</dt><dd>${w.due_date ? fmtDate(w.due_date) + " " + duePill(w.due_date, w.status) : "–"}</dd>
      ${w.plan ? `<dt>Plan</dt><dd>${intervalText({ ...w.plan, meter_unit: "" })}${w.plan.est_minutes ? " · ca " + fmtMin(w.plan.est_minutes) : ""}</dd>` : ""}
      ${w.reported_by ? `<dt>Anmäld av</dt><dd>${esc(w.reported_by)}</dd>` : ""}
      ${w.assigned_to ? `<dt>Ansvarig</dt><dd>${esc(w.assigned_to)}</dd>` : ""}
      <dt>Skapad</dt><dd>${fmtDate(w.created)}</dd>
      ${w.completed ? `<dt>Utförd</dt><dd>${fmtDate(w.completed)}${w.time_minutes ? " · " + fmtMin(w.time_minutes) : ""}${w.cost ? " · " + fmtNum(w.cost) + " kr" : ""}</dd>` : ""}
      ${w.meter_reading != null ? `<dt>Mätarställning</dt><dd>${fmtNum(w.meter_reading)}</dd>` : ""}
    </dl>
    ${w.description ? `<h3>Beskrivning</h3><div class="desc">${esc(w.description)}</div>` : ""}
    ${checklist.length ? `<h3>Checklista</h3><div class="checklist">${checklist.map((c, i) => `<label class="${c.done ? "done" : ""}"><input type="checkbox" data-ci="${i}" ${c.done ? "checked" : ""} ${open ? "" : "disabled"}><span>${esc(c.text)}</span></label>`).join("")}</div>` : ""}
    ${w.completion_note ? `<h3>Kommentar</h3><div class="desc">${esc(w.completion_note)}</div>` : ""}
    ${w.parts_used.length ? `<h3>Använda reservdelar</h3>${w.parts_used.map(p => `<div>${fmtNum(p.qty)} ${esc(p.unit || "")} ${esc(p.name || "(borttagen)")}</div>`).join("")}` : ""}
    <h3>Bilder och filer${w.documents.length ? ` (${w.documents.length})` : ""}</h3>
    <div id="wo-docs">${gallery(w.documents)}</div>
    ${attachButtons("wo")}
    <div class="modal-foot">
      <button class="danger left" id="wo-del">Ta bort</button>
      ${open ? `<select id="wo-status" style="width:auto">${["ny", "planerad", "pagaende", "vantar", "makulerad"].map(s => `<option value="${s}" ${s === w.status ? "selected" : ""}>${STATUS[s]}</option>`).join("")}</select>
      <button id="wo-edit">Redigera</button><button class="primary" id="wo-done">Klarmarkera</button>`
      : `<button id="wo-close">Stäng</button>`}
    </div>`, el => {
    $$("[data-ci]", el).forEach(cb => cb.onchange = async () => {
      checklist[+cb.dataset.ci].done = cb.checked;
      cb.parentElement.classList.toggle("done", cb.checked);
      await PUT(`/api/workorders/${id}`, { checklist });
    });
    const st = $("#wo-status", el);
    if (st) st.onchange = async () => { await PUT(`/api/workorders/${id}`, { status: st.value }); toast("Status ändrad"); openWO(id, after); after && after(); };
    $("#wo-del", el).onclick = async () => { if (!confirm(`Ta bort ${w.number}?`)) return; await DEL(`/api/workorders/${id}`); closeModal(); after && after(); };
    if ($("#wo-close", el)) $("#wo-close", el).onclick = closeModal;
    if ($("#wo-edit", el)) $("#wo-edit", el).onclick = () => openNewWO(w, after);
    if ($("#wo-done", el)) $("#wo-done", el).onclick = () => openComplete({ ...w, checklist }, after);
    const refresh = () => { openWO(id, after); after && after(); };
    bindGallery($("#wo-docs", el), w.documents, refresh);
    bindAttach(el, "wo", $(".modal-box"), async files => { await uploadFiles(files, `/api/workorders/${id}/documents`); refresh(); });
  });
}

async function openNewWO(w, after) {
  if (!cache.assets.length) await loadAssets();
  const edit = !!w.id;
  const fields = [
    { name: "title", label: "Rubrik", full: true, required: true },
    { name: "asset_id", label: "Objekt", type: "select", options: assetOptions() },
    { name: "type", label: "Typ", type: "select", options: Object.entries(TYPE) },
    { name: "priority", label: "Prioritet", type: "select", options: Object.entries(PRIO) },
    { name: "due_date", label: "Förfaller", type: "date" },
    { name: "assigned_to", label: "Ansvarig", placeholder: "t.ex. Själv, Ditte, rörmokare" },
    { name: "reported_by", label: "Anmäld av" },
    { name: "description", label: "Beskrivning", type: "textarea", full: true },
  ];
  if (!edit) fields.push({ name: "checklist", label: "Checklista (en punkt per rad)", type: "textarea", full: true });
  openModal(`<h2>${edit ? "Redigera " + esc(w.number) : "Ny arbetsorder"}</h2>
    ${formHTML(fields, { type: "AU", priority: 2, ...w })}
    ${edit ? "" : `<h3>Bilder och filer</h3><div id="new-files"></div>`}
    <div class="modal-foot"><button onclick="closeModal()">Avbryt</button><button class="primary" id="save">Spara</button></div>`, el => {
    const picker = edit ? null : pendingPicker($("#new-files", el), "new");
    $("#save", el).onclick = async () => {
      const d = readForm($("form", el));
      if (!d.title) return toast("Ange en rubrik", true);
      d.asset_id = d.asset_id ? +d.asset_id : null;
      $("#save", el).disabled = true;
      try {
        if (edit) await PUT(`/api/workorders/${w.id}`, d);
        else {
          const created = await POST("/api/workorders", d);
          try { await uploadFiles(picker.files(), `/api/workorders/${created.id}/documents`); }
          catch (e) { toast(`${created.number} skapad, men alla filer kom inte med`, true); closeModal(); after && after(); return; }
        }
      } catch (e) { $("#save", el).disabled = false; return; }
      toast("Sparat"); closeModal(); after && after();
    };
  });
}

async function openComplete(w, after) {
  const parts = w.suggested_parts || [];
  const allParts = await loadParts();
  openModal(`<h2>Klarmarkera ${esc(w.number)}</h2>
    ${formHTML([
      { name: "completed", label: "Utfört datum", type: "date", value: todayISO() },
      { name: "time_minutes", label: "Tidsåtgång (minuter)", type: "number" },
      { name: "cost", label: "Kostnad (kr)", type: "number", step: "any" },
      { name: "meter_reading", label: "Mätarställning", type: "number", step: "any", hint: "Lämna tomt för senaste avläsningen" },
      { name: "completion_note", label: "Kommentar / åtgärd", type: "textarea", full: true },
    ], {})}
    <h3>Använda reservdelar</h3>
    <div id="parts-used"></div>
    <button class="small" id="add-part" type="button">+ Reservdel</button>
    <h3>Bilder och filer</h3><p class="hint" style="margin:0 0 6px">T.ex. före/efter-bilder, kvitto eller servicerapport.</p>
    <div id="done-files"></div>
    <div class="modal-foot"><button onclick="closeModal()">Avbryt</button><button class="primary" id="save">Klarmarkera</button></div>`, el => {
    const box = $("#parts-used", el);
    const addRow = (pid = "") => {
      const r = document.createElement("div");
      r.style.cssText = "display:flex;gap:8px;margin-bottom:8px";
      r.innerHTML = `<select data-p>${[["", "Välj…"], ...allParts.map(p => [p.id, `${p.name} (${fmtNum(p.qty)} ${p.unit} i lager)`])].map(o => `<option value="${o[0]}" ${String(o[0]) === String(pid) ? "selected" : ""}>${esc(o[1])}</option>`).join("")}</select>
        <input data-q type="number" step="any" value="1" style="width:90px"><button type="button" class="small">✕</button>`;
      $("button", r).onclick = () => r.remove();
      box.appendChild(r);
    };
    // Reservdelar kopplade till objektet visas som snabbval
    if (parts.length) {
      const q = document.createElement("div");
      q.className = "hint"; q.style.marginBottom = "8px";
      q.innerHTML = "Snabbval: " + parts.map(p => `<button type="button" class="small" data-qp="${p.id}">${esc(p.name)}</button>`).join(" ");
      box.before(q);
      $$("[data-qp]", q).forEach(b => b.onclick = () => addRow(+b.dataset.qp));
    }
    $("#add-part", el).onclick = () => addRow();
    const picker = pendingPicker($("#done-files", el), "done");
    $("#save", el).onclick = async () => {
      const d = readForm($("form", el));
      d.parts = $$("#parts-used > div", el).map(r => ({ part_id: +$("[data-p]", r).value, qty: +$("[data-q]", r).value })).filter(p => p.part_id && p.qty);
      d.checklist = w.checklist;
      $("#save", el).disabled = true;
      try {
        await uploadFiles(picker.files(), `/api/workorders/${w.id}/documents`);
        await POST(`/api/workorders/${w.id}/complete`, d);
      } catch (e) { $("#save", el).disabled = false; return; }
      toast(`${w.number} klar`); closeModal(); after && after();
    };
  });
}

/* ---------- Objekt ---------- */
let selAsset = null, openNodes = new Set((() => { try { return JSON.parse(localStorage.getItem("uh-open") || "[]"); } catch (e) { return []; } })());
function saveOpen() { try { localStorage.setItem("uh-open", JSON.stringify([...openNodes])); } catch (e) { /* */ } }
async function renderAssets(arg) {
  await loadAssets();
  if (arg) selAsset = +arg;
  if (!selAsset && cache.assets.length) selAsset = cache.assets[0].id;
  if (selAsset) openNodes.add(selAsset);
  // öppna föräldrar till valt objekt
  let a = cache.assets.find(x => x.id === selAsset);
  while (a && a.parent_id) { openNodes.add(a.parent_id); a = cache.assets.find(x => x.id === a.parent_id); }
  view.innerHTML = `<h1>Objekt <span class="actions"><button class="primary" id="new-asset">+ Objekt</button></span></h1>
    <div class="split"><div class="card tree" id="tree"></div><div id="asset-detail"></div></div>`;
  drawTree();
  $("#new-asset").onclick = () => openAssetForm({ parent_id: selAsset || "" });
  if (selAsset) showAsset(selAsset);
  else $("#asset-detail").innerHTML = `<div class="card empty">Inga objekt ännu.</div>`;
}
function drawTree() {
  const byParent = {};
  cache.assets.forEach(a => (byParent[a.parent_id || 0] ||= []).push(a));
  const node = (a, depth) => {
    const kids = byParent[a.id] || [];
    const isOpen = openNodes.has(a.id);
    return `<div class="node ${a.id === selAsset ? "sel" : ""}" data-id="${a.id}" style="padding-left:${6 + depth * 16}px">
      <span class="tog" data-tog="${a.id}">${kids.length ? (isOpen ? "▾" : "▸") : ""}</span>
      <span>${esc(a.name)}</span>${a.open_count ? `<span class="cnt">●</span>` : ""}<span class="code">${esc(a.code || "")}</span></div>
      ${kids.length && isOpen ? kids.map(k => node(k, depth + 1)).join("") : ""}`;
  };
  $("#tree").innerHTML = (byParent[0] || []).map(a => node(a, 0)).join("") || `<div class="empty">Tomt</div>`;
  $$("#tree .node").forEach(n => n.onclick = e => {
    const id = +n.dataset.id;
    if (e.target.dataset.tog) { openNodes.has(id) ? openNodes.delete(id) : openNodes.add(id); saveOpen(); drawTree(); return; }
    selAsset = id; openNodes.add(id); saveOpen(); drawTree(); showAsset(id);
    history.replaceState(null, "", `#/objekt/${id}`);
  });
}
async function showAsset(id) {
  const a = await GET(`/api/assets/${id}`);
  const el = $("#asset-detail");
  const parent = cache.assets.find(x => x.id === a.parent_id);
  const warrantyLeft = a.warranty_until ? days(a.warranty_until) : null;
  el.innerHTML = `
    <div class="card">
      <h1 style="margin-bottom:10px">${esc(a.name)} <span class="pill">${esc(a.code || "")}</span>
        <span class="actions"><button class="small" id="a-sub">+ Underobjekt</button><button class="small" id="a-edit">Redigera</button></span></h1>
      <dl class="kv">
        ${parent ? `<dt>Ingår i</dt><dd><a href="#/objekt/${parent.id}">${esc(parent.name)}</a></dd>` : ""}
        ${a.category ? `<dt>Kategori</dt><dd>${esc(a.category)}</dd>` : ""}
        ${a.location ? `<dt>Plats</dt><dd>${esc(a.location)}</dd>` : ""}
        ${a.manufacturer || a.model ? `<dt>Fabrikat / modell</dt><dd>${esc([a.manufacturer, a.model].filter(Boolean).join(" "))}</dd>` : ""}
        ${a.serial ? `<dt>Serienummer</dt><dd>${esc(a.serial)}</dd>` : ""}
        ${a.installed ? `<dt>Installerad</dt><dd>${fmtDate(a.installed)}${a.expected_life_years ? ` · livslängd ca ${a.expected_life_years} år` : ""}</dd>` : ""}
        ${a.warranty_until ? `<dt>Garanti till</dt><dd>${fmtDate(a.warranty_until)} ${warrantyLeft < 0 ? `<span class="pill">Utgången</span>` : warrantyLeft < 90 ? `<span class="pill amber">Går ut snart</span>` : `<span class="pill green">Gäller</span>`}</dd>` : ""}
        ${a.purchase_price ? `<dt>Inköpspris</dt><dd>${fmtNum(a.purchase_price)} kr</dd>` : ""}
        <dt>Underhållskostnad</dt><dd>${fmtNum(a.stats.cost)} kr · ${a.stats.n} utförda · ${fmtMin(a.stats.minutes)}</dd>
        ${a.meter_entity || a.meter_unit || a.meter_value != null ? `<dt>Mätare</dt><dd>${a.meter_entity ? `<code>${esc(a.meter_entity)}</code> · ` : ""}${a.meter_value != null ? `<b>${fmtNum(a.meter_value)} ${esc(a.meter_unit)}</b>` : "ingen avläsning"}
          <button class="small" id="a-meter" style="margin-left:6px">Ny avläsning</button></dd>` : ""}
      </dl>
      ${a.notes ? `<div class="desc" style="margin-top:12px">${esc(a.notes)}</div>` : ""}
    </div>
    <div class="card" style="margin-top:16px"><h2 style="display:flex">Underhållsplaner <button class="small" id="a-plan" style="margin-left:auto">+ Plan</button></h2>
      <div class="list">${a.plans.map(p => `<div class="row" data-plan="${p.id}"><div class="main"><div class="t">${esc(p.title)}</div>
        <div class="s">${intervalText({ ...p, meter_unit: a.meter_unit })}${p.season_months ? " · " + seasonText(p.season_months) : ""}${p.performer ? " · " + esc(p.performer) : ""}${p.active ? "" : " · inaktiv"}</div></div>
        <span class="date">${p.trigger_type === "meter" ? `vid ${fmtNum(p.next_meter)} ${esc(a.meter_unit)}` : fmtDate(p.next_due)}</span></div>`).join("") || `<div class="empty">Inga planer.</div>`}</div></div>
    <div class="card" style="margin-top:16px"><h2 style="display:flex">Öppna arbetsordrar <button class="small" id="a-wo" style="margin-left:auto">+ Arbetsorder</button></h2>
      <div class="list">${a.open.map(w => woRow({ ...w, asset_name: a.name })).join("") || `<div class="empty">Inga.</div>`}</div></div>
    <div class="grid cols-2" style="margin-top:16px">
      <div class="card" id="a-docs-card"><h2>Bilder och dokument${a.documents.length ? ` (${a.documents.length})` : ""}</h2>
        <div id="a-docs">${gallery(a.documents, { empty: "Foton, manualer, kvitton, garantibevis…" })}</div>
        ${attachButtons("asset")}</div>
      <div class="card"><h2>Reservdelar</h2><div class="list">${a.parts.map(p => `<div class="row" onclick="location.hash='#/lager'"><div class="main"><div class="t">${esc(p.name)}</div></div><span class="pill ${p.qty <= p.min_qty && p.min_qty > 0 ? "amber" : ""}">${fmtNum(p.qty)} ${esc(p.unit)}</span></div>`).join("") || `<div class="empty">Koppla reservdelar under Reservdelar.</div>`}</div></div>
    </div>
    ${a.wo_documents.length ? `<div class="card" style="margin-top:16px" id="a-wodocs"><h2>Bilder och filer från arbetsordrar (${a.wo_documents.length})</h2>
      ${gallery(a.wo_documents, { deletable: false, caption: d => d.wo_number })}</div>` : ""}
    <div class="card" style="margin-top:16px"><h2>Historik</h2><div class="list">${a.history.map(w => `<div class="row" data-wo="${w.id}"><div class="main"><div class="t">${esc(w.title)}</div>
      <div class="s">${esc(w.number)}${w.doc_count ? ` · 📎${w.doc_count}` : ""}${w.completion_note ? " · " + esc(w.completion_note) : ""}${w.cost ? " · " + fmtNum(w.cost) + " kr" : ""}</div></div>${statusPill(w.status)}<span class="date">${fmtDate(w.completed)}</span></div>`).join("") || `<div class="empty">Ingen historik ännu.</div>`}</div></div>
    <div style="margin-top:16px;text-align:right"><button class="danger small" id="a-del">Ta bort objektet</button></div>`;
  const reload = () => { loadAssets().then(drawTree); showAsset(id); };
  $("#a-edit").onclick = () => openAssetForm(a);
  $("#a-sub").onclick = () => openAssetForm({ parent_id: a.id, category: a.category, location: a.location });
  if ($("#a-meter")) $("#a-meter").onclick = () => openMeter(a, reload);
  $("#a-plan").onclick = () => openPlanForm(null, a.id, reload);
  $("#a-wo").onclick = () => openNewWO({ asset_id: a.id }, reload);
  bindWoRows(el, reload);
  $$("[data-plan]", el).forEach(r => r.onclick = () => openPlanForm(a.plans.find(p => p.id === +r.dataset.plan), null, reload));
  bindGallery($("#a-docs", el), a.documents, reload);
  if ($("#a-wodocs", el)) bindGallery($("#a-wodocs", el), a.wo_documents, reload);
  bindAttach(el, "asset", $("#a-docs-card", el), async files => { await uploadFiles(files, `/api/assets/${id}/documents`); reload(); });
  $("#a-del").onclick = async () => {
    if (!confirm(`Ta bort "${a.name}" med planer, dokument och mätarvärden? Underobjekt flyttas upp en nivå.`)) return;
    await DEL(`/api/assets/${id}`); selAsset = a.parent_id || null; renderAssets();
  };
}
async function haEntities() {
  if (!haEntities._c) haEntities._c = GET("/api/ha-entities").catch(() => ({ meters: [], todos: [] }));
  return haEntities._c;
}
async function openAssetForm(a) {
  if (!cache.assets.length) await loadAssets();
  const ents = await haEntities();
  const edit = !!a.id;
  const cats = [...new Set(["Byggnad", "Installation", "Vitvaror", "Trädgård", "Maskin", "Fordon", "Teknik", "Säkerhet", "Inventarier", ...cache.assets.map(x => x.category).filter(Boolean)])];
  openModal(`<h2>${edit ? "Redigera objekt" : "Nytt objekt"}</h2>
    ${formHTML([
      { name: "name", label: "Namn", required: true },
      { name: "code", label: "Objektskod", placeholder: "t.ex. VIT.DISK", hint: "Unik kod, används från Home Assistant" },
      { name: "parent_id", label: "Ingår i", type: "select", options: assetOptions("– Toppnivå –").filter(o => !edit || +o[0] !== a.id) },
      { name: "category", label: "Kategori", list: "cats" },
      { name: "location", label: "Plats / rum" },
      { name: "manufacturer", label: "Fabrikat" },
      { name: "model", label: "Modell" },
      { name: "serial", label: "Serienummer" },
      { name: "installed", label: "Installerad / köpt", type: "date" },
      { name: "warranty_until", label: "Garanti till", type: "date" },
      { name: "purchase_price", label: "Inköpspris (kr)", type: "number", step: "any" },
      { name: "expected_life_years", label: "Förväntad livslängd (år)", type: "number" },
      ...(setupInfo && setupInfo.ha_configured ? [{ name: "meter_entity", label: "Mätare från Home Assistant", list: "meters", placeholder: "sensor.…", hint: "Drifttimmar, km, antal cykler… för mätarstyrda planer" }] : []),
      { name: "meter_unit", label: "Mätarenhet", placeholder: "h, km, cykler", hint: "För mätarstyrda planer, t.ex. drifttimmar eller mil. Mätarställning anges på objektet." },
      { name: "notes", label: "Anteckningar", type: "textarea", full: true },
    ], a)}
    <datalist id="cats">${cats.map(c => `<option value="${esc(c)}">`).join("")}</datalist>
    <datalist id="meters">${ents.meters.map(m => `<option value="${esc(m.entity_id)}">${esc(m.name)} (${esc(m.state)} ${esc(m.unit)})</option>`).join("")}</datalist>
    <div class="modal-foot"><button onclick="closeModal()">Avbryt</button><button class="primary" id="save">Spara</button></div>`, el => {
    const ent = $("[name=meter_entity]", el), unit = $("[name=meter_unit]", el);
    if (ent) ent.onchange = () => { const m = ents.meters.find(x => x.entity_id === ent.value); if (m && !unit.value) unit.value = m.unit; };
    $("#save", el).onclick = async () => {
      const d = readForm(el);
      if (!d.name) return toast("Ange ett namn", true);
      d.parent_id = d.parent_id ? +d.parent_id : null;
      const r = edit ? await PUT(`/api/assets/${a.id}`, d) : await POST("/api/assets", d);
      toast("Sparat"); closeModal(); selAsset = r.id; location.hash = `#/objekt/${r.id}`; renderAssets(r.id);
    };
  });
}
function openMeter(a, after) {
  openModal(`<h2>Mätaravläsning – ${esc(a.name)}</h2>
    ${formHTML([{ name: "value", label: `Värde (${esc(a.meter_unit || "enhet")})`, type: "number", step: "any", required: true }], { value: a.meter_value ?? "" })}
    ${a.readings.length ? `<h3>Senaste avläsningar</h3><table>${a.readings.slice(0, 8).map(r => `<tr><td>${esc(r.ts)}</td><td class="num">${fmtNum(r.value)}</td><td>${esc(r.source)}</td></tr>`).join("")}</table>` : ""}
    <div class="modal-foot"><button onclick="closeModal()">Avbryt</button><button class="primary" id="save">Spara</button></div>`, el => {
    $("#save", el).onclick = async () => {
      const d = readForm(el);
      if (d.value === "") return;
      const r = await POST(`/api/assets/${a.id}/meter`, d);
      toast(r.created.length ? `Sparat – ${r.created.length} ny AO skapad` : "Sparat"); closeModal(); after();
    };
  });
}

/* ---------- Planer ---------- */
let planSearch = "";
async function renderPlans() {
  const plans = await GET("/api/plans");
  view.innerHTML = `<h1>Underhållsplaner <span class="actions"><button class="primary" id="new-plan">+ Plan</button></span></h1>
    <div class="tabs"><span class="hint">Förebyggande underhåll. En arbetsorder skapas automatiskt när planen är inom ledtiden.</span>
      <input class="search" id="p-search" placeholder="Sök…" value="${esc(planSearch)}"></div>
    <div class="card" style="padding:4px 8px"><table><thead><tr><th>Plan</th><th class="hide-m">Objekt</th><th class="hide-m">Intervall</th><th>Nästa</th><th class="hide-m">Senast</th></tr></thead><tbody id="p-body"></tbody></table></div>`;
  const draw = () => {
    const s = planSearch.toLowerCase();
    $("#p-body").innerHTML = plans.filter(p => !s || `${p.title} ${p.asset_name} ${p.performer}`.toLowerCase().includes(s)).map(p => {
      let next;
      if (p.trigger_type === "meter") {
        const pct = p.meter_value != null && p.next_meter ? Math.min(100, Math.max(0, 100 - (p.next_meter - p.meter_value) / p.meter_interval * 100)) : 0;
        next = p.meter_value == null ? `<span class="pill">Saknar mätarvärde</span>` :
          `${fmtNum(p.meter_value)} / ${fmtNum(p.next_meter)} ${esc(p.meter_unit)}<div class="bar"><div class="${pct >= 100 ? "over" : ""}" style="width:${pct}%"></div></div>`;
      } else next = `${fmtDate(p.next_due)} ${p.open_wo || days(p.next_due) > 60 ? "" : duePill(p.next_due)}`;
      return `<tr class="click ${p.active ? "" : "inactive"}" data-plan="${p.id}">
        <td><b>${esc(p.title)}</b>${p.open_wo ? ` <span class="pill accent">${esc(p.open_wo)}</span>` : ""}<div class="hint">${esc(p.performer || "")}${p.season_months ? " · " + seasonText(p.season_months) : ""}</div></td>
        <td class="hide-m">${esc(p.asset_name)}</td><td class="hide-m">${intervalText(p)}</td><td>${next}</td>
        <td class="hide-m">${p.trigger_type === "meter" ? (p.last_meter != null ? fmtNum(p.last_meter) + " " + esc(p.meter_unit) : "–") : fmtDate(p.last_done)}</td></tr>`;
    }).join("") || `<tr><td colspan="5" class="empty">Inga planer.</td></tr>`;
    $$("[data-plan]").forEach(r => r.onclick = () => openPlanForm(plans.find(p => p.id === +r.dataset.plan), null, renderPlans));
  };
  draw();
  $("#p-search").oninput = e => { planSearch = e.target.value; draw(); };
  $("#new-plan").onclick = () => openPlanForm(null, null, renderPlans);
}
async function openPlanForm(p, assetId, after) {
  if (!cache.assets.length) await loadAssets();
  const edit = !!(p && p.id);
  p = p || { asset_id: assetId, trigger_type: "time", interval_value: 12, interval_unit: "month", lead_days: 14, est_minutes: 30, priority: 2, active: 1, start_date: todayISO(), performer: "Själv" };
  openModal(`<h2>${edit ? "Underhållsplan" : "Ny underhållsplan"} ${p.open_wo ? `<span class="pill accent">${esc(p.open_wo)} öppen</span>` : ""}</h2>
    ${formHTML([
      { name: "title", label: "Åtgärd", full: true, required: true },
      { name: "asset_id", label: "Objekt", type: "select", options: assetOptions("Välj objekt…") },
      { name: "trigger_type", label: "Styrs av", type: "select", options: [["time", "Kalender (tid)"], ["meter", "Mätare (drifttid, km …)"]] },
      { name: "interval_value", label: "Intervall", type: "number" },
      { name: "interval_unit", label: "Enhet", type: "select", options: Object.entries(UNITS).map(([k, v]) => [k, v[1]]) },
      { name: "meter_interval", label: "Mätarintervall", type: "number", step: "any", hint: "t.ex. 200 (h). Objektet behöver en mätare." },
      { name: "season_months", label: "Bara under månader", placeholder: "t.ex. 4,5,10", hint: "Månadsnummer, kommaseparerat. Tomt = året runt" },
      { name: "start_date", label: "Första gång", type: "date", hint: "Används om planen aldrig utförts" },
      { name: "last_done", label: "Senast utförd", type: "date" },
      { name: "lead_days", label: "Skapa AO dagar innan", type: "number" },
      { name: "est_minutes", label: "Beräknad tid (min)", type: "number" },
      { name: "priority", label: "Prioritet", type: "select", options: Object.entries(PRIO) },
      { name: "performer", label: "Utförs av", list: "perf" },
      { name: "instructions", label: "Instruktion", type: "textarea", full: true },
      { name: "checklist", label: "Checklista (en punkt per rad)", type: "textarea", full: true },
      { name: "active", label: "Aktiv", type: "check" },
    ], p)}
    <datalist id="perf"><option value="Själv"><option value="Ditte"><option value="Hantverkare"><option value="Sotare"><option value="Servicefirma"></datalist>
    ${edit ? `<p class="hint">Nästa: <b>${p.trigger_type === "meter" ? `vid ${fmtNum(p.next_meter)}` : fmtDate(p.next_due)}</b> · ${intervalText(p)}</p>` : ""}
    <div class="modal-foot">${edit ? `<button class="danger left" id="del">Ta bort</button>${p.open_wo ? "" : `<button id="mk">Skapa AO nu</button>`}` : ""}
      <button onclick="closeModal()">Avbryt</button><button class="primary" id="save">Spara</button></div>`, el => {
    const tt = $("[name=trigger_type]", el);
    const sync = () => {
      const meter = tt.value === "meter";
      ["interval_value", "interval_unit", "season_months", "start_date", "last_done"].forEach(n => $(`[name=${n}]`, el).closest("label").style.display = meter ? "none" : "");
      $("[name=meter_interval]", el).closest("label").style.display = meter ? "" : "none";
    };
    tt.onchange = sync; sync();
    $("#save", el).onclick = async () => {
      const d = readForm(el);
      if (!d.title || !d.asset_id) return toast("Ange åtgärd och objekt", true);
      d.asset_id = +d.asset_id;
      if (edit) await PUT(`/api/plans/${p.id}`, d); else await POST("/api/plans", d);
      toast("Sparat"); closeModal(); after && after();
    };
    if ($("#del", el)) $("#del", el).onclick = async () => { if (confirm("Ta bort planen? Historiken finns kvar.")) { await DEL(`/api/plans/${p.id}`); closeModal(); after && after(); } };
    if ($("#mk", el)) $("#mk", el).onclick = async () => { const w = await POST(`/api/plans/${p.id}/workorder`); toast(`${w.number} skapad`); closeModal(); after && after(); };
  });
}

/* ---------- Reservdelar ---------- */
async function renderParts() {
  await loadAssets();
  const parts = await loadParts();
  view.innerHTML = `<h1>Reservdelar och förbrukning <span class="actions"><button class="primary" id="new-part">+ Artikel</button></span></h1>
    <div class="card" style="padding:4px 8px"><table><thead><tr><th>Artikel</th><th class="hide-m">Till</th><th class="hide-m">Plats</th><th class="num">I lager</th><th class="num hide-m">Min</th></tr></thead><tbody>
    ${parts.map(p => `<tr class="click" data-part="${p.id}"><td><b>${esc(p.name)}</b>${p.article_no ? `<div class="hint">${esc(p.article_no)}${p.supplier ? " · " + esc(p.supplier) : ""}</div>` : ""}</td>
      <td class="hide-m">${esc(p.used_for || "–")}</td><td class="hide-m">${esc(p.location || "–")}</td>
      <td class="num">${p.min_qty > 0 && p.qty <= p.min_qty ? `<span class="pill amber">${fmtNum(p.qty)} ${esc(p.unit)}</span>` : `${fmtNum(p.qty)} ${esc(p.unit)}`}</td>
      <td class="num hide-m">${fmtNum(p.min_qty)}</td></tr>`).join("") || `<tr><td colspan="5" class="empty">Inga artiklar.</td></tr>`}
    </tbody></table></div>`;
  $$("[data-part]").forEach(r => r.onclick = () => openPartForm(parts.find(p => p.id === +r.dataset.part)));
  $("#new-part").onclick = () => openPartForm({ unit: "st", qty: 0, min_qty: 0 });
}
function openPartForm(p) {
  const edit = !!p.id;
  const linked = new Set(String(p.asset_ids || "").split(",").filter(Boolean).map(Number));
  openModal(`<h2>${edit ? esc(p.name) : "Ny artikel"}</h2>
    ${formHTML([
      { name: "name", label: "Benämning", required: true, full: true },
      { name: "article_no", label: "Artikelnummer" }, { name: "supplier", label: "Leverantör / butik" },
      { name: "qty", label: "Antal i lager", type: "number", step: "any" }, { name: "min_qty", label: "Beställ vid (min)", type: "number", step: "any" },
      { name: "unit", label: "Enhet" }, { name: "price", label: "Pris (kr)", type: "number", step: "any" },
      { name: "location", label: "Förvaringsplats", full: true },
      { name: "notes", label: "Anteckningar", type: "textarea", full: true },
    ], p)}
    <h3>Passar till objekt</h3>
    <select id="p-assets" multiple size="7">${assetOptions().slice(1).map(o => `<option value="${o[0]}" ${linked.has(+o[0]) ? "selected" : ""}>${esc(o[1])}</option>`).join("")}</select>
    <p class="hint">Håll Ctrl/Cmd för att välja flera.</p>
    <div class="modal-foot">${edit ? `<button class="danger left" id="del">Ta bort</button>` : ""}<button onclick="closeModal()">Avbryt</button><button class="primary" id="save">Spara</button></div>`, el => {
    $("#save", el).onclick = async () => {
      const d = readForm($("form", el));
      if (!d.name) return toast("Ange benämning", true);
      d.asset_ids = [...$("#p-assets", el).selectedOptions].map(o => +o.value);
      if (edit) await PUT(`/api/parts/${p.id}`, d); else await POST("/api/parts", d);
      toast("Sparat"); closeModal(); renderParts();
    };
    if ($("#del", el)) $("#del", el).onclick = async () => { if (confirm("Ta bort artikeln?")) { await DEL(`/api/parts/${p.id}`); closeModal(); renderParts(); } };
  });
}

/* ---------- Felanmälan ---------- */
function savedName() { try { return localStorage.getItem("uh-name") || ""; } catch (e) { return ""; } }
async function renderFault() {
  await loadAssets();
  view.innerHTML = `<h1>Felanmälan</h1><div class="card fault-form">
    <p class="hint" style="margin-top:0">Något som gått sönder eller behöver åtgärdas? En avhjälpande arbetsorder skapas direkt.</p>
    ${formHTML([
      { name: "title", label: "Vad är fel?", full: true, required: true, placeholder: "t.ex. Droppar från blandaren i köket" },
      { name: "asset_id", label: "Objekt", type: "select", options: assetOptions("Vet ej / inget objekt") },
      { name: "priority", label: "Hur bråttom?", type: "select", options: [[1, "Akut / hög"], [2, "Normal"], [3, "Kan vänta"]] },
      { name: "reported_by", label: "Anmäld av", value: savedName() },
      { name: "description", label: "Beskrivning", type: "textarea", full: true },
    ], { priority: 2 })}
    <h3>Bilder</h3><p class="hint" style="margin:0 0 6px">Ta ett foto på felet, det hjälper när det ska åtgärdas.</p>
    <div id="fault-files"></div>
    <div class="modal-foot"><button class="primary" id="send">Skicka felanmälan</button></div></div>`;
  const picker = pendingPicker($("#fault-files"), "fault");
  $("#send").onclick = async () => {
    const d = readForm($("form", view));
    if (!d.title) return toast("Beskriv felet", true);
    d.asset_id = d.asset_id ? +d.asset_id : null;
    try { localStorage.setItem("uh-name", d.reported_by); } catch (e) { /* */ }
    $("#send").disabled = true;
    let w;
    try { w = await POST("/api/felanmalan", d); } catch (e) { $("#send").disabled = false; return; }
    try {
      await uploadFiles(picker.files(), `/api/workorders/${w.id}/documents`);
      toast(`${w.number} skapad`);
    } catch (e) { toast(`${w.number} skapad, men alla bilder kom inte med. Lägg till dem på arbetsordern.`, true); }
    location.hash = "#/ao";
  };
}

/* ---------- Inställningar ---------- */
const ANDROID_APP_URL = "https://github.com/sethha1/underhall/releases/latest";
let mobileTimer = null;

async function renderMobileCard() {
  const el = $("#mobil-card");
  if (!el) return;
  clearInterval(mobileTimer);
  const m = await GET("/api/mobile");
  const on = m.desktop ? m.enabled : true;
  const left = () => m.expires ? Math.max(0, Math.round((m.expires * 1000 - Date.now()) / 1000)) : 0;
  const devs = m.devices.length ? `<div class="list">${m.devices.map(d => `<div class="row" style="cursor:default"><span class="ficon">📱</span>
      <div class="main"><div class="t">${esc(d.name)}</div><div class="s">Parkopplad ${fmtDate(d.created)}${d.last_seen ? " · senast " + esc(d.last_seen.slice(0, 16)) : ""}</div></div>
      <button class="small danger" data-rmdev="${d.id}">Ta bort</button></div>`).join("")}</div>` : `<div class="empty">Inga telefoner parkopplade än.</div>`;
  el.innerHTML = `<h2 style="display:flex;align-items:center;gap:8px">📱 Mobil ${m.desktop ? `<label class="switch"><input type="checkbox" id="mob-on" ${m.enabled ? "checked" : ""}><span></span></label>` : ""}</h2>
    ${!on ? `<p class="hint" style="margin-top:0">Använd Underhåll i telefonen när den är på samma wifi som den här datorn. Slå på mobilåtkomst, så visas en QR-kod att skanna.</p>
      <p class="hint">Datorn måste vara på och Underhåll igång (ikonen vid klockan).</p>` : `
    <div class="mob-grid">
      <div class="qr">${m.qr || ""}</div>
      <div>
        ${m.lan_error ? `<p style="color:var(--red);margin-top:0">${esc(m.lan_error)}</p>` : ""}
        ${m.desktop && !m.lan_running && !m.lan_error ? `<p class="hint" style="margin-top:0">Startar nätverksservern…</p>` : ""}
        ${!m.urls.length ? `<p style="color:var(--red);margin-top:0">Hittar ingen nätverksadress. Är datorn ansluten till wifi eller nätverkskabel?</p>` : `
        <ol class="steps">
          <li>Anslut telefonen till <b>samma wifi</b> som datorn.</li>
          <li>Skanna QR-koden med <b>Underhåll-appen</b> eller telefonens kamera.</li>
          ${m.require_pairing ? `<li>Klart! Telefonen kommer ihåg kopplingen.</li>` : ""}
        </ol>
        ${m.require_pairing ? `<p class="hint">Koden gäller en telefon och i <b id="mob-left">${Math.floor(left() / 60)}:${String(left() % 60).padStart(2, "0")}</b> till. <button class="small" id="mob-new">Ny kod</button></p>` : ""}
        <p class="hint">Adress: <code>${esc(m.urls[0])}</code>${m.urls.length > 1 ? `<br>Andra adresser: ${m.urls.slice(1).map(u => `<code>${esc(u)}</code>`).join(" ")}` : ""}</p>`}
        ${m.desktop ? `<p class="hint">Första gången frågar Windows om brandväggen. Välj <b>Tillåt</b> för privata nätverk.</p>` : ""}
        <p class="hint"><a href="${ANDROID_APP_URL}" target="_blank" rel="noopener">Ladda ner Android-appen</a> · fungerar även i telefonens webbläsare.</p>
      </div>
    </div>
    ${!m.desktop ? `<label class="check hint" style="display:flex;gap:8px;align-items:center;margin:8px 0"><input type="checkbox" id="mob-req" ${m.require_pairing ? "checked" : ""}> Kräv parkoppling för telefoner och andra datorer</label>` : ""}
    <h3>Parkopplade telefoner</h3>${devs}`}
    ${m.autostart_supported ? `<label class="check" style="display:flex;gap:8px;align-items:center;margin-top:14px;font-size:14px"><input type="checkbox" id="mob-auto" ${m.autostart ? "checked" : ""}> Starta Underhåll med Windows (i bakgrunden)</label>
      <p class="hint" style="margin:4px 0 0">Bra om telefonen ska kunna nå programmet utan att du öppnar det först.</p>` : ""}`;
  if ($("#mob-on")) $("#mob-on").onchange = async e => {
    await POST("/api/mobile", { enabled: e.target.checked });
    if (e.target.checked) setTimeout(renderMobileCard, 2500);
    renderMobileCard();
  };
  if ($("#mob-req")) $("#mob-req").onchange = async e => { await POST("/api/mobile", { require_pairing: e.target.checked }); renderMobileCard(); };
  if ($("#mob-auto")) $("#mob-auto").onchange = async e => { await POST("/api/mobile", { autostart: e.target.checked }); toast(e.target.checked ? "Startar med Windows" : "Startar inte med Windows"); };
  if ($("#mob-new")) $("#mob-new").onclick = async () => { await POST("/api/mobile/new-code"); renderMobileCard(); };
  $$("[data-rmdev]", el).forEach(b => b.onclick = async () => {
    if (!confirm("Ta bort telefonen? Den kommer inte längre åt Underhåll förrän den parkopplas igen.")) return;
    await DEL(`/api/mobile/devices/${b.dataset.rmdev}`); renderMobileCard();
  });
  if (on && m.require_pairing && m.expires) {
    let devCount = m.devices.length;
    mobileTimer = setInterval(async () => {
      if (!document.body.contains(el)) return clearInterval(mobileTimer);
      const l = left();
      const span = $("#mob-left");
      if (span) span.textContent = `${Math.floor(l / 60)}:${String(l % 60).padStart(2, "0")}`;
      if (l <= 0) return renderMobileCard();
      if (l % 5 === 0) {  // ny telefon parkopplad? uppdatera listan
        const n = (await GET("/api/mobile")).devices.length;
        if (n !== devCount) { devCount = n; toast("Telefonen är parkopplad"); renderMobileCard(); }
      }
    }, 1000);
  } else if (m.desktop && m.enabled && !m.lan_running) {
    mobileTimer = setTimeout(renderMobileCard, 2000);
  }
}

async function renderSettings(arg) {
  const s = await GET("/api/settings");
  const haOn = !!(s.has_token && s.ha_url);
  const ents = haOn ? await GET("/api/ha-entities") : { todos: [] };
  haEntities._c = null;
  const base = s.public_url || location.origin;
  const haForm = `${formHTML([
          { name: "ha_url", label: "Adress till Home Assistant", placeholder: "t.ex. http://homeassistant.local:8123", full: true, hint: "Använd gärna IP-adressen, t.ex. http://192.168.1.20:8123" },
          { name: "ha_token", label: "Long-lived access token", type: "password", full: true, hint: "Skapas i HA under din profil → Säkerhet → Långlivade åtkomsttokens", placeholder: s.has_token ? "" : "Klistra in token" },
          ...(haOn ? [{ name: "ha_todo_entity", label: "Spegla arbetsordrar till att-göra-lista", type: "select", full: true,
            options: [["", "– Ingen –"], ...ents.todos.map(t => [t.entity_id, `${t.name} (${t.entity_id})`]), ...(s.ha_todo_entity && !ents.todos.find(t => t.entity_id === s.ha_todo_entity) ? [[s.ha_todo_entity, s.ha_todo_entity]] : [])],
            hint: "Skapa gärna en egen lista i HA (Lokal att göra-lista) som heter Underhåll. Avbockat i HA = klarmarkerad här." }] : []),
          { name: "ha_sync_minutes", label: "Synka var … minut", type: "number" },
          { name: "public_url", label: "Adress till detta program", placeholder: location.origin, hint: "Används i länkar från HA" },
          { name: "ha_enabled", label: "Koppling aktiv", type: "check" },
        ], { ...s, ha_enabled: s.ha_enabled ? 1 : 0 })}
        ${haOn ? `<p class="hint">Senaste synk: ${esc(s.last_sync || "aldrig")} ${s.last_sync_error ? `<br><span style="color:var(--red)">${esc(s.last_sync_error)}</span>` : ""}</p>` : ""}
        <div class="modal-foot">${haOn ? `<button id="ha-off" class="left danger">Koppla från</button>` : ""}<button id="test">Testa anslutning</button>${haOn ? `<button id="sync">Synka nu</button>` : ""}<button class="primary" id="save">Spara</button></div>`;
  view.innerHTML = `<h1>Inställningar</h1>
    ${window.UnderhallApp ? `<div class="card" style="margin-bottom:16px;display:flex;gap:10px;align-items:center;flex-wrap:wrap"><span>📱 Du använder Underhåll-appen.</span>
      <button class="small" onclick="UnderhallApp.changeServer()" style="margin-left:auto">Byt dator/server</button></div>` : ""}
    <div class="grid cols-2">
      <div class="card" id="mobil-card"><h2>📱 Mobil</h2><div class="empty">Laddar…</div></div>
      <div class="card"><h2>Säkerhetskopia</h2>
        <p class="hint" style="margin-top:0">Spara undan allt (objekt, planer, arbetsordrar, bilder och dokument) i en fil, t.ex. på ett USB-minne eller i molnet. Gör det gärna regelbundet.</p>
        <p style="display:flex;gap:8px;flex-wrap:wrap"><a class="btn primary" href="/api/backup" style="background:var(--accent);color:#fff;border-color:var(--accent)">⬇ Spara säkerhetskopia (.zip)</a>
          <label class="btn">⬆ Återställ från fil<input type="file" id="restore" accept=".zip,.db" hidden></label></p>
        <p class="hint">Återställning ersätter allt nuvarande innehåll. Det som fanns innan sparas i en undanmapp, ifall du ångrar dig.</p>
        <p class="hint">Datamapp: <code>${esc(s.data_dir || "")}</code></p>
      </div>
      <div class="card"><h2 style="display:flex;align-items:center;gap:8px">Home Assistant ${haOn ? `<span class="status-dot ${s.last_sync_error ? "err" : s.last_sync ? "ok" : ""}"></span>` : `<span class="pill">valfritt</span>`}</h2>
        ${haOn ? haForm : `<p class="hint" style="margin-top:0">Underhåll fungerar helt utan Home Assistant. Har du Home Assistant kan du koppla ihop dem: då visas underhållet som sensorer i HA, du kan bocka av uppgifter i HA-appen och få notiser, och mätarställningar (t.ex. drifttimmar) kan hämtas automatiskt.</p>
          <button id="ha-show">Koppla Home Assistant…</button><div id="ha-form" style="display:none;margin-top:14px">${haForm}</div>`}
      </div>
      ${haOn ? `<div class="card"><h2>Från Home Assistant till Underhåll</h2>
        <p class="hint" style="margin-top:0">HA kan skapa felanmälningar (t.ex. från en läckagesensor), klarmarkera AO och skicka mätarställningar. Lägg detta i <code>configuration.yaml</code> och nyckeln i <code>secrets.yaml</code> som <code>underhall_api_key</code>.</p>
        <dl class="kv"><dt>API-nyckel</dt><dd><code id="key">${esc(s.api_key)}</code> <button class="small" id="newkey">Ny nyckel</button></dd></dl>
        <pre class="code">rest_command:
  underhall_felanmalan:
    url: "${esc(base)}/api/ha/felanmalan"
    method: POST
    headers:
      X-Api-Key: !secret underhall_api_key
    content_type: "application/json"
    payload: >
      {"title": {{ title | tojson }}, "objekt": {{ (objekt | default('')) | tojson }},
       "description": {{ (description | default('')) | tojson }}, "priority": {{ priority | default(1) }}}
  underhall_klar:
    url: "${esc(base)}/api/ha/klar"
    method: POST
    headers:
      X-Api-Key: !secret underhall_api_key
    content_type: "application/json"
    payload: '{"ao": {{ ao | tojson }}}'</pre>
      </div>
      <div class="card"><h2>Sensorer i Home Assistant</h2>
        <p class="hint" style="margin-top:0">Uppdateras vid varje synk:</p>
        <table><tr><td><code>sensor.underhall_forsenade</code></td><td>Antal försenade AO</td></tr>
          <tr><td><code>sensor.underhall_kommande</code></td><td>Förfaller inom 14 dagar</td></tr>
          <tr><td><code>sensor.underhall_oppna</code></td><td>Alla öppna AO</td></tr>
          <tr><td><code>sensor.underhall_felanmalningar</code></td><td>Öppna felanmälningar</td></tr>
          <tr><td><code>sensor.underhall_lagt_lager</code></td><td>Reservdelar att köpa</td></tr>
          <tr><td><code>sensor.underhall_nasta</code></td><td>Nästa uppgift</td></tr></table>
        <p class="hint">Händelser: <code>underhall_ao_skapad</code>, <code>underhall_ao_forsenad</code>, <code>underhall_ao_klar</code></p>
      </div>` : ""}
      <div class="card"><h2>Händelselogg</h2><div id="log" style="max-height:260px;overflow:auto;font-size:13px"></div>
        <p class="hint">Underhåll version ${esc(s.version)}</p>
      </div>
    </div>`;
  const form = $("form", view);
  const saveHa = async () => { await PUT("/api/settings", readForm(form)); };
  if ($("#ha-show")) $("#ha-show").onclick = () => { $("#ha-form").style.display = ""; $("#ha-show").style.display = "none"; };
  $("#save").onclick = async () => { await saveHa(); toast("Sparat"); haEntities._c = null; setupInfo = null; renderSettings(); };
  $("#test").onclick = async () => {
    await saveHa();
    const r = await POST("/api/settings/test");
    toast(r.ok ? `Ansluten: ${r.message}` : `Fel: ${r.message}`, !r.ok);
    if (r.ok && !haOn) renderSettings();
  };
  if ($("#sync")) $("#sync").onclick = async () => {
    const r = await POST("/api/sync");
    toast(r.error ? `Fel: ${r.error}` : `Synkat${r.ha ? " med HA" : ""}${r.created.length ? ` – ${r.created.length} nya AO` : ""}`, !!r.error);
    renderSettings();
  };
  if ($("#ha-off")) $("#ha-off").onclick = async () => {
    if (!confirm("Koppla från Home Assistant? Adress och token tas bort här (sensorerna i HA försvinner vid nästa omstart av HA).")) return;
    await PUT("/api/settings", { ha_url: "", ha_token: "", ha_todo_entity: "", clear_token: true });
    toast("Bortkopplad"); setupInfo = null; renderSettings();
  };
  if ($("#newkey")) $("#newkey").onclick = async () => { if (confirm("Skapa ny nyckel? Den gamla slutar fungera.")) { await POST("/api/settings/new-api-key"); renderSettings(); } };
  $("#restore").onchange = async e => {
    const f = e.target.files[0]; e.target.value = "";
    if (!f) return;
    if (!confirm(`Återställa från ${f.name}?\n\nAllt nuvarande innehåll ersätts. (Det sparas i en undanmapp ifall du ångrar dig.)`)) return;
    const fd = new FormData(); fd.append("file", f);
    toast("Återställer…");
    const r = await api("POST", "/api/restore", fd);
    toast(`Återställt – ${r.assets} objekt`);
    cache = { assets: [], parts: [] };
    location.hash = "#/"; route();
  };
  renderMobileCard().then(() => { if (arg === "mobil") $("#mobil-card").scrollIntoView({ behavior: "smooth" }); });
  const log = await GET("/api/log");
  $("#log").innerHTML = log.map(l => `<div style="padding:3px 0;border-bottom:1px solid var(--line);${l.level === "error" ? "color:var(--red)" : ""}"><span class="hint">${esc(l.ts)}</span> ${esc(l.message)}</div>`).join("") || `<div class="empty">Tom</div>`;
}

/* ---------- Startguide (första start) ---------- */
async function renderSetup(info) {
  const desc = {
    villa: "Hus med tak, fasad, fönster, VVS, ventilation, värme, el, brandskydd, vitvaror, tomt och teknik.",
    lagenhet: "Lägenhet eller bostadsrätt: ventilation, golvbrunn, el, brandskydd, fönster, balkong och vitvaror.",
  };
  $$(".side a").forEach(a => a.classList.remove("active"));
  view.innerHTML = `<h1>Välkommen till Underhåll</h1>
    <div class="card" style="max-width:820px">
      <p style="margin-top:0">Håll koll på underhållet av ditt hem och dina saker: <b>objekt</b> (det du äger), <b>underhållsplaner</b> som påminner i tid, <b>arbetsordrar</b> med checklistor och bilder, <b>felanmälan</b> och <b>reservdelar</b>.</p>
      <p>Vill du börja med en färdig mall? Du kan ändra, ta bort och lägga till allt efteråt.</p>
      <div class="grid cols-3 setup-grid">
        ${info.templates.map(t => `<button class="setup-choice" data-t="${t.key}"><span class="si">${t.key === "villa" ? "🏡" : "🏢"}</span><b>${esc(t.label)}</b>
          <span class="hint">${desc[t.key] || ""}</span><span class="hint">${t.assets} objekt · ${t.plans} underhållsplaner</span></button>`).join("")}
        <button class="setup-choice" data-t="tom"><span class="si">📄</span><b>Börja tomt</b><span class="hint">Lägg in dina egna objekt och planer från början.</span></button>
      </div>
      <p class="hint" style="margin-bottom:0">Har du en säkerhetskopia från en annan dator? <label class="btn small" style="margin-left:4px">Återställ från fil<input type="file" id="setup-restore" accept=".zip,.db" hidden></label></p>
    </div>`;
  $$("[data-t]").forEach(b => b.onclick = async () => {
    $$("[data-t]").forEach(x => x.disabled = true);
    await POST("/api/setup", { template: b.dataset.t });
    toast(b.dataset.t === "tom" ? "Klart – lägg till ditt första objekt" : "Mallen är inläst");
    location.hash = b.dataset.t === "tom" ? "#/objekt" : "#/";
    route();
  });
  $("#setup-restore").onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    const fd = new FormData(); fd.append("file", f);
    toast("Återställer…");
    const r = await api("POST", "/api/restore", fd);
    toast(`Återställt – ${r.assets} objekt`); location.hash = "#/"; route();
  };
}

// Livstecken till servern (Windows-appen stänger av sig när fönstret varit stängt en stund)
setInterval(() => fetch("/api/ping").catch(() => {}), 20000);

route();
