// When it doesn't work, the first start, and the Demo sheet that shows them.
function halt(name, state, line, link, title, text) {
  end(); button('TALK'); mode(name); mood(state, line);
  $('link').textContent = link; $('stopTitle').textContent = title; $('stopText').textContent = text; $('stop').hidden = false;
}
function back() {
  clearTimeout(later); $('scan').disabled = false; $('scanned').textContent = '';
  $('stop').hidden = $('first').hidden = true; $('link').textContent = 'PC on'; mode('chat'); rest();
}
$('retry').onclick = () => { $('link').textContent = 'Connecting'; mood('thinking', 'Looking for your PC'); later = setTimeout(() => { back(); say('toby', "I'm back. Nothing was sent while you were away."); }, 1500); };
$('scan').onclick = () => {
  $('scan').disabled = true; $('scanned').textContent = 'Got it. Now say yes on your PC.'; mood('asking', 'Say yes on your PC');
  later = setTimeout(() => { back(); start(); mood('happy', 'Connected', 3); }, 2200);
};
const SCENES = {
  'He asks first': () => request("message Sam I'm on my way"),
  'He listens': () => listen(true),
  'PC is off': () => halt('off', 'sleeping', 'Asleep', 'PC off', 'Your PC is off', "Turn it on and I come back by myself. You can read the chat, but I can't take requests now."),
  'No internet': () => halt('lost', 'worried', 'Not connected', 'No internet', 'This phone has no internet', 'Your jobs go on at the PC. I connect again as soon as I can.'),
  'A job fails': () => { const j = job('Play Straight Up', ['Opening Spotify'], 1, .3); Object.assign(j, {status: 'failed', why: 'Spotify did not open'}); show(j); say('toby', "I couldn't play it: Spotify did not open.", true); mood('error', "That didn't work", 4); },
  'First start': () => { body.classList.remove('small'); mode('first'); $('first').hidden = false; $('link').textContent = 'Not connected'; mood('idle', "Hi, I'm Toby"); },
  'No jobs': () => { clearJobs(); rest(); },
  'Start again': start,
};
for (const name in SCENES) { const b = el('button', '', name); b.onclick = () => { $('sheet').close(); asked = null; end(); button('TALK'); back(); SCENES[name](); }; $('scenes').append(b); }
$('mood').append(...Beetle.STATES.map(s => new Option(s)));
$('mood').onchange = () => { mood($('mood').value, `Mood: ${$('mood').value}`, 8); beetle.level = .7; };
$('demo').onclick = () => $('sheet').showModal();
$('close').onclick = () => $('sheet').close();
