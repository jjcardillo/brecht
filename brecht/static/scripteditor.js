// The script editor (Screenwriting stage), on ProseMirror copied into vendor/. One document of typed lines
// (scene heading, action, character…). Every scene heading carries the card id(s) it came from and a snapshot
// of each card as it was when pulled (attrs `cards`, `pulled`); the editor keeps them as they are and never
// reads the cards itself: the cards change the script only when the writer pulls (a later step).
import { Schema, Slice, Fragment } from "./vendor/prosemirror-model.js";
import { EditorState, Plugin, PluginKey, TextSelection } from "./vendor/prosemirror-state.js";
import { EditorView, Decoration, DecorationSet } from "./vendor/prosemirror-view.js";
import { keymap } from "./vendor/prosemirror-keymap.js";
import { history, undo, redo } from "./vendor/prosemirror-history.js";
import { baseKeymap, toggleMark } from "./vendor/prosemirror-commands.js";

// The elements, in shortcut order (Cmd+1…8); Text ("general") and Note from the menu.
export const ELEMENTS = [
  ["scene_heading", "Scene heading"], ["action", "Action"], ["character", "Character"], ["parenthetical", "Parenthetical"],
  ["dialogue", "Dialogue"], ["transition", "Transition"], ["shot", "Shot"], ["act", "Act"], ["general", "Text"], ["centered", "Centred text"],
  ["lyric", "Lyrics"], ["page_break", "Page break"], ["note", "Note (never printed)"], ["section", "Section (never printed)"], ["synopsis", "Synopsis (never printed)"],
];
// Lines that never print: they take no room in the page count.
const UNPRINTED = new Set(["note", "section", "synopsis"]);
const line = (name, extra = {}) => ({
  content: "inline*", group: "block", marks: "_", defining: true, ...extra,
  parseDOM: [{ tag: `p.sx-${name}`, getAttrs: extra.attrs ? (dom) => JSON.parse(dom.dataset.attrs || "{}") : undefined }],
  toDOM: (node) => ["p", { class: `sx-${name}` }, 0],
});
const nodes = { doc: { content: "block+" }, text: { group: "inline" } };
for (const [name] of ELEMENTS) nodes[name] = line(name);
nodes.scene_heading = {
  // sid: kept so drafts saved while scenes could be tied to Drawer items still open.
  ...line("scene_heading", { attrs: { cards: { default: [] }, pulled: { default: {} }, sid: { default: "" } } }),
  toDOM: (node) => ["p", { class: "sx-scene_heading", "data-attrs": JSON.stringify(node.attrs) }, 0],
};
// Two speeches side by side (dual dialogue): a pair of speech columns, each a name and its lines.
const SPEECH_LINES = ["character", "parenthetical", "dialogue"];
nodes.dual = { content: "speech speech", group: "block", parseDOM: [{ tag: "div.sx-dual" }], toDOM: () => ["div", { class: "sx-dual" }, 0] };
nodes.speech = { content: "(character | parenthetical | dialogue)+", isolating: true, parseDOM: [{ tag: "div.sx-speech" }], toDOM: () => ["div", { class: "sx-speech" }, 0] };
const schema = new Schema({
  nodes,
  marks: {
    strong: { parseDOM: [{ tag: "b" }, { tag: "strong" }], toDOM: () => ["b", 0] },
    em: { parseDOM: [{ tag: "i" }, { tag: "em" }], toDOM: () => ["i", 0] },
    underline: { parseDOM: [{ tag: "u" }], toDOM: () => ["u", 0] },
    // A note on these words (scriptnotes.py): the highlight moves with the words. Notes may overlap.
    comment: { attrs: { id: {} }, inclusive: false, excludes: "",
      parseDOM: [{ tag: "span[data-note]", getAttrs: (dom) => ({ id: dom.dataset.note }) }],
      toDOM: (m) => ["span", { class: "sx-nm", "data-note": m.attrs.id }, 0] },
  },
});

// Enter makes the next line. Tab turns the line into the next kind in CYCLE, starting from what it is now (Shift+Tab
// goes back), on an empty line or one with words alike; inside a pair side by side, only name, direction, speech.
const AFTER = { scene_heading: "action", action: "action", character: "dialogue", parenthetical: "dialogue", dialogue: "action",
  transition: "scene_heading", shot: "action", act: "scene_heading", general: "general", note: "action", centered: "action", lyric: "lyric",
  page_break: "scene_heading", section: "scene_heading", synopsis: "scene_heading" };
// What a line typed as action turns out to be when Enter is pressed at its end (the way Beat and Final Draft read it):
// "CUT TO:" or "FADE OUT." is a transition; a short line all in capitals is a name, and the next line its speech.
const TRANSITION_RE = /^(?:[A-Z][A-Z .'’-]*\bTO:|FADE OUT\.?|FADE TO BLACK\.?|CUT TO BLACK\.?|SMASH CUT:?|MATCH CUT:?|JUMP CUT:?|BACK TO:?|INTERCUT:?)$/;
const NAME_RE = /^(?=.*[A-Z])[A-Z0-9 .'’\-]{1,32}(\s*\([^)]*\))?$/;
// Lines in capitals that are never names.
const NOT_NAMES = /^(THE END|END|BLACK|BLACKOUT|SILENCE|DARKNESS|MONTAGE|END MONTAGE|SERIES OF SHOTS|END SERIES OF SHOTS|FLASHBACK|END FLASHBACK|BACK TO PRESENT|BACK TO SCENE|INTERCUT|END INTERCUT|CONTINUOUS|LATER|CONTINUED|OMITTED|TITLE|SUPER|CREDITS|OPENING CREDITS|END CREDITS|DREAM SEQUENCE|END DREAM SEQUENCE)$/;
function readsAs(text) {
  const t = text.trim();
  if (!t || t !== t.toUpperCase()) return null;
  if (TRANSITION_RE.test(t)) return "transition";
  if (/^(INT|EXT|EST|I\/E)[.\s/]/.test(t) || /[.!?:;,]$/.test(t.replace(/\([^)]*\)$/, "").trim())) return null;
  if (NOT_NAMES.test(t)) return null;
  if (NAME_RE.test(t) && t.split(/\s+/).length <= 4) return "character";
  return null;
}
const CYCLE = ["scene_heading", "action", "character", "parenthetical", "dialogue", "transition", "shot"];

const here = (state) => state.selection.$from.parent;
// Inside one of two speeches side by side?
const inColumn = ($p) => $p.depth >= 2 && $p.node($p.depth - 1).type.name === "speech";

// A heading tabbed through the other kinds gets its card link back when it comes round to a heading again.
let tabbedHeading = null;

function setLine(type, byTab = false) {
  return (state, dispatch) => {
    const { $from } = state.selection, node = $from.parent, at = $from.before();
    if (inColumn($from) && !SPEECH_LINES.includes(type)) return false;
    if (dispatch) {
      let attrs = type === "scene_heading" && node.type.name === "scene_heading" ? node.attrs : null;
      if (byTab && node.type.name === "scene_heading" && type !== "scene_heading") tabbedHeading = { at, attrs: node.attrs };
      if (byTab && type === "scene_heading" && tabbedHeading?.at === at) attrs = tabbedHeading.attrs;
      if (!byTab) tabbedHeading = null;
      // Marked so a line that starts "INT." isn't turned straight back into a heading.
      dispatch(state.tr.setNodeMarkup(at, schema.nodes[type], attrs).setMeta("sx-tab", byTab).scrollIntoView());
    }
    return true;
  };
}

// Enter in a speech side by side: a name or direction goes on to its speech; at the end of a speech (or on an
// empty line), the left one goes over to the right, the right one out below the pair, as action.
function enterColumn(state, dispatch) {
  const { $from } = state.selection, node = $from.parent, name = node.type.name;
  const atEnd = $from.parentOffset === node.content.size, col = $from.index($from.depth - 2);
  if (node.content.size && !(atEnd && name === "dialogue")) {
    if (!dispatch) return true;
    const tr = state.tr.deleteSelection();
    dispatch(tr.split(tr.selection.from, 1, [{ type: schema.nodes[atEnd ? "dialogue" : name] }]).scrollIntoView());
    return true;
  }
  if (!dispatch) return true;
  let tr = state.tr;
  const speech = $from.node($from.depth - 1);
  if (!node.content.size && speech.childCount > 1) tr = tr.delete($from.before(), $from.after());
  const pairPos = tr.mapping.map($from.before($from.depth - 2));
  if (col === 0) {
    const pairNode = tr.doc.nodeAt(pairPos), right = pairPos + 1 + pairNode.child(0).nodeSize;
    tr.setSelection(TextSelection.create(tr.doc, right + 2 + pairNode.child(1).child(0).content.size));
  } else {
    const after = pairPos + tr.doc.nodeAt(pairPos).nodeSize;
    tr.insert(after, schema.nodes.action.create());
    tr.setSelection(TextSelection.create(tr.doc, after + 1));
  }
  dispatch(tr.scrollIntoView());
  return true;
}

function enter(state, dispatch) {
  const { $from, $to, empty } = state.selection, node = $from.parent;
  if (!empty && $from.parent !== $to.parent) return false;
  if (inColumn($from)) return enterColumn(state, dispatch);
  let name = node.type.name;
  // Enter on an empty speech line straight after a name: it wasn't a name after all (a sound, a sign: "SILENCE"), so
  // both go back to action, as in Beat.
  if (!node.content.size && name === "dialogue" && $from.depth === 1 && $from.index(0) > 0 && state.doc.child($from.index(0) - 1).type.name === "character") {
    if (dispatch) {
      const prevPos = $from.before() - state.doc.child($from.index(0) - 1).nodeSize;
      dispatch(state.tr.setNodeMarkup(prevPos, schema.nodes.action).setNodeMarkup($from.before(), schema.nodes.action).scrollIntoView());
    }
    return true;
  }
  // A page break is a line of its own: Enter on it starts a new line under it (a scene heading, usually).
  if (name === "page_break" && $from.depth === 1) {
    if (dispatch) {
      const at = $from.after(), tr = state.tr.insert(at, schema.nodes.scene_heading.create());
      dispatch(tr.setSelection(TextSelection.create(tr.doc, at + 1)).scrollIntoView());
    }
    return true;
  }
  if (!node.content.size && name !== "action") return setLine("action")(state, dispatch); // an empty line ⏎: back to action
  if (!dispatch) return true;
  let tr = state.tr.deleteSelection();
  if (name === "action" && empty && $from.parentOffset === node.content.size) {
    const as = readsAs(node.textContent);
    if (as) { tr.setNodeMarkup($from.before(), schema.nodes[as]); name = as; }
  }
  const pos = tr.selection.from, $p = tr.doc.resolve(pos);
  if ($p.parentOffset === 0) {
    // At the start of a line: a new empty line above, so the line (and a heading's card link) stays itself.
    tr = tr.insert($p.before(), schema.nodes.action.create());
  } else {
    tr = tr.split(tr.selection.from, 1, [{ type: schema.nodes[AFTER[name] || "action"] }]);
  }
  dispatch(tr.scrollIntoView());
  return true;
}

function tab(back) {
  return (state, dispatch) => {
    const name = here(state).type.name, cycle = inColumn(state.selection.$from) ? SPEECH_LINES : CYCLE;
    const i = cycle.indexOf(name), n = cycle.length;
    // A kind outside the cycle (act, text, note) starts it from the top, or from the end going back.
    const next = i < 0 ? cycle[back ? n - 1 : 0] : cycle[(i + (back ? n - 1 : 1)) % n];
    return setLine(next, true)(state, dispatch);
  };
}

// The speech the cursor is in, at the top level: its first and last line's index (a name and what follows it).
function speechAround(doc, i) {
  while (i >= 0 && ["dialogue", "parenthetical"].includes(doc.child(i).type.name)) i--;
  if (i < 0 || doc.child(i).type.name !== "character") return null;
  let j = i + 1;
  while (j < doc.childCount && ["dialogue", "parenthetical"].includes(doc.child(j).type.name)) j++;
  return { from: i, to: j };
}
const posOf = (doc, i) => { let p = 0; for (let k = 0; k < i; k++) p += doc.child(k).nodeSize; return p; };

// Side by side (⌃⌥D): the speech the cursor is in and the one after it go side by side; with no speech after it, an
// empty one is made beside it. In a pair already, the two go back to one under the other.
function sideBySide(state, dispatch) {
  const { $from } = state.selection, doc = state.doc;
  if ($from.depth < 1) return false;
  const top = $from.index(0), at = doc.child(top);
  if (at.type.name === "dual") {
    if (dispatch) {
      const lines = [];
      at.forEach((sp) => sp.forEach((l) => lines.push(l)));
      const p = posOf(doc, top), tr = state.tr.replaceWith(p, p + at.nodeSize, lines);
      // The cursor stays on its line: the pair's and the columns' edges are gone from before it.
      if ($from.depth >= 3) tr.setSelection(TextSelection.create(tr.doc, $from.pos - ($from.index(1) === 0 ? 2 : 4)));
      dispatch(tr.setMeta("sx-message", "put two speeches back one under the other").scrollIntoView());
    }
    return true;
  }
  const a = speechAround(doc, top);
  if (!a) return false;
  if (!dispatch) return true;
  const b = a.to < doc.childCount && doc.child(a.to).type.name === "character" ? speechAround(doc, a.to) : null;
  const take = (r) => { const l = []; for (let k = r.from; k < r.to; k++) l.push(doc.child(k)); return l; };
  const left = schema.nodes.speech.create(null, take(a));
  const right = b ? schema.nodes.speech.create(null, take(b)) : schema.nodes.speech.create(null, [schema.nodes.character.create()]);
  const from = posOf(doc, a.from), to = posOf(doc, (b || a).to);
  const tr = state.tr.replaceWith(from, to, schema.nodes.dual.create(null, [left, right]));
  tr.setSelection(TextSelection.create(tr.doc, b ? $from.pos + 2 : from + 1 + left.nodeSize + 2));
  dispatch(tr.setMeta("sx-message", "put two speeches side by side").scrollIntoView());
  return true;
}

// "INT." or "EXT." typed at the start of a line makes it a scene heading; brackets are drawn round a
// parenthetical, so typed ones at its ends are taken out. Checked after every change to the line being typed in,
// however the text arrived.
const typing = new Plugin({
  appendTransaction(trs, _old, state) {
    if (!trs.some((t) => t.docChanged) || trs.some((t) => t.getMeta("sx-tab"))) return null;
    const $f = state.selection.$from, node = $f.parent, start = $f.start(), text = node.textContent;
    if (node.type.name === "page_break" && text && $f.depth === 1) {
      const tr = state.tr.delete(start, start + text.length), at = tr.mapping.map($f.after());
      tr.insert(at, schema.nodes.action.create(null, schema.text(text)));
      return tr.setSelection(TextSelection.create(tr.doc, at + 1 + text.length));
    }
    if (/^(int|ext|int\.\/ext|i\/e)\.(\s|$)/i.test(text) && ["action", "general"].includes(node.type.name))
      return state.tr.setNodeMarkup($f.before(), schema.nodes.scene_heading);
    if (node.type.name === "character") {
      // Extensions kept in one spelling: "(v.o)", "(vo)", "(0.s.)", "(contd)" become (V.O.), (O.S.), (CONT'D).
      const tr = state.tr;
      for (const m of [...text.matchAll(/\(([^()]*)\)/g)].reverse()) {
        const one = EXT_SPELLING[m[1].toUpperCase().replace(/0/g, "O").replace(/[\s.'’-]/g, "")];
        if (one && one !== m[1]) tr.insertText(one, start + m.index + 1, start + m.index + 1 + m[1].length);
      }
      if (tr.docChanged) return tr;
    }
    // A speech line that starts with "(" (typed or pasted) is a direction: the brackets are drawn, so they come out.
    if (node.type.name === "dialogue" && text.startsWith("(") && $f.depth >= 1) {
      const prev = $f.index($f.depth - 1) > 0 ? $f.node($f.depth - 1).child($f.index($f.depth - 1) - 1).type.name : "";
      if (prev === "character" || prev === "dialogue" || prev === "parenthetical") {
        const tr = state.tr;
        if (text.length > 1 && text.endsWith(")")) tr.delete(start + text.length - 1, start + text.length);
        return tr.delete(start, start + 1).setNodeMarkup($f.before(), schema.nodes.parenthetical);
      }
    }
    if (node.type.name === "parenthetical" && /^\(|\)$/.test(text)) {
      const tr = state.tr;
      if (text.endsWith(")")) tr.delete(start + text.length - 1, start + text.length);
      if (text.startsWith("(")) tr.delete(start, start + 1);
      return tr;
    }
    return null;
  },
});

// The extensions after a character's name, each in one spelling (typed variants are put right as they close).
export const EXTENSIONS = ["V.O.", "O.S.", "O.C.", "CONT'D", "PRE-LAP", "FILTERED"];
const EXT_SPELLING = Object.fromEntries(EXTENSIONS.map((x) => [x.replace(/[.'-]/g, ""), x]));

const shortcuts = {};
ELEMENTS.slice(0, 8).forEach(([name], i) => (shortcuts[`Mod-${i + 1}`] = setLine(name)));

// ---------- pasting ----------
// Text pasted from outside (a text file, Word, a web page, an email) is read the way a script is written: a line
// starting INT. or EXT. is a heading, a short line in capitals with words under it is a name and its speech ("(…)"
// lines being directions), CUT TO: is a transition, "> words <" is centred, and the rest is action. One line pasted
// goes into the line the cursor is on. Lines copied inside the script keep their kinds as they are.
const HEAD_RE = /^(\.(?=[A-Za-z0-9])|(int|ext|est|int\.?\/ext|i\/e)[.\s])/i;
function textToSlice(text) {
  const rows = text.replace(/\r\n?/g, "\n").split("\n");
  if (rows.length === 1) return rows[0] ? new Slice(Fragment.from(schema.text(rows[0])), 0, 0) : Slice.empty;
  const out = [], line = (k, t) => out.push(schema.nodes[k].create(null, t ? schema.text(t) : null));
  const blank = (j) => j < 0 || j >= rows.length || !rows[j].trim();
  for (let i = 0; i < rows.length; i++) {
    const t = rows[i].trim();
    if (!t) continue;
    if (HEAD_RE.test(t) && blank(i - 1)) { line("scene_heading", t.replace(/^\./, "")); continue; }
    if (TRANSITION_RE.test(t)) { line("transition", t); continue; }
    if (/^>.*<$/.test(t)) { line("centered", t.slice(1, -1).trim()); continue; }
    if (readsAs(t) === "character" && blank(i - 1) && !blank(i + 1)) {
      line("character", t);
      while (!blank(i + 1)) {
        const u = rows[++i].trim();
        if (/^\(.*\)$/.test(u)) line("parenthetical", u.slice(1, -1).trim()); else line("dialogue", u);
      }
      continue;
    }
    line("action", t);
  }
  return out.length ? new Slice(Fragment.from(out), 1, 1) : Slice.empty;
}
const pasting = new Plugin({
  props: {
    clipboardTextParser: (text) => textToSlice(text),
    handlePaste(view, event) {
      const html = event.clipboardData?.getData("text/html") || "", text = event.clipboardData?.getData("text/plain") || "";
      if (!text || /class="?sx-/.test(html)) return false;  // copied inside the script: the editor keeps the kinds
      view.dispatch(view.state.tr.replaceSelection(textToSlice(text)).scrollIntoView().setMeta("sx-message", ""));
      return true;
    },
  },
});

// ---------- pages ----------
// The script is one document drawn as US Letter pages: 54 lines of 12-pt type (9 in) a page. Each line's height
// is measured as drawn, and a page break is drawn before the line that would run past the foot of a page. A scene
// heading is never left alone at a page foot, nor a name (with its bracketed direction) without its speech. A long
// speech is cut at the end of a sentence, at least two lines on each side: "(MORE)" under the first part, and the
// name again with "(CONT'D)" at the top of the next page. Notes take their room on the sheets drawn here (so every
// sheet is a true letter page), but the page count leaves them out: they never print.
const LINE = 16, PAGE = 864, BLANK = new Set(["scene_heading", "action", "character", "transition", "shot", "act", "general", "dual", "centered", "lyric"]);
const pagesKey = new PluginKey("pages");

// A drawn block's own height and line geometry, leaving out any cut already drawn inside it.
function geometry(view, pos, node) {
  const el = view.nodeDOM(pos);
  if (!el || !el.offsetHeight) return { h: LINE };
  const cuts = [...el.querySelectorAll(".sx-speechcut")];
  const h = el.offsetHeight - cuts.reduce((t, c) => t + c.offsetHeight, 0);
  const box = el.getBoundingClientRect(), ratio = el.offsetHeight / (box.height || 1);
  // The line (from 0) that the character at offset k sits on.
  const lineOf = (k) => {
    const c = view.coordsAtPos(pos + 1 + k, 1);
    let y = (c.top - box.top) * ratio;
    cuts.forEach((x) => { const r = x.getBoundingClientRect(); if (r.bottom <= c.top + 1) y -= x.offsetHeight; });
    return Math.max(0, Math.floor((y + 2) / LINE));
  };
  return { h, lineOf, text: node.textContent };
}

// Where to cut a speech (from offset `from`, where an earlier cut left it) so the part before the cut fits in
// `room` with its "(MORE)" line: {k, first, rest} in lines, or null.
function cutSpeech(g, room, from = 0) {
  const base = from ? g.lineOf?.(from) || 0 : 0, most = Math.floor(room / LINE) - 1, total = Math.round(g.h / LINE) - base;
  if (most < 2 || total < 4 || !g.lineOf) return null;
  let best = null;
  for (const m of g.text.matchAll(/[.!?…][)"'”’]*\s+(?=\S)/g)) {
    if (m.index < from) continue;
    const k = m.index + m[0].length, endLine = g.lineOf(m.index) - base, nextLine = g.lineOf(k) - base;
    const first = endLine + 1, rest = total - nextLine + (nextLine === endLine ? 1 : 0);
    if (first > most) break;
    if (first >= 2 && rest >= 2) best = { k, first, rest };
  }
  return best;
}

// With `notes` false, as printed: notes take no room (the page count). With it true, as drawn on screen.
function measure(view, notes = true) {
  const blocks = [];
  view.state.doc.forEach((node, pos) => blocks.push({ node, pos, ...(UNPRINTED.has(node.type.name) && !notes ? { h: 0 } : geometry(view, pos, node)) }));
  const kind = (j) => blocks[j]?.node.type.name;
  const breaks = [];
  let y = 0, speaker = "";
  // The space above line i, and the whole of a speech j that has to be on the page if it can't be cut.
  const gap = (j) => (BLANK.has(kind(j)) || (notes && UNPRINTED.has(kind(j))) ? LINE : 0);
  let forced = false;
  blocks.forEach((b, i) => {
    const t = kind(i);
    if (UNPRINTED.has(t) && !notes) return;
    if (t === "page_break") { if (y > 0) forced = true; return; }
    if (forced) { forced = false; breaks.push({ pos: b.pos, fill: Math.max(0, PAGE - y) }); y = b.h; return; }
    if (t === "character") speaker = b.node.textContent;
    const top = y === 0 ? 0 : gap(i);
    let need = top + b.h;
    // What must stay with a heading (its next line) or a name (its directions and two lines of its speech).
    const speechStays = (j, used) => (y + used + blocks[j].h <= PAGE || cutSpeech(blocks[j], PAGE - y - used) ? Math.min(blocks[j].h, 2 * LINE) : blocks[j].h);
    if (t === "scene_heading" && blocks[i + 1] && (notes || !UNPRINTED.has(kind(i + 1)))) need += gap(i + 1) + Math.min(blocks[i + 1].h, PAGE / 2);
    if (t === "character") {
      let j = i + 1;
      while (kind(j) === "parenthetical") need += blocks[j++].h;
      if (kind(j) === "dialogue") need += speechStays(j, need);
    }
    if (t === "dialogue" && y > 0 && y + need > PAGE) {
      // Cut as often as it takes: a speech longer than a page goes on over several.
      let from = 0, cut, room = PAGE - y - top, cuts = 0;
      while ((cut = cutSpeech(b, room, from)) && cuts++ < 20) {
        breaks.push({ pos: b.pos + 1 + cut.k, fill: Math.max(0, room - (cut.first + 1) * LINE), cue: speaker });
        y = (1 + cut.rest) * LINE; from = cut.k; room = PAGE - LINE;
        if (y <= PAGE) break;
      }
      if (cuts) return;
    }
    if (y > 0 && y + need > PAGE) {
      breaks.push({ pos: b.pos, fill: PAGE - y });
      y = b.h;
    } else y += top + b.h;
  });
  return { breaks, last: Math.max(0, PAGE - y) };
}

const sheetTurn = (n, fill) => `<div class="sx-break-foot" style="height:${fill + 96}px"></div><div class="sx-break-gap"></div><div class="sx-break-head"><span>${n}.</span></div>`;

function pageBreak(n, fill) {
  return () => {
    const el = document.createElement("div");
    el.className = "sx-break";
    el.contentEditable = "false";
    el.innerHTML = sheetTurn(n, fill);
    return el;
  };
}

// A speech cut across the page: drawn inside the speech, at the start of the sentence that goes over.
function speechCut(n, fill, cue) {
  return () => {
    const el = document.createElement("span");
    el.className = "sx-break sx-speechcut";
    el.contentEditable = "false";
    const name = cue.replace(/\s*\(CONT['’]D\)\s*$/i, "").trim().toUpperCase().replace(/[&<>]/g, "");
    el.innerHTML = `<span class="sx-more">(MORE)</span>${sheetTurn(n, fill)}<span class="sx-contd">${name} (CONT'D)</span>`;
    return el;
  };
}

// ---------- suggestions as you type a scene heading ----------
// Like the writing tools writers know: an empty heading offers INT. / EXT. / INT./EXT.; after that, every heading
// ending already written in this script that starts with what's typed ("NEW YORK - NIGHT", "NEW YORK (A CALL…"),
// so the list learns the script's places and times as it grows. The first is highlighted: Enter or Tab takes it,
// Up and Down choose another, Escape closes. It opens only while typing, never just because the cursor arrives.
// A heading that came from a card without INT. or EXT. offers them when the cursor is put at its very start.
const PREFIXES = ["INT. ", "EXT. ", "INT./EXT. "];
const TIMES = ["DAY", "NIGHT", "CONTINUOUS", "LATER", "MORNING", "EVENING", "MOMENTS LATER", "SAME TIME"];
const PREFIX_RE = /^\s*(int\.\/ext\.|i\/e\.?|int\.|ext\.|est\.)\s*/i;
const suggestKey = new PluginKey("suggest");

// A character's name: while typing it, the names in People and the names already speaking in this script that
// start with what's typed; after "(", the extensions.
const cueName = (text) => text.replace(/\s*\(.*$/, "").trim().toUpperCase();

function cueSuggestions(state, typing, people) {
  const { $from } = state.selection, node = $from.parent, text = node.textContent, at = $from.parentOffset, start = $from.start();
  if (!typing || at !== text.length || !text.trim()) return null;
  const open = text.lastIndexOf("(");
  if (open >= 0) {
    if (text.indexOf(")", open) >= 0) return null;
    const typed = text.slice(open + 1).toUpperCase();
    const items = EXTENSIONS.filter((x) => x.startsWith(typed)).map((x) => `(${x})`);
    return items.length ? { from: start + open, to: start + at, items, pick: 0 } : null;
  }
  const typed = text.toUpperCase().trimStart(), seen = new Set();
  const add = (name) => { const n = cueName(name || ""); if (n && n.startsWith(typed) && n !== typed.trim()) seen.add(n); };
  state.doc.descendants((n) => { if (n.type.name === "character" && n !== node) add(n.textContent); return n.isBlock && !n.isTextblock; });
  (people() || []).forEach(add);
  const items = [...seen].sort();
  return items.length ? { from: start, to: start + at, items, pick: 0 } : null;
}

// A direction under a name: while typing, the languages ("in Spanish", "in Japanese"…) and the directions already used in
// this script that start with what's typed, then the common ones. Any other language can simply be typed: "in Wolof".
const LANGUAGES = ["Spanish", "Basque", "English", "French", "Italian", "German", "Portuguese", "Catalan", "Galician", "Arabic",
  "Japanese", "Chinese", "Russian", "Greek", "Latin", "Hebrew", "Yiddish", "Dutch", "Polish", "Irish", "Welsh"];
const DIRECTIONS = ["beat", "pause", "into phone", "on phone", "quietly", "whispering", "to herself", "to himself", "to themselves", "re: ", "then", "subtitled"];
function directionSuggestions(state, typing) {
  const { $from } = state.selection, node = $from.parent, text = node.textContent, at = $from.parentOffset, start = $from.start();
  if (!typing || at !== text.length || !text.trim()) return null;
  // After a ";" the next part of the direction ("in Spanish; quietly").
  const cut = text.lastIndexOf(";") + 1, part = text.slice(cut).trimStart(), from = start + text.length - part.length;
  if (!part) return null;
  const used = new Map();
  state.doc.descendants((n) => {
    if (n.type.name === "parenthetical" && n !== node) n.textContent.split(";").map((x) => x.trim()).filter(Boolean).forEach((x) => used.set(x.toLowerCase(), x));
    return n.isBlock && !n.isTextblock;
  });
  const low = part.toLowerCase(), seen = new Map();
  const add = (x) => { if (x.toLowerCase().startsWith(low) && x.toLowerCase() !== low && !seen.has(x.toLowerCase())) seen.set(x.toLowerCase(), x); };
  [...used.values()].forEach(add);
  LANGUAGES.forEach((l) => add(`in ${l}`));
  DIRECTIONS.forEach(add);
  const items = [...seen.values()].slice(0, 8);
  return items.length ? { from, to: start + at, items, pick: 0, lower: true } : null;
}

function suggestions(state, typing, people) {
  const { $from, empty } = state.selection, node = $from.parent;
  if (empty && node.type.name === "character") return cueSuggestions(state, typing, people);
  if (empty && node.type.name === "parenthetical") return directionSuggestions(state, typing);
  if (!empty || node.type.name !== "scene_heading") return null;
  const text = node.textContent, at = $from.parentOffset, start = $from.start();
  const pre = text.match(PREFIX_RE);
  if (!pre) {
    const typed = text.slice(0, at);
    if (!text.trim()) return { from: start, to: start + at, items: PREFIXES, pick: 0 };
    if (typing && at === text.length && !/\s/.test(typed)) {
      const fits = PREFIXES.filter((p) => p.toUpperCase().startsWith(typed.toUpperCase()));
      return fits.length ? { from: start, to: start + at, items: fits, pick: 0 } : null;
    }
    return at === 0 ? { from: start, to: start, items: PREFIXES, pick: -1 } : null;
  }
  if (!typing || at < pre[0].length || at !== text.length) return null;
  const typed = text.slice(pre[0].length).toUpperCase();
  const seen = new Set();
  state.doc.forEach((n) => {
    if (n.type.name !== "scene_heading" || n === node) return;
    const m = n.textContent.match(PREFIX_RE), rest = (m ? n.textContent.slice(m[0].length) : n.textContent).trim().toUpperCase();
    if (rest && rest.startsWith(typed) && rest !== typed.trim()) seen.add(rest);
  });
  let items = [...seen].sort();
  const dash = typed.lastIndexOf(" - ");
  if (!items.length && dash >= 0) items = TIMES.filter((t) => t.startsWith(typed.slice(dash + 3)) && t !== typed.slice(dash + 3)).map((t) => typed.slice(0, dash + 3) + t);
  return items.length && typed.trim() ? { from: start + pre[0].length, to: start + at, items, pick: 0 } : null;
}

function suggestPlugin(people) {
  let box = null, list = null, pick = -1;
  const close = () => { box?.remove(); box = null; list = null; pick = -1; };
  const take = (view, i) => {
    const item = list.items[i], { from, to } = list;
    close();
    view.dispatch(view.state.tr.insertText(item, from, to));
    view.focus();
  };
  const draw = (view) => {
    if (!box) {
      box = document.createElement("div"); box.className = "sx-suggest";
      box.addEventListener("mousedown", (e) => { const li = e.target.closest("[data-i]"); if (li) { e.preventDefault(); take(view, Number(li.dataset.i)); } });
      document.body.appendChild(box);
    }
    box.classList.toggle("lower", !!list.lower);
    box.innerHTML = list.items.map((x, i) => `<div data-i="${i}" class="${i === pick ? "on" : ""}">${x.trim().replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]))}</div>`).join("");
    box.querySelector(".on")?.scrollIntoView({ block: "nearest" });
    const c = view.coordsAtPos(list.from);
    const h = box.offsetHeight, below = c.bottom + 4 + h < innerHeight;
    box.style.left = `${c.left}px`; box.style.top = `${below ? c.bottom + 4 : Math.max(4, c.top - 4 - h)}px`;
  };
  return new Plugin({
    key: suggestKey,
    props: {
      handleKeyDown(view, e) {
        if (!list) return false;
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          const n = list.items.length;
          pick = e.key === "ArrowDown" ? (pick + 1) % n : pick <= 0 ? n - 1 : pick - 1;
          draw(view); return true;
        }
        if (e.key === "Tab" && !e.shiftKey) { take(view, Math.max(0, pick)); return true; }
        if (e.key === "Enter" && pick >= 0) { take(view, pick); return true; }
        if (e.key === "Escape") { close(); return true; }
        return false;
      },
      handleDOMEvents: { blur: () => { setTimeout(close, 150); return false; } },
    },
    view: () => ({
      update(view, prev) {
        const typing = !prev.doc.eq(view.state.doc);
        const next = view.hasFocus() ? suggestions(view.state, typing, people) : null;
        if (!next) return close();
        const same = list && list.from === next.from && list.items.join() === next.items.join();
        list = next;
        if (!same) pick = next.pick;
        draw(view);
      },
      destroy: close,
    }),
  });
}

const pages = new Plugin({
  key: pagesKey,
  state: {
    init: () => ({ breaks: [], last: PAGE }),
    apply(tr, v) {
      const m = tr.getMeta(pagesKey);
      if (m) return m;
      return tr.docChanged ? { ...v, breaks: v.breaks.map((b) => ({ ...b, pos: tr.mapping.map(b.pos, -1) })) } : v;
    },
  },
  props: {
    decorations(state) {
      const { breaks } = pagesKey.getState(state), deco = [];
      breaks.forEach((b, i) => {
        if (b.cue != null) {
          deco.push(Decoration.widget(b.pos, speechCut(i + 2, b.fill, b.cue), { side: -1, key: `pc${i}-${b.fill}-${b.cue}`, ignoreSelection: true, marks: [] }));
          return;
        }
        const node = state.doc.nodeAt(b.pos);
        if (!node) return;
        deco.push(Decoration.widget(b.pos, pageBreak(i + 2, b.fill), { side: -1, key: `pb${i}-${b.fill}`, ignoreSelection: true }));
        deco.push(Decoration.node(b.pos, b.pos + node.nodeSize, { class: "sx-pagetop" }));
      });
      return DecorationSet.create(state.doc, deco);
    },
  },
  view(view) {
    // A cut speech rewraps once drawn, so the pages may be measured again; a few rounds at most after each change.
    let frame = 0, rounds = 0;
    const run = (fresh) => {
      clearTimeout(frame);
      if (fresh) rounds = 0;
      frame = setTimeout(() => {
        const next = measure(view), printed = measure(view, false).breaks.length + 1, cur = pagesKey.getState(view.state);
        view.dom.style.paddingBottom = `${next.last}px`;
        if (JSON.stringify(next) !== JSON.stringify(cur) && rounds++ < 4) view.dispatch(view.state.tr.setMeta(pagesKey, next).setMeta("addToHistory", false));
        view.dom.dispatchEvent(new CustomEvent("sx-pages", { detail: { sheets: next.breaks.length + 1, printed } }));
      }, 120);
    };
    run(true);
    document.fonts?.ready.then(() => run(true));
    return { update: (v, prev) => { const fresh = !prev.doc.eq(v.state.doc); if (fresh || pagesKey.getState(prev) !== pagesKey.getState(v.state)) run(fresh); }, destroy: () => clearTimeout(frame) };
  },
});

// ---------- marks from the cards ----------
// A heading whose card has changed since its pull, or whose card was set aside, gets a small mark after its text
// (never printed). `cardMark(node)` (from the page) says which; a click calls `onCardMark(pos, kind)`. Nothing in the
// script changes until the writer chooses.
function cardMarks(getMark, onMark) {
  return new Plugin({
    props: {
      decorations(state) {
        const deco = [];
        state.doc.forEach((node, pos) => {
          if (node.type.name !== "scene_heading") return;
          const kind = getMark(node);
          if (!kind) return;
          deco.push(Decoration.widget(pos + node.nodeSize - 1, (view) => {
            const el = document.createElement("button");
            el.type = "button"; el.className = `sx-cardmark ${kind}`; el.contentEditable = "false";
            el.textContent = kind === "changed" ? "card changed" : "card set aside";
            el.title = kind === "changed" ? "The scene card has changed since this scene was pulled. Click to see what's new." : "This scene's card was set aside on the Scenes tab.";
            el.addEventListener("mousedown", (e) => { e.preventDefault(); onMark(pos, kind); });
            return el;
          }, { side: 1, key: `cm${pos}${kind}`, ignoreSelection: true }));
        });
        return DecorationSet.create(state.doc, deco);
      },
    },
  });
}

// ---------- find ----------
// Every place the words being looked for appear (any capitals), lit on the page; the one being looked at, brighter.
const findKey = new PluginKey("find");
const findAll = (doc, q) => {
  const out = [];
  if (!q) return out;
  const low = q.toLowerCase();
  doc.descendants((node, pos) => {
    if (!node.isTextblock) return;
    const t = node.textContent.toLowerCase();
    for (let i = t.indexOf(low); i >= 0; i = t.indexOf(low, i + low.length)) out.push({ from: pos + 1 + i, to: pos + 1 + i + q.length });
    return false;
  });
  return out;
};
const finder = new Plugin({
  key: findKey,
  state: {
    init: () => ({ q: "", at: -1 }),
    apply: (tr, v) => tr.getMeta(findKey) || v,
  },
  props: {
    decorations(state) {
      const { q, at } = findKey.getState(state);
      if (!q) return null;
      return DecorationSet.create(state.doc, findAll(state.doc, q).map((m, i) => Decoration.inline(m.from, m.to, { class: i === at ? "sx-found on" : "sx-found" })));
    },
  },
});

// The scene note for a scene played in Basque (the writer's rule: one note, then the whole scene in English).
export const BASQUE_NOTE = "NOTE: All dialogue in this scene is in Basque, subtitled.";
const SPANISH = "in Spanish";

const words = (doc) => {
  let n = 0;
  doc.descendants((node) => {
    if (node.isTextblock && !UNPRINTED.has(node.type.name)) n += (node.textContent.match(/\S+/g) || []).length;
    return !node.isTextblock;
  });
  return n;
};

// A scene's lasting key: its card's id, or the name given to a scene with no card.
const sceneKey = (node) => (node.attrs.cards || [])[0] || node.attrs.sid || "";

export function mountScript(el, { doc, people = () => [], onChange, onLine, onPages, onScene, onNoteClick = () => {}, cardMark = () => null, onCardMark = () => {} }) {
  const state = EditorState.create({
    doc: doc && doc.content?.length ? schema.nodeFromJSON(doc) : schema.node("doc", null, [schema.nodes.scene_heading.create()]),
    plugins: [
      suggestPlugin(people), pasting, history(), typing, pages, finder, cardMarks((n) => cardMark(n), (pos, kind) => onCardMark(pos, kind)),
      keymap({ ...shortcuts, Enter: enter, Tab: tab(false), "Shift-Tab": tab(true),
        "Mod-z": undo, "Shift-Mod-z": redo, "Mod-y": redo,
        "Mod-b": toggleMark(schema.marks.strong), "Mod-i": toggleMark(schema.marks.em), "Mod-u": toggleMark(schema.marks.underline), "Ctrl-Alt-d": sideBySide }),
      keymap(baseKeymap),
    ],
  });
  const view = new EditorView(el, {
    state,
    // A click on highlighted words shows their note(s) beside the page.
    handleClick(v, pos, event) {
      const ids = [];
      for (let x = event.target; x && x !== v.dom; x = x.parentElement) if (x.dataset?.note) ids.push(x.dataset.note);
      if (ids.length) onNoteClick(ids);
      return false;
    },
    dispatchTransaction(tr) {
      view.updateState(view.state.apply(tr));
      if (tr.docChanged) onChange?.(tr.getMeta("sx-message") || "");
      onLine?.(here(view.state).type.name);
      onScene?.(sceneAt());
    },
  });
  // The scene the cursor is in: {pos, n, key, title}, or null before the first heading.
  const sceneAt = () => {
    const at = view.state.selection.from;
    let found = null, n = 0;
    view.state.doc.forEach((node, pos) => {
      if (node.type.name !== "scene_heading" || pos > at) return;
      n++;
      found = { pos, n, key: sceneKey(node), heading: node.textContent,
        title: Object.values(node.attrs.pulled || {}).map((p) => p.card?.title || "").filter(Boolean).join(" + ") };
    });
    return found;
  };
  view.dom.addEventListener("sx-pages", (e) => onPages?.(e.detail));
  onLine?.(here(view.state).type.name);
  // A scene runs from its heading to the next heading.
  const sceneEnd = (pos) => {
    let end = view.state.doc.content.size;
    view.state.doc.forEach((node, p) => { if (p > pos && node.type.name === "scene_heading" && end === view.state.doc.content.size) end = p; });
    return end;
  };
  return {
    view,
    json: () => view.state.doc.toJSON(),
    words: () => words(view.state.doc),
    setLine: (name) => { setLine(name)(view.state, view.dispatch); if (name === "page_break") enter(view.state, view.dispatch); view.focus(); },
    // Scenes for the cells beside the page: [{pos, heading, title, cards}].
    scenes: () => {
      const out = [];
      view.state.doc.forEach((node, pos) => {
        if (node.type.name === "scene_heading") out.push({ pos, n: out.length + 1, key: sceneKey(node), heading: node.textContent, cards: node.attrs.cards || [],
          title: Object.values(node.attrs.pulled || {}).map((p) => p.card?.title || "").filter(Boolean).join(" + ") });
      });
      return out;
    },
    sceneAt,
    // Notes. addNote(id): marks the selected words (or, with nothing selected, the heading of the scene the cursor is
    // in) with the note `id`; returns {on: "words" | "scene", quote} or null. noteSpots(): where each note's words are.
    addNote(id) {
      const st = view.state, { from, to, empty } = st.selection;
      let a = from, b = to, on = "words";
      if (empty) {
        const sc = sceneAt();
        if (!sc) return null;
        const head = st.doc.nodeAt(sc.pos);
        if (!head.content.size) return null;
        a = sc.pos + 1; b = sc.pos + head.nodeSize - 1; on = "scene";
      }
      const quote = st.doc.textBetween(a, b, " ").slice(0, 400);
      if (!quote.trim()) return null;
      view.dispatch(st.tr.addMark(a, b, schema.marks.comment.create({ id })).setMeta("sx-message", "added a note"));
      return { on, quote };
    },
    removeNote(id) {
      const tr = view.state.tr;
      view.state.doc.descendants((node, pos) => {
        if (node.isText) node.marks.forEach((m) => { if (m.type === schema.marks.comment && m.attrs.id === id) tr.removeMark(pos, pos + node.nodeSize, m); });
      });
      if (tr.docChanged) view.dispatch(tr.setMeta("sx-message", ""));
    },
    noteSpots() {
      const out = {};
      view.state.doc.descendants((node, pos) => {
        if (!node.isText) return;
        node.marks.forEach((m) => {
          if (m.type !== schema.marks.comment) return;
          const o = out[m.attrs.id] || (out[m.attrs.id] = { from: pos, to: pos + node.nodeSize });
          o.from = Math.min(o.from, pos); o.to = Math.max(o.to, pos + node.nodeSize);
        });
      });
      return out;
    },
    goToNote(id) {
      const spot = this.noteSpots()[id];
      if (!spot) return false;
      view.dispatch(view.state.tr.setSelection(TextSelection.create(view.state.doc, spot.from, spot.to)).scrollIntoView());
      const el = view.dom.querySelector(`[data-note="${CSS.escape(id)}"]`);
      el?.scrollIntoView({ block: "center" });
      view.dom.querySelectorAll(`[data-note="${CSS.escape(id)}"]`).forEach((x) => { x.classList.add("sx-nm-flash"); setTimeout(() => x.classList.remove("sx-nm-flash"), 1600); });
      return true;
    },
    // The line at index i of the script (as Tips counts them), brought into view with the cursor on it.
    goToIndex(i) {
      const doc = view.state.doc;
      if (i == null || i < 0 || i >= doc.childCount) return;
      let pos = 0;
      for (let k = 0; k < i; k++) pos += doc.child(k).nodeSize;
      const inner = doc.child(i).isTextblock ? pos + 1 : pos + 3;
      view.dispatch(view.state.tr.setSelection(TextSelection.create(view.state.doc, Math.min(inner, view.state.doc.content.size))).scrollIntoView());
      view.focus();
      const el = view.nodeDOM(pos);
      el?.scrollIntoView({ block: "center" });
      el?.classList.add("sx-flash"); setTimeout(() => el?.classList.remove("sx-flash"), 1600);
    },
    goTo: (pos) => {
      view.dispatch(view.state.tr.setSelection(TextSelection.create(view.state.doc, pos + 1)));
      view.focus();
      view.nodeDOM(pos)?.scrollIntoView({ block: "start" });
    },
    // Where a drop at (x, y) would land: the gap between two lines, and that gap's height on the page.
    dropAt(x, y) {
      const hit = view.posAtCoords({ left: x, top: y });
      if (!hit) return null;
      const $p = view.state.doc.resolve(Math.min(hit.pos, view.state.doc.content.size));
      if ($p.depth < 1) return { pos: $p.pos, edge: null };
      const start = $p.before(1), node = view.state.doc.nodeAt(start), dom = view.nodeDOM(start);
      const r = dom.getBoundingClientRect(), after = y > r.top + r.height / 2;
      return { pos: after ? start + node.nodeSize : start, dom, after };
    },
    // A note (never printed) under the line the cursor is on, or at the end: how the Drawer pulls something in.
    insertNote(text, message) {
      const { $from } = view.state.selection;
      const at = $from.depth >= 1 ? $from.after(1) : view.state.doc.content.size;
      const tr = view.state.tr.insert(at, schema.nodes.note.create(null, text ? schema.text(text) : null));
      view.dispatch(tr.setSelection(TextSelection.create(tr.doc, at + 1)).setMeta("sx-message", message).scrollIntoView());
      view.focus();
    },
    // Pulls from a scene's card, and the reorder: each one change, saved with a plain message, undoable with Cmd+Z.
    heading: (pos) => view.state.doc.nodeAt(pos),
    setHeadingText(pos, text, message) {
      const node = view.state.doc.nodeAt(pos);
      view.dispatch(view.state.tr.replaceWith(pos + 1, pos + node.nodeSize - 1, text ? schema.text(text) : []).setMeta("sx-message", message));
    },
    noteAfterHeading(pos, text, message) {
      const node = view.state.doc.nodeAt(pos), at = pos + node.nodeSize;
      view.dispatch(view.state.tr.insert(at, schema.nodes.note.create(null, schema.text(text))).setMeta("sx-message", message));
    },
    setPulled(pos, attrs, message) {
      const node = view.state.doc.nodeAt(pos);
      view.dispatch(view.state.tr.setNodeMarkup(pos, null, { ...node.attrs, ...attrs }).setMeta("sx-message", message));
    },
    cutScene(pos, message) {
      view.dispatch(view.state.tr.delete(pos, sceneEnd(pos)).setMeta("sx-message", message));
    },
    refresh: () => view.dispatch(view.state.tr.setMeta("cardmarks", true)),
    // Bold, italic, underline on the selected words (or on what's typed next).
    mark(name) { toggleMark(schema.marks[name])(view.state, view.dispatch); view.focus(); },
    marksHere: () => {
      const { $from, from, to, empty } = view.state.selection;
      const on = (m) => (empty ? (view.state.storedMarks || $from.marks()).some((x) => x.type === m) : view.state.doc.rangeHasMark(from, to, m));
      return { strong: on(schema.marks.strong), em: on(schema.marks.em), underline: on(schema.marks.underline) };
    },
    // Find and replace. find(q) lights every match and goes to the first after the cursor: {count, at}.
    find(q, step = 0) {
      const all = findAll(view.state.doc, q), cur = findKey.getState(view.state);
      let at = -1;
      if (all.length) {
        if (step && cur.q === q && cur.at >= 0) at = (cur.at + step + all.length) % all.length;
        else { const from = view.state.selection.from; at = all.findIndex((m) => m.from >= from); if (at < 0) at = 0; }
      }
      const tr = view.state.tr.setMeta(findKey, { q, at }).setMeta("addToHistory", false);
      if (at >= 0) tr.setSelection(TextSelection.create(tr.doc, all[at].from, all[at].to)).scrollIntoView();
      view.dispatch(tr);
      if (at >= 0) {
        // Bring the match to the middle of whatever scrolls the page (a long speech can be taller than the window).
        const c = view.coordsAtPos(all[at].from);
        let box = view.dom.parentElement;
        while (box && !(box.scrollHeight > box.clientHeight && /auto|scroll/.test(getComputedStyle(box).overflowY))) box = box.parentElement;
        if (box) { const r = box.getBoundingClientRect(); box.scrollTop += c.top - r.top - r.height / 2; }
      }
      return { count: all.length, at };
    },
    replace(q, by) {
      const all = findAll(view.state.doc, q), { at } = findKey.getState(view.state), m = all[at];
      if (!m) return this.find(q);
      view.dispatch(view.state.tr.insertText(by, m.from, m.to).setMeta("sx-message", ""));
      return this.find(q);
    },
    replaceAll(q, by) {
      const all = findAll(view.state.doc, q);
      if (!all.length) return 0;
      const tr = view.state.tr;
      [...all].reverse().forEach((m) => tr.insertText(by, m.from, m.to));
      view.dispatch(tr.setMeta(findKey, { q, at: -1 }).setMeta("sx-message", `replaced "${q}" with "${by}" (${all.length})`));
      return all.length;
    },
    endFind() { view.dispatch(view.state.tr.setMeta(findKey, { q: "", at: -1 }).setMeta("addToHistory", false)); },
    // "(in Spanish)" under the name of the speech the cursor is in: on, or off again. Returns false outside a speech.
    sideBySide: () => { const ok = sideBySide(view.state, view.dispatch); view.focus(); return ok; },
    toggleSpanish() {
      const { $from } = view.state.selection;
      if ($from.depth < 1) return false;
      const d = $from.depth - 1, doc = $from.node(d), i0 = $from.index(d);
      let i = i0;
      while (i >= 0 && ["dialogue", "parenthetical"].includes(doc.child(i).type.name)) i--;
      if (i < 0 || doc.child(i).type.name !== "character") return false;
      let pos = $from.start(d);
      for (let j = 0; j <= i; j++) pos += doc.child(j).nodeSize;
      const next = doc.child(i + 1), tr = view.state.tr;
      if (next?.type.name === "parenthetical") {
        const t = next.textContent;
        if (t.toLowerCase().startsWith(SPANISH.toLowerCase())) {
          const rest = t.slice(SPANISH.length).replace(/^[;,]\s*/, "");
          if (rest) tr.replaceWith(pos + 1, pos + next.nodeSize - 1, schema.text(rest));
          else tr.delete(pos, pos + next.nodeSize);
          view.dispatch(tr.setMeta("sx-message", "took off \"in Spanish\"")); view.focus(); return true;
        }
        tr.insertText(`${SPANISH}; `, pos + 1);
      } else tr.insert(pos, schema.nodes.parenthetical.create(null, schema.text(SPANISH)));
      view.dispatch(tr.setMeta("sx-message", "marked a speech \"in Spanish\"")); view.focus();
      return true;
    },
    // The Basque note under the heading of the scene the cursor is in: on, or off again. False before any scene.
    toggleBasque() {
      const sc = sceneAt();
      if (!sc) return false;
      const head = view.state.doc.nodeAt(sc.pos), at = sc.pos + head.nodeSize, next = view.state.doc.nodeAt(at);
      if (next && next.textContent.trim() === BASQUE_NOTE) view.dispatch(view.state.tr.delete(at, at + next.nodeSize).setMeta("sx-message", "took off the Basque note"));
      else view.dispatch(view.state.tr.insert(at, schema.nodes.action.create(null, schema.text(BASQUE_NOTE))).setMeta("sx-message", "marked a scene as played in Basque, subtitled"));
      view.focus();
      return true;
    },
    // The kind of speech line the cursor is in, for the toolbar: is it in Spanish? Is the scene in Basque?
    langHere() {
      const { $from } = view.state.selection;
      let spanish = false, basque = false, pair = false;
      if ($from.depth >= 1) {
        const doc = $from.node($from.depth - 1);
        pair = inColumn($from);
        let i = $from.index($from.depth - 1);
        while (i >= 0 && ["dialogue", "parenthetical"].includes(doc.child(i).type.name)) i--;
        if (i >= 0 && doc.child(i).type.name === "character" && i + 1 < doc.childCount) spanish = doc.child(i + 1).type.name === "parenthetical" && doc.child(i + 1).textContent.toLowerCase().startsWith(SPANISH.toLowerCase());
      }
      const sc = sceneAt();
      if (sc) { const n = view.state.doc.nodeAt(sc.pos + view.state.doc.nodeAt(sc.pos).nodeSize); basque = n?.textContent.trim() === BASQUE_NOTE; }
      return { spanish, basque, pair };
    },
    setDoc(json, message) {
      view.dispatch(view.state.tr.replaceWith(0, view.state.doc.content.size, schema.nodeFromJSON(json).content).setMeta("sx-message", message));
    },
    // Put the scenes in the order of `rank(node)` (a number, or null for a scene with no card: it keeps its place
    // after the scene before it). Lines before the first heading stay first. Returns false when nothing moves.
    reorder(rank, message) {
      const blocks = [], scenesL = [];
      let cur = null;
      view.state.doc.forEach((node) => {
        if (node.type.name === "scene_heading") { cur = { head: node, nodes: [node] }; scenesL.push(cur); }
        else if (cur) cur.nodes.push(node); else blocks.push(node);
      });
      let last = -1;
      scenesL.forEach((sc, i) => { const r = rank(sc.head); sc.key = r == null ? last + 0.001 * (i + 1) : r; if (r != null) last = r; sc.i = i; });
      const sorted = [...scenesL].sort((a, b) => a.key - b.key || a.i - b.i);
      if (sorted.every((sc, i) => sc.i === i)) return false;
      const content = [...blocks, ...sorted.flatMap((sc) => sc.nodes)];
      view.dispatch(view.state.tr.replaceWith(0, view.state.doc.content.size, content).setMeta("sx-message", message));
      return true;
    },
    insertScene(pos, nodes, message) {
      const frag = nodes.map((n) => schema.nodeFromJSON(n));
      view.dispatch(view.state.tr.insert(pos, frag).setMeta("sx-message", message));
    },
    moveScene(from, to, message) {
      const end = sceneEnd(from);
      if (to >= from && to <= end) return false;
      const slice = view.state.doc.slice(from, end), tr = view.state.tr.delete(from, end);
      tr.insert(tr.mapping.map(to), slice.content);
      view.dispatch(tr.setMeta("sx-message", message));
      return true;
    },
  };
}
