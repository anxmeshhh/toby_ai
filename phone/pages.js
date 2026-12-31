// The panel, with what your PC says. What is in a row: docs/learn/phone.md, "The pages". Only the open page is asked for, and again
// every 10 seconds. Nothing here changes a thing by itself: it sends words like you'd type them, or asks for something stricter.
const sheets = new Map();  // page: {rows, problem, at: when we asked}. Gone when the line breaks
const pcTime = seconds => (seconds - ahead) * 1000;  // the PC's time, on this phone's clock
const isNumber = n => typeof n === 'number' && Number.isFinite(n), cap = s => /^[a-z]+( |$)/.test(s) ? s[0].toUpperCase() + s.slice(1) : s;  // not "gpt-oss-120b"

/** What a row says under its name. */
function about(r) {
  return [r.note, isNumber(r.since) && `Since ${day(pcTime(r.since))}`, isNumber(r.when) && day(pcTime(r.when)), isNumber(r.last) && (r.last ? `Last: ${day(pcTime(r.last))}` : 'Not yet'),
    r.how !== 'done' && cap(str(r.how))].filter(Boolean).map(s => cap(s.replace(/\.$/, ''))).join('. ');
}
/** Something that comes: it counts down, on the page itself. */
function coming(r, words) {
  const ends = pcTime(r.ends), li = item(r.text, `${words} ${day(ends)}`, el('span', 'time')), show = () => { li.lastChild.textContent = left(ends - Date.now()); };
  ticks.push(show); show(); return li;
}
const LEVEL = {off: 'Off', ask: 'Ask', auto: 'Auto'};
function skill(r) {
  const can = Array.isArray(r.can) && may('ask') ? r.can : [], now = LEVEL[r.now];
  const li = item(r.text, '', pick(r.text, ['Ask', 'Auto', 'Off'], now, to => { if (to !== now) line?.send({t: 'do', what: 'permission', skill: r.skill, to: to.toLowerCase()}); }, Object.keys(LEVEL).filter(k => !can.includes(k) && k !== r.now).map(k => LEVEL[k])));
  li.classList.add('skill'); return li;
}
const limit = r => { const n = isNumber(r.used) && r.most > 0 ? Math.min(100, Math.round(r.used / r.most * 100)) : 0, li = el('li'); li.append(meter(r.text, n, n + '%', `${r.used?.toLocaleString()} of ${r.most?.toLocaleString()} ${r.note}`)); return li; };
const onOff = (yes, no) => r => item(r.text, [about(r), r.on ? yes : no].filter(Boolean).join('. '));
/** Heading: how its rows look, if not as text and note. A page can have a look for all of its rows. */
const LOOKS = {
  Jobs: {'Kept up to date': onOff('', 'Paused'), Automatic: onOff('On', 'Paused')},
  Schedule: {'Timers and reminders': r => coming(r, r.total ? 'Rings at' : 'Reminds you at'), Automatic: r => coming(r, 'Runs at')},
  Permissions: {all: skill},
  Memory: {all: r => isNumber(r.number) && may('ask') ? item(r.text, about(r), act('Fix', () => write(`fix memory ${r.number}: ${r.text}`), r.text), act('Forget', () => write(`forget ${r.text}`), r.text)) : item(r.text, about(r))},
  Skills: {'Try one': r => link(r.text, r.note, () => write(r.note)), 'Jobs he learned': r => link(r.text, r.note, () => write(r.text)),
    'Your window setups': r => item(r.text, r.note, act('Bring back', () => quick(`bring back the ${r.text} setup`), r.text))},
  Usage: {Limits: limit},
  Connections: {Phones: r => item(r.text, about(r)), all: r => /^(Not c|C)onnected$/.test(r.text) ? item(r.text) : onOff('Allowed', 'Not allowed yet')(r)},
  'Voice and brain': {'How he speaks': r => r.text === 'Aloud at the PC' && r.on && may('ask') ? item(r.text, about(r), act('Mute', () => line?.send({t: 'do', what: 'mute'}), 'his voice at the PC')) : item(r.text, about(r))},
};
const NOTES = {
  Schedule: 'Say "set a timer for 10 minutes" in the chat.', Permissions: 'More careful works right away. Less careful works only at the PC.',
  Memory: 'He keeps all of this on your PC, not on this phone. Fix and Forget put the words in the box, and you send them.',
  Connections: 'You sign in and out at the PC. He never sees your password.', 'Voice and brain': 'You change these at the PC. His voice there comes back only there.',
};
function sheet(name) {
  const s = sheets.get(name), out = name === 'Jobs' ? [LIST.box] : [];
  if (!can) return [...out, note("We're not connected. I'll show this when we are.")];
  if (!s?.rows) return [...out, note(s?.problem || 'One moment.')];
  const groups = new Map();
  for (const r of s.rows) { if (!groups.has(r.in)) groups.set(r.in, []); groups.get(r.in).push(r); }
  for (const [title, rows] of groups) {
    if (title === 'Tokens a day') { const days = rows.map(r => isNumber(r.used) ? r.used : 0), sum = n => thousands(days.slice(-n).reduce((a, b) => a + b, 0)); out.push(stats([['Today', sum(1)], ['7 days', sum(7)], ['14 days', sum(14)]]), chart(days)); continue; }
    const look = LOOKS[name]?.[title] || LOOKS[name]?.all || (r => item(r.text, about(r)));
    out.push(group(title, ...rows.map(look)));
  }
  if (!s.rows.length && !out.length) out.push(note('Nothing here yet.'));
  if (s.problem) out.push(note(s.problem));
  if (NOTES[name]) out.push(note(NOTES[name]));
  if (name === 'Voice and brain' && talks) out.unshift(group('On this phone', item('Answer aloud when I talk', '', flip(aloud, 'Answer aloud when I talk', on => { aloud = on; store('readwrite', s => s.put(on, 'aloud')).catch(() => {}); }))));
  return out;
}
const PAGES = Object.fromEntries(Object.entries({
  Jobs: [() => { const n = jobs.filter(j => !ENDS[j.status]).length; return n ? `${n} now` : 'Watching, automatic, Claude Code'; }, 'tasks queue automations rules watching living claude code stop'],
  Schedule: [() => 'Timers, reminders, what comes', 'timers reminders today calendar alarm automatic'],
  Permissions: [() => 'What he may do by himself', 'approvals ask auto off safety allowed skills'],
  Memory: [() => may('private') ? 'What he knows about you' : 'You can allow this at the PC', 'facts learned about you chats forget fix'],
  Log: [() => may('private') ? 'What he did' : 'You can allow this at the PC', 'activity history did today answers'],
  Skills: [() => 'Try one, learned, window setups', 'apps recipes learned setups windows examples'],
  Usage: [() => 'Tokens and limits', 'tokens limits groq budget models'],
  Connections: [() => 'Accounts and phones', 'gmail google calendar accounts phone'],
  'Voice and brain': [() => 'How he thinks and speaks', 'config settings speak speed groq ollama model aloud mute quiet'],
}).map(([name, [says, words]]) => [name, [says, words, () => sheet(name)]]));

/** Asks for the open page: now, or when it's 10 seconds old. */
function look(now) {
  if (!shown || !can || document.hidden || !body.classList.contains('open')) return;
  const s = sheets.get(shown);
  if (!now && s && Date.now() - s.at < 10e3) return;
  if (line?.send({t: 'page', name: shown})) sheets.set(shown, {...s, at: Date.now()});
}
setInterval(look, 1000, false);
function came(m) {
  const rows = (Array.isArray(m.rows) ? m.rows : []).filter(r => r && typeof r === 'object').map(r => ({...r, in: str(r.in), text: str(r.text), note: str(r.note)}));
  if (Object.hasOwn(PAGES, str(m.name))) sheets.set(m.name, {rows, at: sheets.get(m.name)?.at || Date.now()});
}

// ---- the first page ----
/** Words like in the chat, and the answer comes up here as well. */
function quick(text) { const id = request(text); if (id) asks.get(id).quick = true; else toast("We're not connected, so I sent nothing."); }
const says = (icon, label, text) => round(icon, label, () => quick(text));
const MAY = {jobs: 'See my jobs', ask: 'Ask for things and answer my questions', files: 'Send and get files', private: 'See log and memory', push: 'Get notifications'};
function home() {
  const words = Object.entries(MAY).filter(([k]) => may(k)).map(([, text]) => text);
  const bye = act('Forget', () => { if (confirm("Forget this PC? This phone's key is deleted. To come back, you need a new code from the PC.")) forget(); }, 'this PC');
  const out = [LIST.box];
  if (asked) out.unshift(group('Waiting for you', link(asked > 1 ? `${asked} questions` : 'One question', 'Tap to see it in the chat', () => { panel(false); $('me').click(); })));
  if (may('ask')) out.push(
    group('Right now', item('Music', '', says('back', 'Previous song', 'previous song'), says('pause', 'Pause the music', 'pause the music'), says('play', 'Play', 'play'), says('next', 'Next song', 'next track')),
      item('Volume', '', act('Quieter', () => quick('make it quieter')), act('Louder', () => quick('make it louder')), act('Mute', () => quick('mute the sound'), 'the sound'))),
    group('Your PC', item('Battery, memory, disk', '', act('Ask', () => quick('how is my pc?'), 'how is my PC')), item('Lock it', pcIs === 'Your PC is locked' ? 'It is locked' : '', act('Lock', () => quick('lock my pc'), 'my PC'))));
  if (may('jobs')) out.push(group('More', ...Object.entries(PAGES).map(([name, [says]]) => link(name, says(), () => { go(name); look(true); }))));
  out.push(group('This phone', item(can ? 'Connected' : 'Not connected', can ? `Since ${clock(since)}` : seen ? `Your PC was last seen: ${day(seen)}` : ''),
    bellRow(), ...words.length ? [item('It may', words.join('. '))] : [], item('Your PC', 'Only this phone and your PC can read what we say', bye)));
  return out;
}
