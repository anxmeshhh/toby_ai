// What the pages of the panel and the talking are made of, for your real PC and for the made-up one.
// PAGES: {name: [what the list says about it, words to find it by, what is on it]}, home() and the rest are in pages.js or demo-pages.js.
const left = ms => { const s = Math.max(0, Math.round(ms / 1000)), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60; return h ? `${h} h ${m} min` : `${m}:${String(s % 60).padStart(2, '0')}`; };
const clock = ms => new Date(ms).toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'});
let ticks = [];  // what counts down or moves on the open page, once a second
function link(title, sub, does) { const li = el('li', 'link'), b = el('button'); b.type = 'button'; b.append(el('b', '', title), el('span', '', sub)); b.onclick = does; li.append(b, icon('next')); return li; }
function flip(on, label, does) { const c = el('input', 'switch'); c.type = 'checkbox'; c.role = 'switch'; c.defaultChecked = c.checked = on; c.ariaLabel = label; c.onchange = () => does(c.checked); return c; }
function pick(about, options, now, does, off = []) {
  const g = el('div', 'pick'); g.role = 'group'; g.ariaLabel = about;
  for (const o of options) { const b = el('button', '', o); b.type = 'button'; b.ariaPressed = String(o === now); b.disabled = off.includes(o); b.onclick = () => does(o); g.append(b); }
  return g;
}
function meter(name, percent, value, note) {
  const d = el('div', 'meter' + (percent >= 85 ? ' high' : '')), top = el('p'), bar = el('pre', '', '#'.repeat(Math.round(percent / 100 * 16)).padEnd(16, '.'));
  bar.ariaHidden = 'true'; top.append(el('b', '', name), el('span', '', value)); d.append(top, bar); if (note) d.append(el('span', 'small', note));
  return d;
}
function wide(control, text) { const li = el('li', 'wide'); if (text) li.append(el('span', '', text)); li.append(control); return li; }
function stats(list) { const d = el('div', 'stats'); for (const [k, v] of list) { const p = el('p'); p.append(el('span', '', k), el('b', '', v)); d.append(p); } return d; }
const thousands = n => n < 1000 ? String(n) : Math.round(n / 1000) + 'K';
let picked = -1;  // the day you tapped
/** Tokens a day. One color, because it's one thing; tap a day to read it. */
function chart(days) {
  const f = el('figure'), says = el('figcaption'), bars = el('div', 'bars'), top = Math.max(1, ...days);
  const day = i => { const d = new Date(); d.setDate(d.getDate() - (days.length - 1 - i)); return i === days.length - 1 ? 'Today' : d.toLocaleDateString([], {weekday: 'short', day: 'numeric', month: 'short'}); };
  const show = i => { picked = i; says.replaceChildren(el('span', '', `Tokens, ${day(i)}`), el('b', '', thousands(days[i]))); [...bars.children].forEach((b, n) => { b.ariaPressed = String(n === i); }); };
  days.forEach((n, i) => { const b = el('button'), bar = el('i'); b.type = 'button'; b.ariaLabel = `${day(i)}: ${thousands(n)} tokens`; bar.style.height = n / top * 100 + '%'; b.append(bar); b.onclick = b.onpointerenter = b.onfocus = () => show(i); bars.append(b); });
  const ends = el('p'); ends.append(el('span', '', day(0)), el('span', '', 'Today'));
  f.append(says, bars, ends); show(picked < 0 ? days.length - 1 : picked); return f;
}

// ---- going between the pages ----
let shown = '';
/** Puts words in the chat box, for you to finish. */
function write(text) { panel(false); $('text').value = text; typed(); $('text').focus(); }

/** Shows the open page anew, and keeps your place and the button you are on. What didn't change stays: you may be just tapping it. */
function redraw() {
  const page = $('page'), before = ticks; ticks = [];
  const nodes = shown ? PAGES[shown][2]() : home();
  if (nodes.length === page.childNodes.length && nodes.every((n, i) => n.isEqualNode(page.childNodes[i]))) { ticks = before; return; }
  const was = document.activeElement, at = page.contains(was) ? [...page.querySelectorAll('button,input')].indexOf(was) : -1, label = was?.ariaLabel || was?.textContent, top = $('side').scrollTop;
  page.replaceChildren(...nodes);
  $('side').scrollTop = top;
  if (at < 0) return;
  const now = [...page.querySelectorAll('button,input')]; (now.find(b => (b.ariaLabel || b.textContent) === label) || now[Math.min(at, now.length - 1)])?.focus({preventScroll: true});
}
function go(name) {
  shown = name; picked = -1; $('find').value = ''; $('hits').hidden = true; $('page').hidden = false;
  $('title').textContent = name || 'Toby'; $('back').hidden = !name; $('home').hidden = $('screens').hidden = !!name;
  redraw(); $('side').scrollTop = 0; (name ? $('back') : $('shut')).focus({preventScroll: true});
}
$('back').onclick = () => go('');
$('find').oninput = () => {
  const q = $('find').value.trim().toLowerCase(), hits = Object.entries(PAGES).filter(([name, [, find]]) => (name + ' ' + find).toLowerCase().includes(q));
  $('hits').hidden = !q; $('page').hidden = $('screens').hidden = !!q;
  $('hits').replaceChildren(...hits.length ? hits.map(([name, [about]]) => link(name, about(), () => go(name))) : [item('Nothing found', 'Ask me in the chat instead')]);
};
setInterval(() => {
  if (!body.classList.contains('open')) return;
  ticks.forEach(t => t());
}, 1000);

// ---- talking ----
let level = 0;  // how loud it is now, 0 to 1
// The wave, drawn with letters: the newest sound is at the right.
const past = Array(120).fill(0);
setInterval(() => {
  const c = $('wave'), w = c.clientWidth, h = c.clientHeight;
  if (c.hidden || !w) return;
  past.push(level); past.shift();
  const dpr = Math.min(devicePixelRatio || 1, 3), ch = 7, line = 7, cols = Math.min(past.length, Math.floor(w / ch)), rows = Math.floor(h / line), g = c.getContext('2d');
  c.width = w * dpr; c.height = h * dpr; g.scale(dpr, dpr); g.fillStyle = getComputedStyle(c).color; g.font = '10px "JetBrains Mono", monospace'; g.textAlign = 'center'; g.textBaseline = 'middle';
  for (let x = 0; x < cols; x++) for (let y = 0; y < rows; y++) {
    const far = Math.abs(y - (rows - 1) / 2) / (rows / 2), sound = past[past.length - cols + x], left = sound - far;
    if (left > 0 || far < .2) { g.globalAlpha = .35 + .65 * x / cols; g.fillText(left > .5 ? '#' : left > .25 ? '+' : left > 0 ? ':' : '.', (x + .5) * ch + (w - cols * ch) / 2, (y + .5) * line + (h - rows * line) / 2); }
  }
}, 70);

function button(name, label) { $('talk').replaceChildren(icon(name)); $('talk').ariaLabel = label; }
const HOLD = 350;  // milliseconds: shorter is a tap
let turn = null;  // while you talk with him
// The round button does the next sensible thing: start, send what you said, or make him stop talking.
let held = 0, began = false;
function press(hands) {
  if (!turn || turn.back) { listen(hands); return true; }
  if (turn.part === 'listening') send(); else quit();
  return false;
}
$('talk').onpointerdown = e => { if (e.button) return; e.target.closest('button').setPointerCapture(e.pointerId); held = performance.now(); began = press(false); };
$('talk').onpointerup = e => {
  if (!began || !['starting', 'listening'].includes(turn?.part)) return;
  began = false;
  if (document.elementFromPoint(e.clientX, e.clientY)?.closest('#cancel')) return quit();
  if (performance.now() - held > HOLD) return send();
  handsFree();  // a tap
};
$('talk').onpointercancel = () => { if (began) quit(); };
$('talk').onclick = e => { if (!e.detail) press(true); };  // Enter or Space
$('talk').oncontextmenu = e => e.preventDefault();
$('call').onclick = () => press(true);
$('cancel').onclick = () => quit();
addEventListener('keydown', e => { if (e.key === 'Escape' && turn) quit(); });
