// Last of the page's own scripts: the rest of them.
for (const name of ['parts', 'lock', 'line', 'pages', 'talk', 'files', 'push', 'live']) {
  const s = document.createElement('script');
  s.src = name + '.js'; s.async = false;  // in this order
  document.body.append(s);
}
