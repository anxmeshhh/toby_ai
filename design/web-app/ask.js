// His questions, as a card in the chat. Nothing leaves without your yes, and the card shows exactly what goes to whom.
let asked = null;
function question(title, facts, yes, no, does, doesnt) {
  end();  // asked by voice: the mic closes while you decide
  mode('chat');
  const li = el('li', 'card'), dl = el('dl'), two = el('div', 'two'), h = el('h3', '', title);
  for (const [k, v] of Object.entries(facts)) dl.append(el('dt', '', k), el('dd', k === 'Message' ? 'text' : '', v));
  asked = ok => { asked = null; li.remove(); (ok ? yes : no)(); };
  for (const [ok, text] of [[false, no && doesnt], [true, does]]) { const b = el('button', 'big', text); b.type = 'button'; b.onclick = () => asked?.(ok); two.append(b); }
  h.tabIndex = -1; li.append(h, dl, two); put(li); mood('asking', 'Needs your yes'); h.focus({preventScroll: true});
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
