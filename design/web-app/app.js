// Chat and jobs. All of it is made up: answers come from ANSWERS below, and jobs only count up.
const $ = id => document.getElementById(id), body = document.body, all = q => [...document.querySelectorAll(q)];
const beetle = Beetle.live(all('.logo')), calm = matchMedia('(prefers-reduced-motion: reduce)');
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
const icon = name => { const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), u = document.createElementNS('http://www.w3.org/2000/svg', 'use'); u.setAttribute('href', '#i-' + name); s.append(u); return s; };
const round = (name, label, does) => { const b = el('button', 'round'); b.type = 'button'; b.ariaLabel = label; b.append(icon(name)); b.onclick = does; return b; };

// ---- his mood, and the line under his name ----
let aloud = true;  // he answers aloud when you talk
let jobs = [], moodEnds = 0, later = 0;  // later: what comes in a moment, unless you do something else first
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
  mood(n ? 'working' : 'idle', n > 1 ? `Working on ${n} things` : n ? running()[0].title : 'Your PC is on');
}
function mode(name) { body.dataset.mode = name; $('cancel').hidden = $('wave').hidden = name !== 'voice'; }

// ---- chat ----
const down = () => { $('log').scrollTop = $('log').scrollHeight; };
function put(li) { $('log').append(li); down(); return li; }
function say(who, text, bad) { return put(el('li', who + (bad ? ' bad' : ''), text)); }
function fixable(text) {  // only your last request can be fixed
  $('log').querySelector('.fix')?.remove();
  const li = el('li', 'fix'), b = el('button', '', 'Edit'); b.ariaLabel = 'Edit your last request';
  b.onclick = () => { $('text').value = text; typed(); $('text').focus(); };
  li.append(b); put(li);
}
const page = title => ['+' + '-'.repeat(60), `|  ${title}`, '|', '|  ' + '='.repeat(26), '|  ' + '='.repeat(31), '|  ' + '='.repeat(19)].join('\n');
function doc(title) {  // what he made, as a card
  const li = el('li', 'doc'), pre = el('pre', '', page(title)), b = el('button'); pre.ariaHidden = 'true'; b.type = 'button';
  b.append(el('b', '', title), el('span', '', 'Word document. Tap to open it on your PC'));
  b.onclick = () => say('toby', "It's open on your PC.");
  li.append(pre, b); put(li);
}
const WRITES = ['Finding a good start', 'Writing the text', 'Checking the spelling', 'Saving it'], big = s => s[0].toUpperCase() + s.slice(1);
const ANSWERS = [  // what you say, and what he does
  [/^(stop|cancel)\b/i, () => { const n = running().length; running().forEach(stop); return n ? `Stopped ${n === 1 ? 'the job' : `all ${n} jobs`}.` : 'Nothing was running.'; }],
  [/^play (.+)/i, m => { job(`Play ${m[1]}`, ['Opening Spotify', 'Finding the song'], 3); return `Playing ${m[1]} on your PC.`; }],
  [/^(write|draft|make) (?:about )?(.+)/i, m => { job(big(m[0]), WRITES, 1, 0, big(m[2])); return "I'm on it. You can keep asking me things while I write."; }],
  [/timer|remind/i, () => 'Tell me when, like "set a timer for 10 minutes".'],
  [/lock/i, () => 'Your PC is locked. I can still do files, mail and reminders.'],
  [/pause/i, () => { DATA.song.on = false; return 'Paused.'; }],
  [/doing|status/i, () => { const r = running(); return r.length ? `${r.length === 1 ? 'One thing' : r.length + ' things'}: ${r.map(j => j.title[0].toLowerCase() + j.title.slice(1)).join(', and ')}.` : 'Nothing right now. What do you need?'; }],
  [/^(hi|hey|hello)\b/i, () => 'Hi. What do you need?'],
];
const NO_IDEA = 'This is a drawing, so I only know a few things here. Try "play starboy", "write about space", "message Sam I\'m on my way" or "stop".';
function answer(text) {
  for (const [ask, reply] of ANSWERS) { const m = text.match(ask); if (m) return reply(m); }
  return NO_IDEA;
}
/** You typed or said something. `heard` gets his answer and the bubble if he should say it aloud. `spoken`: your bubble is there already. */
function request(text, heard, spoken) {
  if (!spoken) say('you', text);
  fixable(text);
  const dots = put(el('li', 'dots', '...')); dots.ariaLabel = 'Toby is thinking';
  if (!asked) mood('thinking', 'Thinking');
  clearTimeout(later);
  later = setTimeout(() => {
    dots.remove();
    const reply = answer(text);
    if (reply === null) return;  // he has a question first
    const li = say('toby', heard || calm.matches ? reply : '…');
    if (heard) return heard(reply, li);
    rest();
    if (calm.matches) return;
    const words = reply.split(' '); let n = 0;
    const next = setInterval(() => { li.textContent = words.slice(0, ++n).join(' '); down(); if (n >= words.length) clearInterval(next); }, 40);
  }, 900);
}
function typed() {
  const t = $('text'), has = !!t.value.trim();
  $('send').hidden = !has; $('talk').hidden = has;
  t.style.height = 'auto'; t.style.height = t.scrollHeight + 'px';
}
$('text').oninput = typed;
$('text').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('dock').requestSubmit(); } };
$('dock').onsubmit = e => { e.preventDefault(); const text = $('text').value.trim(); if (!text) return; $('text').value = ''; typed(); request(text); };

// ---- jobs ----
const LIST = {box: $('jobs'), busy: $('busy'), past: $('past'), pastTitle: $('pastTitle')};  // kept here, because most pages of the panel don't show it
const running = () => jobs.filter(j => j.status === 'running');
const ENDS = {done: 'Done', stopped: 'Stopped', waiting: 'Needs your yes'};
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
  j.bar.hidden = !['running', 'paused'].includes(j.status);
  if (!j.bar.hidden) { const on = j.status === 'running'; j.li.append(round(on ? 'pause' : 'play', `${on ? 'Pause' : 'Go on'}: ${j.title}`, () => { j.status = on ? 'paused' : 'running'; show(j); j.li.querySelector('.round').focus(); rest(); })); }
  if (!j.bar.hidden || j.status === 'queued') j.li.append(round('stop', `Stop: ${j.title}`, () => { stop(j); say('toby', `Stopped: ${j.title}.`); rest(); }));
  if (j.status === 'failed') j.li.append(round('redo', `Try again: ${j.title}`, () => { Object.assign(j, {status: 'running', done: 0, why: ''}); show(j); rest(); }));
  const past = jobs.filter(x => ENDS[x.status] && x.status !== 'waiting').slice(-4).reverse(), now = jobs.filter(x => !ENDS[x.status] || x.status === 'waiting');
  LIST.busy.replaceChildren(...now.length ? now.map(x => x.li) : [el('li', 'none', 'Nothing. Ask me for something.')]);
  LIST.past.replaceChildren(...past.map(x => x.li)); LIST.pastTitle.hidden = !past.length;
}
function stop(j) { if (['running', 'paused', 'queued'].includes(j.status)) { j.status = 'stopped'; show(j); } }
setInterval(() => {
  if (['off', 'lost', 'first'].includes(body.dataset.mode)) return;
  for (const j of running()) {
    j.done = Math.min(1, j.done + .008 * j.speed);
    if (j.done === 1) {
      j.status = 'done'; logged(j.title, 'Your Auto setting');
      const next = jobs.find(x => x.status === 'queued'); if (next) { next.status = 'running'; show(next); }
      if (j.makes) { say('toby', "It's ready."); doc(j.makes); }
      if (body.dataset.mode === 'chat' && !asked) mood('done', 'Done', 3);
    }
    show(j);
  }
}, 250);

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

function start() {
  jobs = []; LIST.busy.replaceChildren(); LIST.past.replaceChildren(); LIST.pastTitle.hidden = true; asked = null; $('log').replaceChildren(); mode('chat');
  say('toby', 'Hi. Your PC is on, and I have two things going.');
  say('you', 'what did you find in Downloads?'); say('toby', '214 files. Most are pictures and old installers. I sort them into folders and delete nothing.');
  job('Write about space', WRITES, 1, .35, 'Space'); job('Tidy the Downloads folder', ['Looking at 214 files', 'Sorting them into folders'], .5, .2);
  const third = job('Turn the report into a PDF', ['Opening Word', 'Saving it']); third.status = 'queued'; show(third);
  rest();
}
