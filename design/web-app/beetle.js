// Toby's beetle, in real letters. Shapes and moods are the ones of toby/bug.py: change both.
const Beetle = (() => {
  const COLORS = {A: '#9fe8ff', H: '#2c647d', W: '#ffffff', P: '#4a8ea8', K: '#8fd3ea', R: '#ff5f5f', C: '#5fd7ff', h: '#d2f6ff',
    D: '#2a7fa8', S: '#2f86b0', L: '#4a8ea8', Z: '#8fa5ba', '*': '#ffd75f', o: '#5fd7ff', Y: '#f5a742', B: '#4f8dff', G: '#5fe0a0', M: '#ffe9a8'};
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
      dy = level > .55 ? -1 : 0;  // the sound waves are drawn around him, see paint()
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

  const RAMP = '.:-=+*#%@', OWN = {Z: 'Z', '*': '*', o: 'o', M: ')', G: '/', B: 'o'}, MID = {x: 8.5, y: 9.5};  // the middle of his shell, in beetle pixels
  // Only letters: which one says how much light falls there, its colour which part of him it is.
  function paint(canvas, state, t, level, accent) {
    const w = canvas.clientWidth, h = canvas.clientHeight, dpr = Math.min(devicePixelRatio || 1, 3);
    if (!w || !h) return;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
    const g = canvas.getContext('2d'), rows = frame(state, t, level);
    const pixel = Math.min(w / 26.4, h / (HEIGHT + .4), 40), fine = pixel >= 28 ? 3 : pixel >= 13 ? 2 : 1;  // letters for each beetle pixel: 2 x 1, 4 x 2 or 6 x 3
    const ch = pixel / (2 * fine), line = pixel / fine, left = w / 2 - (MID.x + .5) * pixel, top = (h - HEIGHT * pixel) / 2;
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
    g.font = `${line / 1.12}px "JetBrains Mono", monospace`; g.textBaseline = 'middle'; g.textAlign = 'center';
    const wave = state === 'listening' ? 1 : state === 'talking' ? -1 : 0;  // into him, or out of him
    const c0 = -Math.ceil(left / ch), c1 = Math.ceil((w - left) / ch), r0 = -Math.ceil(top / line), r1 = Math.ceil((h - top) / line);
    for (let r = r0; r < r1; r++) for (let c = c0; c < c1; c++) {
      const px = (c + .5) / (2 * fine), py = (r + .5) / fine, part = rows[Math.floor(py)]?.[Math.floor(px)] || '.';
      if (part === '.' && !wave) continue;
      const far = Math.hypot(px - MID.x - .5, (py - MID.y) * 1.15), ring = wave ? Math.sin(far * 1.25 + wave * t * 9) * level : 0;
      let light, color, alpha = 1;
      if (part === '.') {
        light = ring * Math.max(0, 1.25 - far / 17) * .8 - .12;
        if (light <= 0) continue;
        color = accent; alpha = Math.min(.85, .35 + light);
      } else {
        color = COLORS[part];
        light = 'CDS'.includes(part) ? .3 + Math.max(0, .36 - (px - MID.x) * .045 - (py - MID.y) * .075 + (part === 'S' ? -.12 : 0)) + ring * .4
          : part === 'P' ? .1 : 'WhG*YMZRB'.includes(part) ? .95 : part === 'H' ? .75 : .7;
        if (part === 'C' || part === 'S') alpha = Math.min(1, .55 + light * .6);
      }
      g.fillStyle = color; g.globalAlpha = alpha;
      g.fillText(OWN[part] || RAMP[Math.max(0, Math.min(8, Math.floor(light * 9)))], left + (c + .5) * ch, top + (r + .5) * line);
    }
    g.globalAlpha = 1;
  }

  // One beetle on the page: set .state, and .level (0 to 1) while somebody talks.
  function live(canvas) {
    const me = {state: 'idle', level: 0}, still = matchMedia('(prefers-reduced-motion: reduce)');
    let last = 0, shown = '', level = 0;
    const accent = getComputedStyle(canvas).color;
    const step = now => {
      requestAnimationFrame(step);
      if (now - last < 48) return;  // 20 pictures a second are enough for letters
      last = now; level += (me.level - level) * .35;
      const key = me.state + canvas.clientWidth + 'x' + canvas.clientHeight;
      if (still.matches && key === shown) return;
      shown = key;
      paint(canvas, me.state, still.matches ? 1 : now / 1000, still.matches ? .5 : level, accent);
    };
    document.fonts.load('12px "JetBrains Mono"').finally(() => { shown = ''; requestAnimationFrame(step); });
    return me;
  }
  return {STATES, frame, paint, live};
})();
