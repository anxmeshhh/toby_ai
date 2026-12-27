// Toby's beetle, now his logo. Shapes and moods are the ones of toby/bug.py: change both.
const Beetle = (() => {
  const COLORS = {A: '#9fe8ff', H: '#1d4457', W: '#ffffff', P: '#0b1116', K: '#8fd3ea', R: '#ff5f5f', C: '#5fd7ff', h: '#d2f6ff',
    D: '#2a7fa8', S: '#1f5f80', L: '#4a8ea8', Z: '#8fa5ba', '*': '#ffd75f', o: '#5fd7ff', Y: '#f5a742', B: '#4f8dff', G: '#5fe0a0', M: '#ffe9a8'};
  const BODY = ['....A......A....', '.....A....A.....', '.....HHHHHH.....', '....HWWHHWWH....', '....HWPHHWPH....', '...CCCCDDCCCC...',
    'L.ChCCCDDCCCCC.L', '.LCCSSCDDCSSCCL.', 'L.CCSSCDDCSSCC.L', '.LCCCCCDDCCCCCL.', '...CCCCDDCCCC...', '....CCCCCCCC....', '...L........L...'];
  const EYES = {open: ['....HWWHHWWH....', '....HWPHHWPH....'], up: ['....HWPHHWPH....', '....HWWHHWWH....'],
    left: ['....HWWHHWWH....', '....HPWHHPWH....'], closed: ['....HHHHHHHH....', '....HKKHHKKH....'],
    happy: ['....HKKHHKKH....', '....HHHHHHHH....'], error: ['....HRRHHRRH....', '....HRRHHRRH....']};
  const ANTENNAE = {up: ['....A......A....', '.....A....A.....'], left: ['...A......A.....', '.....A....A.....'],
    right: ['.....A......A...', '.....A....A.....'], droop: ['................', '....A......A....']};
  const WALK = {6: '.LChCCCDDCCCCCL.', 7: 'L.CCSSCDDCSSCC.L', 8: '.LCCSSCDDCSSCCL.', 9: 'L.CCCCCDDCCCCC.L', 12: '....L......L....'};
  const Z = ['ZZ', '.Z', 'ZZ'], ZZ = ['ZZZ', '..Z', '.Z.', 'Z..', 'ZZZ'], BROWS = '.....YHHHHY.....', QUESTION = ['YY.', '..Y', '.Y.', '...', '.Y.'],
    TICK = ['....G', '...G.', 'G.G..', '.G...'], DROP = ['.B', 'BB'], MOON = ['.MM', 'MM.', 'MM.', '.MM'], SPARKLE = ['.*.', '***', '.*.'];
  const WIDTH = 22, HEIGHT = 16, X = 1, Y = 2;
  const STATES = ['idle', 'thinking', 'working', 'talking', 'happy', 'error', 'sleeping', 'listening', 'watching', 'asking', 'done', 'worried', 'dozing'];

  function frame(state, t, level = 0) {
    const n = (every, of) => Math.floor(t / every) % of;
    let eyes = 'open', ant = 'up', walk = false, dx = 0, dy = 0;
    const extras = [];
    if (state === 'idle') {
      if (t % 3.6 < .14) eyes = 'closed';
      const p = t % 6;
      ant = p > 2 && p < 2.4 ? 'left' : p > 2.4 && p < 2.8 ? 'right' : 'up';
    } else if (state === 'thinking') {
      eyes = 'up'; ant = n(.18, 2) ? 'left' : 'right'; dy = n(.4, 2) ? -1 : 0;
      [[17, 3], [19, 2], [21, 1]].forEach(([x, y], i) => i < n(.3, 4) && extras.push([['o'], x, y]));
    } else if (state === 'working') {
      walk = n(.13, 2) === 1; dy = walk ? -1 : 0; ant = n(.26, 2) ? 'left' : 'right';
    } else if (state === 'talking') {
      dy = n(.22, 2) ? -1 : 0; ant = n(.44, 2) ? 'up' : 'left';
    } else if (state === 'happy' || state === 'done') {
      eyes = 'happy'; dy = [0, -1, -2, -2, -1, 0, 0, 0][n(.08, 8)];
      if (state === 'done') { extras.push([TICK, 17, 1]); if (n(.4, 2)) extras.push([SPARKLE, 18, 9]); }
      else if (n(.25, 2)) extras.push([SPARKLE, 18, 1], [SPARKLE, 19, 10]);
      else extras.push([SPARKLE, 19, 5]);
    } else if (state === 'error') {
      eyes = 'error'; ant = 'droop'; dx = t % 2 < .5 ? [-1, 1][n(.07, 2)] : 0;
    } else if (state === 'listening') {
      dy = level > .55 ? -1 : 0;
    } else if (state === 'sleeping') {
      eyes = 'closed'; ant = 'droop';
      if (n(.7, 3) >= 1) extras.push([Z, 17, 6]);
      if (n(.7, 3) >= 2) extras.push([ZZ, 19, 0]);
    } else if (state === 'watching') {
      eyes = t % 3 < .16 ? 'closed' : 'left'; dx = -1; ant = t % 2 < .3 ? 'up' : 'left';
    } else if (state === 'asking') {
      eyes = 'up'; ant = n(.3, 2) ? 'left' : 'right'; extras.push([QUESTION, 18, 1 + n(.6, 2)]);
    } else if (state === 'worried') {
      eyes = t % 3 < .16 ? 'closed' : 'open'; ant = 'droop'; dx = t % 2.5 < .4 ? [-1, 1][n(.08, 2)] : 0;
      extras.push([DROP, 17, 3 + Math.floor(t % 1.6 / .4)]);
    } else if (state === 'dozing') {
      eyes = 'closed'; ant = 'droop'; dy = t % 4 < 2 ? 0 : 1; extras.push([MOON, 19, 0]);
      if (n(.9, 3) === 2) extras.push([Z, 17, 6]);
    }
    const body = [...BODY];
    if (state === 'worried') body[2] = BROWS;
    [body[0], body[1]] = ANTENNAE[ant]; [body[3], body[4]] = EYES[eyes];
    if (walk) for (const i in WALK) body[i] = WALK[i];
    const grid = Array.from({length: HEIGHT}, () => Array(WIDTH).fill('.'));
    for (const [sprite, x, y] of [[body, X + dx, Y + dy], ...extras])
      sprite.forEach((row, r) => [...row].forEach((ch, c) => { if (ch !== '.' && grid[y + r]?.[x + c]) grid[y + r][x + c] = ch; }));
    return grid.map(row => row.join(''));
  }

  // The logo: small squares, as in the HUD. The middle of his body is the middle of the picture; what floats beside him may be cut.
  function paint(canvas, state, t) {
    const size = canvas.clientWidth, dpr = Math.min(devicePixelRatio || 1, 3), side = Math.round(size * dpr);
    if (!side) return;
    if (canvas.width !== side) canvas.width = canvas.height = side;
    const g = canvas.getContext('2d'), p = Math.max(1, Math.floor(side / 20)), left = Math.round(side / 2 - 9 * p), top = Math.round(side / 2 - 8.5 * p);
    g.clearRect(0, 0, side, side);
    frame(state, t).forEach((row, y) => [...row].forEach((ch, x) => { if (COLORS[ch]) { g.fillStyle = COLORS[ch]; g.fillRect(left + x * p, top + y * p, p, p); } }));
  }

  // All logos on the page show the same mood: set .state.
  function live(canvases) {
    const me = {state: 'idle'}, still = matchMedia('(prefers-reduced-motion: reduce)');
    setInterval(() => canvases.forEach(c => paint(c, me.state, still.matches ? 1 : performance.now() / 1000)), 80);
    return me;
  }
  return {STATES, frame, paint, live};
})();
