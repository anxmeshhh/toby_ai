// Last of the page's own scripts: the rest of them, for your PC or for the made-up one.
for (const name of DEMO ? ['parts', 'demo', 'demo-voice', 'demo-pages', 'demo-scenes'] : ['parts', 'lock', 'line', 'pages', 'talk', 'files', 'push', 'live']) {
  const s = document.createElement('script');
  s.src = name + '.js'; s.async = false;  // in this order
  document.body.append(s);
}
