// When it doesn't work, the first start, and the buttons in the panel that show them.
function halt(name, state, line, title, text) {
  end(); mode(name); mood(state, line); $('stopTitle').textContent = title; $('stopText').textContent = text; $('stop').hidden = false; down();
}
function back() {
  clearTimeout(later); $('log').querySelector('.dots')?.remove(); $('scan').disabled = false; $('scanned').textContent = '';
  $('stop').hidden = $('first').hidden = true; mode('chat'); rest();
}
$('retry').onclick = () => { mood('thinking', 'Looking for your PC'); later = setTimeout(() => { back(); say('toby', "I'm back. Nothing was sent while you were away."); }, 1500); };
$('scan').onclick = () => {
  $('scan').disabled = true; $('scanned').textContent = 'Got it. Now say yes on your PC.';
  later = setTimeout(() => { back(); start(); mood('happy', 'Connected', 3); }, 2200);
};
const SCENES = {
  'He asks first': () => request("message Sam I'm on my way"),
  'He listens': () => listen(true),
  'PC is off': () => halt('off', 'sleeping', 'Your PC is off', 'Your PC is off', "Turn it on and I come back by myself. You can read the chat, but I can't take requests now."),
  'No internet': () => halt('lost', 'worried', 'Not connected', 'This phone has no internet', 'Your jobs go on at the PC. I connect again as soon as I can.'),
  'A job fails': () => { const j = job('Play Straight Up', ['Opening Spotify'], 1, .3); Object.assign(j, {status: 'failed', why: 'Spotify did not open'}); show(j); say('toby', "I couldn't play Straight Up: Spotify did not open.", true); mood('error', "That didn't work", 4); },
  'First start': () => { mode('first'); $('first').hidden = false; mood('idle', 'Not connected'); $('scan').focus({preventScroll: true}); },
  'Start again': start,
};
for (const name in SCENES) {
  const b = el('button', '', name); b.type = 'button';
  b.onclick = () => { if (body.classList.contains('open')) panel(false); asked?.(false); end(); back(); SCENES[name](); };
  $('scenes').append(b);
}
start(); typed();
