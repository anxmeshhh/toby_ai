// Everything the HUD on the PC shows, in the panel behind his logo: a first page with what matters now, and one page per HUD tab.
// The skills, voices and rules are Toby's real ones (toby/tools.py, kokoro.py, phonon.py, hud_pages.py). What they did is made up.
const DATA = {
  song: {name: 'Starboy', by: 'The Weeknd', on: true},
  pc: [['Processor', 18, '%', ''], ['Memory', 71, '%', '11.2 of 15.8 GB'], ['Disk C', 88, '%', '28 GB free'], ['Battery', 82, '%', 'Charging']],
  timers: [{name: 'Tea', ends: Date.now() + 4 * 60e3 + 12e3, total: 10 * 60e3}, {name: 'Call Sam', ends: Date.now() + 95 * 60e3, total: 180 * 60e3, reminder: true}],
  watches: [['Tell me when the download is done', 'For 12 minutes']],
  living: [{name: 'Trip plan', about: 'Prices and weather', last: 'Updated 2 hours ago', on: true}],
  rules: [{text: 'When I open VS Code, play lofi', on: true}, {text: 'Every day at 9, tidy Downloads', on: false}],
  claude: [['my-app', 'Finished 5 minutes ago. 2 commits, last: Add the dark mode'], ['website', 'Working on the contact page']],
  ask: {read: 'open_app window_control read_window open_web open_path find_files clipboard vscode_open system_status media_keys set_timer memory search_knowledge notes window_setup open_claude claude_prompt compose play_song plan automation clips watch ask_file focus living_doc web_answer',
    write: 'close_app type_into click_button rewrite_selection reply_here desktop_doc tidy_folder convert_file pc_setting', sensitive: 'power run_command tell_claude message_contact look_at_window'},
  modes: {},
  answers: [['Message Sam on WhatsApp', true, '10:42'], ['Shut down the PC', false, 'Yesterday']],
  log: [['Sorted 41 files in Downloads', '10:50', 'Your Auto setting', true], ['Sent a message to Sam', '10:42', 'You said yes'], ['Made report.docx on the Desktop', '10:15', 'Your Auto setting', true], ['Opened Spotify', '9:58', 'No need to ask']],
  facts: {Basics: ['Lives in Pune'], 'Work and projects': ['Studies computer science', 'Builds my-app in VS Code'], 'Likes and dislikes': ['Likes lofi while working'], 'How Toby should be': ['Answers short and simple']},
  chats: [['What is the capital of Iceland?', 'Reykjavik.', 'Today'], ['Make a list for the trip', 'It is on your Desktop.', 'Yesterday']],
  apps: [['WhatsApp', "message Mom that I'll be late"], ['Spotify', 'play lofi on Spotify'], ['Excel', 'open budget in Excel'], ['VS Code', 'open my-app in VS Code'], ['Outlook', 'email sam@example.com about lunch'], ['Telegram', "message Mom on Telegram that I'll be late"], ['Teams', "message Mom on Teams that I'll be late"], ['Discord', "message Mom on Discord that I'll be late"], ['Signal', "message Mom on Signal that I'll be late"]],
  learned: [['Open my notes and add the date', 'Worked 6 of 6 times'], ['Save the picture as PDF', 'Worked 3 of 4 times']],
  setups: [['Study mode', 'Chrome, Notepad and Spotify'], ['Work', 'VS Code and a terminal']],
  tokens: [22, 41, 18, 64, 75, 30, 12, 58, 96, 83, 47, 71, 109, 38],  // thousands a day, the last one is today
  models: [['gpt-oss-120b', '31K in, 4K out', '78 of 100 requests left'], ['gpt-oss-20b', '2K in, 1K out', '96 of 100 requests left']],
  accounts: [{name: 'Gmail', on: true, may: ['Read and search your mail', 'Write drafts, and send mail after asking you']}, {name: 'Google Calendar', on: false, may: ['See your events, and add new ones']}],
  voices: {Kokoro: ['Natural, works offline', ['Heart', 'Bella', 'Emma (British)', 'Michael', 'Fenrir', 'Puck', 'George (British)']], Phonon: ['Small and quick, works offline', ['Zoey', 'Easton']], Windows: ['Speaks when no other voice can', ['David', 'Zira']]},
  voice: 'Heart', speed: 1, chats_first: 'Often', brain: 'Auto', color: 'Cyan', focus: 0, work: '',
};
const COLORS = {Cyan: ['#007a94', '#3fd8f0'], Blue: ['#2459c9', '#8fb0ff'], Amber: ['#8a5200', '#f5a742'], Plain: ['#33444d', '#d8e2e6']};
const BRAINS = {Smart: 'Groq thinks. The smartest, with a free limit for each day.', Unlimited: 'Your PC thinks. No limit, but less smart. Web answers still go to Groq.', Auto: "Groq thinks. Your PC takes over while Groq's limit or the internet is gone."};
const LEVELS = [['read', 'Looks things up, harmless'], ['write', 'Changes things'], ['sensitive', 'Sensitive, never on its own']];
const words = id => big(id.replaceAll('_', ' ').replace('vscode', 'VS Code')), skills = level => DATA.ask[level].split(' ');
const allowed = (id, level) => DATA.modes[id] || (level === 'sensitive' ? 'Ask' : 'Auto');
const left = ms => { const s = Math.max(0, Math.round(ms / 1000)), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60; return h ? `${h} h ${m} min` : `${m}:${String(s % 60).padStart(2, '0')}`; };
const clock = ms => new Date(ms).toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'});

// ---- the pieces a page is made of ----
let ticks = [];  // what counts down or moves on the open page, once a second
const group = (title, ...rows) => { const s = el('section'), ul = el('ul', 'group'); if (title) s.append(el('h2', '', title)); ul.append(...rows.length ? rows : [item('Nothing here')]); s.append(ul); return s; };
function item(title, sub, ...controls) {
  const li = el('li'), mid = el('div'); mid.append(el('b', '', title)); if (sub) mid.append(el('span', '', sub));
  li.append(mid, ...controls); return li;
}
const act = (label, does, about = '') => { const b = el('button', 'act', label); b.type = 'button'; if (about) b.ariaLabel = `${label}: ${about}`; b.onclick = does; return b; };
function link(title, sub, does) { const li = el('li', 'link'), b = el('button'); b.type = 'button'; b.append(el('b', '', title), el('span', '', sub)); b.onclick = does; li.append(b, icon('next')); return li; }
function flip(on, label, does) { const c = el('input', 'switch'); c.type = 'checkbox'; c.role = 'switch'; c.checked = on; c.ariaLabel = label; c.onchange = () => does(c.checked); return c; }
function pick(about, options, now, does, off = []) {
  const g = el('div', 'pick'); g.role = 'group'; g.ariaLabel = about;
  for (const o of options) { const b = el('button', '', o); b.type = 'button'; b.ariaPressed = String(o === now); b.disabled = off.includes(o); b.onclick = () => does(o); g.append(b); }
  return g;
}
function meter(name, percent, value, note) {
  const d = el('div', 'meter' + (percent >= 85 ? ' high' : '')), top = el('p'), bar = el('pre', '', '#'.repeat(Math.round(percent / 100 * 16)).padEnd(16, '.'));
  bar.ariaHidden = 'true'; top.append(el('b', '', name), el('span', '', value)); d.append(top, bar); if (note) d.append(el('span', 'small', note));
  return d;
}
const note = text => el('p', 'note', text);
let toastEnds = 0;
function toast(text, undo) {
  $('toast').replaceChildren(el('span', '', text)); if (undo) $('toast').append(act('Undo', () => { undo(); $('toast').hidden = true; redraw(); }));
  $('toast').hidden = false; clearTimeout(toastEnds); toastEnds = setTimeout(() => { $('toast').hidden = true; }, 5000);
}
/** Takes one thing out of a list, with Undo. */
function drop(list, thing, text) { const i = list.indexOf(thing); list.splice(i, 1); toast(text, () => list.splice(i, 0, thing)); redraw(); }
/** The phone alone can only make him more careful. Anything looser needs your yes on the PC: a lost phone can't open doors. */
function onPC(does) { toast('Now say yes on your PC.'); setTimeout(() => { does(); toast('Done. You said yes on your PC.'); redraw(); }, 2200); }
function logged(what, by, undo) { DATA.log.unshift([what, clock(Date.now()), by, undo]); if (shown === 'Log') redraw(); }

const pcTiles = () => { const d = el('div', 'tiles'); for (const [name, n, unit, about] of DATA.pc) d.append(meter(name, n, n + unit, about)); return d; };
function timerRow(t) {
  const li = item(t.name, `${t.reminder ? 'Reminds you' : 'Rings'} at ${clock(t.ends)}`, el('span', 'time'), act('+5 min', () => { t.ends += 5 * 60e3; t.total += 5 * 60e3; redraw(); }, t.name), round('close', `Cancel ${t.name}`, () => drop(DATA.timers, t, `Cancelled: ${t.name}`)));
  const show = () => { li.querySelector('.time').textContent = left(t.ends - Date.now()); }; ticks.push(show); show();
  return li;
}

// ---- the pages: [what the list says about it, words to find it by, what is on it] ----
const PAGES = {
  Jobs: [() => { const n = jobs.filter(j => !ENDS[j.status]).length; return n ? `${n} now, ${DATA.rules.filter(r => r.on).length} automatic` : 'Nothing running'; }, 'tasks queue automations rules watching claude code agents pause stop', () => [
    LIST.box,
    group('Watching', ...DATA.watches.map(w => item(w[0], w[1], round('close', `Stop watching: ${w[0]}`, () => drop(DATA.watches, w, 'Stopped watching'))))),
    group('Kept up to date', ...DATA.living.map(d => item(d.name, `${d.about}. ${d.on ? d.last : 'Paused'}`, act('Update', () => { d.last = 'Updated just now'; redraw(); }, d.name), flip(d.on, `Keep ${d.name} up to date`, on => { d.on = on; redraw(); })))),
    group('Automatic', ...DATA.rules.map(r => item(r.text, r.on ? 'On' : 'Paused', flip(r.on, r.text, on => { r.on = on; redraw(); }), round('close', `Delete: ${r.text}`, () => drop(DATA.rules, r, 'Deleted'))))),
    group('Claude Code', ...DATA.claude.map(c => item(...c))),
  ]],
  Schedule: [() => DATA.timers.length ? `${DATA.timers.length} set, next in ${left(Math.min(...DATA.timers.map(t => t.ends)) - Date.now())}` : 'No timers', 'timers reminders today calendar alarm', () => [
    group('Timers and reminders', ...DATA.timers.map(timerRow)),
    group('Earlier today', ...DATA.log.filter(l => !/day/i.test(l[1])).map(l => item(l[0], l[1]))),
    note('Say "set a timer for 10 minutes" in the chat.'),
  ]],
  Permissions: [() => asked ? 'One question waits for you' : 'Nothing waiting', 'approvals ask auto off safety rules allowed ' + Object.values(DATA.ask).join(' ').replaceAll('_', ' '), () => [
    group('Waiting for you', asked ? link('Send this message?', 'Tap to see it in the chat', () => { panel(false); $('log').querySelector('.card')?.scrollIntoView({block: 'nearest'}); }) : item('Nothing', 'Risky things always stop here first')),
    note('Making something looser needs a yes on your PC. Being more careful works right away.'),
    ...LEVELS.map(([level, title]) => group(title, ...skills(level).map(id => {
      const now = allowed(id, level), order = ['Off', 'Ask', 'Auto'];
      const li = item(words(id), '', pick(words(id), ['Ask', 'Auto', 'Off'], now, to => { const set = () => { DATA.modes[id] = to; redraw(); }; if (order.indexOf(to) > order.indexOf(now)) onPC(set); else set(); }, level === 'sensitive' ? ['Auto'] : []));
      li.classList.add('skill'); return li;
    }))),
    group('Your last answers', ...DATA.answers.map(([what, ok, when]) => item(what, `${ok ? 'You said yes' : 'You said no'}. ${when}`))),
    act('Reset to safe', () => { const was = DATA.modes; DATA.modes = {}; toast('Everything is as it came', () => { DATA.modes = was; }); redraw(); }),
  ]],
  Memory: [() => `${Object.values(DATA.facts).flat().length} things about you`, 'facts learned about you chats conversations forget', () => [
    ...Object.entries(DATA.facts).filter(([, f]) => f.length).map(([part, facts]) => group(part, ...facts.map(f => item(f, '', act('Fix', () => write(`fix: ${f}`), f), round('close', `Forget: ${f}`, () => drop(facts, f, 'Forgotten')))))),
    group('Earlier chats', ...DATA.chats.map(c => item(c[0], `${c[1]} ${c[2]}`, round('close', `Delete: ${c[0]}`, () => drop(DATA.chats, c, 'Deleted'))))),
    note('He keeps all of this on your PC, not on this phone.'),
  ]],
  Log: [() => `${DATA.log.length} things today`, 'activity history undo export did today', () => [
    note(`Today I did ${DATA.log.length} things for you. Everything I do is listed here.`),
    group('', ...DATA.log.map(l => item(l[0], `${l[1]}. ${l[4] ? 'Undone' : l[2]}`, ...l[3] && !l[4] ? [act('Undo', () => { l[4] = true; toast(`Undone: ${l[0]}`); redraw(); }, l[0])] : []))),
    act('Save as a file on my PC', () => toast('Saved on your Desktop')),
  ]],
  Skills: [() => `${Object.values(DATA.ask).join(' ').split(' ').length} skills, ${DATA.learned.length} learned`, 'apps recipes learned setups windows examples ' + DATA.apps.map(a => a[0]).join(' '), () => [
    group('Try one', ...DATA.apps.map(([app, say]) => link(app, say, () => write(say)))),
    group('Jobs he learned', ...DATA.learned.map(l => item(l[0], l[1], round('close', `Forget: ${l[0]}`, () => drop(DATA.learned, l, 'Forgotten'))))),
    group('Your window setups', ...DATA.setups.map(s => item(s[0], s[1], act('Bring back', () => toast(`${s[0]} is back on your PC`), s[0])))),
    group('All skills', ...LEVELS.flatMap(([l]) => skills(l)).map(id => item(words(id)))),
  ]],
  Usage: [() => `${DATA.tokens.at(-1)}K of 150K tokens today`, 'tokens limits groq budget models month pace', () => {
    const sum = DATA.tokens.reduce((a, b) => a + b), week = DATA.tokens.slice(-7).reduce((a, b) => a + b), today = DATA.tokens.at(-1);
    return [stats([['Today', today + 'K'], ['7 days', week + 'K'], ['14 days', sum + 'K']]), chart(DATA.tokens),
      group('Limits', ...[['Toby budget', Math.round(today / 1.5), 'Starts again at midnight'], ['Groq free tier', Math.round(today / 2), '200K tokens a day'], ['Voice', 21, '6.4 of 30 minutes'], ['Memory', 2, '5 of 300 facts']].map(m => { const li = el('li'); li.append(meter(m[0], m[1], m[1] + '%', m[2])); return li; })),
      group('By model, today', ...DATA.models.map(m => item(m[0], `${m[1]}. ${m[2]}`))), note('Past the daily budget, simple commands still work.')];
  }],
  Connections: [() => DATA.accounts.filter(a => a.on).map(a => a.name).join(', ') || 'None', 'gmail google calendar accounts sign in phone', () => [
    ...DATA.accounts.map(a => group(a.name, ...a.may.map(m => item(m, a.on ? 'Allowed' : 'Not allowed yet')), item(a.on ? 'Connected' : 'Not connected', '', act(a.on ? 'Disconnect' : 'Connect', () => a.on ? (a.on = false, toast(`${a.name} is disconnected`), redraw()) : onPC(() => { a.on = true; }), a.name)))),
    group('Phones', item('This phone', 'Connected today', act('Remove', () => { panel(false); SCENES['First start'](); }, 'this phone'))),
    note("You sign in on Google's own page, on your PC. Toby never sees your password, and the AI only sees results, never the keys."),
  ]],
  'Voice and brain': [() => `${DATA.voice}, ${DATA.brain}`, 'config settings speak speed kokoro phonon windows groq ollama model color look aloud starts talking', () => [
    group('Brain', wide(pick('Brain', Object.keys(BRAINS), DATA.brain, b => { DATA.brain = b; redraw(); }), BRAINS[DATA.brain]), item('Thinks now', DATA.brain === 'Unlimited' ? 'Nobody yet: your PC has no model' : 'gpt-oss-120b, at Groq'), item('Models for your PC', 'They need Ollama, a free program', act('Get', () => onPC(() => {}), 'Ollama'))),
    group('How he speaks', item('Answer aloud when I talk', '', flip(aloud, 'Answer aloud when I talk', on => { aloud = on; })), item('Speed', '', act('Slower', () => { DATA.speed = Math.max(-5, DATA.speed - 1); redraw(); }), el('span', 'time', (DATA.speed > 0 ? '+' : '') + DATA.speed), act('Faster', () => { DATA.speed = Math.min(5, DATA.speed + 1); redraw(); })),
      wide(pick('Starts talking himself', ['Off', 'Sometimes', 'Often'], DATA.chats_first, c => { DATA.chats_first = c; redraw(); }), 'Starts talking himself')),
    ...Object.entries(DATA.voices).map(([engine, [about, names]]) => group(engine, el('li', 'about', about), ...names.map(v => item(v, v === DATA.voice ? 'In use' : '', ...v === DATA.voice ? [] : [act('Use', () => { DATA.voice = v; toast(`${v} speaks from now on`); redraw(); }, v)])))),
    group('Color', wide(pick('Color', Object.keys(COLORS), DATA.color, paint))),
  ]],
};
function wide(control, text) { const li = el('li', 'wide'); if (text) li.append(el('span', '', text)); li.append(control); return li; }
function stats(list) { const d = el('div', 'stats'); for (const [k, v] of list) { const p = el('p'); p.append(el('span', '', k), el('b', '', v)); d.append(p); } return d; }
/** Tokens a day. One color, because it's one thing; tap a day to read it. */
function chart(days) {
  const f = el('figure'), says = el('figcaption'), bars = el('div', 'bars'), top = Math.max(...days);
  const day = i => { const d = new Date(); d.setDate(d.getDate() - (days.length - 1 - i)); return i === days.length - 1 ? 'Today' : d.toLocaleDateString([], {weekday: 'short', day: 'numeric', month: 'short'}); };
  const show = i => { says.replaceChildren(el('span', '', `Tokens, ${day(i)}`), el('b', '', days[i] + 'K')); [...bars.children].forEach((b, n) => { b.ariaPressed = String(n === i); }); };
  days.forEach((n, i) => { const b = el('button'), bar = el('i'); b.type = 'button'; b.ariaLabel = `${day(i)}: ${n}K tokens`; bar.style.height = n / top * 100 + '%'; b.append(bar); b.onclick = b.onpointerenter = b.onfocus = () => show(i); bars.append(b); });
  const ends = el('p'); ends.append(el('span', '', day(0)), el('span', '', 'Today'));
  f.append(says, bars, ends); show(days.length - 1); return f;
}
function paint(name) { DATA.color = name; const [light, dark] = COLORS[name]; document.documentElement.style.setProperty('--go', `light-dark(${light},${dark})`); redraw(); }
/** Puts words in the chat box, for you to finish. */
function write(text) { panel(false); $('text').value = text; typed(); $('text').focus(); }

// ---- the first page, and going between them ----
let shown = '';
function home() {
  const s = DATA.song, focus = DATA.focus > Date.now();
  const song = item(s.name, `${s.by}. ${s.on ? 'Playing' : 'Paused'} on your PC`, round('back', 'Previous song', () => toast('Previous song')), round(s.on ? 'pause' : 'play', s.on ? 'Pause' : 'Play', () => { s.on = !s.on; redraw(); }), round('next', 'Next song', () => toast('Next song')));
  const f = item('Focus', focus ? '' : 'Holds back messages for 45 minutes', flip(focus, 'Focus', on => { DATA.focus = on ? Date.now() + 45 * 60e3 : 0; redraw(); }));
  if (focus) { const t = el('span'); f.firstChild.append(t); const show = () => { t.textContent = `${left(DATA.focus - Date.now())} until your break`; }; ticks.push(show); show(); }
  const pc = group('Your PC'), full = DATA.pc.find(p => p[0] === 'Memory');
  pc.querySelector('ul').replaceWith(pcTiles()); if (full[1] >= 70) pc.append(note('Chrome uses the most memory: 2.1 GB.'));
  const next = DATA.timers.length ? [timerRow(DATA.timers.reduce((a, b) => a.ends < b.ends ? a : b))] : [];
  return [LIST.box, group('Right now', song, ...next), pc,
    group('Modes', f, item('Work mode', DATA.work ? 'Working on my-app' : 'Opens your project and remembers the goal', flip(!!DATA.work, 'Work mode', on => { DATA.work = on ? 'my-app' : ''; redraw(); }))),
    group('More', ...Object.entries(PAGES).map(([name, [about]]) => link(name, about(), () => go(name))))];
}
function redraw() {
  const was = document.activeElement, at = $('page').contains(was) ? [...$('page').querySelectorAll('button,input')].indexOf(was) : -1, label = was?.ariaLabel || was?.textContent, top = $('side').scrollTop;
  ticks = [];
  $('page').replaceChildren(...(shown ? PAGES[shown][2]() : home()));
  $('side').scrollTop = top;
  if (at < 0) return;
  const now = [...$('page').querySelectorAll('button,input')]; (now.find(b => (b.ariaLabel || b.textContent) === label) || now[Math.min(at, now.length - 1)])?.focus({preventScroll: true});
}
function go(name) {
  shown = name; $('find').value = ''; $('hits').hidden = true; $('page').hidden = false;
  $('title').textContent = name || 'Toby'; $('back').hidden = !name; $('home').hidden = $('screens').hidden = !!name;
  redraw(); $('side').scrollTop = 0; (name ? $('back') : $('shut')).focus({preventScroll: true});
}
$('back').onclick = () => go('');
$('find').oninput = () => {
  const q = $('find').value.trim().toLowerCase(), hits = Object.entries(PAGES).filter(([name, [, find]]) => (name + ' ' + find).toLowerCase().includes(q));
  $('hits').hidden = !q; $('page').hidden = $('screens').hidden = !!q;
  $('hits').replaceChildren(...hits.length ? hits.map(([name, [about]]) => link(name, about(), () => go(name))) : [item('Nothing found', 'Ask me in the chat instead')]);
};
setInterval(() => {
  if (!body.classList.contains('open')) return;
  ticks.forEach(t => t());
}, 1000);
setInterval(() => {
  for (const t of DATA.timers.filter(t => t.ends <= Date.now())) { DATA.timers.splice(DATA.timers.indexOf(t), 1); say('toby', `${t.reminder ? 'Reminder' : 'Time is up'}: ${t.name}.`); if (body.classList.contains('open')) redraw(); }
}, 1000);

// ---- the same things, asked in the chat ----
function pcCard() { const li = el('li', 'card pc'), tiles = pcTiles(); li.append(el('h3', '', 'Your PC'), tiles); put(li); return 'Your PC is fine. The disk is getting full: 28 GB left.'; }
ANSWERS.unshift(
  [/\b(?:set|start) a timer for (\d{1,4}) (second|minute|hour)/i, m => { const total = m[1] * {second: 1e3, minute: 60e3, hour: 3600e3}[m[2].toLowerCase()]; DATA.timers.push({name: `${m[1]} ${m[2]}${m[1] === '1' ? '' : 's'}`, ends: Date.now() + total, total}); return `Done. It rings at ${clock(Date.now() + total)}, here and on your PC.`; }],
  [/how('s| is) my pc|battery|cpu/i, pcCard],
  [/^(?:open|show)(?: me)? (?:my |the )?(.+)/i, m => { const q = m[1].toLowerCase(), hit = Object.keys(PAGES).find(p => (p + ' ' + PAGES[p][1]).toLowerCase().includes(q)); if (!hit) return `Opening ${m[1]} on your PC.`; panel(true); go(hit); return `Here: ${hit}.`; }]);
