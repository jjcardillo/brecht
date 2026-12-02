const $app = document.getElementById("app");
const $crumb = document.getElementById("crumb");
// Brecht: a screenwriting app. Its first page lists your scripts; a script opens on its page, and everything saves
// into that script's own folder.
const LOGIN = "/login";
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const api = async (url, opts = {}) => {
  const r = await fetch(url, { headers: { "Content-Type": "application/json" }, ...opts });
  if (r.status === 401) { location.href = LOGIN; throw new Error("Please sign in."); }
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
};

// Who's signed in: the owner sees everything; a collaborator, the projects shared with them.
let ME = { name: "", role: "" };
const isOwner = () => ME.role === "owner";
async function whoAmI() {
  ME = await api("/api/me");
  document.getElementById("me").innerHTML = `${esc(ME.name)} · <a href="#" id="signout">Sign out</a>`;
  document.getElementById("signout").onclick = async (e) => { e.preventDefault(); await post("/api/logout"); location.href = LOGIN; };
}
const put = (url, body) => api(url, { method: "PUT", body: JSON.stringify(body) });
const post = (url, body) => api(url, { method: "POST", body: JSON.stringify(body || {}) });

function askYesNo(question, yes = "Yes", no = "No") {
  return new Promise((done) => {
    const box = document.createElement("div"); box.className = "ask-overlay";
    box.innerHTML = `<div class="ask-box" role="dialog" aria-modal="true"><p>${esc(question)}</p><div class="row"><button class="primary ask-yes">${esc(yes)}</button><button class="ask-no">${esc(no)}</button></div></div>`;
    const end = (v) => { document.removeEventListener("keydown", key, true); box.remove(); done(v); };
    const key = (ev) => { if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); end(false); } else if (ev.key === "Enter") { ev.preventDefault(); ev.stopPropagation(); end(true); } };
    box.querySelector(".ask-yes").onclick = () => end(true); box.querySelector(".ask-no").onclick = () => end(false);
    box.onclick = (ev) => ev.target === box && end(false);
    document.addEventListener("keydown", key, true); document.body.appendChild(box); box.querySelector(".ask-yes").focus();
  });
}

// The history of a draft, like the version history of a writing tool: past versions by day (kept every 10 minutes
// while writing, whenever the writer saves, pulls or moves something, and before going back), each readable as
// script pages; go back to one (what it replaces is kept first, so that can be undone too) or make it a new draft.
async function historyWindow(pid, d, done) {
  const { versions, older = 0 } = await api(`/api/p/${pid}/script/history/${d.id}`);
  const box = document.createElement("div"); box.className = "ask-overlay sx-modal";
  const day = (iso) => new Date(iso).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
  const time = (iso) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  let last = "";
  const rowsHtml = (list) => { last = ""; return list.map((v) => { const g = day(v.at) !== last ? `<div class="sx-pick-g">${esc(day(v.at))}</div>` : ""; last = day(v.at);
    return `${g}<button class="sx-hist-row" data-v="${esc(v.id)}"><b>${time(v.at)}</b><span>${esc(v.why || "")}</span><span class="muted">${v.words.toLocaleString("en-GB")} words · ${v.scenes} scenes</span></button>`; }).join(""); };
  box.innerHTML = `<div class="sx-modal-box sx-histbox" role="dialog" aria-modal="true" aria-label="History">
    <div class="sx-modal-top"><b>History of ${esc(d.name || "this draft")}</b><span class="muted">${versions.length} version${versions.length === 1 ? "" : "s"}</span><span class="spacer"></span><button class="sx-x" title="Close">×</button></div>
    <div class="sx-hist"><div class="sx-hist-list">${rowsHtml(versions) || `<p class="muted">No past versions yet. One is kept every 10 minutes while you write, and whenever you press Save.</p>`}
        ${older ? `<details class="sx-hist-older"><summary>Older versions, kept on this Mac (${older})</summary><p class="muted">More than 30 days old: moved out of the app to the project's drafts folder, compressed. They open the same way.</p><div id="sxh-older"><p class="muted">Loading…</p></div></details>` : ""}</div>
      <div class="sx-hist-view"><div class="sx-hist-bar" hidden><span id="sxh-what"></span><span class="spacer"></span><button id="sxh-new">Make it a new draft</button><button class="primary" id="sxh-back">Go back to this version</button></div>
        <div class="sx-hist-read" id="sxh-read"><p class="muted">Choose a version to read it.</p></div></div></div></div>`;
  document.body.appendChild(box);
  const $ = (q) => box.querySelector(q);
  const close = () => { box.remove(); document.removeEventListener("keydown", key, true); window.removeEventListener("hashchange", close); };
  const key = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
  $(".sx-x").onclick = close; box.onclick = (e) => { if (e.target === box) close(); };
  document.addEventListener("keydown", key, true); window.addEventListener("hashchange", close);
  // A version drawn as script pages (one long sheet), read only.
  const render = (doc) => (doc?.content || []).map((n) => n.type === "dual" ? `<div class="sx-dual">${(n.content || []).map((sp) => `<div class="sx-speech">${render(sp)}</div>`).join("")}</div>`
    : `<p class="sx-${esc(n.type)}">${esc((n.content || []).map((t) => t.text || "").join(""))}</p>`).join("");
  let chosen = null;
  const wire = (root) => root.querySelectorAll("[data-v]").forEach((b) => (b.onclick = async () => {
    box.querySelectorAll(".sx-hist-row.on").forEach((x) => x.classList.remove("on")); b.classList.add("on");
    chosen = await api(`/api/p/${pid}/script/history/${d.id}/${b.dataset.v}`); chosen.id = b.dataset.v;
    $(".sx-hist-bar").hidden = false; $("#sxh-what").textContent = `${day(chosen.at)}, ${time(chosen.at)}`;
    $("#sxh-read").innerHTML = `<div class="sx-sheet sx-page sx-hist-sheet"><div class="ProseMirror">${render(chosen.doc)}</div></div>`;
  }));
  wire(box);
  const od = $(".sx-hist-older");
  if (od) od.ontoggle = async () => {
    if (!od.open || od.dataset.loaded) return;
    od.dataset.loaded = "1";
    const r = await api(`/api/p/${pid}/script/history/${d.id}?older=true`);
    $("#sxh-older").innerHTML = rowsHtml(r.versions); wire($("#sxh-older"));
  };
  $("#sxh-back").onclick = async () => {
    if (!chosen || !(await askYesNo(`Go back to the version of ${day(chosen.at)}, ${time(chosen.at)}? What's there now is kept in the history first, so you can come back to it.`, "Go back", "Cancel"))) return;
    await post(`/api/p/${pid}/script/history/${d.id}/${chosen.id}/restore`); close(); done("reload");
  };
  $("#sxh-new").onclick = async () => {
    if (!chosen) return;
    await post(`/api/p/${pid}/script/drafts`, { doc: chosen.doc }); close(); done("reload");
  };
}

// ---------- the script out and in (Export, Import) ----------
function exportWindow(pid, d, set) {
  const box = document.createElement("div"); box.className = "ask-overlay sx-modal";
  box.innerHTML = `<div class="sx-modal-box sx-export" role="dialog" aria-modal="true" aria-label="Export the script">
    <div class="sx-modal-top"><b>Export ${esc(d.name)}</b><span class="spacer"></span><button class="sx-x" title="Close">×</button></div>
    <div class="sx-modal-all">
      <label class="sx-opt"><input type="radio" name="fmt" value="pdf" checked> <span><b>PDF</b>, to print or send. Laid out to the industry standard: Courier 12, US Letter, (MORE) and (CONT'D) at page breaks.</span></label>
      <label class="sx-opt"><input type="radio" name="fmt" value="fountain"> <span><b>Fountain</b>, to open in Beat, Highland or Slugline (plain text: notes and sections come too).</span></label>
      <label class="sx-opt"><input type="radio" name="fmt" value="fdx"> <span><b>Final Draft</b> (.fdx), for Final Draft, WriterDuet, Fade In and most production software.</span></label>
      <div class="sx-pdfopts">
        <label>Page size <select id="ex-page"><option value="letter">US Letter (the standard)</option><option value="a4">A4</option></select></label>
        <label><input type="checkbox" id="ex-num"> Scene numbers in the margins (for a shooting script; leave off for a script you send out)</label>
        <label><input type="checkbox" id="ex-tp" checked> Title page</label>
        <label><input type="checkbox" id="ex-contd"> Add (CONT'D) when the same person speaks again after action in a scene</label>
      </div>
      <p class="muted">Notes, sections and synopses never print.</p>
      <div class="row"><button class="primary" id="ex-go">Export</button><button class="sx-close">Cancel</button></div></div></div>`;
  const $ = (q) => box.querySelector(q);
  $("#ex-page").value = set.page || "letter"; $("#ex-num").checked = !!set.scene_numbers; $("#ex-contd").checked = set.contd !== false;
  const close = () => { box.remove(); document.removeEventListener("keydown", key, true); };
  const key = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
  box.querySelectorAll("[name=fmt]").forEach((r) => (r.onchange = () => ($(".sx-pdfopts").hidden = r.value !== "pdf" || !r.checked)));
  $("#ex-go").onclick = async () => {
    const fmt = box.querySelector("[name=fmt]:checked").value;
    const opts = { page: $("#ex-page").value, scene_numbers: $("#ex-num").checked, contd: $("#ex-contd").checked };
    Object.assign(set, await put(`/api/p/${pid}/script/settings`, opts).catch(() => opts));
    const url = `/api/p/${pid}/script/export?fmt=${fmt}&draft=${encodeURIComponent(d.id)}&page=${opts.page}&scene_numbers=${opts.scene_numbers ? 1 : 0}&title_page=${$("#ex-tp").checked ? 1 : 0}`;
    if (fmt === "pdf") window.open(url, "_blank");
    else { const a = document.createElement("a"); a.href = url; a.download = ""; document.body.appendChild(a); a.click(); a.remove(); }
    close();
  };
  $(".sx-x").onclick = close; $(".sx-close").onclick = close; box.onclick = (e) => { if (e.target === box) close(); };
  document.addEventListener("keydown", key, true); document.body.appendChild(box);
}

function importScript(pid, done) {
  const input = document.createElement("input");
  input.type = "file"; input.accept = ".fountain,.fdx,.txt,.spmd,.md,text/plain";
  input.onchange = async () => {
    const f = input.files[0]; if (!f) return;
    const fd = new FormData(); fd.append("file", f);
    const r = await fetch(`/api/p/${pid}/script/import`, { method: "POST", body: fd });
    if (!r.ok) return alert((await r.json().catch(() => ({}))).detail || "That file couldn't be read.");
    const j = await r.json();
    alert(`“${f.name}” is now ${j.draft.name}. Your other drafts are as they were (switch between them in the Drafts menu).`);
    done();
  };
  input.click();
}

// ---------- Notes on the script: post-its beside the page (scriptnotes.py) ----------
// Each writer has a colour; open notes light their words in it. A note can be replied to, marked Done, Dismissed or
// kept for the Next draft, and opened again; nothing is deleted. Notes never print.
const NOTE_COLOURS = [["#FAC775", "#633806"], ["#9FE1CB", "#085041"], ["#B5D4F4", "#0C447C"], ["#F4C0D1", "#72243E"], ["#C0DD97", "#27500A"], ["#CECBF6", "#3C3489"], ["#F5C4B3", "#712B13"]];
const NOTE_FILTERS = [["open", "Open"], ["next", "Next draft"], ["done", "Done"], ["dismissed", "Dismissed"]];
function noteColour(name, order) {
  let i = order.indexOf(name);
  if (i < 0) { order.push(name); i = order.length - 1; }
  return NOTE_COLOURS[i % NOTE_COLOURS.length];
}
function notesPanel(el, pid, d, { ed, save, show }) {
  let all = [], me = "", filter = "open", pending = null, focusIds = [], order = [];
  const style = document.getElementById("sx-note-css") || document.head.appendChild(Object.assign(document.createElement("style"), { id: "sx-note-css" }));
  const when = (iso) => { const t = new Date(iso); return isNaN(t) ? "" : t.toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }); };
  const paint = () => {
    // The order of writers fixes their colours: the owner first, then each writer as they first appear.
    all.forEach((n) => noteColour(n.author, order));
    style.textContent = all.filter((n) => n.status === "open" || n.status === "next").map((n) => {
      const [bg, ink] = noteColour(n.author, order), q = CSS.escape(n.id);
      return n.status === "open" ? `.sx-page [data-note="${q}"] { background: ${bg}; color: ${ink}; border-radius: 2px; cursor: pointer; }`
        : `.sx-page [data-note="${q}"] { text-decoration: underline dashed ${bg}; text-underline-offset: 3px; cursor: pointer; }`;
    }).join("\n") + `\n.sx-page .sx-nm-flash { outline: 3px solid #EF9F27; outline-offset: 1px; }`;
  };
  const load = async () => {
    const r = await api(`/api/p/${pid}/script/notes?draft=${encodeURIComponent(d.id)}`).catch(() => ({ notes: [], me: "" }));
    all = r.notes || []; me = r.me || "";
    if (!order.length && me) order.push(me);
    paint();
    if (!el.hidden) draw();
  };
  const postit = (n) => {
    const [bg, ink] = noteColour(n.author, order), spots = ed.noteSpots(), cut = n.on !== "draft" && !spots[n.id];
    const btn = (k, label, title = "") => `<button data-act="${k}" data-id="${esc(n.id)}" title="${esc(title)}">${label}</button>`;
    return `<div class="sx-postit ${focusIds.includes(n.id) ? "focus" : ""}" data-note-card="${esc(n.id)}" style="background:${bg};color:${ink}">
      <div class="sx-postit-top">${esc(n.author)} · ${esc(when(n.at))}${n.carried_from ? " · from the last draft" : ""}${n.carried_to ? " · carried into the next draft" : ""}${n.status !== "open" ? ` · <b>${esc(NOTE_FILTERS.find(([k]) => k === n.status)[1])}</b>` : ""}</div>
      ${n.on === "draft" ? `<div class="sx-postit-on">On the whole draft</div>` : `<button class="sx-postit-on link" data-act="go" data-id="${esc(n.id)}" title="Show it in the script">${n.on === "scene" ? "Scene: " : ""}“${esc(n.quote.length > 90 ? n.quote.slice(0, 90) + "…" : n.quote)}”</button>${cut ? `<div class="sx-postit-cut">The words it was on have been cut from the script.</div>` : ""}`}
      <div class="sx-postit-text" data-text="${esc(n.id)}">${esc(n.text).replace(/\n/g, "<br>") || "<i>(no words)</i>"}</div>
      ${(n.replies || []).map((r) => `<div class="sx-postit-reply" style="border-color:${ink}"><span>${esc(r.author)} · ${esc(when(r.at))}</span><br>${esc(r.text).replace(/\n/g, "<br>")}</div>`).join("")}
      <div class="sx-postit-do">${btn("reply", "Reply")}${n.status === "open" ? btn("done", "Done", "Dealt with") + btn("dismissed", "Dismiss", "Not taking this one") + btn("next", "Next draft", "Keep it for the next draft: it opens again there") : btn("open", "Reopen")}${n.author === me ? btn("edit", "Edit") : ""}</div>
      <div class="sx-postit-form" data-form="${esc(n.id)}" hidden><textarea rows="3"></textarea><div class="row"><button class="primary" data-act="send" data-id="${esc(n.id)}">Save</button><button data-act="cancel" data-id="${esc(n.id)}">Cancel</button></div></div></div>`;
  };
  const draw = () => {
    const spots = ed.noteSpots(), pos = (n) => (n.on === "draft" ? -1 : spots[n.id]?.from ?? 1e12);
    const count = (k) => all.filter((n) => n.status === k).length;
    const list = all.filter((n) => n.status === filter).sort((a, b) => pos(a) - pos(b) || a.at.localeCompare(b.at));
    el.innerHTML = `<div class="sx-notes-top"><div class="sx-notes-filters">${NOTE_FILTERS.map(([k, l]) => `<button data-filter="${k}" class="${k === filter ? "on" : ""}">${l} ${count(k)}</button>`).join("")}</div>
        <button id="sxn-draft" class="link" title="A note about the draft as a whole">+ Note on the whole draft</button></div>
      ${pending ? `<div class="sx-postit new" style="background:${noteColour(me, order)[0]};color:${noteColour(me, order)[1]}"><div class="sx-postit-top">${esc(me)} · new note</div>
        <div class="sx-postit-on">${pending.on === "draft" ? "On the whole draft" : `${pending.on === "scene" ? "Scene: " : ""}“${esc(pending.quote.slice(0, 90))}”`}</div>
        <textarea id="sxn-text" rows="3" placeholder="Your note"></textarea><div class="row"><button class="primary" id="sxn-save">Save note</button><button id="sxn-cancel">Cancel</button></div></div>` : ""}
      ${list.map(postit).join("") || (pending ? "" : `<p class="muted sx-notes-empty">${filter === "open" ? "No open notes. Select some words and press Note (⌘⇧M), or put the cursor in a scene to note the whole scene." : "None."}</p>`)}
      <p class="muted sx-notes-foot">Each writer has their own colour. Notes never print, and nothing here is ever deleted.</p>`;
    el.querySelectorAll("[data-filter]").forEach((b) => (b.onclick = () => { filter = b.dataset.filter; draw(); }));
    el.querySelector("#sxn-draft").onclick = () => { if (pending) return; pending = { id: newId(), on: "draft", quote: "" }; filter = "open"; draw(); el.querySelector("#sxn-text")?.focus(); };
    if (pending) {
      const t = el.querySelector("#sxn-text");
      el.querySelector("#sxn-save").onclick = async () => {
        if (!t.value.trim()) { t.placeholder = "Write the note first"; t.focus(); return; }
        const p = pending;
        await save();
        const n = await post(`/api/p/${pid}/script/notes`, { draft: d.id, id: p.id, on: p.on, quote: p.quote, text: t.value }).catch((e) => { alert(e.message); return null; });
        if (!n) return;
        pending = null; all.push(n); paint(); draw();
      };
      el.querySelector("#sxn-cancel").onclick = () => { if (pending.on !== "draft") ed.removeNote(pending.id); pending = null; draw(); };
    }
    el.querySelectorAll("[data-act]").forEach((b) => (b.onclick = async () => {
      const id = b.dataset.id, n = all.find((x) => x.id === id), act = b.dataset.act, form = el.querySelector(`[data-form="${CSS.escape(id)}"]`);
      if (act === "go") { if (!ed.goToNote(id)) alert("The words this note was on have been cut from the script."); return; }
      if (act === "reply" || act === "edit") { form.hidden = false; form.dataset.mode = act; const ta = form.querySelector("textarea"); ta.value = act === "edit" ? n.text : ""; ta.placeholder = act === "edit" ? "" : "Your reply"; ta.focus(); return; }
      if (act === "cancel") { form.hidden = true; return; }
      let r = null;
      if (act === "send") {
        const text = form.querySelector("textarea").value;
        if (!text.trim()) { form.querySelector("textarea").focus(); return; }
        r = form.dataset.mode === "edit" ? await put(`/api/p/${pid}/script/notes/${id}`, { text }).catch((e) => alert(e.message))
          : await post(`/api/p/${pid}/script/notes/${id}/reply`, { text }).catch((e) => alert(e.message));
      } else r = await put(`/api/p/${pid}/script/notes/${id}`, { status: act }).catch((e) => alert(e.message));
      if (r) { all = all.map((x) => (x.id === r.id ? r : x)); paint(); draw(); }
    }));
  };
  const newId = () => "n" + [...crypto.getRandomValues(new Uint8Array(5))].map((x) => x.toString(16).padStart(2, "0")).join("");
  return {
    load, draw,
    // Note button: mark the words (or the scene) and open a new post-it to write in.
    start() {
      if (pending) { show(); el.querySelector("#sxn-text")?.focus(); return true; }
      const id = newId(), got = ed.addNote(id);
      if (!got) return false;
      pending = { id, ...got }; filter = "open"; show(); draw(); el.querySelector("#sxn-text")?.focus();
      return true;
    },
    // A click on highlighted words: their notes, shown and lit.
    focus(ids) {
      const known = all.filter((n) => ids.includes(n.id));
      if (!known.length) return;
      focusIds = ids; filter = known[0].status; show(); draw();
      el.querySelector(`[data-note-card="${CSS.escape(known[0].id)}"]`)?.scrollIntoView({ block: "nearest" });
      setTimeout(() => { focusIds = []; el.querySelectorAll(".sx-postit.focus").forEach((x) => x.classList.remove("focus")); }, 1800);
    },
  };
}

// ---------- Tips: suggestions and criticism on the script so far ----------
// The machine's notes (scriptcheck.py): one to start with, then the rest by area; each names whose rule it is, and can
// be put aside as "noted, intentional". Claude's notes (asked for here, done by the standing chat) show below them.
const TIP_AREAS = ["Structure", "Scenes", "Action", "Dialogue", "Characters", "Format"];
const MODES = [["classical", "Classical (three acts, page targets)"], ["art", "Art cinema (looser; structure notes become questions)"],
  ["ensemble", "Ensemble (many leads)"], ["nonlinear", "Out of order (flashbacks, broken time)"]];
function tipsPanel(el, pid, d, set, { goTo, save }) {
  let data = null, open = new Set(), loading = false, again = false;
  // The method picker: pick a method (a person, book or set of rules), then what to do with it. Claude answers.
  let meth = null, pick = { method: "mckee", action: "judge", other: "", method2: "mckee", other2: "" };
  api(`/api/script/methods`).then((m) => { meth = m; if (data) { const f = el.querySelector("#tp-focus")?.value || ""; draw(); restorePick(); el.querySelector("#tp-focus").value = f; } }).catch(() => {});
  const methodOptions = (sel) => {
    const groups = [];
    meth.methods.forEach((m) => { let g = groups.find((x) => x[0] === m.group); if (!g) groups.push((g = [m.group, []])); g[1].push(m); });
    return groups.map(([g, ms]) => `<optgroup label="${esc(g)}">${ms.map((m) => `<option value="${esc(m.id)}" ${m.id === sel ? "selected" : ""} title="${esc(m.source)}">${esc(m.name)}</option>`).join("")}</optgroup>`).join("")
      + `<option value="other" ${sel === "other" ? "selected" : ""}>Someone else…</option>`;
  };
  const methodHtml = () => !meth ? "" : `<div class="sx-method">
      <h4 class="sx-tips-h">Read it through one method</h4>
      <p class="muted">Pick a writer, book or set of rules, then what to do with it. Claude answers here, like the notes.</p>
      <label>Method <select id="tp-method">${methodOptions(pick.method)}</select></label>
      <input id="tp-other" placeholder="Name of the writer, book or method" ${pick.method === "other" ? "" : "hidden"}>
      <label>Do <select id="tp-action">${meth.actions.map((a) => `<option value="${esc(a.id)}" ${a.id === pick.action ? "selected" : ""}>${esc(a.label)}</option>`).join("")}</select></label>
      <span id="tp-with" ${pick.action === "compare" ? "" : "hidden"}><label>with <select id="tp-method2">${methodOptions(pick.method2)}</select></label>
      <input id="tp-other2" placeholder="Name of the writer, book or method" ${pick.method2 === "other" ? "" : "hidden"}></span>
      <div class="row"><button id="tp-method-go">Ask Claude</button></div></div>`;
  const keepPick = () => { const v = (id) => el.querySelector(id)?.value; if (el.querySelector("#tp-method")) Object.assign(pick, { method: v("#tp-method"), action: v("#tp-action"), other: v("#tp-other"), method2: v("#tp-method2"), other2: v("#tp-other2") }); return pick; };
  const restorePick = () => { const o = el.querySelector("#tp-other"), o2 = el.querySelector("#tp-other2"); if (o) o.value = pick.other; if (o2) o2.value = pick.other2; };
  const tipHtml = (t, first) => `<div class="sx-tip ${t.size}" data-tip="${esc(t.id)}">
      <p class="sx-tip-say">${t.page ? `<span class="sx-tip-page">p. ${t.page}</span>` : ""}${esc(t.say)}</p>
      ${first || t.size === "big" ? `<p class="sx-tip-why">${esc(t.why)}</p>` : ""}
      <p class="sx-tip-fix"><b>Try:</b> ${esc(t.fix)}</p>
      ${t.items ? `<details class="sx-tip-items"><summary>Where (${t.items.length})</summary>${t.items.map((x) => `<button class="link" data-go="${x.at ?? ""}">${x.page ? `p. ${x.page}: ` : ""}${esc(x.say)}</button>`).join("")}</details>` : ""}
      <p class="sx-tip-src">${esc(t.source)}</p>
      <div class="sx-tip-do">${t.at != null ? `<button data-go="${t.at}">Show me</button>` : ""}<button data-dismiss="${esc(t.id)}" title="Hide this note for this script (you can bring it back)">Noted, intentional</button></div></div>`;
  const stat = (s) => !s.pages ? "" : `<details class="sx-stats"><summary>The script in numbers</summary>
      <p>${s.pages} page${s.pages === 1 ? "" : "s"} (about ${s.minutes} minute${s.minutes === 1 ? "" : "s"} on screen) · ${s.scenes} scene${s.scenes === 1 ? "" : "s"} · ${s.words.toLocaleString("en-GB")} words · ${s.dialogue_share}% dialogue</p>
      ${s.characters.length ? `<table><tr><th>Who speaks</th><th>Speeches</th><th>Words</th><th>First</th></tr>${s.characters.slice(0, 15).map((c) => `<tr><td>${esc(c.name)}</td><td>${c.speeches}</td><td>${c.words}</td><td>p. ${c.first_page}</td></tr>`).join("")}</table>` : ""}
      <p>${Object.entries(s.int_ext).map(([k, v]) => `${esc(k)} ${v}`).join(" · ")}${Object.keys(s.day_night).length ? " — " + Object.entries(s.day_night).map(([k, v]) => `${esc(k)} ${v}`).join(" · ") : ""}</p>
      ${s.longest.length ? `<p>Longest scenes: ${s.longest.slice(0, 3).map((x) => `<button class="link" data-go="${x.at}">${x.n}. ${esc(x.heading || "no heading")} (${Math.floor(x.eighths / 8) ? Math.floor(x.eighths / 8) + " " : ""}${x.eighths % 8 ? x.eighths % 8 + "/8" : ""} pp.)</button>`).join(", ")}</p>` : ""}</details>`;
  const claudeHtml = (c) => `<div class="sx-claude ${c.status === "done" ? "done" : ""}"><p><b>${esc(c.title)}</b> <span class="muted">${c.status === "done" ? `written ${esc((c.answered_at || "").slice(0, 10))}` : c.status === "waiting" ? "waiting for Claude" : esc(c.status)}</span></p>
      ${c.answer ? `<div class="sx-claude-text">${esc(c.answer).replace(/\n/g, "<br>")}</div>` : c.status === "waiting" ? `<p class="muted">It's on the For Claude list. A Claude Code chat opened in Brecht's folder picks it up, and the notes appear here.</p>` : ""}</div>`;
  const draw = () => {
    if (!data) { el.innerHTML = `<p class="muted">Reading the script…</p>`; return; }
    const tips = data.tips || [], byArea = {};
    tips.forEach((t) => (byArea[t.area] = byArea[t.area] || []).push(t));
    const first = tips[0];
    el.innerHTML = `<div class="sx-tips-top"><label>Read the structure as <select id="tp-mode">${MODES.map(([k, l]) => `<option value="${k}" ${k === (data.mode || set.mode) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label></div>
      ${tips.length ? `<h4 class="sx-tips-h">Start with this</h4>${tipHtml(first, true)}
        <h4 class="sx-tips-h">Everything else (${tips.length - 1})</h4>
        ${TIP_AREAS.filter((a) => byArea[a]).map((a) => `<details data-area="${a}" ${open.has(a) ? "open" : ""}><summary>${a} <i>${byArea[a].filter((t) => t !== first).length}</i></summary>${byArea[a].filter((t) => t !== first).map((t) => tipHtml(t)).join("") || `<p class="muted">Only the one above.</p>`}</details>`).join("")}`
      : `<p class="sx-tips-none">Nothing for the machine to flag${data.stats?.pages ? " so far" : ""}. ${data.stats?.pages < 3 ? "Write a few pages and look again." : "Ask Claude below for the notes a person would give."}</p>`}
      ${data.dismissed ? `<p class="muted">${data.dismissed} note${data.dismissed === 1 ? "" : "s"} put aside as intentional. <button class="link" id="tp-undismiss">Bring them back</button></p>` : ""}
      ${stat(data.stats || {})}
      <h4 class="sx-tips-h">Notes from Claude</h4>
      <p class="muted">The machine counts and spots patterns. For judgement (does each scene turn, who wants what, is the dialogue on the nose), ask Claude. It reads the whole draft as it is when you ask.</p>
      <textarea id="tp-focus" rows="2" placeholder="Anything in particular? (optional: “the opening ten pages”, “is Rose active enough?”)"></textarea>
      <div class="row"><button id="tp-ask">Ask Claude for notes</button><button id="tp-demolish" title="The most serious problems, worst first, one at a time, with no fixes offered: you find them.">Toughest problems, one at a time</button></div>
      ${methodHtml()}
      ${(data.claude || []).map(claudeHtml).join("")}
      <p class="muted sx-tips-foot">The rules come from Syd Field, Robert McKee, Blake Snyder, John Truby, David Mamet, William Goldman, Billy Wilder, Linda Seger, Karl Iglesias, Trey Parker and Matt Stone, and readers' practice. Each note says whose. They are habits of the trade, not laws: put aside any that don't fit your film.</p>`;
    el.querySelectorAll("details[data-area]").forEach((x) => (x.ontoggle = () => (x.open ? open.add(x.dataset.area) : open.delete(x.dataset.area))));
    el.querySelectorAll("[data-go]").forEach((b) => (b.onclick = () => { if (b.dataset.go !== "") goTo(Number(b.dataset.go)); }));
    el.querySelectorAll("[data-dismiss]").forEach((b) => (b.onclick = async () => {
      const t = (data.tips || []).find((x) => x.id === b.dataset.dismiss), ids = t?.items ? [t.id, ...t.items.map((x) => x.id)] : [b.dataset.dismiss];
      set.dismissed = [...new Set([...(set.dismissed || []), ...ids])];
      await put(`/api/p/${pid}/script/settings`, { dismissed: set.dismissed }).catch((e) => alert(e.message)); load();
    }));
    el.querySelector("#tp-undismiss")?.addEventListener("click", async () => { set.dismissed = []; await put(`/api/p/${pid}/script/settings`, { dismissed: [] }); load(); });
    el.querySelector("#tp-mode").onchange = async (e) => { set.mode = e.target.value; await put(`/api/p/${pid}/script/settings`, { mode: set.mode }); load(); };
    const ask = async (how) => {
      await save();
      const focus = el.querySelector("#tp-focus").value;
      const r = await post(`/api/p/${pid}/script/ask-notes`, { draft: d.id, how, focus }).catch((e) => alert(e.message));
      if (r) load();
    };
    el.querySelector("#tp-ask").onclick = () => ask("notes");
    if (meth) {
      const show = () => { keepPick(); el.querySelector("#tp-other").hidden = pick.method !== "other"; el.querySelector("#tp-with").hidden = pick.action !== "compare"; el.querySelector("#tp-other2").hidden = pick.method2 !== "other"; };
      ["#tp-method", "#tp-action", "#tp-method2"].forEach((id) => (el.querySelector(id).onchange = show));
      el.querySelector("#tp-method-go").onclick = async () => {
        keepPick(); await save();
        const focus = el.querySelector("#tp-focus").value;
        const r = await post(`/api/p/${pid}/script/ask-notes`, { draft: d.id, how: "method", focus, ...pick }).catch((e) => alert(e.message));
        if (r) load();
      };
    }
    el.querySelector("#tp-demolish").onclick = () => ask("demolish");
  };
  const load = async () => {
    if (loading) { again = true; return; }
    loading = true;
    try { data = await api(`/api/p/${pid}/script/tips?draft=${encodeURIComponent(d.id)}`); } catch (e) { el.innerHTML = `<p class="muted">Tips couldn't be read: ${esc(e.message)}</p>`; loading = false; return; }
    loading = false;
    const focus = el.querySelector("#tp-focus")?.value || "", scrolled = el.parentElement?.scrollTop || 0;
    keepPick();
    draw();
    restorePick();
    el.querySelector("#tp-focus").value = focus; if (el.parentElement) el.parentElement.scrollTop = scrolled;
    if (again) { again = false; load(); }
  };
  draw();
  return { load };
}


const VIEWS = {
  // change; "Save as new draft" keeps the draft as it was and carries on in a copy.
  async script(main, pid) {
    main.classList.add("wide");
    const [{ mountScript, ELEMENTS }, st, people, sxSet] = await Promise.all([import("/static/scripteditor.js"), api(`/api/p/${pid}/script`),
      Promise.resolve([]),  // names are learnt from the cues already in the script
      api(`/api/p/${pid}/script/settings`).catch(() => ({ languages: [], mode: "classical" }))]);
    const langs = sxSet.languages || [];
    if (!st.draft) {
      main.innerHTML = `<h1>The script</h1>
        <div class="card"><div class="row"><button class="primary" id="sx-blank">Start on a blank page</button><button id="sx-imp0">Import a script…</button></div>
        <p class="muted">Import takes a Fountain file (from Beat, Highland or Slugline), a Final Draft file (.fdx) or plain text.</p></div>`;
      main.querySelector("#sx-blank").onclick = async () => { try { await post(`/api/p/${pid}/script/blank`); VIEWS.script(main, pid); } catch (e) { alert(e.message); } };
      main.querySelector("#sx-imp0").onclick = () => importScript(pid, () => VIEWS.script(main, pid));
      return;
    }
    const d = st.draft, tp = { title: "", by: "Written by", author: "", based: "", contact: "", draft_date: "", ...(d.title_page || {}) };
    // Two windows may have the same script open. `rev` is how far this draft had got when this page read it; a save
    // from an older copy is refused by the server (409) instead of writing over newer work. `remote` marks a change
    // that came from the other window, so it isn't saved back as if typed here.
    let rev = d.rev || 0, remote = false, conflict = false, saving = false;
    if (!tp.title) tp.title = (await api(`/api/p/${pid}/brief`).catch(() => ({ brief: {} }))).brief.title || "";
    main.classList.add("sx-main"); document.body.classList.add("sx-on");
    // Three panes side by side, each as wide as the writer drags it: the scenes, the script, and a pane kept
    // free for what comes next. Widths are remembered in this browser.
    main.innerHTML = `<div class="sx-shell">
      <div class="sx-bar">
        <span class="sx-viewswitch" role="group" aria-label="View"><button data-view="quiet" title="Only the page and what you need to write (⌘⇧W)">Writing</button><button data-view="all" title="Every tool: drafts, history, export, find, Tips… (⌘⇧W)">All tools</button></span>
        <button id="sx-lefttog" class="sx-quiet-only" title="The list of scenes (⌘1 opens headings; this opens the list)">Scenes</button>
        <select id="sx-el" title="The kind of line the cursor is on (Tab and Shift+Tab change it)">${ELEMENTS.map(([k, l], i) => `<option value="${k}">${esc(l)}${i < 8 ? ` · ⌘${i + 1}` : ""}</option>`).join("")}</select>
        <span class="sx-fmt"><button data-mark="strong" title="Bold (⌘B)"><b>B</b></button><button data-mark="em" title="Italic (⌘I)"><i>I</i></button><button data-mark="underline" title="Underline (⌘U)"><u>U</u></button></span>
        <button id="sx-es" ${langs.includes("Spanish") ? "" : "hidden"} title="Mark the speech the cursor is in as spoken in Spanish: “(in Spanish)” goes under the name. Click again to take it off.">In Spanish</button><button id="sx-eu" ${langs.includes("Basque") ? "" : "hidden"} title="Put the note “All dialogue in this scene is in Basque, subtitled” under this scene's heading, and write the scene in English. Click again to take it off.">Scene in Basque</button>
        <button id="sx-dual" title="Put the speech the cursor is in and the next one side by side, two people speaking at once (⌃⌥D). Click again to put them back one under the other.">Side by side</button>
        <button id="sx-find" title="Find and replace (⌘F)">Find</button>
        <select id="sx-draft" title="Drafts">${st.drafts.map((x) => `<option value="${esc(x.id)}" ${x.id === d.id ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select>
        <button id="sx-save">Save</button><button id="sx-new">Save as new draft</button><button id="sx-hist" title="Past versions of this draft">History</button>
        <button id="sx-export" title="Save the script as a PDF to print or send, or as a Fountain or Final Draft file">Export</button><button id="sx-import" title="Bring in a script from Beat, Final Draft, Highland or plain text, as a new draft">Import</button>
        <button id="sx-note" title="A note on the words you've selected, or on the scene the cursor is in (⌘⇧M)">Note</button><button id="sx-tipsbtn" class="sx-tipsbtn" title="Suggestions and criticism on what you've written">Tips</button>
        <span id="sx-status" class="muted"></span>
        <span class="spacer"></span><span class="hint">Enter: next line · Tab, Shift+Tab: change the line</span>
        <button id="sx-righttog" class="sx-quiet-only" title="Notes, Tips and the Drawer">Notes</button></div>
      <div class="sx-conflict" id="sx-conflict" hidden></div>
      <div class="sx-findbar" id="sx-findbar" hidden><input id="sxf-q" placeholder="Find" aria-label="Find"><button id="sxf-prev" title="Previous (Shift+Enter)">‹</button><button id="sxf-next" title="Next (Enter)">›</button><span id="sxf-n" class="muted"></span>
        <input id="sxf-by" placeholder="Replace with" aria-label="Replace with"><button id="sxf-one">Replace</button><button id="sxf-all">Replace all</button><button id="sxf-x" class="sx-x" title="Close (Escape)">×</button></div>
      <div class="sx-panes">
        <aside class="sx-pane sx-left"><div class="sx-left-list" id="sx-cells"></div><div class="sx-left-here" id="sx-here"></div></aside><div class="sx-split" data-i="0"></div>
        <div class="sx-pane sx-mid" id="sx-mid"><div class="sx-fit" id="sx-fit"><div class="sx-scale" id="sx-scale">
          <div class="sx-sheet sx-tp">
            <div class="sx-tp-mid"><div contenteditable="true" data-tp="title" class="sx-tp-title"></div><div contenteditable="true" data-tp="by"></div><div contenteditable="true" data-tp="author" data-ph="Your name"></div><div contenteditable="true" data-tp="based" class="sx-tp-based" data-ph="Based on… (if it is)"></div></div>
            <div contenteditable="true" data-tp="contact" class="sx-tp-contact" data-ph="Contact details"></div><div contenteditable="true" data-tp="draft_date" class="sx-tp-date" data-ph="Draft date"></div></div>
          <div class="sx-sheet sx-page" id="sx-page"></div><div class="sx-dropline" id="sx-drop" hidden></div></div></div></div>
        <div class="sx-split" data-i="1"></div><aside class="sx-pane sx-right"><div class="sx-rtabs" role="tablist"><button data-rt="drawer" class="on" role="tab">Drawer</button><button data-rt="notes" role="tab">Notes</button><button data-rt="tips" role="tab">Tips</button></div><div id="sx-side"></div><div id="sx-notes" hidden></div><div id="sx-tips" hidden></div></aside>
      </div>
      <div class="sx-foot"><button id="sx-goal" class="sx-goalpill"></button><span id="sx-pages"></span><span id="sx-words"></span><span class="spacer"></span>
        <span class="sx-zoom"><button id="sx-zoom-out" title="Smaller (⌘−)" aria-label="Smaller">−</button><button id="sx-zoom-n" title="Fit the page to the window (⌘0)"></button><button id="sx-zoom-in" title="Bigger (⌘+)" aria-label="Bigger">+</button></span><span id="sx-saved" class="muted" title="Saved on this Mac, in the project's folder, a moment after every change"></span></div>
    </div>`;
    const $ = (q) => main.querySelector(q);
    const $st = $("#sx-status"), $el = $("#sx-el"), $cells = $("#sx-cells"), $mid = $("#sx-mid"), $fit = $("#sx-fit"), $scale = $("#sx-scale"), $drop = $("#sx-drop");
    main.querySelectorAll("[data-tp]").forEach((x) => { x.textContent = tp[x.dataset.tp] || ""; x.oninput = () => { tp[x.dataset.tp] = x.innerText.trim(); changed(""); }; });

    // The panes: fit the shell to the window, and let the two bars between panes be dragged.
    const shell = $(".sx-shell"), panes = $(".sx-panes");
    // Brecht gives the page most of the room to begin with; each keeps its own widths.
    const PANES_KEY = "brechtPanes";
    let sizes = [0.75, 2, 1];
    try { const v = JSON.parse(localStorage.getItem(PANES_KEY)); if (Array.isArray(v) && v.length === 3) sizes = v; } catch {}
    const lay = () => { [...panes.querySelectorAll(".sx-pane")].forEach((p, i) => (p.style.flex = `${sizes[i]} 1 0`)); };
    const fitShell = () => { if (!shell.isConnected) return window.removeEventListener("resize", fitShell); shell.style.height = `${innerHeight - shell.getBoundingClientRect().top - 4}px`; };
    lay(); fitShell(); window.addEventListener("resize", fitShell);
    panes.querySelectorAll(".sx-split").forEach((bar) => (bar.onpointerdown = (e) => {
      const i = Number(bar.dataset.i), all = panes.getBoundingClientRect().width, total = sizes.reduce((x, y) => x + y, 0);
      const x0 = e.clientX, a0 = sizes[i], b0 = sizes[i + 1];
      bar.setPointerCapture(e.pointerId); document.body.classList.add("sx-dragging");
      bar.onpointermove = (ev) => {
        const dv = ((ev.clientX - x0) / all) * total, min = 0.12 * total;
        const a = Math.max(min, Math.min(a0 + b0 - min, a0 + dv));
        sizes[i] = a; sizes[i + 1] = a0 + b0 - a; lay();
      };
      bar.onpointerup = () => { bar.onpointermove = null; document.body.classList.remove("sx-dragging"); try { localStorage.setItem(PANES_KEY, JSON.stringify(sizes)); } catch {} };
    }));
    // The page is drawn at full size and scaled: to the writer's zoom (50%–200%, remembered in this browser), or, on
    // Fit, to the width of the middle pane. − and + at the foot, or ⌘− ⌘+ and ⌘0 (Fit), change it.
    let scale = 1, zoom = "fit";
    try { const z = localStorage.getItem("scriptZoom"); if (z) zoom = z === "fit" ? "fit" : Math.min(2, Math.max(0.5, Number(z) || 1)); } catch {}
    const ZOOMS = [0.5, 0.6, 0.7, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2];
    const fitPage = () => {
      // At 100% or less the page never spills out of its column (opening the side panes shrinks it to fit); above 100%
      // the writer has asked for it bigger, and the column scrolls sideways.
      const fits = Math.min(1, Math.max(0.3, ($mid.clientWidth - 32) / 816));
      scale = zoom === "fit" ? fits : zoom <= 1 ? Math.min(zoom, fits) : zoom;
      $scale.style.transform = `scale(${scale})`;
      $fit.style.width = `${816 * scale}px`; $fit.style.height = `${$scale.offsetHeight * scale}px`;
      $fit.style.setProperty("--fitw", `${816 * scale}px`);
      const z = $("#sx-zoom-n"); if (z) z.textContent = zoom === "fit" ? `Fit (${Math.round(scale * 100)}%)` : `${Math.round(scale * 100)}%`;
    };
    const setZoom = (z) => { zoom = z; try { localStorage.setItem("scriptZoom", String(z)); } catch {} fitPage(); };
    const stepZoom = (dir) => {
      const now = zoom === "fit" ? scale : zoom;
      const next = dir > 0 ? ZOOMS.find((x) => x > now + 0.001) : [...ZOOMS].reverse().find((x) => x < now - 0.001);
      if (next) setZoom(next);
    };
    new ResizeObserver(fitPage).observe($mid); new ResizeObserver(fitPage).observe($scale);
    $("#sx-zoom-out").onclick = () => stepZoom(-1); $("#sx-zoom-in").onclick = () => stepZoom(1); $("#sx-zoom-n").onclick = () => setZoom("fit");

    // Saving: a moment (1.5 s) after every change, at once on Cmd+S or Save, and before leaving the page. The foot
    // bar says when it last saved.
    let timer = null, dirty = false, message = "", checkpoint = false, extra = {}, tipsAfterSave = null, noteKey = () => false, onNoteClickHook = () => {};
    const savedAt = (iso) => {
      const t = iso ? new Date(iso) : new Date();
      $("#sx-saved").textContent = `Last saved at ${t.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })} on ${t.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}`;
      // Brecht shows the title, the draft and when it was saved at the top.
      document.dispatchEvent(new CustomEvent("sx-saved", { detail: { at: t.toISOString(), draft: d.name, title: tp.title } }));
    };
    const save = async () => {
      clearTimeout(timer);
      if (!dirty || conflict) return;
      const msg = message, cp = checkpoint, ex = extra; dirty = false; message = ""; checkpoint = false; extra = {}; $st.textContent = "Saving…";
      saving = true;
      try {
        const res = await fetch(`/api/p/${pid}/script`, { method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ draft: d.id, doc: ed.json(), title_page: tp, message: msg, checkpoint: cp, rev, ...ex }) });
        if (res.status === 401) { location.href = LOGIN; return; }
        const r = await res.json().catch(() => ({}));
        if (res.status === 409) { dirty = true; return showConflict(r); }
        if (!res.ok) throw new Error(r.detail || res.statusText);
        rev = r.rev ?? rev + 1;
        if (!dirty) $st.textContent = "Saved"; savedAt(r.saved); tipsAfterSave?.();
      } catch (e) { dirty = true; $st.textContent = "Not saved: " + e.message; } finally { saving = false; }
    };
    // Saved from another window since this page read the draft: nothing is written over, and the writer chooses.
    const showConflict = (r) => {
      conflict = true;
      const box = $("#sx-conflict"), when = r.saved ? new Date(r.saved).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : "";
      $st.textContent = "Not saved";
      box.hidden = false;
      box.innerHTML = `<b>${esc(d.name)} was changed in another window${when ? ` at ${when}` : ""}</b> while you were writing here. Your newest lines aren't saved yet, and nothing has been written over.
        <span class="row"><button class="primary" id="sxc-both">Keep both</button><button id="sxc-theirs">Use the other version</button></span>
        <span class="muted">Keep both saves what's on this page as a new draft; the other version stays as ${esc(d.name)}.</span>`;
      box.querySelector("#sxc-both").onclick = async () => {
        const n = await post(`/api/p/${pid}/script/drafts`, { doc: ed.json() }).catch((e) => alert(e.message));
        if (!n) return;
        dirty = false; conflict = false;
        alert(`What was on this page is now ${n.draft.name}. The other version is still ${d.name}, in the Drafts menu.`);
        VIEWS.script(main, pid);
      };
      box.querySelector("#sxc-theirs").onclick = async () => {
        if (!(await askYesNo(`Show the other version of ${d.name}? What you wrote here since your last save will be lost.`, "Use the other version", "Cancel"))) return;
        dirty = false; conflict = false; VIEWS.script(main, pid);
      };
      fitShell();
    };
    // Every few seconds: has the other window saved this draft, or made a newer draft? When this page has nothing
    // unsaved, it takes the newer words in at once; otherwise the next save shows the choice above.
    let checking = false, stayed = "";
    const check = async () => {
      if (!shell.isConnected) { clearInterval(watch); window.removeEventListener("focus", check); document.removeEventListener("visibilitychange", check); return; }
      if (conflict || checking) return;
      checking = true;
      try { await checkOnce(); } finally { checking = false; }
    };
    const checkOnce = async () => {
      const s2 = await api(`/api/p/${pid}/script/stamp?draft=${encodeURIComponent(d.id)}`).catch(() => null);
      if (!s2) return;
      if (s2.current && s2.current !== d.id && !dirty && s2.current !== stayed) {
        const box = $("#sx-conflict");
        if (box.hidden || box.dataset.newer !== s2.current) {
          box.hidden = false; box.dataset.newer = s2.current;
          box.innerHTML = `<b>${esc(s2.current_name)} has been made in another window.</b> <span class="row"><button class="primary" id="sxc-open">Open ${esc(s2.current_name)}</button><button id="sxc-stay">Stay on ${esc(d.name)}</button></span>`;
          box.querySelector("#sxc-open").onclick = () => VIEWS.script(main, pid);
          box.querySelector("#sxc-stay").onclick = () => { stayed = s2.current; box.hidden = true; box.dataset.newer = ""; fitShell(); };
          fitShell();
        }
      }
      if (s2.exists && s2.rev !== rev && !dirty && !saving) {
        const fresh = await api(`/api/p/${pid}/script?draft=${encodeURIComponent(d.id)}`).catch(() => null);
        if (!fresh?.draft || dirty) return;
        remote = true;
        try {
          ed.setDoc(fresh.draft.doc, "");
          Object.assign(tp, fresh.draft.title_page || {});
          main.querySelectorAll("[data-tp]").forEach((x) => { if (document.activeElement !== x) x.textContent = tp[x.dataset.tp] || ""; });
        } finally { remote = false; }
        rev = fresh.draft.rev || 0; dirty = false;
        savedAt(fresh.draft.saved); $st.textContent = "Updated from the other window";
        notes?.load?.();
      }
    };
    // Checked every 4 seconds, and at once when the writer comes back to this window.
    const watch = setInterval(check, 4000);
    window.addEventListener("focus", check); document.addEventListener("visibilitychange", check);
    const changed = (msg) => {
      if (remote) return;
      dirty = true; $st.textContent = "Not saved yet"; clearTimeout(timer);
      if (msg) { message = msg; save(); } else timer = setTimeout(save, 1500);
      clearTimeout(cellTimer); cellTimer = setTimeout(showCells, 300); showWords();
    };

    // The left pane: the script's scenes, in order. Clicking one goes to it.
    let cellTimer = null;
    const showCells = () => {
      const sc = ed.scenes();
      $cells.innerHTML = `<div class="sx-toc-plain"><h3>Scenes</h3>${sc.map((x, i) => `<a href="#" class="sx-toc-scene" data-go="${x.pos}"><b>${i + 1}</b>${esc(x.heading.toUpperCase() || "New scene")}</a>`).join("")
        || `<p class="muted">No scenes yet. Each scene heading you write shows here.</p>`}</div>`;
      $cells.querySelectorAll("[data-go]").forEach((g) => g.addEventListener("click", (e) => { e.preventDefault(); ed.goTo(Number(g.dataset.go)); }));
    };

    // The bar at the foot: today's words against the day's goal, pages and words.
    // Today by this Mac's own clock, worked out afresh each time, so a day's goal starts at local midnight.
    const dayNow = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
    let today = dayNow();
    let goals = await api(`/api/p/${pid}/script/goals`).catch(() => ({ daily: 1000, total: 0, deadline: "", days: {} }));
    const showWords = () => {
      // Past midnight: the new day starts from the words there are now.
      if (dayNow() !== today) { today = dayNow(); if (goals.days[today] == null) { saveGoals({ days: { ...goals.days, [today]: ed.words() } }); return; } }
      const w = ed.words(), done = Math.max(0, w - (goals.days[today] ?? w));
      $("#sx-words").textContent = `${w.toLocaleString("en-GB")} words`;
      $("#sx-goal").textContent = `${done.toLocaleString("en-GB")}/${Number(goals.daily || 0).toLocaleString("en-GB")}`;
      $("#sx-goal").classList.toggle("met", goals.daily > 0 && done >= goals.daily);
      const pop = main.querySelector(".sx-goals");
      if (pop) pop.querySelector("[data-done]").innerHTML = goalNumbers(w, done);
    };
    const goalNumbers = (w, done) => {
      const bar = `<div class="sx-goalbar"><i style="width:${Math.min(100, goals.daily ? (100 * done) / goals.daily : 0)}%"></i></div>`;
      let need = "";
      if (goals.total && goals.deadline) {
        const left = Math.ceil((Date.parse(goals.deadline) - Date.parse(today)) / 864e5) + 1;
        need = left <= 0 ? "You've passed your deadline." : goals.total <= w ? "You've reached your total." : `${Math.ceil((goals.total - w) / left).toLocaleString("en-GB")} words a day to finish by the deadline (${left} day${left === 1 ? "" : "s"} left).`;
      }
      return `<div class="row"><span>Today's word count</span><b>${done.toLocaleString("en-GB")}</b></div>${bar}${need ? `<p>${need}</p>` : ""}`;
    };
    const saveGoals = async (g) => { goals = { ...goals, ...g }; showWords(); await put(`/api/p/${pid}/script/goals`, goals).catch((e) => alert(e.message)); };
    $("#sx-goal").onclick = () => {
      const open = main.querySelector(".sx-goals");
      if (open) return open.remove();
      const box = document.createElement("div"); box.className = "sx-goals";
      box.innerHTML = `<h3>Goals</h3><div data-done></div>
        <label class="row"><span>Today's word goal</span><input type="number" min="0" step="50" data-g="daily" value="${Number(goals.daily) || 0}"></label>
        <details ${goals.total ? "open" : ""}><summary>A total and a deadline</summary><p class="muted">Set a total word count and a deadline to see how many words a day you need.</p>
        <label class="row"><span>Total word goal</span><input type="number" min="0" step="500" data-g="total" value="${Number(goals.total) || ""}"></label>
        <label class="row"><span>Deadline</span><input type="date" data-g="deadline" value="${esc(goals.deadline || "")}"></label></details>`;
      $(".sx-foot").appendChild(box);
      box.querySelectorAll("[data-g]").forEach((i) => (i.onchange = () => saveGoals({ [i.dataset.g]: i.type === "number" ? Number(i.value) || 0 : i.value })));
      showWords();
    };

    // The Drawer, on the right: sticky notes for ideas that come up while writing, and photos, to look at while
    // writing. Nothing here goes into the script by itself.
    const $side = $("#sx-side");
    let sideItems = (await api(`/api/p/${pid}/script/side`).catch(() => ({ items: [] }))).items, sideTimer = null, sideFind = "";
    sideItems.forEach((x) => delete x.scenes);  // ties to scenes were tried and taken out (6 Nov)
    let ed = null;
    const saveSide = (now) => { clearTimeout(sideTimer); sideTimer = setTimeout(() => put(`/api/p/${pid}/script/side`, { items: sideItems }).catch((e) => alert(e.message)), now ? 0 : 800); };
    const addSide = (item) => { sideItems.unshift({ id: "s" + Date.now().toString(36), ...item }); saveSide(true); showSide(); };
    // What an item would put into the script as a note, with where it came from.
    const noteText = (x) => {
      const from = [x.where || x.title || x.card && `the card "${x.card}"` || x.source, x.label && `p. ${x.label}` || x.pages && `p. ${x.pages}`].filter(Boolean).join(", ");
      const body = x.kind === "note" ? x.text : x.kind === "research" ? [x.label, x.note, x.why].filter(Boolean).join(". ") : x.kind === "photo" ? `Photo of ${x.name}: ${x.caption || ""}` : x.kind === "image" || x.kind === "upload" ? `Picture: ${x.caption || ""}` : x.kind === "person" ? `${x.name}: ${x.one_line || ""}`
        : x.kind === "place" ? `${x.name}${x.where ? `, ${x.where}` : ""}: ${x.why || ""}` : x.kind === "question" ? `Open question: ${x.question}` : x.kind === "theme" ? `${x.kindLabel || "Theme"}: ${x.title}${x.note ? `. ${x.note}` : ""}` : x.english || x.text || "";
      return `${(body || "").trim()}${from ? ` (from ${from})` : ""}`;
    };
    const sideItem = (x) => {
      const tools = `<div class="sx-it-tools"><button data-into="${esc(x.id)}" title="Put it into the script as a note under the line your cursor is on">Into the script</button></div>`;
      const head = (label) => `<div class="sx-it-h"><span>${label}</span><span class="sx-it-acts">${x.archived
        ? `<button class="sx-it-arc" data-unarc="${esc(x.id)}" title="Put it back in the drawer">Bring back</button>`
        : `<button class="sx-it-arc" data-arc="${esc(x.id)}" title="Done with it for now: move it to the archive at the bottom">Archive</button>`}<button class="sx-it-x" data-x="${esc(x.id)}" title="Take it out of the drawer (you can undo)">×</button></span></div>`;
      if (x.kind === "note") return `<div class="sx-it sx-sticky" data-id="${esc(x.id)}">${head("Note")}<textarea data-note="${esc(x.id)}" placeholder="An idea…">${esc(x.text || "")}</textarea>${tools}</div>`;
      if (x.kind === "upload") return `<div class="sx-it" data-id="${esc(x.id)}">${head("Photo")}<img src="/api/p/${pid}/script/photos/${encodeURIComponent(x.file)}" alt="${esc(x.caption || "")}" loading="lazy"><input class="sx-it-cap" data-cap="${esc(x.id)}" value="${esc(x.caption || "")}" placeholder="What it is">${tools}</div>`;
      // Anything else (brought in by another app that writes to this drawer) shows as its text.
      return `<div class="sx-it" data-id="${esc(x.id)}">${head(esc(x.kind || "Item"))}<p>${esc(noteText(x))}</p>${tools}</div>`;
    };
    // Removing can be undone (the bar at the top, for 20 seconds after each removal); archiving moves an item to a
    // folded Archive at the bottom, from where it can be brought back.
    let removed = [], undoTimer = null, glowTimer = null, undoEnds = 0, archiveOpen = false;
    const itemName = (x) => String(x.name || x.title || x.question || x.caption || x.label || x.text || x.card || "a note").replace(/\s+/g, " ").slice(0, 50);
    const drawerBody = () => {
      const live = sideItems.filter((x) => !x.archived), arch = sideItems.filter((x) => x.archived);
      const match = (x) => !sideFind || JSON.stringify(x).toLowerCase().includes(sideFind.toLowerCase());
      const archive = arch.length ? `<details class="sx-archive" ${archiveOpen ? "open" : ""}><summary>Archive (${arch.length})</summary>${arch.filter(match).map(sideItem).join("") || `<p class="muted">Nothing in the archive matches.</p>`}</details>` : "";
      if (!live.length) return (arch.length ? `<p class="muted sx-side-empty">Everything is in the archive.</p>` : emptyDrawer()) + archive;
      return (live.filter(match).map(sideItem).join("") || `<p class="muted">Nothing in the drawer matches.</p>`) + archive;
    };
    const emptyDrawer = () => {
      if (!sideItems.length) return `<p class="muted sx-side-empty">Press + to add a sticky note or a photo. It waits for you here.</p>`;
      return "";
    };
    const showSide = () => {
      const pickOpen = $side.querySelector("#sx-picker");  // a list being picked from stays open as items go in
      $side.innerHTML = `<div class="sx-side-top"><button class="sx-plus" id="sx-plus" title="Add to the drawer">+</button><b class="sx-drawer-name">The Drawer</b></div>
        <div id="sx-picker"></div>${sideItems.length > 4 ? `<input class="sx-side-find" id="sx-find" placeholder="Find in the drawer" value="${esc(sideFind)}">` : ""}${drawerBody()}
        ${removed.length ? `<div class="sx-undo ${Date.now() > undoEnds - 5000 ? "ending" : ""}"><span>Removed “${esc(itemName(removed[removed.length - 1].item))}”</span><button id="sx-undo">Undo</button></div>` : ""}`;
      $side.querySelectorAll("[data-cap]").forEach((c) => (c.oninput = () => { sideItems.find((x) => x.id === c.dataset.cap).caption = c.value; saveSide(); }));
      $side.querySelectorAll("[data-note]").forEach((t) => {
        const fit = () => { t.style.height = "auto"; t.style.height = `${t.scrollHeight}px`; };
        fit(); t.oninput = () => { sideItems.find((x) => x.id === t.dataset.note).text = t.value; fit(); saveSide(); };
      });
      if (pickOpen && pickOpen.innerHTML) $side.querySelector("#sx-picker").replaceWith(pickOpen);
      const find = $("#sx-find");
      if (find) find.oninput = () => { sideFind = find.value; const at = find.selectionStart; showSide(); const f = $("#sx-find"); f.focus(); f.setSelectionRange(at, at); };
      $side.querySelectorAll("[data-into]").forEach((b) => (b.onclick = () => {
        const x = sideItems.find((y) => y.id === b.dataset.into);
        ed.insertNote(noteText(x), `pulled into the script from the drawer: ${(x.where || x.card || x.name || "a note").slice(0, 60)}`);
        b.textContent = "Put in ✓"; setTimeout(() => (b.textContent = "Into the script"), 1200);
      }));
      $side.querySelectorAll("[data-x]").forEach((b) => (b.onclick = () => {
        const i = sideItems.findIndex((x) => x.id === b.dataset.x);
        // The bar stays 20 seconds; for its last 5 the Undo button pulses, then it goes.
        clearTimeout(undoTimer); clearTimeout(glowTimer); undoEnds = Date.now() + 20000;
        removed.push({ item: sideItems[i], index: i }); sideItems.splice(i, 1); saveSide(true); showSide();
        glowTimer = setTimeout(() => $side.querySelector(".sx-undo")?.classList.add("ending"), 15000);
        undoTimer = setTimeout(() => { removed = []; if ($side.isConnected) showSide(); }, 20000);
      }));
      const undo = $("#sx-undo");
      if (undo) undo.onclick = () => {
        const { item, index } = removed.pop();
        sideItems.splice(Math.min(index, sideItems.length), 0, item); saveSide(true); showSide();
      };
      $side.querySelectorAll("[data-arc], [data-unarc]").forEach((b) => (b.onclick = () => {
        const x = sideItems.find((y) => y.id === (b.dataset.arc || b.dataset.unarc));
        if (b.dataset.arc) x.archived = true; else delete x.archived;
        saveSide(true); showSide();
      }));
      const ar = $side.querySelector(".sx-archive"); if (ar) ar.ontoggle = () => (archiveOpen = ar.open);
      $("#sx-plus").onclick = () => { const pk = $("#sx-picker"); pk.innerHTML ? (pk.innerHTML = "") : pickMenu(pk); };
    };
    const pickMenu = (pk) => {
      pk.innerHTML = `<div class="sx-pick">${[["note", "A sticky note"], ["upload", "Upload a photo"]]
        .map(([k, l]) => `<button data-k="${k}">${l}</button>`).join("")}</div>`;
      pk.querySelectorAll("[data-k]").forEach((b) => (b.onclick = async () => {
        const k = b.dataset.k;
        if (k === "note") { pk.innerHTML = ""; addSide({ kind: "note", text: "" }); $side.querySelector("textarea")?.focus(); return; }
        if (k === "upload") {
          const f = document.createElement("input"); f.type = "file"; f.accept = "image/*"; f.multiple = true;
          f.onchange = async () => {
            for (const file of f.files) {
              const fd = new FormData(); fd.append("file", file);
              const r = await fetch(`/api/p/${pid}/script/upload`, { method: "POST", body: fd });
              if (!r.ok) { alert((await r.json().catch(() => ({}))).detail || "That photo couldn't be kept."); continue; }
              addSide({ kind: "upload", ...(await r.json()) });
            }
            pk.innerHTML = "";
          };
          f.click(); return;
        }
      }));
    };
    showSide();
    // The buttons show what's on where the cursor is.
    const showFmt = () => {
      if (!ed) return;
      const m = ed.marksHere(), l = ed.langHere();
      main.querySelectorAll("[data-mark]").forEach((b) => b.classList.toggle("on", m[b.dataset.mark]));
      $("#sx-dual").classList.toggle("on", l.pair); $("#sx-es").classList.toggle("on", l.spanish); $("#sx-eu").classList.toggle("on", l.basque);
    };
    ed = mountScript($("#sx-page"), {
      onNoteClick: (ids) => onNoteClickHook(ids),
      doc: d.doc,
      onChange: changed,
      people: () => people,
      onLine: (name) => { $el.value = name; showFmt(); },
      // The pages as drawn; when notes (never printed) make more of them than will print, the printed count too.
      onPages: ({ sheets, printed }) => {
        $("#sx-pages").textContent = `${sheets} page${sheets === 1 ? "" : "s"}${printed !== sheets ? ` · ${printed} printed` : ""}`;
        $("#sx-pages").title = printed !== sheets ? "Notes are on the pages here but never print, so the printed script is shorter." : "";
        fitPage();
      },
    });
    if (goals.days[today] == null) saveGoals({ days: { ...goals.days, [today]: ed.words() } });
    showCells(); showWords(); fitPage(); showSide();
    $st.textContent = ""; if (d.saved) savedAt(d.saved);
    $el.onchange = () => ed.setLine($el.value);
    // Bold, italic, underline; the language marks (the writer's rule: Spanish marked on the speech, a Basque scene gets one note).
    main.querySelectorAll("[data-mark]").forEach((b) => { b.onmousedown = (e) => { e.preventDefault(); ed.mark(b.dataset.mark); showFmt(); }; });
    $("#sx-es").onmousedown = (e) => { e.preventDefault(); if (!ed.toggleSpanish()) alert("Put the cursor in a speech (a character's name or what they say) first."); };
    $("#sx-dual").onmousedown = (e) => { e.preventDefault(); if (!ed.sideBySide()) alert("Put the cursor in a speech (a character's name or what they say) first."); };
    $("#sx-eu").onmousedown = (e) => { e.preventDefault(); if (!ed.toggleBasque()) alert("Put the cursor in a scene first."); };
    // Find and replace: a bar under the toolbar; Enter goes to the next, Shift+Enter the one before, Escape closes.
    const $fb = $("#sx-findbar"), $fq = $("#sxf-q"), $fby = $("#sxf-by"), $fn = $("#sxf-n");
    const said = (r) => { $fn.textContent = !$fq.value ? "" : r.count ? `${r.at + 1} of ${r.count}` : "Not found"; };
    const openFind = () => { $fb.hidden = false; const sel = ed.view.state.selection; if (!sel.empty) $fq.value = ed.view.state.doc.textBetween(sel.from, sel.to).slice(0, 80); $fq.focus(); $fq.select(); if ($fq.value) said(ed.find($fq.value)); fitShell(); };
    const closeFind = () => { $fb.hidden = true; ed.endFind(); $fn.textContent = ""; fitShell(); ed.view.focus(); };
    $("#sx-find").onclick = () => ($fb.hidden ? openFind() : closeFind());
    $fq.oninput = () => said(ed.find($fq.value));
    $fq.onkeydown = $fby.onkeydown = (e) => {
      if (e.key === "Escape") { e.preventDefault(); closeFind(); }
      else if (e.key === "Enter" && e.target === $fq) { e.preventDefault(); said(ed.find($fq.value, e.shiftKey ? -1 : 1)); }
      else if (e.key === "Enter") { e.preventDefault(); $("#sxf-one").click(); }
    };
    $("#sxf-next").onclick = () => said(ed.find($fq.value, 1));
    $("#sxf-prev").onclick = () => said(ed.find($fq.value, -1));
    $("#sxf-one").onclick = () => { if ($fq.value) said(ed.replace($fq.value, $fby.value)); };
    $("#sxf-all").onclick = async () => {
      if (!$fq.value) return;
      const n = ed.find($fq.value).count;
      if (!n || !(await askYesNo(`Replace all ${n} of “${$fq.value}” with “${$fby.value}”? You can undo it with ⌘Z.`, "Replace all", "Cancel"))) return;
      ed.replaceAll($fq.value, $fby.value); said(ed.find($fq.value));
    };
    $("#sxf-x").onclick = closeFind;
    $("#sx-save").onclick = () => { dirty = true; checkpoint = true; save(); };
    $("#sx-hist").onclick = async () => { await save(); historyWindow(pid, d, (r) => r === "reload" ? VIEWS.script(main, pid) : null); };
    $("#sx-new").onclick = async () => {
      await save();
      const r = await post(`/api/p/${pid}/script/drafts`, { doc: ed.json() }).catch((e) => alert(e.message));
      if (r) { if (r.carried) alert(`${r.draft.name} is made. ${r.carried} open note${r.carried === 1 ? " comes" : "s come"} with it.`); VIEWS.script(main, pid); }
    };
    $("#sx-draft").onchange = async (e) => { await save(); await put(`/api/p/${pid}/script/current/${e.target.value}`); VIEWS.script(main, pid); };
    // The writing view (24 Nov 2026): only the page, the kind of line, bold/italic/underline and Note; the scenes and
    // the side pane open on a button and close again; every other tool is one click away under "All tools".
    const shellEl = $(".sx-shell"), QUIET_KEY = "brechtQuiet";
    let quiet = true;
    try { const q = localStorage.getItem(QUIET_KEY); if (q != null) quiet = q === "1"; } catch {}
    const showQuiet = () => {
      shellEl.classList.toggle("sx-quiet", quiet);
      if (!quiet) shellEl.classList.remove("open-left", "open-right");
      main.querySelectorAll("[data-view]").forEach((b) => b.classList.toggle("on", (b.dataset.view === "quiet") === quiet));
      $("#sx-lefttog").classList.toggle("on", shellEl.classList.contains("open-left"));
      $("#sx-righttog").classList.toggle("on", shellEl.classList.contains("open-right"));
    };
    const setQuiet = (q) => { quiet = q; try { localStorage.setItem(QUIET_KEY, q ? "1" : "0"); } catch {} showQuiet(); ed.view.focus(); };
    main.querySelectorAll("[data-view]").forEach((b) => (b.onclick = () => setQuiet(b.dataset.view === "quiet")));
    $("#sx-lefttog").onclick = () => { shellEl.classList.toggle("open-left"); showQuiet(); };
    $("#sx-righttog").onclick = () => { shellEl.classList.toggle("open-right"); showQuiet(); };
    showQuiet();
    // Export and Import.
    $("#sx-export").onclick = async () => { await save(); exportWindow(pid, d, sxSet); };
    $("#sx-import").onclick = async () => { await save(); importScript(pid, () => VIEWS.script(main, pid)); };
    // The right pane: the Drawer, or Tips (remembered in this browser).
    const $tips = $("#sx-tips"), $rtabs = main.querySelectorAll("[data-rt]");
    const $notes = $("#sx-notes");
    const showPane = (which, quietly = false) => {
      if (!quietly && shellEl.classList.contains("sx-quiet") && !shellEl.classList.contains("open-right")) { shellEl.classList.add("open-right"); showQuiet(); }
      $rtabs.forEach((b) => b.classList.toggle("on", b.dataset.rt === which));
      $side.hidden = which !== "drawer"; $tips.hidden = which !== "tips"; $notes.hidden = which !== "notes";
      if (which === "notes") notes.draw();
      $("#sx-tipsbtn").classList.toggle("on", which === "tips");
      try { localStorage.setItem("scriptPane", which); } catch {}
      if (which === "tips") tips.load();
    };
    const tips = tipsPanel($tips, pid, d, sxSet, { goTo: (i) => ed.goToIndex(i), save });
    tipsAfterSave = () => { if (!$tips.hidden) tips.load(); };
    $rtabs.forEach((b) => (b.onclick = () => showPane(b.dataset.rt)));
    $("#sx-tipsbtn").onclick = () => showPane($tips.hidden ? "tips" : "drawer");
    // Notes: post-its beside the page (scriptnotes.py).
    const notes = notesPanel($notes, pid, d, { ed, save, show: () => showPane("notes") });
    await notes.load();
    const newNote = () => { if (!notes.start()) alert("Select the words the note is about, or put the cursor in a scene to note the whole scene."); };
    $("#sx-note").onmousedown = (e) => { e.preventDefault(); newNote(); };
    noteKey = (e) => { if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.key.toLowerCase() === "m") { e.preventDefault(); newNote(); return true; } return false; };
    onNoteClickHook = (ids) => notes.focus(ids);
    try { const w = localStorage.getItem("scriptPane"); if (w === "tips" || w === "notes") showPane(w, true); } catch {}
    // Cmd+S anywhere on the page saves now (and never opens the browser's own "save page" box).
    const cmdS = (e) => {
      if (!shell.isConnected) return document.removeEventListener("keydown", cmdS, true);
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "f") { e.preventDefault(); openFind(); return; }
      if ((e.metaKey || e.ctrlKey) && !e.altKey && ["=", "+", "-", "0"].includes(e.key)) { e.preventDefault(); e.key === "0" ? setZoom("fit") : stepZoom(e.key === "-" ? -1 : 1); return; }
      if (noteKey(e)) return;
      if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.key.toLowerCase() === "w") { e.preventDefault(); setQuiet(!quiet); return; }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") { e.preventDefault(); e.stopPropagation(); dirty = true; checkpoint = true; save(); saveSide(true); }
    };
    document.addEventListener("keydown", cmdS, true);
    // Leaving the page or closing the tab saves what's there first.
    window.addEventListener("hashchange", () => {
      main.classList.remove("sx-main"); save(); if (sideTimer) saveSide(true);
      setTimeout(() => { ed.view.destroy(); document.querySelectorAll(".sx-suggest, .sx-ghost").forEach((x) => x.remove()); }, 0);  // after the save has read the script
    }, { once: true });
    window.addEventListener("beforeunload", (e) => { if (dirty) { save(); e.preventDefault(); } }, { once: true });
    ed.view.focus();
  },
  // Home: the story at a glance. The calendar of the story as a strip of days (the shoot day by day, then
};

// Brecht's opening page: the script last worked on, large, to carry on with; the others as small title pages; and a
// blank one to start a new idea. Each is a title page in miniature: the title as it is typed there, the draft, when
// it was saved and how long it is.
async function brechtHome() {
  document.body.classList.remove("sx-on");
  $crumb.textContent = "";
  document.getElementById("brecht-links")?.remove();
  let last = null;
  try { last = localStorage.getItem("brechtLast"); } catch {}
  const projects = (await api("/api/projects")).filter((p) => p.exists);
  const sums = await Promise.all(projects.map((p) => api(`/api/p/${p.id}/script/summary`).catch(() => ({ started: false, title: p.name }))));
  const items = projects.map((p, i) => ({ ...p, ...sums[i] }));
  const first = items.find((p) => String(p.id) === last) || items.filter((p) => p.started).sort((a, b) => String(b.saved).localeCompare(a.saved))[0];
  const rest = items.filter((p) => p !== first).sort((a, b) => (b.started - a.started) || String(b.saved).localeCompare(a.saved));
  const line = (p) => p.started ? `${esc(p.draft)} · ${esc(brechtWhen(p.saved))} · ${p.pages} page${p.pages === 1 ? "" : "s"}` : "Not started yet";
  const sheet = (p, big) => `<a class="brecht-sheet ${big ? "big" : ""}" href="#/p/${p.id}/script">
      <span class="brecht-sheet-title">${esc(p.title)}</span>${big && p.author ? `<span class="brecht-sheet-by">written by<br>${esc(p.author)}</span>` : ""}
      <span class="brecht-sheet-foot">${line(p)}</span></a>`;
  $app.innerHTML = `<main class="brecht-open">
    ${first ? `<section class="brecht-carry"><h2>Carry on</h2>${sheet(first, true)}</section>` : ""}
    <section class="brecht-shelf"><h2>${first ? "Your other scripts" : "Your scripts"}</h2><div class="brecht-sheets">
      ${rest.map((p) => sheet(p)).join("")}
      ${isOwner() ? `<div class="brecht-sheet new"><span class="brecht-sheet-title">A new script</span>
        <input id="bn-title" placeholder="Its title" aria-label="Title of the new script">
        <textarea id="bn-line" rows="2" placeholder="What's it about? (one line, if you like)" aria-label="What it's about"></textarea><button class="primary" id="bn-go">Start writing</button>
        <span class="brecht-sheet-foot">Saved in Documents/Brecht.</span></div>` : ""}
    </div></section></main>`;
  const go = $app.querySelector("#bn-go");
  if (go) {
    const start = async () => {
      const title = $app.querySelector("#bn-title").value.trim();
      if (!title) return $app.querySelector("#bn-title").focus();
      go.disabled = true;
      try {
        const r = await post("/api/projects/new", { title, logline: $app.querySelector("#bn-line").value.trim() });
        await post(`/api/p/${r.id}/script/blank`).catch(() => {});
        location.hash = `#/p/${r.id}/script`;
      } catch (e) { alert(e.message); go.disabled = false; }
    };
    go.onclick = start;
    $app.querySelector("#bn-title").onkeydown = (e) => { if (e.key === "Enter") start(); };
  }
}

// The top of Brecht: the screenplay's title as it stands on its title page, and under it the draft and when it was
// last saved ("Draft 2 · saved 3 minutes ago"), kept up to date as the writer works.
let brechtTop = null;
function brechtWhen(iso) {
  const t = new Date(iso), mins = Math.round((Date.now() - t) / 60000);
  if (isNaN(t)) return "";
  if (mins < 1) return "saved just now";
  if (mins < 60) return `saved ${mins} minute${mins === 1 ? "" : "s"} ago`;
  const today = new Date().toDateString() === t.toDateString();
  return today ? `saved at ${t.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}` : `saved ${t.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}, ${t.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}`;
}
document.addEventListener("sx-saved", (e) => {
  brechtTop = { ...(brechtTop || {}), ...e.detail };
  const t = document.querySelector(".brecht-title"), s = document.querySelector(".brecht-sub");
  if (t && e.detail.title) t.textContent = e.detail.title;
  if (s) s.textContent = `${brechtTop.draft} · ${brechtWhen(brechtTop.at)}`;
});
setInterval(() => { const s = document.querySelector(".brecht-sub"); if (s && brechtTop) s.textContent = `${brechtTop.draft} · ${brechtWhen(brechtTop.at)}`; }, 30000);

async function brechtScript(pid) {
  try { localStorage.setItem("brechtLast", String(pid)); } catch {}
  const { brief } = await api(`/api/p/${pid}/brief`);
  brechtTop = null;
  $crumb.innerHTML = `<div class="brecht-head"><div class="brecht-title">${esc(brief.title)}</div><div class="brecht-sub"></div></div>`;
  document.getElementById("brecht-links")?.remove();
  document.getElementById("me").insertAdjacentHTML("beforebegin", `<span id="brecht-links" class="brecht-links"><a href="#/" title="All your scripts">All scripts</a></span>`);
  $app.innerHTML = `<div class="layout brecht-layout"><main id="main"></main></div>`;
  await VIEWS.script(document.getElementById("main"), pid);
}

function brechtRoute(parts) {
  if (parts[0] !== "p") return brechtHome();
  const pid = Number(parts[1]);
  if (parts[2] === "script") return brechtScript(pid);
  location.replace(`#/p/${pid}/script`);
}

// ---------- start ----------
const route = () => brechtRoute(location.hash.replace(/^#\/?/, "").split("/").filter(Boolean));
window.addEventListener("hashchange", route);
document.body.classList.add("brecht");
document.title = "Brecht";
window.name = "brecht";
whoAmI().then(route);
