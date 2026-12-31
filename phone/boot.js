// Last of the page's own scripts: the rest of them, for your PC or for the made-up one.
document.body.dataset.for = DEMO ? 'demo' : 'pc';
for (const name of ['demo', 'demo-voice', 'demo-pages', 'demo-scenes']) {
  const s = document.createElement('script');
  s.src = name + '.js'; s.async = false;  // in this order
  document.body.append(s);
}
