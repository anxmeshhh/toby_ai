// The lock between this phone and your PC: only the two of them can read what is sent. The other side of it is toby/lock.py,
// and docs/learn/phone.md says how it works. A changed, repeated, left out or old frame doesn't open.
function toText(bytes) {  // base64url
  let s = ''; for (let i = 0; i < bytes.length; i += 8192) s += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return btoa(s).replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '');
}
function bytesOf(text) {  // empty when it isn't base64url
  try { return Uint8Array.from(atob(text.replaceAll('-', '+').replaceAll('_', '/')), c => c.charCodeAt(0)); } catch { return new Uint8Array(0); }
}
function fromText(text) {  // exactly 32 bytes in base64url, or an error that doesn't say what it was
  if (typeof text === 'string' && /^[\w-]{43}$/.test(text)) {
    const bytes = bytesOf(text);
    if (toText(bytes) === text) return bytes;
  }
  throw new Error('not 32 bytes');
}
/** The secret both sides know, as something that can be used here but not read out again. */
const keep = bytes => crypto.subtle.importKey('raw', bytes, 'HKDF', false, ['deriveKey', 'deriveBits']);
const hkdf = (phoneN, pcN, info) => ({name: 'HKDF', hash: 'SHA-256', salt: new Uint8Array([...phoneN, ...pcN]), info: new TextEncoder().encode(info)});

/** One connection. Frames must be sealed and opened in the order they travel. */
class Lock {
  static async make(key, phoneN, pcN) {
    const lock = new Lock(), derive = (info, use) => crypto.subtle.deriveKey(hkdf(phoneN, pcN, info), key, {name: 'AES-GCM', length: 256}, false, [use]);
    [lock.out, lock.back] = await Promise.all([derive('toby phone to pc', 'encrypt'), derive('toby pc to phone', 'decrypt')]);
    lock.sent = lock.got = 0;
    return lock;
  }
  static nonce(n) { const iv = new DataView(new ArrayBuffer(12)); iv.setBigUint64(4, BigInt(n)); return {name: 'AES-GCM', iv: iv.buffer}; }
  async seal(text) { return crypto.subtle.encrypt(Lock.nonce(this.sent++), this.out, new TextEncoder().encode(text)); }
  async open(frame) {
    const raw = await crypto.subtle.decrypt(Lock.nonce(this.got), this.back, frame);
    this.got++;
    return new TextDecoder('utf-8', {fatal: true}).decode(raw);
  }
}
/** The 4 digits that both sides show while your PC asks about a new phone. */
async function checkDigits(key, phoneN, pcN) {
  const bits = await crypto.subtle.deriveBits(hkdf(phoneN, pcN, 'toby check'), key, 32);
  return String(new DataView(bits).getUint32(0) % 10000).padStart(4, '0');
}
