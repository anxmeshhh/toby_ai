// First of all scripts: the code from your PC's screen comes in the address, after #c=, and holds a key. It's taken out of
// the address before anything else runs, so it isn't in the history, a bookmark or a picture of the screen.
const DEMO = new URLSearchParams(location.search).has('demo');  // made-up data, no PC
document.documentElement.dataset.for = DEMO ? 'demo' : 'pc';
let code = /^#c=/.test(location.hash) ? location.hash.slice(3) : '';
if (location.hash) history.replaceState(null, '', location.pathname + location.search);
