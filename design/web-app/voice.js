// Talking. Hold TALK and let go to send, or tap once and talk hands-free until you close it.
// A drawing: what you "say" comes from HEARD, and the waves follow a made-up voice.
const HEARD = ["what are you doing?", "play starboy by the weeknd", "message Sam I'm on my way"];
const HOLD = 350;  // milliseconds: shorter is a tap
let turn = null, next = 0;
const loud = () => Math.abs(Math.sin(performance.now() / 170) * Math.sin(performance.now() / 410)) * .8 + .2;

function end() { clearInterval(turn?.timer); clearTimeout(turn?.wait); turn = null; beetle.level = 0; }
function button(text) { $('talk').textContent = text; }
function quit() { end(); button('TALK'); if (body.dataset.mode === 'voice') mode('chat'); rest(); }

function listen(hands) {
  end();
  const words = HEARD[next++ % HEARD.length].split(' '); let n = 0, ticks = 0;
  turn = {part: 'listening', hands, said: '', all: words.join(' ')};
  mode('voice'); mood('listening', hands ? 'Listening' : 'Let go to send'); button(hands ? 'SEND' : 'LET GO TO SEND'); $('words').textContent = '';
  const mine = turn;
  mine.timer = setInterval(() => {
    beetle.level = n < words.length ? loud() : .08;
    if (++ticks % 4 === 0 && ticks > 6 && n < words.length) { n++; mine.said = words.slice(0, n).join(' '); $('words').textContent = mine.said; }
    if (hands && ticks > words.length * 4 + 24) send();  // you stopped talking
  }, 80);
}
function send() {
  const said = turn.said && turn.all, {hands} = turn; end();  // let go early: he heard all of it anyway
  if (!said) { quit(); return mood('idle', 'I heard nothing. Hold TALK while you speak.', 3); }
  turn = {part: 'thinking', hands}; mood('thinking', 'Thinking'); button('STOP');
  const mine = turn;
  request(said, reply => { if (turn === mine) speak(reply, hands); });
}
function speak(reply, hands) {
  if (muted) { $('words').textContent = reply; turn.wait = setTimeout(() => hands ? listen(true) : quit(), 2600); return mood('idle', 'Muted'); }
  const words = reply.split(' '), heard = el('span'), rest = el('i', '', reply); let n = 0;
  $('words').replaceChildren(heard, rest);
  turn.part = 'talking'; mood('talking', 'Toby');
  turn.timer = setInterval(() => {
    beetle.level = loud();
    if (++n % 3) return;
    heard.textContent = words.slice(0, n / 3).join(' ') + ' '; rest.textContent = words.slice(n / 3).join(' ');
    if (n / 3 > words.length + 1) hands ? listen(true) : quit();
  }, 90);
}
// TALK does the next sensible thing: start, send what you said, or make him stop talking.
let down = 0, began = false;
function press(hands) {
  if (!turn) { listen(hands); return true; }
  if (turn.part === 'listening') send(); else quit();
  return false;
}
$('talk').onpointerdown = e => { if (e.button) return; e.target.setPointerCapture(e.pointerId); down = performance.now(); began = press(false); };
$('talk').onpointerup = e => {
  if (!began || turn?.part !== 'listening') return;
  began = false;
  if (document.elementFromPoint(e.clientX, e.clientY) === $('cancel')) return quit();
  if (performance.now() - down > HOLD) return send();
  turn.hands || listenOn();
};
$('talk').onpointercancel = () => { if (began) quit(); };
$('talk').onclick = e => { if (!e.detail) press(true); };  // Enter or Space
$('talk').oncontextmenu = e => e.preventDefault();
function listenOn() { next--; listen(true); }  // a tap: the same sentence, hands-free
$('cancel').onclick = quit;
addEventListener('keydown', e => { if (e.key === 'Escape' && turn) quit(); });
