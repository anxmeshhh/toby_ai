// Chat and jobs. All of it is made up: answers come from ANSWERS below, and jobs only count up.
const $ = id => document.getElementById(id), body = document.body, beetle = Beetle.live($('beetle'));
const calm = matchMedia('(prefers-reduced-motion: reduce)');
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };

for (const box of document.querySelectorAll('.box')) for (const [cls, text] of
  [['t', '+' + '-'.repeat(400)], ['b', '+' + '-'.repeat(400)], ['s', '|\n'.repeat(80)], ['s', '|\n'.repeat(80)]]) {
  const side = el('i', cls, text); side.ariaHidden = 'true'; box.append(side);
}

// ---- his mood, and the line under him ----
const COLORS = ['var(--accent)', '#a99bff', '#5fe0a0', '#ff8fc7', '#7fb0ff'];
let jobs = [], number = 0, moodEnds = 0, later = 0;  // later: what comes in a moment, unless you do something else first
function mood(state, line, seconds = 0) {
  beetle.state = state; $('now').textContent = line;
  clearTimeout(moodEnds); moodEnds = seconds ? setTimeout(rest, seconds * 1000) : 0;
}
function rest() {
  if (body.dataset.mode !== 'chat') return;
  const busy = jobs.filter(j => j.status === 'running');
  mood(busy.length ? 'working' : 'idle', busy.length > 1 ? `Doing ${busy.length} jobs` : busy.length ? busy[0].title : 'Ready');
}
function mode(name) { body.dataset.mode = name; $('ask').hidden = name !== 'ask'; $('cancel').hidden = name !== 'voice'; }

// ---- chat ----
function say(who, text, bad) {
  const li = el('li', who + (bad ? ' bad' : ''), who === 'you' ? '' : text);
  if (who === 'you') {
    const fix = el('button', '', 'Fix'); fix.ariaLabel = 'Fix this request: ' + text;
    fix.onclick = () => { $('text').value = text; $('text').focus(); typed(); };
    li.append(el('span', '', text), fix);
  }
  $('log').append(li); $('log').scrollTop = $('log').scrollHeight;
  return li;
}
const WRITES = ['Finding a good start', 'Writing the text', 'Checking the spelling', 'Saving it'];
const ANSWERS = [  // what you say, and what he does. A function gives his answer.
  [/^(stop|cancel)\b/i, () => { const n = running().length; jobs.forEach(stop); return n ? `Stopped ${n === 1 ? 'the job' : `all ${n} jobs`}.` : 'Nothing was running.'; }],
  [/^play (.+)/i, m => { job(`Playing ${m[1]}`, ['Opening Spotify', 'Finding the song'], 2); return `Playing ${m[1]} on your PC.`; }],
  [/^(write|draft|make) (.+)/i, m => { job(`${m[1][0].toUpperCase() + m[1].slice(1)} ${m[2]}`, WRITES); return "I'm on it. It opens on your PC, and you can keep asking me things."; }],
  [/timer|remind/i, () => 'Done. I tell you here and on your PC.'],
  [/battery/i, () => 'Your PC is at 82% and charging.'],
  [/lock/i, () => 'Your PC is locked. I can still do files, mail and reminders.'],
  [/pause/i, () => 'Paused.'],
  [/doing|status/i, () => { const r = running(); return r.length ? `${r.length === 1 ? 'One job' : r.length + ' jobs'}: ${r.map(j => j.title.toLowerCase()).join(', and ')}.` : 'Nothing right now. What do you need?'; }],
  [/^(hi|hey|hello)\b/i, () => 'Hi. What do you need?'],
];
const NO_IDEA = 'This is a drawing, so I only know a few things here. Try "play starboy", "write about space", "message Sam I\'m on my way" or "stop".';
function answer(text) {
  for (const [ask, reply] of ANSWERS) { const m = text.match(ask); if (m) return reply(m); }
  return NO_IDEA;
}
/** You said or typed something. `heard` gets his answer if he should say it aloud; without it he only writes. */
function request(text, heard) {
  body.classList.add('small'); say('you', text);
  if (body.dataset.mode === 'chat') mood('thinking', 'Thinking');
  clearTimeout(later);
  later = setTimeout(() => {
    const reply = answer(text);
    if (reply === null) return;  // he has a question first
    const li = say('toby', heard || calm.matches ? reply : '');
    if (heard) return heard(reply);
    rest();
    if (calm.matches) return;
    const words = reply.split(' ');
    const next = setInterval(() => { li.textContent += (li.textContent ? ' ' : '') + words.shift(); $('log').scrollTop = $('log').scrollHeight; if (!words.length) clearInterval(next); }, 45);
  }, 900);
}
function typed() { const has = !!$('text').value.trim(); $('send').hidden = !has; $('talk').hidden = has; }
$('text').oninput = typed;
$('dock').onsubmit = e => { e.preventDefault(); const text = $('text').value.trim(); if (!text) return; $('text').value = ''; typed(); request(text); };

// ---- jobs ----
const running = () => jobs.filter(j => j.status === 'running');
function job(title, steps, speed = 1, done = 0) {
  const j = {n: ++number, title, steps, speed, done, status: 'running', li: el('li')};
  j.li.style.setProperty('--c', COLORS[(j.n - 1) % COLORS.length]);
  j.li.innerHTML = '<b class="n"></b><span class="t"></span><div class="p"><pre aria-hidden="true"></pre><span></span></div>';
  j.li.querySelector('.n').textContent = `[${j.n}]`; j.li.querySelector('.t').textContent = title;
  jobs.push(j);
  while (jobs.length > 3 && jobs.some(x => x.status !== 'running' && x.status !== 'waiting')) jobs.splice(jobs.findIndex(x => x.status !== 'running' && x.status !== 'waiting'), 1);
  $('list').replaceChildren(...jobs.map(x => x.li)); show(j);
  return j;
}
const ENDS = {done: 'done', waiting: 'needs you', stopped: 'stopped'};
function show(j) {
  const full = Math.round(j.done * 10), [bar, step] = [j.li.querySelector('pre'), j.li.querySelector('.p span')];
  bar.textContent = `[${'#'.repeat(full)}${'.'.repeat(10 - full)}]`;
  step.textContent = j.why || (j.status === 'running' ? j.steps[Math.min(j.steps.length - 1, Math.floor(j.done * j.steps.length))] : '');
  if (j.shown !== j.status) {  // the button stays the same one while he works, so it keeps the focus
    j.shown = j.li.className = j.status; j.li.querySelector('button,em')?.remove();
    const b = ENDS[j.status] ? el('em', '', ENDS[j.status]) : el('button', j.status === 'failed' ? 'again' : '', j.status === 'failed' ? 'Try again' : 'STOP');
    b.ariaLabel = `${b.textContent}: ${j.title}`;
    if (j.status === 'running') b.onclick = () => { stop(j); say('toby', `Stopped: ${j.title}.`); rest(); };
    if (j.status === 'failed') b.onclick = () => { Object.assign(j, {status: 'running', done: 0, why: ''}); show(j); rest(); };
    j.li.append(b);
  }
  const busy = running().length, waits = jobs.filter(x => x.status === 'waiting').length, folded = $('jobs').classList.contains('shut');
  $('fold').replaceChildren(el('span', '', `${waits ? '1 job needs you' : busy ? `${busy} ${busy === 1 ? 'job' : 'jobs'} running` : 'Jobs'}${folded ? ' +' : ''}`));
}
function stop(j) { if (j.status === 'running') { j.status = 'stopped'; show(j); } }
function clearJobs() { jobs = []; $('list').replaceChildren(el('li', 'none', 'No jobs. Ask me for something.')); $('fold').replaceChildren(el('span', '', 'Jobs')); }
$('fold').onclick = () => { $('fold').ariaExpanded = String(!$('jobs').classList.toggle('shut')); if (jobs[0]) show(jobs[0]); };
setInterval(() => {
  if (['off', 'lost', 'first'].includes(body.dataset.mode)) return;
  for (const j of running()) {
    j.done = Math.min(1, j.done + .006 * j.speed);
    if (j.done === 1) { j.status = 'done'; say('toby', `Done: ${j.title}.`); if (body.dataset.mode === 'chat') mood('done', 'Done', 3); }
    show(j);
  }
}, 250);

for (const [name, text] of [['Pause music', 'pause the music'], ['What are you doing?', 'what are you doing?'], ['Battery', 'battery'], ['Lock PC', 'lock my pc']]) {
  const b = el('button', '', name); b.onclick = () => request(text); $('quick').append(b);
}
let muted = false;
$('sound').onclick = () => { muted = !muted; $('sound').textContent = muted ? 'Muted' : 'Sound on'; };

// The keyboard of an iPhone lies over the page instead of making it shorter.
function fit() {
  const v = visualViewport; if (!v) return;
  body.style.setProperty('--h', v.height + 'px'); scrollTo(0, 0);
  body.classList.toggle('typing', innerWidth < 700 && document.activeElement === $('text') && v.height < screen.height * .62);
  $('log').scrollTop = $('log').scrollHeight;
}
visualViewport?.addEventListener('resize', fit); $('text').addEventListener('blur', () => setTimeout(fit, 50)); fit();

function start() {
  clearJobs(); $('log').replaceChildren(); number = 0; body.classList.remove('small'); mode('chat');
  say('toby', 'Hi. Your PC is on, and I have two jobs running. Ask me for more any time.');
  job('Write about space', WRITES, 1, .35); job('Tidy the Downloads folder', ['Looking at 214 files', 'Sorting them into folders'], .6, .1);
  rest();
}
start();
