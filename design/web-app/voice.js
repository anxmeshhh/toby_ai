// Talking. Hold the mic and let go to send, or tap it (or the phone) once and talk hands-free until you close it.
// A drawing: what you "say" comes from HEARD, and the wave follows a made-up voice.
const HEARD = ['what are you doing?', 'play starboy by the weeknd', "message Sam I'm on my way"];
const HOLD = 350;  // milliseconds: shorter is a tap
let turn = null, next = 0, level = 0;
const loud = () => Math.abs(Math.sin(performance.now() / 170) * Math.sin(performance.now() / 410)) * .8 + .2;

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
function end() { clearInterval(turn?.timer); clearTimeout(turn?.wait); if (turn?.part === 'listening') turn.li?.remove(); turn = null; level = 0; button('mic', 'Talk: hold, or tap for hands-free'); }
function quit() { end(); if (body.dataset.mode === 'voice') mode('chat'); rest(); }

function listen(hands) {
  end(); more(false);
  const words = HEARD[next++ % HEARD.length].split(' '); let n = 0, ticks = 0;
  const mine = turn = {part: 'listening', hands, li: null, all: words.join(' ')};
  $('talk').hidden = false; past.fill(0); mode('voice'); mood('listening', hands ? 'Listening' : 'Let go to send'); button('send', 'Send what I said');
  mine.timer = setInterval(() => {
    level = n < words.length ? loud() : .06;
    if (++ticks % 4 === 0 && ticks > 6 && n < words.length) { mine.li ??= say('you', ''); mine.li.textContent = words.slice(0, ++n).join(' '); down(); }
    if (hands && ticks > words.length * 4 + 20) send();  // you stopped talking
  }, 80);
}
function send() {
  const {all: said, li, hands} = turn; turn.li = null; end();
  if (!li) { quit(); return mood('idle', 'I heard nothing', 3); }
  li.textContent = said;  // let go early: he heard all of it anyway
  const mine = turn = {part: 'thinking', hands}; button('stop', 'Stop');
  request(said, (reply, his) => { if (turn === mine) speak(reply, his, hands); }, true);
}
function speak(reply, li, hands) {
  const mine = turn, words = reply.split(' '), done = () => { li.textContent = reply; hands ? listen(true) : quit(); }; let n = 0;
  mine.part = 'talking';
  if (!$('sound').checked) { mood('idle', 'Sound is off'); mine.wait = setTimeout(done, 1800); return; }
  mood('talking', 'Talking');
  mine.timer = setInterval(() => { level = loud(); if (++n % 3 === 0) { li.textContent = words.slice(0, n / 3).join(' '); down(); } if (n / 3 > words.length + 1) done(); }, 90);
}
// The round button does the next sensible thing: start, send what you said, or make him stop talking.
let held = 0, began = false;
function press(hands) {
  if (!turn) { listen(hands); return true; }
  if (turn.part === 'listening') send(); else quit();
  return false;
}
$('talk').onpointerdown = e => { if (e.button) return; e.target.closest('button').setPointerCapture(e.pointerId); held = performance.now(); began = press(false); };
$('talk').onpointerup = e => {
  if (!began || turn?.part !== 'listening') return;
  began = false;
  if (document.elementFromPoint(e.clientX, e.clientY)?.closest('#cancel')) return quit();
  if (performance.now() - held > HOLD) return send();
  turn.hands = true; next--; listen(true);  // a tap: the same sentence, hands-free
};
$('talk').onpointercancel = () => { if (began) quit(); };
$('talk').onclick = e => { if (!e.detail) press(true); };  // Enter or Space
$('talk').oncontextmenu = e => e.preventDefault();
$('call').onclick = () => listen(true);
$('cancel').onclick = quit;
addEventListener('keydown', e => { if (e.key === 'Escape' && turn) quit(); });
