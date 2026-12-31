// Made-up answers and jobs, for ?demo. Nothing here reaches a PC or a microphone.
let aloud = true, later = 0;  // he answers aloud when you talk; what comes in a moment, unless you do something else first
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
function stop(j) { if (['running', 'paused', 'queued'].includes(j.status)) { j.status = 'stopped'; show(j); } }
function pressedStop(j) { stop(j); say('toby', `Stopped: ${j.title}.`); rest(); }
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

function start() {
  jobs = []; LIST.busy.replaceChildren(); LIST.past.replaceChildren(); LIST.pastTitle.hidden = true; asked = null; $('log').replaceChildren(); mode('chat');
  say('toby', 'Hi. Your PC is on, and I have two things going.');
  say('you', 'what did you find in Downloads?'); say('toby', '214 files. Most are pictures and old installers. I sort them into folders and delete nothing.');
  job('Write about space', WRITES, 1, .35, 'Space'); job('Tidy the Downloads folder', ['Looking at 214 files', 'Sorting them into folders'], .5, .2);
  const third = job('Turn the report into a PDF', ['Opening Word', 'Saving it']); third.status = 'queued'; show(third);
  rest();
}
// ---- he asks first ----
function question(title, facts, yes, no, does, doesnt) {
  end();  // asked by voice: the mic closes while you decide
  mode('chat');
  const li = card(title, facts, doesnt, does, ok => asked?.(ok));
  asked = ok => { asked = null; li.remove(); (ok ? yes : no)(); };
  put(li); mood('asking', 'Needs your yes'); li.querySelector('h3').focus({preventScroll: true});
}
function message(who, text) {
  if (asked) return 'One moment: first your answer to the question above.';
  const name = big(who), j = job(`Message ${name}`, ['Finding the chat'], 1, .5);
  j.status = 'waiting'; show(j);
  question('Send this message?', {To: `${name}, on WhatsApp`, Message: text},
    () => { j.status = 'done'; show(j); logged(`Sent a message to ${name}`, 'You said yes'); say('toby', `Sent to ${name}: "${text}"`); mood('done', 'Sent', 3); },
    () => { j.status = 'stopped'; show(j); say('toby', "Okay, I won't send it."); rest(); }, 'Send', "Don't send");
  return null;
}
ANSWERS.unshift([/^(?:message|tell|text|send) (\w+) (.+)/is, m => message(m[1], m[2])],
  [/^(yes|no|send it|don't)\b/i, m => { if (!asked) return 'Yes to what? I have no question open.'; asked(/yes|send/i.test(m[1])); return null; }]);
