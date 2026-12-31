// Toby on your PC, behind the page. What both sides say to each other is in docs/learn/phone.md.
let pc = null, line = null, can = null;  // {door, id, key}; the connection; what this phone may do
let ahead = 0, seen = 0, since = 0, tries = 0, again = 0, noes = 0, refused = false, fresh = null;  // ahead: the PC's clock minus ours, in seconds. fresh: what came since we connected
const may = what => !!can?.includes(what);
const asks = new Map(), cards = new Map();  // what you asked: {text, li, job, answer}; his open questions: {li, title, said, born}
const day = ms => new Date(ms).toDateString() === new Date().toDateString() ? clock(ms) : new Date(ms).toLocaleString([], {day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'});
const str = value => typeof value === 'string' ? value : '';

// ---- what this phone keeps: which PC, its key (it can be used, but not read out), and when it was last seen ----
const store = (how, does) => new Promise((ok, no) => {
  const open = indexedDB.open('toby', 1);
  open.onupgradeneeded = () => open.result.createObjectStore('kept');
  open.onerror = () => no(open.error);
  open.onsuccess = () => {
    const t = open.result.transaction('kept', how), r = does(t.objectStore('kept'));
    t.oncomplete = () => { open.result.close(); ok(r.result); };
    t.onabort = t.onerror = () => no(t.error);
  };
});
const saw = () => { seen = Date.now(); store('readwrite', s => s.put(seen, 'seen')).catch(() => {}); };  // only a time

// ---- connected or not ----
function dial() {
  clearTimeout(again);
  if (line || !pc || refused || !$('first').hidden) return;
  if (!navigator.onLine) { off('offline'); again = setTimeout(dial, 30e3); return; }
  fresh = null;
  line = connect(pc, 'phone', {t: 'ping'}, {got: heard, over});
}
function over(how) {
  line = null; can = null; fresh = null; sheets.clear();
  broke(); filesBroke(); pushBroke();
  if (how === 'lost') { saw(); if (Date.now() - since > 10e3) tries = 0; }
  for (const c of cards.values()) c.li.querySelectorAll('button').forEach(b => { b.disabled = true; });
  noes = how === 'refused' ? noes + 1 : 0; refused = noes > 1;  // twice: once can be bad luck, when strangers crowd the door
  if (how === 'lost' && !tries || noes === 1) mood('thinking', 'Connecting again'); else off(navigator.onLine ? how : 'offline');
  if (refused) return;  // no more by itself: the PC counts each one as a wrong key
  again = setTimeout(dial, tries ? Math.min(30, 2 ** tries) * 1000 * (.8 + Math.random() * .4) : 300);
  tries++;
}
const WHY = {
  offline: ['worried', 'No internet', 'This phone has no internet', () => 'My jobs go on at the PC. I connect again as soon as I can.'],
  away: ['sleeping', 'Your PC is off', 'Your PC is off', () => `Or it's asleep, or I'm closed or in private mode there. I come back by myself.${seen ? ` Last seen: ${day(seen)}.` : ''}`],
  shut: ['sleeping', 'In private mode', "I'm in private mode", () => 'Then nobody gets in from outside. You can only end that at the PC. I try again by myself.'],
  refused: ['worried', 'Not allowed in', 'Your PC no longer knows this phone', () => 'It was removed there. To come back, show a new code on the PC: in Settings, under Phone.'],
  lost: ['worried', 'Not connected', 'The line breaks again and again', () => 'I keep trying. Your jobs go on at the PC.'],
};
function off(how) {
  if (!$('first').hidden) return;
  const [face, short, title, text] = WHY[how];
  doubt(); more(false); mode('off'); mood(face, short);
  $('stopTitle').textContent = title; $('stopText').textContent = text(); $('forget').hidden = how !== 'refused'; $('stop').hidden = false;
  down(); if (body.classList.contains('open')) redraw();
}
/** You asked something, and the line broke before he said anything about it. Never sent again by itself. */
function doubt() {
  for (const a of asks.values()) if (a.li && !a.job) { a.li.className = 'toby bad'; a.li.textContent = "The line broke. I don't know if this arrived, so look at my jobs before you ask again."; }
}
$('retry').onclick = () => { refused = false; noes = noes && 1; tries = 0; mood('thinking', 'Looking for your PC'); dial(); };
const awake = () => { if (document.hidden) return; if (line) line.check(); else { tries = 0; dial(); } };
document.addEventListener('visibilitychange', awake); addEventListener('online', awake); addEventListener('offline', () => line?.check());

// ---- what he says ----
const HEARS = {
  state(m) {
    const again = !fresh;
    if (Number.isFinite(m.now)) ahead = m.now - Date.now() / 1000;
    if (!fresh) { fresh = new Set(); since = Date.now(); saw(); $('stop').hidden = true; mode('chat'); down(); }
    pcIs = m.locked ? 'Your PC is locked' : 'Your PC is on';
    if (Array.isArray(m.can)) { const could = can; can = m.can; allowed(could); }
    if (again) offer();  // a file that was on its way when the line broke
    calm_down();
  },
  pong(m) {
    if (Number.isFinite(m.now)) ahead = m.now - Date.now() / 1000;
    if (!fresh || fresh.whole) return;
    fresh.whole = true;  // the first one comes after everything that is still going on: the rest is over
    for (const q of [...cards.keys()]) if (!fresh.has(q)) gone(q);
    jobs = jobs.filter(j => fresh.has(j.id)); for (const a of asks.values()) if (a.job && !fresh.has(a.job)) a.job = '';
    lists(); doubt(); calm_down();
  },
  job(m) {
    const id = str(m.id), title = str(m.title), status = m.status === 'cancelled' ? 'stopped' : str(m.status);
    if (!id) return;
    fresh?.add(id);
    const j = jobs.find(x => x.id === id) || Object.assign(job(title, ['']), {id});
    j.steps = [str(m.step) || 'Working on it']; j.status = status; show(j);
    if (ENDS[status] && status !== 'waiting') { const ended = jobs.filter(x => ENDS[x.status] && x.status !== 'waiting'); if (ended.length > 10) jobs.splice(jobs.indexOf(ended[0]), 1); }
    const a = [...asks.values()].find(x => x.job === id) || [...asks.values()].find(x => x.li && !x.job && x.text.slice(0, 300) === title);
    if (a?.li) { a.job = id; doing(a, j); }
    calm_down();
  },
  said(m) {
    const id = str(m.id), text = str(m.text), a = asks.get(id) || {text: '', li: null}, old = !asks.has(id);
    if (!asks.has(id)) { if (!$('log').querySelector('.when')) put(el('li', 'when', 'Before you opened this page')); asks.set(id, a); }
    if (m.who === 'you') {  // what he understood
      if (a.you) a.you.textContent = text; else { a.you = say('you', text); if (a.li) a.li.before(a.you); }
      a.text = old ? '' : text; understood(id); return;
    }
    a.li?.remove(); a.li = null;
    if (a.quick && body.classList.contains('open')) toast(text);
    if (a.answer) { a.answer.textContent = text; return; }
    a.answer = say('toby', text);
    if (answered(id)) return;
    if (a.text) { calm_down(); if (!asked && !waiting()) mood('done', 'Done', 3); }
  },
  page: came,
  voice, file: fileSaid, part: partCame, push: pushSaid,
  error(m) {
    const id = str(m.id), a = asks.get(id), text = str(m.text) || "That didn't work.";
    if (Object.hasOwn(PAGES, id)) return void sheets.set(id, {problem: text, at: Date.now()});
    if (fileFailed(id, text) || pushFailed(id, text)) return;
    a?.li?.remove(); if (a) a.li = null;
    failed(id);
    if (body.classList.contains('open')) toast(text);
    if (id || !shown) say('toby', text, true);
    calm_down();
  },
  question(m) {
    const q = str(m.q), old = cards.get(q)?.li, facts = {}, text = str(m.text), to = str(m.to);
    if (!q) return;
    fresh?.add(q); if (turn && turn.part !== 'listening') quit();
    if (to && !/^To: /m.test(text)) facts.To = to;
    if (text) facts['All of it'] = text;
    const li = card(str(m.title), facts, to ? "Don't send" : 'No', to ? 'Send' : 'Yes', ok => decide(q, ok)), follow = atEnd();
    cards.set(q, {li, born: performance.now()}); asked = cards.size;
    if (old) old.replaceWith(li); else put(li);
    if (follow && li.offsetHeight > $('log').clientHeight - 150) li.scrollIntoView({block: 'start'});  // read it from the top: the buttons come last
    if (document.activeElement !== $('text')) li.querySelector('h3').focus({preventScroll: true});
    calm_down();
  },
  question_gone(m) { gone(str(m.q)); calm_down(); },
};
const heard = m => { if (Object.hasOwn(HEARS, str(m.t))) HEARS[m.t](m); if (body.classList.contains('open')) redraw(); };
const waiting = () => [...asks.values()].some(a => a.li?.classList.contains('dots'));
function calm_down() { if ((asked || !waiting()) && turn?.part !== 'talking') rest(); }

function doing(a, j) {  // each step, where you asked for it
  if (!a.li.classList.contains('doing')) {
    const stop = act('Stop', () => pressedStop(j), j.title);
    a.li.className = 'doing'; a.li.removeAttribute('aria-label'); a.li.replaceChildren(el('span'), stop); down();
  }
  const [step, stop] = a.li.children;
  if (step.textContent !== j.step.textContent) step.textContent = j.step.textContent;
  stop.disabled = !!j.stopping; stop.hidden = !!ENDS[j.status] && j.status !== 'waiting';
}
function lists() { LIST.busy.replaceChildren(); LIST.past.replaceChildren(); LIST.pastTitle.hidden = true; for (const j of jobs) { j.shown = ''; show(j); } if (!jobs.length) LIST.busy.append(el('li', 'none', 'Nothing. Ask me for something.')); }

// ---- what you say. Each press goes out once, and only over a line that works now ----
function request(text) {
  const long = text.length > 4000, id = crypto.randomUUID();
  if (long || !can?.includes('ask') || !line?.send({t: 'ask', id, text, at: Date.now() / 1000 + ahead})) {
    if (!$('text').value) { $('text').value = text; typed(); }
    say('toby', long ? "That's too long: 4,000 characters at most. I sent nothing." : "We're not connected, so I sent nothing. Your words are still in the box.", true); down();
    return '';
  }
  if (turn) quit();
  say('you', text); fixable(text);
  const dots = put(el('li', 'dots', '...')); dots.setAttribute('role', 'img'); dots.ariaLabel = 'Toby is thinking'; down();
  asks.set(id, {text, li: dots, job: ''});
  if (!asked) mood('thinking', 'Thinking');
  return id;
}
function pressedStop(j) {
  if (j.stopping || !line?.send({t: 'stop', job: j.id})) return;
  j.stopping = true; j.li.querySelectorAll('.round').forEach(b => { b.disabled = true; });
  for (const a of asks.values()) if (a.li && a.job === j.id) doing(a, j);
}
function decide(q, yes) {
  const c = cards.get(q);
  if (!c || c.said !== undefined || performance.now() - c.born < 500 || !line?.send({t: 'answer', q, yes})) return;  // half a second: it may have come up under your finger
  c.said = yes; c.li.querySelectorAll('button').forEach(b => { b.disabled = true; });
}
function gone(q) {  // the card stays to read, without its buttons
  const c = cards.get(q); if (!c) return;
  cards.delete(q); asked = cards.size || null;
  c.li.querySelector('.two').replaceWith(el('p', 'note', c.said === undefined ? 'This question is over: it was answered at the PC, or it ran out.' : c.said ? 'You said yes.' : 'You said no.'));
}
/** What this phone may do changed, at the PC. */
function allowed(could) {
  const ask = can.includes('ask'), t = $('text');
  t.disabled = $('talk').disabled = $('call').disabled = !ask; t.placeholder = ask ? 'Ask Toby' : 'This phone can only look';
  for (const b of $('more').children) b.disabled = !ask;
  filesAllowed(); pushAllowed(could); $('plus').disabled = !ask && !may('files');
  if (!ask) for (const q of [...cards.keys()]) gone(q);
  if (!ask && turn) quit();  // the microphone goes off
  if (!ask && could?.includes('ask') !== false) say('toby', 'You can see my jobs here, but not ask for things. You can allow that on the PC: in Settings, under Phone.');
  if (!can.includes('jobs')) { jobs = []; lists(); if (shown && body.classList.contains('open')) go(''); }
  sheets.clear(); look(true);
}

async function forget() {
  if (may('push')) line?.send({t: 'push', on: false});
  bellOff().catch(() => {});
  const old = line; pc = null; line = null; refused = false; noes = 0; clearTimeout(again); old?.hangUp(); clearTimeout(again);
  for (const c of cards.values()) c.li.remove();
  await store('readwrite', s => s.clear()).catch(() => {});
  forgetFiles(); cards.clear(); asks.clear(); sheets.clear(); asked = null; jobs = []; seen = 0; lists(); $('log').replaceChildren(); $('text').value = ''; typed();
  $('stop').hidden = true; if (body.classList.contains('open')) panel(false);
  first();
}
$('forget').onclick = forget;

// ---- the first start: a code from the PC's screen ----
let invited = null;
function readCode(text) {  // the link, or only what comes after #c=
  try {
    const raw = atob(text.trim().replace(/^.*#c=/s, '').replaceAll('-', '+').replaceAll('_', '/')), c = JSON.parse(new TextDecoder().decode(Uint8Array.from(raw, x => x.charCodeAt(0)))), door = new URL(c.door);
    const fine = c.v === 1 && door.protocol === 'wss:' && /\.ngrok(-free)?\.(app|dev|io)$/.test(door.hostname) && !door.username && typeof c.id === 'string' && /^[\w-]{1,64}$/.test(c.id);
    return fine ? {door: door.href, id: c.id, key: fromText(c.key)} : null;
  } catch { return null; }
}
const APPLE = /iPhone|iPad|iPod/.test(navigator.userAgent) || /Mac/.test(navigator.userAgent) && navigator.maxTouchPoints > 1;
const NAME = /iPhone/.test(navigator.userAgent) ? 'iPhone' : APPLE ? 'iPad' : /Android/.test(navigator.userAgent) ? 'Android phone' : 'Browser';
const own = matchMedia('(display-mode: standalone)').matches || navigator.standalone;  // opened from the Home Screen
function first(problem = '') {
  const steps = [['Show the code on your PC', "In Toby's Settings, under Phone, press Show the code."],
    APPLE ? ['Copy its link', 'Point the camera at the code, hold your finger on the link that comes up, and copy it. Paste it here.'] : ['Scan it', 'With the camera. This page opens by itself, and you tap Connect. Or paste the link here.'],
    ['Say yes on your PC', 'Both show the same number.']];
  if (APPLE && !own) steps.unshift(['Put me on your Home Screen', 'In Safari, tap Share, then Add to Home Screen. Open me from there.']);
  $('how').replaceChildren(...steps.map(([title, text]) => { const li = el('li'); li.append(el('b', '', title), text); return li; }));
  $('how').hidden = $('paste').hidden = !!invited; $('scan').hidden = $('why').hidden = !invited; $('scan').disabled = false; $('scan').textContent = 'Connect';
  $('why').textContent = (pc ? 'This phone knows a PC already. Connecting takes the new one instead. ' : '') + 'Only connect if you just scanned the code on your own PC.' + (APPLE && !own ? ' You want me on your Home Screen? Then add me there first, and connect from there.' : '');
  $('leave').hidden = !(pc && invited); $('digits').hidden = true; $('scanned').textContent = problem;
  $('stop').hidden = true; mode('first'); $('first').hidden = false; mood('idle', 'Not connected');
}
function closeFirst() { invited = null; $('first').hidden = true; mode('chat'); mood('thinking', 'Looking for your PC'); tries = 0; dial(); }
$('leave').onclick = closeFirst;
$('paste').onsubmit = e => {
  e.preventDefault(); invited = readCode($('link').value); $('link').value = '';
  if (invited) pair(); else $('scanned').textContent = "That isn't a code of mine. Copy the link again from the code on your PC.";
};
$('scan').onclick = () => { if (invited) pair(); };
async function pair() {
  const {door, id, key: bytes} = invited, key = await keep(bytes); bytes.fill(0);
  let answered = false, asking = 0, digits = 0;
  first(); $('scan').disabled = true; $('leave').hidden = true; $('scanned').textContent = 'Looking for your PC';
  const no = text => { clearTimeout(digits); invited = null; first(text); };
  connect({door, id, key}, 'pair', {t: 'hello', name: NAME}, {
    ready(mine, his) {
      asking = Date.now();
      digits = setTimeout(async () => {  // a code that doesn't work is refused before this
        const n = await checkDigits(key, mine, his);
        if (answered || $('first').hidden) return;
        $('scanned').textContent = 'Your PC asks about this phone. It must show the same number:';
        const seen = el('span', '', n), heard = el('span', 'vh', [...n].join(', ')); seen.ariaHidden = 'true';
        $('digits').replaceChildren(seen, heard); $('digits').hidden = false;
      }, 1000);
    },
    async got(m) {
      if (answered) return;
      answered = true; clearTimeout(digits);
      if (m.t !== 'paired') return no(str(m.text) || 'Your PC said no.');
      try {
        const now = {door, id: str(m.id), key: await keep(fromText(m.key))};
        await store('readwrite', s => s.put(now, 'pc'));
        line?.hangUp(); pc = now; navigator.storage?.persist?.(); closeFirst();
      } catch { no("This browser can't keep my key. Open me in a normal window, not a private one, and show a new code on the PC."); }
    },
    over(how) {
      if (answered) return;
      answered = true;
      no(how === 'away' ? "I can't reach your PC. Is it on, with Phone switched on in Toby's Settings? Then show a new code." : how === 'shut' ? "I'm in private mode, so nobody gets in. End that at the PC, and show a new code."
        : how === 'lost' || Date.now() - asking > 5e3 ? 'The line broke before you said yes. Show a new code on the PC.' : "This code was used already, or it's too old. Show a new one at the PC, and if it wasn't you who used it, say No there.");
    },
  });
}

(async () => {
  lists(); typed(); mood('thinking', 'Looking for your PC');
  const bad = code && !(invited = readCode(code)) ? "That code didn't come over whole. Scan it again." : ''; code = '';
  store('readonly', s => s.get('aloud')).then(kept => { aloud = kept !== false; }).catch(() => {});
  try { [pc, seen] = [await store('readonly', s => s.get('pc')) || null, await store('readonly', s => s.get('seen')) || 0]; } catch { pc = null; }
  if (invited || bad || !pc) first(bad); else dial();
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});  // so it opens without internet, and says so
})();
