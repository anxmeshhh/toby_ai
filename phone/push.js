// Notifications: "a job is done" and "he needs your yes", while the page is closed. sw.js shows them. Off until you switch them on
// twice: at the PC for this phone, and here. docs/learn/phone.md, "Notifications".
let told = null, busy = false;  // told: {key: the PC's public key, on}, since we connected. busy: between your tap and his answer
const bells = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
const subscribed = async () => (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription();
const sameKey = sub => { const k = sub.options.applicationServerKey; return !!k && toText(new Uint8Array(k)) === told.key; };

async function bellOn() {
  const to = told.key, reg = await navigator.serviceWorker.ready;
  const {endpoint, keys} = (await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: bytesOf(to)})).toJSON();
  if (!line?.send({t: 'push', endpoint, p256dh: keys.p256dh, auth: keys.auth})) throw new Error('no line');
}
async function bellOff() { await (await subscribed())?.unsubscribe(); }
/** You tapped the switch. */
async function bell(on) {
  busy = true; redraw();
  try {
    if (!on) { line?.send({t: 'push', on: false}); await bellOff(); }  // he hears it first: then nothing more comes, whatever this phone does
    else if (await Notification.requestPermission() === 'granted') await bellOn();
    else { busy = false; toast('Your phone said no, so they stay off.'); }
  } catch { busy = false; toast(on ? "That didn't work, so they stay off. Try again." : 'They are off at your PC.'); }
  redraw();
}
/** What he says about it: when we connect, and after each change. */
async function pushSaid(m) {
  const first = !told; told = {key: str(m.key), on: m.on === true}; busy = false;
  if (!first || !bells) return;
  try {  // the first time: do both sides still think the same?
    const sub = await subscribed();
    if (!told.on) return void await sub?.unsubscribe();
    if (sub && !sameKey(sub)) await sub.unsubscribe();
    if (Notification.permission === 'granted') await bellOn();  // the address can have changed while you were away
    else throw new Error('not allowed here any more');
  } catch { line?.send({t: 'push', on: false}); }
}
function pushFailed(id, text) { if (id !== 'push') return false; busy = false; toast(text); if (!told?.on) bellOff().catch(() => {}); return true; }
function pushBroke() { told = null; busy = false; }
function pushAllowed(could) {
  const had = could?.includes('push'), has = may('push');
  if (has && !had) line?.send({t: 'push'});  // is it on, and with which key?
  if (!has && had !== false) { told = null; bellOff().catch(() => {}); }
}

function bellRow() {
  const row = (text, ...more) => item('Notifications', text, ...more);
  if (!can) return row('');
  if (!may('push')) return row('Off. You can allow them at the PC: in Settings, under Phone');
  if (!bells) return row(APPLE && !own ? 'Only when I am on your Home Screen: tap Share, then Add to Home Screen' : "This browser can't show them");
  if (Notification.permission === 'denied') return row('Your phone blocks them. You can allow them in its settings, under Toby');
  const c = flip(!!told?.on, 'Notifications', bell); if (busy || !told) { c.ariaDisabled = 'true'; c.onclick = e => e.preventDefault(); }  // not disabled: it would lose the focus
  return row(busy ? 'One moment' : 'When a job is done or I need your yes. Never what it is about', c);
}
