// The page's lock against tests/phone_example.json, the file the PC's side is tested with. test_phone_page.py runs this in Node.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInThisContext} from 'node:vm';

const here = name => readFileSync(new URL(name, import.meta.url), 'utf8');
const {Lock, checkDigits, fromText, keep, toText} = runInThisContext(here('../phone/lock.js') + '\n;({Lock, checkDigits, fromText, keep, toText})');
const x = JSON.parse(here('phone_example.json')), hex = buffer => Buffer.from(buffer).toString('hex'), raw = text => Uint8Array.from(Buffer.from(text, 'hex'));
const key = await keep(fromText(x.key)), n = [fromText(x.phone_n), fromText(x.pc_n)], open = () => Lock.make(key, ...n);

let lock = await open();
for (const {text, frame} of x.phone_to_pc) assert.equal(hex(await lock.seal(text)), frame);
for (const {text, frame} of x.pc_to_phone) assert.equal(await lock.open(raw(frame)), text);
await assert.rejects(lock.open(raw(x.pc_to_phone[0].frame)), 'an old frame opened again');

lock = await open();
const first = raw(x.pc_to_phone[0].frame), bent = first.slice(); bent[3] ^= 1;
for (const bad of [bent, raw(x.pc_to_phone[1].frame), raw(x.phone_to_pc[0].frame), new Uint8Array(0)]) await assert.rejects(lock.open(bad));
assert.equal(await lock.open(first), x.pc_to_phone[0].text);  // a bad one doesn't count as one
const other = await Lock.make(await keep(new Uint8Array(32)), ...n);
await assert.rejects(other.open(first));

await assert.rejects(crypto.subtle.exportKey('raw', key), 'the key can be read out');
for (const text of ['', 'abc', 'a'.repeat(42), '!'.repeat(43), '_'.repeat(43), x.key + '=', null, 5]) assert.throws(() => fromText(text));
assert.equal(toText(fromText(x.key)), x.key);
const digits = await checkDigits(key, ...n);
assert.match(digits, /^\d{4}$/);
console.log(JSON.stringify({digits}));
