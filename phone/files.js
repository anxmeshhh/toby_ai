// Files, one at a time: yours go to your PC, his come here. They are only in this open page: never kept on the phone, and gone when
// you close it. What both sides say: docs/learn/phone.md, "Files from the phone" and "Files from the PC".
const BIGGEST = 25e6, PIECE = 120e3;  // bytes. Small pieces, so that "Stop" and your words don't wait long behind them
const sizeOf = n => n >= 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`;
/** A line in the chat that says how far a file is. VoiceOver reads the words, not each percent. */
function moving(words, stops) {
  const li = el('li', 'doing'), says = el('span', '', words), far = el('span'); far.ariaHidden = 'true'; li.append(says, far);
  if (stops) li.append(act('Stop', stops, 'sending the file'));
  return {li, says(text) { if (says.textContent !== text) { says.textContent = text; far.textContent = ''; } }, far(part) { far.textContent = Math.floor(part * 100) + '%'; }};
}

// ---- yours ----
let sending = null;  // {file, id, name, row, line: the connection it goes over, tries}
const sent = new Set();  // the ids of all of them
const picker = el('input'), choose = el('button', '', 'Send a photo or file');
picker.type = 'file'; picker.hidden = true; picker.ariaLabel = 'Photo or file'; body.append(picker);
choose.type = 'button'; choose.onclick = () => { more(false); picker.click(); }; $('more').prepend(choose);
picker.onchange = () => { const file = picker.files[0]; if (file) sendFile(file); picker.value = ''; };

function sendFile(file) {
  const name = file.name || 'photo.jpg', big = file.size > BIGGEST;
  if (big || !file.size) return void say('toby', `${name} is ${big ? 'over 25 MB, too big for me' : 'empty'}. I sent nothing.`, true);
  say('you', `${name}, ${sizeOf(file.size)}`);
  sending = {file, name, id: crypto.randomUUID(), row: moving('Waiting for the line', stopFile), line: null, tries: 0};
  sent.add(sending.id); choose.disabled = true; put(sending.row.li); down(); offer();
}
/** Tells your PC about it. Also after the line broke: with the same id, so it's never there twice. */
function offer() {
  const s = sending; if (!s || !line) return;
  if (s.tries++ > 3) return fileOver('The line breaks each time, so I stopped sending it. Try again later.', true);
  if (!line.send({t: 'file', id: s.id, name: s.name, size: s.file.size})) return void s.tries--;  // not through yet: again when it is
  s.row.says('Sending');
  clearTimeout(s.wait); s.wait = setTimeout(() => s.row.says('Look at your PC: it asks if this phone may send files'), 1500);  // only the first time
}
async function pour(s) {
  const to = line; if (s.line === to) return;
  s.line = to; clearTimeout(s.wait); s.row.says('Sending');
  try {
    for (let at = 0, i = 0; at < s.file.size; at += PIECE, i++) {
      const data = new Uint8Array(await s.file.slice(at, at + PIECE).arrayBuffer());
      while (sending === s && line === to && to.waiting() > 2 * PIECE) await new Promise(ok => { setTimeout(ok, 50); });
      if (sending !== s || line !== to) return;
      to.send({t: 'part', id: s.id, i, data: toText(data)}); s.row.far(Math.min(1, (at + PIECE) / s.file.size));
    }
  } catch { if (sending === s) { letGo(s); fileOver("I can't read that file any more, so your PC didn't get it. Choose it again.", true); } }
}
function fileOver(text, bad) { clearTimeout(sending.wait); sending.row.li.remove(); sending = null; choose.disabled = !may('files'); say('toby', text, bad); if (body.classList.contains('open')) toast(text); }
const letGo = s => line?.send({t: 'part', id: s.id, i: 0, data: ''});  // an empty part: he throws away what he has, and stops asking
function stopFile() { letGo(sending); fileOver('Stopped sending it.'); }

// ---- his ----
const arriving = new Map();  // id: {name, size, got, parts, row}
const KINDS = {  // what it's called, what it is
  pdf: ['PDF', 'application/pdf'], docx: ['Word document', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'], doc: ['Word document', 'application/msword'],
  xlsx: ['Excel table', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'], pptx: ['PowerPoint slides', 'application/vnd.openxmlformats-officedocument.presentationml.presentation'],
  zip: ['Zip file', 'application/zip'], mp3: ['Sound', 'audio/mpeg'], m4a: ['Sound', 'audio/mp4'], wav: ['Sound', 'audio/wav'], mp4: ['Video', 'video/mp4'], mov: ['Video', 'video/quicktime'],
  png: ['Picture', 'image/png'], jpg: ['Picture', 'image/jpeg'], jpeg: ['Picture', 'image/jpeg'], gif: ['Picture', 'image/gif'], webp: ['Picture', 'image/webp'], heic: ['Picture', 'image/heic'],
  txt: ['Text', 'text/plain'], md: ['Text', 'text/plain'], csv: ['Table', 'text/csv'],
};
function fileSaid(m) {
  const id = str(m.id), name = str(m.name).replace(/\p{C}/gu, '').slice(0, 300), size = m.size;
  if (sent.has(id)) {
    const saved = str(m.saved) && `Saved on your PC as ${m.saved}: in Downloads, in the folder "From your phone".`;
    if (sending?.id !== id) { if (saved) say('toby', 'Too late to stop it. ' + saved); } else if (saved) fileOver(saved); else if (m.ready === true) pour(sending);
    return;
  }
  if (!id || !name || arriving.has(id) || !(Number.isInteger(size) && size > 0 && size <= BIGGEST)) return;
  const row = moving(`Getting ${name}`); put(row.li);  // at the end: after what you asked, and after his question about it
  arriving.set(id, {name, size, got: 0, parts: [], row});
}
function partCame(m) {
  const id = str(m.id), f = arriving.get(id), data = bytesOf(str(m.data)); if (!f) return;
  if (m.i !== f.parts.length || !data.length || f.got + data.length > f.size) return lost(id, 'That file got mixed up on the way, so I threw it away. Ask for it again.');
  f.parts.push(data); f.got += data.length; f.row.far(f.got / f.size);
  if (f.got < f.size) return;
  arriving.delete(id); line?.send({t: 'file', id, got: true});
  const follow = atEnd(); f.row.li.replaceWith(paper(f)); if (follow) down();
}
function lost(id, text) { const f = arriving.get(id); arriving.delete(id); f.row.li.className = 'toby bad'; f.row.li.textContent = text; }

/** The file in the chat. Nothing opens before you press it: a picture or a text right there, anything else with what your phone has for it. */
function paper({name, size, parts}) {
  const [kind, type] = KINDS[name.split('.').pop().toLowerCase()] || ['File', 'application/octet-stream'], file = new File(parts, name, {type});
  const li = el('li', 'doc'), b = el('button'), here = /^image\/(?!heic)|^text/.test(type);
  b.type = 'button'; b.append(el('b', '', name), el('span', '', `${kind}, ${sizeOf(size)}. Tap to ${here ? 'see it' : 'open or save it'}`)); li.append(b);
  if (!here) { b.onclick = () => give(file); return li; }
  const save = el('button', 'save', 'Save or share'); save.type = 'button'; save.onclick = () => give(file); save.hidden = true; li.append(save);
  let view = null; b.ariaExpanded = 'false';
  b.onclick = async () => {
    if (!view) {
      const image = type.startsWith('image'); view = el(image ? 'img' : 'pre'); view.hidden = true; save.before(view);
      if (image) { view.alt = name; view.src = URL.createObjectURL(file); view.onload = view.onerror = () => URL.revokeObjectURL(view.src); }
      else { view.tabIndex = 0; const text = await file.text(); view.textContent = text.length > 1e5 ? text.slice(0, 1e5) + '\n\n[This is the start. Save it to read all of it.]' : text; }
    }
    view.hidden = save.hidden = !view.hidden; b.ariaExpanded = String(!view.hidden);
    if (!view.hidden) li.scrollIntoView({block: 'nearest'});
  };
  return li;
}
/** Hands it to the phone: its own sheet with "Save to Files" and your apps, or a download where there is none. */
async function give(file) {
  if (matchMedia('(pointer:coarse)').matches && navigator.canShare?.({files: [file]})) {
    try { return await navigator.share({files: [file]}); } catch (e) { if (e.name === 'AbortError') return; }  // you closed it
  }
  const a = el('a'), url = URL.createObjectURL(file); a.href = url; a.download = file.name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 60e3);
}

// ---- what live.js tells ----
/** An error about a file. False if it's about something else. */
function fileFailed(id, text) {
  if (arriving.has(id)) { lost(id, text); return true; }
  if (sending?.id === id) fileOver(text, true);
  return sent.has(id);  // the PC may complain again about one that is over
}
function filesBroke() {
  for (const id of [...arriving.keys()]) lost(id, 'The line broke, so that file is not here. Ask for it again.');
  if (sending) { clearTimeout(sending.wait); sending.line = null; sending.row.says('Waiting for the line'); }
}
function filesAllowed() { const ok = may('files'); if (!ok && sending) { letGo(sending); fileOver("This phone may not send files. You can allow it at the PC: in Settings, under Phone.", true); } choose.disabled = !ok || !!sending; }
function forgetFiles() { if (sending) clearTimeout(sending.wait); sending = null; arriving.clear(); }
