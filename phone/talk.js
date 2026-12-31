// Talking with Toby. Hold the mic and let go to send, or tap it (or the phone) once and talk hands-free until you close it.
// What you say goes to your PC while you talk, encrypted like everything else, and is never kept. docs/learn/phone.md, "When you talk".
// turn: {part: starting, listening, thinking or talking, hands, id, i: the next part's number, kept: [0.1 seconds each], sent: how many of those are gone}
talks = !!(navigator.mediaDevices?.getUserMedia && window.AudioWorkletNode);
let aloud = true, misses = 0;  // aloud: he answers in his voice when you talk. misses: hands-free, times in a row that he didn't understand
let sound = null, out = null, mic = null, opening = null;  // his voice and your microphone share one AudioContext, that a touch must start
const MOST = 580, SILENCE = 12, PART = 30;  // in 0.1 seconds: the longest you can talk, the pause that ends it, one part on its way

function wake() {
  if (!sound) { sound = new AudioContext(); out = sound.createAnalyser(); out.fftSize = 512; out.connect(sound.destination); }
  if (sound.state !== 'running') sound.resume().catch(() => {});
}
async function openMic() {
  const stream = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true}});
  try {
    sound.mic ??= sound.audioWorklet.addModule('mic.js'); await sound.mic;
    const from = sound.createMediaStreamSource(stream), node = new AudioWorkletNode(sound, 'mic');
    node.port.onmessage = e => took(new Int16Array(e.data)); from.connect(node); node.connect(sound.destination);  // it gives silence, but only runs when connected
    stream.getTracks().forEach(t => { t.onended = () => { if (turn?.part === 'listening') quit(); }; });
    return {stream, from, node};
  } catch (e) { sound.mic = null; stream.getTracks().forEach(t => t.stop()); throw e; }
}
function closeMic() { mic?.stream.getTracks().forEach(t => t.stop()); mic?.from.disconnect(); mic?.node.disconnect(); mic = null; }

function end() {
  const was = turn; turn = null; level = 0; clearTimeout(was?.wait);
  for (const s of was?.playing || []) { s.onended = null; s.stop(); }
  button('mic', 'Talk: hold, or tap for hands-free');
}
function quit() { end(); closeMic(); if (body.dataset.mode === 'voice') mode('chat'); typed(); rest(); }
function handsFree() { turn.hands = true; if (turn.part === 'listening') mood('listening', 'Listening'); }

async function listen(hands) {
  end(); more(false);
  if (!may('ask') || !line) return say('toby', "We're not connected, so I can't hear you.", true);
  wake();
  const mine = turn = {part: 'starting', hands, id: crypto.randomUUID(), i: 0, kept: [], sent: 0, waited: 0, loud: 0, quiet: 0, spoke: false, noise: [], playing: new Set(), next: 0};
  past.fill(0); $('talk').hidden = false; mode('voice'); mood('listening', 'One moment'); button('send', 'Send what I said');
  try {
    if (!mic) { opening ??= openMic().finally(() => { opening = null; }); mic = await opening; }
  } catch (e) {
    if (turn === mine) quit();
    return say('toby', e.name === 'NotFoundError' ? "I can't find a microphone." : "I can't hear you: this page may not use the microphone. You can allow it in the settings of your browser.", true);
  }
  if (turn !== mine) { if (!turn || turn.back) closeMic(); return; }  // you let go meanwhile
  wake(); mine.part = 'listening'; mood('listening', mine.hands ? 'Listening' : 'Let go to send');
}
/** 0.1 seconds from the microphone. */
function took(piece) {
  const t = turn; if (t?.part !== 'listening') return;
  const power = Math.sqrt(piece.reduce((sum, n) => sum + n * n, 0) / piece.length) / 32768;
  level = Math.min(1, power * 6); t.kept.push(piece);
  if (t.hands) {  // when do you start, and when are you done? Louder than the room is talking
    t.noise.push(power); if (t.noise.length > 30) t.noise.shift();
    const loud = power > Math.max(.012, 3 * Math.min(...t.noise, t.noise.length < 10 ? .004 : 1));
    if (t.spoke) t.quiet = loud ? 0 : t.quiet + 1;
    else {
      t.loud = loud ? t.loud + 1 : 0; t.spoke = t.loud > 1;
      if (!t.spoke && !t.sent && t.kept.length > 5) t.kept.shift();  // the half second before you start is enough
      if (!t.spoke && ++t.waited > 120) { quit(); mood('idle', 'I heard nothing', 3); return; }
    }
  }
  if (t.spoke && t.quiet >= SILENCE || t.sent + t.kept.length >= MOST) send();
  else if (t.kept.length >= PART) part(false);
}
function part(last) {
  const t = turn, all = new Int16Array(t.kept.length * 1600);
  t.kept.forEach((piece, i) => all.set(piece, i * 1600)); t.sent += t.kept.length; t.kept = [];
  return line?.send({t: 'voice', id: t.id, i: t.i++, data: toText(new Uint8Array(all.buffer)), last, ...last && {at: Date.now() / 1000 + ahead, sound: aloud}});
}
function send() {
  const t = turn;
  if (t.hands && !t.spoke) { quit(); return mood('idle', 'I heard nothing', 3); }
  if (t.part !== 'listening' || t.sent + t.kept.length < 5) { quit(); return mood('idle', 'Hold it while you talk', 3); }
  if (!part(true)) return quit();
  const dots = put(el('li', 'dots', '...')); dots.setAttribute('role', 'img'); dots.ariaLabel = 'Toby is thinking'; down();
  asks.set(t.id, {text: '', li: dots, job: ''});
  t.part = 'thinking'; level = 0;
  if (t.hands) button('stop', 'End talking'); else { t.back = true; closeMic(); mode('chat'); button('mic', 'Talk: hold, or tap for hands-free'); typed(); }  // back to the chat: a job can take long
  mood('thinking', 'Thinking');
}

// ---- his voice ----
function next() { if (turn.hands && line) listen(true); else quit(); }
function spoken() { if (turn?.over && !turn.playing.size) next(); }
/** One part of an answer. What belongs to something older is left out: you stopped it. */
function voice(m) {
  const t = turn; if (!t || t.id !== m.id || !['thinking', 'talking'].includes(t.part)) return;
  clearTimeout(t.wait);
  const raw = bytesOf(m.data), many = raw.length >> 1;
  if (many && m.rate >= 8000 && m.rate <= 96000) {
    wake();
    const buffer = sound.createBuffer(1, many, m.rate), to = buffer.getChannelData(0), from = new Int16Array(raw.buffer, 0, many), s = sound.createBufferSource();
    for (let i = 0; i < many; i++) to[i] = from[i] / 32768;
    s.buffer = buffer; s.connect(out); s.onended = () => { t.playing.delete(s); if (turn === t) spoken(); };
    t.next = Math.max(sound.currentTime + .05, t.next); s.start(t.next); t.next += buffer.duration; t.playing.add(s);
    if (t.part !== 'talking') { t.part = 'talking'; button('stop', 'Stop talking'); }
    mood('talking', sound.state === 'running' ? 'Touch to stop me' : 'Tap to hear me');
  }
  t.over = m.last === true; spoken();
}
/** Your touch stops his voice at once. The job goes on. */
function shush() { line?.send({t: 'stop', voice: true}); for (const s of turn.playing) { s.onended = null; s.stop(); } turn.playing.clear(); next(); }
addEventListener('pointerdown', e => {
  if (turn?.part !== 'talking' || sound.state !== 'running') return;
  shush(); if (e.target.closest('#talk')) e.stopPropagation();  // this touch was only for that
}, true);
addEventListener('pointerup', () => { if (sound) { wake(); if (turn?.part === 'talking') mood('talking', 'Touch to stop me'); } }, true);
setInterval(() => {
  if (turn?.part !== 'talking') return;
  const now = new Uint8Array(out.fftSize); out.getByteTimeDomainData(now); level = Math.min(1, Math.max(...now.map(n => Math.abs(n - 128))) / 64);
}, 70);

// ---- what live.js tells ----
function understood(id) { if (turn?.id === id) misses = 0; }
/** He answered. His voice comes after it; if it doesn't, don't wait for ever. */
function answered(id) { if (turn?.id !== id || turn.part !== 'thinking') return false; if (!aloud && turn.hands) { next(); return true; } turn.wait = setTimeout(() => { if (turn?.id === id) next(); }, 30e3); return true; }
function failed(id) { if (turn?.id !== id) return; if (turn.hands && ++misses < 2) listen(true); else { misses = 0; quit(); } }
function broke() { if (!turn) return; const said = turn.part === 'listening'; quit(); if (said) say('toby', 'The line broke while you talked. Say it again.', true); }
document.addEventListener('visibilitychange', () => { if (document.hidden && turn) quit(); });  // it never listens when you can't see it
if (talks) document.documentElement.dataset.talks = '';
