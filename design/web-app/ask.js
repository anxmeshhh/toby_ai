// His questions. Nothing leaves without YES, and the question shows exactly what goes to whom.
let asked = null;
function question(title, facts, yes, no) {
  end(); button('TALK');  // asked by voice: the mic closes while you decide
  asked = {yes, no};
  $('q').textContent = title;
  $('what').replaceChildren(...Object.entries(facts).flatMap(([k, v]) => [el('dt', '', k), el('dd', '', v)]));
  mode('ask'); mood('asking', 'I need your yes'); $('q').focus();
}
function decide(ok) {
  if (!asked) return;
  const {yes, no} = asked; asked = null; mode('chat'); (ok ? yes : no)();
}
$('yes').onclick = () => decide(true);
$('no').onclick = () => decide(false);
$('ask').onsubmit = e => e.preventDefault();

function message(who, text) {
  const name = who[0].toUpperCase() + who.slice(1), j = job(`Message ${name}`, ['Finding the chat', 'Sending it'], 4, .5);
  j.status = 'waiting'; show(j);
  question('Send this message?', {To: `${name}, on WhatsApp`, Text: text},
    () => { Object.assign(j, {status: 'done', done: 1}); show(j); say('toby', `Sent to ${name}.`); mood('done', 'Sent', 3); },
    () => { j.status = 'stopped'; show(j); say('toby', "Okay, I won't send it."); rest(); });
  return null;
}
ANSWERS.unshift([/^(?:message|tell|text|send) (\w+) (.+)/i, m => message(m[1], m[2])]);
