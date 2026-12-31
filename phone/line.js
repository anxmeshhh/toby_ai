/** One connection to your PC. pc: {door, id, key}. kind: 'pair' for a new phone, else 'phone'. first: the message that shows
    we have the key. on.ready(phone's n, PC's n), on.got(message), and on.over(how) once:
      'away'     no way to the PC: it's off, asleep, or Toby is closed or private
      'shut'     Toby is there, but lets nobody in now
      'refused'  he closed it when he saw our key
      'lost'     it worked, and then it ended                                            */
function connect(pc, kind, first, on) {
  const mine = crypto.getRandomValues(new Uint8Array(32));
  let ws, lock = null, how = 'away', over = false, heard = 0, patience = 0, beat = 0, work = Promise.resolve();
  function ended() { if (over) return; over = true; clearTimeout(patience); clearInterval(beat); on.over(how); }
  function hangUp() { if (how === 'refused') how = 'lost'; try { ws.close(); } catch { /* it never opened */ } ended(); }  // a dead line takes long to close, so don't wait
  const within = seconds => { clearTimeout(patience); patience = setTimeout(hangUp, seconds * 1000); };
  const next = job => { work = work.then(() => over || job()).catch(hangUp); };  // one after the other: frames have an order
  const seal = async message => ws.send(await lock.seal(JSON.stringify(message)));
  function send(message) { if (over || how !== 'lost') return false; next(() => seal(message)); return true; }
  async function read(data) {
    if (!lock) {
      const his = JSON.parse(data);
      if (his.v !== 1) throw new Error('another version');
      const n = fromText(his.n);
      lock = await Lock.make(pc.key, mine, n); how = 'refused';
      clearTimeout(patience); if (kind === 'phone') within(15);  // a new phone waits for your yes
      on.ready?.(mine, n);
      return seal(first);
    }
    const message = JSON.parse(await lock.open(data));
    clearTimeout(patience); how = 'lost'; heard = Date.now();
    if (message && typeof message === 'object') queueMicrotask(() => on.got(message));
  }
  try {
    ws = new WebSocket(pc.door); ws.binaryType = 'arraybuffer';
    ws.onopen = () => { how = 'shut'; within(15); ws.send(JSON.stringify({v: 1, id: pc.id, kind, n: toText(mine)})); };
    ws.onmessage = e => next(() => read(e.data));
    ws.onclose = e => { work = work.then(() => { if (how === 'refused' && !e.wasClean) how = 'lost'; ended(); }); };  // after what came before it
    within(15);
    if (kind === 'phone') beat = setInterval(() => { if (Date.now() - heard > 50e3) hangUp(); else send({t: 'ping'}); }, 20e3);
  } catch { setTimeout(ended); }
  return {send, hangUp, waiting: () => ws.bufferedAmount, check() { if (send({t: 'ping'})) within(6); }};  // check: is it still alive, after the phone slept?
}
