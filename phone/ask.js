// His questions, as a card in the chat. Nothing leaves without your yes, and the card shows exactly what goes to whom.
let asked = null;  // set while a question is open
function card(title, facts, no, yes, does) {
  const li = el('li', 'card'), dl = el('dl'), two = el('div', 'two'), h = el('h3', '', title);
  for (const [k, v] of Object.entries(facts)) dl.append(el('dt', '', k), el('dd', k === 'Message' || k === 'All of it' ? 'text' : '', v));
  for (const [ok, text] of [[false, no], [true, yes]]) { const b = el('button', 'big', text); b.type = 'button'; b.onclick = () => does(ok); two.append(b); }
  h.tabIndex = -1; li.append(h, dl, two); return li;
}
