// The chat, the list of jobs and the panel. What fills them: live.js, from your PC, or the demo-*.js files, which make it all up.
const $ = id => document.getElementById(id), body = document.body, all = q => [...document.querySelectorAll(q)];
const beetle = Beetle.live(all('.logo')), calm = matchMedia('(prefers-reduced-motion: reduce)');
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
const icon = name => { const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), u = document.createElementNS('http://www.w3.org/2000/svg', 'use'); u.setAttribute('href', '#i-' + name); s.append(u); return s; };
const round = (name, label, does) => { const b = el('button', 'round'); b.type = 'button'; b.ariaLabel = label; b.append(icon(name)); b.onclick = does; return b; };

// ---- his mood, and the line under his name ----
let talks = DEMO;  // whether you can talk here
let jobs = [], moodEnds = 0, pcIs = 'Your PC is on';
function mood(state, line, seconds = 0) {
  beetle.state = state;
  for (const n of all('.now')) if (n.textContent !== line) n.textContent = line;
  body.classList.toggle('needs', state === 'asking');
  clearTimeout(moodEnds); moodEnds = seconds ? setTimeout(rest, seconds * 1000) : 0;
}
function rest() {
  if (body.dataset.mode !== 'chat') return;
  if (asked) return mood('asking', 'Needs your yes');
  const n = running().length;
  mood(n ? 'working' : 'idle', n > 1 ? `Working on ${n} things` : n ? running()[0].title : pcIs);
}
function mode(name) { body.dataset.mode = name; $('cancel').hidden = $('wave').hidden = name !== 'voice'; }

// ---- chat ----
const down = () => { $('log').scrollTop = $('log').scrollHeight; };
const atEnd = () => { const l = $('log'); return l.scrollHeight - l.scrollTop - l.clientHeight < 80; };
function put(li) { const follow = DEMO || atEnd(); $('log').append(li); if (follow) down(); return li; }  // not away from what you're reading
function say(who, text, bad) { return put(el('li', who + (bad ? ' bad' : ''), text)); }
function fixable(text) {  // only your last request can be fixed
  $('log').querySelector('.fix')?.remove();
  const li = el('li', 'fix'), b = el('button', '', 'Edit'); b.ariaLabel = 'Edit your last request';
  b.onclick = () => { $('text').value = text; typed(); $('text').focus(); };
  li.append(b); put(li);
}
function typed() {
  const t = $('text'), has = !!t.value.trim();
  if (talks) { $('send').hidden = !has; $('talk').hidden = has; } else { $('send').hidden = false; $('send').disabled = !has; }
  t.style.height = 'auto'; t.style.height = t.scrollHeight + 'px';
}
$('text').oninput = typed;
$('text').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('dock').requestSubmit(); } };
$('dock').onsubmit = e => { e.preventDefault(); const text = $('text').value.trim(); if (!text) return; $('text').value = ''; typed(); request(text); };

// ---- jobs ----
const LIST = {box: $('jobs'), busy: $('busy'), past: $('past'), pastTitle: $('pastTitle')};  // kept here, because most pages of the panel don't show it
const running = () => jobs.filter(j => j.status === 'running');
const ENDS = {done: 'Done', stopped: 'Stopped', waiting: 'Needs your yes', ...!DEMO && {failed: "Didn't work"}};
/** makes: the title of the document he makes. */
function job(title, steps, speed = 1, done = 0, makes = '') {
  const j = {title, steps, speed, done, makes, status: 'running', why: '', li: el('li'), bar: el('pre'), step: el('span')}, mid = el('div');
  j.bar.ariaHidden = 'true'; mid.append(el('b', '', title), j.step, j.bar); j.li.append(mid);
  jobs.push(j); show(j);
  return j;
}
function show(j) {
  const full = Math.round(j.done * 16);
  j.bar.textContent = '#'.repeat(full) + '.'.repeat(16 - full);
  const step = j.why || ENDS[j.status] || {paused: 'Paused', queued: 'Next in line'}[j.status] || j.steps[Math.min(j.steps.length - 1, Math.floor(j.done * j.steps.length))];
  if (j.step.textContent !== step) j.step.textContent = step;
  if (j.shown === j.status) return;  // the button stays the same one while he works, so it keeps the focus
  j.shown = j.li.className = j.status; j.li.querySelectorAll('.round').forEach(b => b.remove());
  j.bar.hidden = !DEMO || !['running', 'paused'].includes(j.status);
  if (!j.bar.hidden) { const on = j.status === 'running'; j.li.append(round(on ? 'pause' : 'play', `${on ? 'Pause' : 'Go on'}: ${j.title}`, () => { j.status = on ? 'paused' : 'running'; show(j); j.li.querySelector('.round').focus(); rest(); })); }
  if (!ENDS[j.status] || !DEMO && j.status === 'waiting') j.li.append(round('stop', `Stop: ${j.title}`, () => pressedStop(j)));
  if (DEMO && j.status === 'failed') j.li.append(round('redo', `Try again: ${j.title}`, () => { Object.assign(j, {status: 'running', done: 0, why: ''}); show(j); rest(); }));
  const past = jobs.filter(x => ENDS[x.status] && x.status !== 'waiting').slice(-4).reverse(), now = jobs.filter(x => !ENDS[x.status] || x.status === 'waiting');
  LIST.busy.replaceChildren(...now.length ? now.map(x => x.li) : [el('li', 'none', 'Nothing. Ask me for something.')]);
  LIST.past.replaceChildren(...past.map(x => x.li)); LIST.pastTitle.hidden = !past.length;
}
// ---- the panel, and the quick actions ----
function panel(open) {
  if (open) go('');
  body.classList.toggle('open', open);
  all('main')[0].inert = open; (open ? $('shut') : $('me')).focus({preventScroll: true});
}
$('menu').onclick = () => panel(true);
$('me').onclick = () => { const card = $('log').querySelector('.card .two'); if (card) card.scrollIntoView({block: 'nearest'}); else panel(true); };
$('shut').onclick = () => panel(false);
function more(open) { $('more').hidden = !open; $('plus').ariaExpanded = String(open); }
$('plus').onclick = () => more($('more').hidden);
addEventListener('pointerdown', e => { if (!e.target.closest('#more,#plus')) more(false); if (body.classList.contains('open') && !e.target.closest('#side')) panel(false); });
addEventListener('keydown', e => { if (e.key !== 'Escape') return; more(false); if (body.classList.contains('open')) shown ? go('') : panel(false); });
for (const [name, text] of [['What are you doing?', 'what are you doing?'], ['Pause the music', 'pause the music'], ['How is my PC?', 'how is my pc?'], ['Lock my PC', 'lock my pc']]) {
  const b = el('button', '', name); b.type = 'button'; b.onclick = () => { more(false); request(text); }; $('more').append(b);
}

// The keyboard of an iPhone lies over the page instead of making it shorter. Only then the page takes the height that is left.
function fit() {
  const v = visualViewport, keys = innerHeight - v.height > 120 && v.scale < 1.05;
  body.style.setProperty('--h', keys ? v.height + 'px' : '100%'); body.classList.toggle('keys', keys);
  if (keys) scrollTo(0, 0);
  down();
}
visualViewport?.addEventListener('resize', fit); addEventListener('resize', down);

// ---- the pieces a page of the panel is made of ----
const group = (title, ...rows) => { const s = el('section'), ul = el('ul', 'group'); if (title) s.append(el('h2', '', title)); ul.append(...rows.length ? rows : [item('Nothing here')]); s.append(ul); return s; };
function item(title, sub, ...controls) {
  const li = el('li'), mid = el('div'); mid.append(el('b', '', title)); if (sub) mid.append(el('span', '', sub));
  li.append(mid, ...controls); return li;
}
const act = (label, does, about = '') => { const b = el('button', 'act', label); b.type = 'button'; if (about) b.ariaLabel = `${label}: ${about}`; b.onclick = does; return b; };
const note = text => el('p', 'note', text);
let toastEnds = 0;
function toast(text, undo) {
  $('toast').replaceChildren(el('span', '', text)); if (undo) $('toast').append(act('Undo', () => { undo(); $('toast').hidden = true; redraw(); }));
  $('toast').hidden = false; clearTimeout(toastEnds); toastEnds = setTimeout(() => { $('toast').hidden = true; }, 5000);
}
