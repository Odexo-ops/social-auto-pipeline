/* Long-video renderer. Everything is on one paused GSAP timeline, so any frame can be drawn with seek(t).
   Python reads window.READY / TOTAL, calls seek(t) and screenshots each frame. */
function build() {
  const D = window.DATA;
  const root = document.getElementById('root');
  const tl = gsap.timeline({ paused: true });
  let seed = D.seed || 7;
  const rnd = () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
  const THEME = s => D.themes[s] || D.themes._default;
  const el = (tag, cls, parent, html) => { const e = document.createElement(tag); if (cls) e.className = cls;
    if (html !== undefined) e.innerHTML = html; (parent || root).appendChild(e); return e; };
  const esc = s => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const box = (parent, x, y, w, h, cls) => { const e = el('div', 'abs ' + (cls || ''), parent);
    Object.assign(e.style, { left: x + 'px', top: y + 'px', width: w + 'px', height: h + 'px' }); return e; };
  const overflow = [];

  /* Shrink text until it fits its box. */
  function fit(e, max, min, label) {
    e.classList.add('fit');
    let size = max;
    e.style.fontSize = size + 'px';
    while (size > min && (e.scrollHeight > e.clientHeight + 2 || e.scrollWidth > e.clientWidth + 2)) {
      size -= 2; e.style.fontSize = size + 'px';
    }
    if (e.scrollHeight > e.clientHeight + 2 || e.scrollWidth > e.clientWidth + 2)
      overflow.push((label || 'text') + ': "' + e.textContent.slice(0, 60) + '"');
    return size;
  }
  function words(e, text) {   // wrap each word so it can rise out of a mask
    e.innerHTML = String(text).split(/\s+/).filter(Boolean).map(w => '<span class="w"><span>' + esc(w) + '</span></span>').join(' ');
    return e.querySelectorAll('.w > span');
  }

  /* ---------------- background ---------------- */
  const bg = el('div', '', root); bg.id = 'bg';
  const grid = el('div', '', root); grid.id = 'grid';
  const water = el('div', '', root); water.id = 'water';
  const blobs = [0, 1, 2].map(i => { const b = el('div', 'blob', root);
    gsap.set(b, { x: [-200, 1100, 500][i], y: [-300, 300, 600][i], scale: [1, .8, .6][i] }); return b; });
  const dots = []; for (let i = 0; i < 26; i++) { const d = el('div', 'dot', root); gsap.set(d, { x: rnd() * 1920, y: 1100, scale: .5 + rnd() * 1.4, opacity: .2 + rnd() * .5 }); dots.push(d); }
  const vig = el('div', '', root); vig.id = 'vignette';
  const grain = el('canvas', '', root); grain.id = 'grain'; grain.width = 480; grain.height = 270;
  (() => { const g = grain.getContext('2d'), im = g.createImageData(480, 270);
    for (let i = 0; i < im.data.length; i += 4) { const v = rnd() * 255; im.data[i] = im.data[i + 1] = im.data[i + 2] = v; im.data[i + 3] = 255; }
    g.putImageData(im, 0, 0); grain.style.width = '1920px'; grain.style.height = '1080px'; })();

  const T = D.total;
  blobs.forEach((b, i) => {
    const dur = 11 + i * 4, reps = Math.ceil(T / dur) + 1;
    tl.to(b, { x: '+=' + [700, -800, 500][i], y: '+=' + [300, -200, -350][i], scale: '+=.3', duration: dur, ease: 'sine.inOut', repeat: reps, yoyo: true }, 0);
  });
  tl.to(grid, { backgroundPositionY: '+=' + Math.round(T * 40) + 'px', duration: T, ease: 'none' }, 0);
  const dotMotion = dots.map(() => ({ dur: 9 + rnd() * 10, phase: rnd(), x: rnd() * 1920 }));
  const clock = { t: 0 };
  tl.fromTo(clock, { t: 0 }, { t: T, duration: T, ease: 'none', onUpdate: () => {
    dots.forEach((d, i) => { const m = dotMotion[i], p = (clock.t / m.dur + m.phase) % 1;
      gsap.set(d, { y: 1100 - p * 1160, x: m.x + Math.sin(p * 6.28) * 60 }); });
  } }, 0);
  tl.fromTo(water, { x: 0 }, { x: -1400, duration: T, ease: 'none' }, 0);

  /* ---------------- HUD ---------------- */
  const brand = el('div', '', root); brand.id = 'brand';
  el('div', 'logo', brand, '<i></i>' + esc(D.series.toUpperCase()));
  const tagBox = el('div', '', brand); tagBox.style.position = 'relative'; tagBox.style.height = '52px';
  const tags = {}, waters = {};
  [null].concat(Object.keys(D.themes).filter(k => k !== '_default')).forEach(sh => {
    const k = sh || '';
    if (sh) { const t = el('div', '', tagBox, esc(sh)); t.id = ''; t.className = 'showtag'; Object.assign(t.style, { position: 'absolute', left: 0, top: 0, whiteSpace: 'nowrap', opacity: 0 }); tags[k] = t; }
    const w = el('div', '', water, esc(((sh || D.series) + ' · ').repeat(4))); Object.assign(w.style, { position: 'absolute', left: 0, top: 0, opacity: 0 }); waters[k] = w;
  });
  let curShow = '';
  const date = el('div', '', root, esc(D.date)); date.id = 'date';
  const prog = el('div', '', root); prog.id = 'progress';
  const fill = el('div', 'fill', prog);
  (D.ticks || []).forEach(f => { const k = el('div', 'tick', prog); k.style.left = (f * 100) + '%'; });
  tl.fromTo(fill, { scaleX: 0 }, { scaleX: 1, duration: T, ease: 'none' }, 0);
  gsap.set([brand, date, prog], { opacity: 0 });

  function applyTheme(show, at, dur) {
    const [c0, c1, acc] = THEME(show);
    tl.to(document.documentElement, { '--c0': c0, '--c1': c1, '--acc': acc, duration: dur, ease: 'power2.inOut' }, at);
    const k = show || '';
    if (tags[curShow]) tl.set(tags[curShow], { opacity: 0 }, at);
    if (waters[curShow] && curShow !== k) tl.set(waters[curShow], { opacity: 0 }, at);
    if (tags[k]) tl.set(tags[k], { opacity: 1 }, at);
    if (waters[k]) tl.set(waters[k], { opacity: 1 }, at);
    curShow = k;
  }

  /* ---------------- captions ---------------- */
  // Captions are drawn from the clock (binary search), not thousands of timeline tweens: much faster seeks.
  const capLayer = el('div', '', root);
  Object.assign(capLayer.style, { position: 'absolute', left: 0, top: 0, width: '1920px', height: '1080px', zIndex: 50 });
  const caps = D.captions.map(g => {
    const c = el('div', 'cap', capLayer), b = el('span', 'box', c);
    b.innerHTML = g.w.map(w => '<b>' + esc(w[0]) + '</b>').join(' ');
    let size = 46; b.style.fontSize = size + 'px';
    while (b.offsetWidth > 1600 && size > 30) { size -= 2; b.style.fontSize = size + 'px'; }
    c.style.display = 'none';
    return { g, c, b, spans: b.querySelectorAll('b'), on: -1 };
  });
  let capShown = null;
  function drawCaptions(t) {
    let lo = 0, hi = caps.length - 1, k = -1;
    while (lo <= hi) { const m = (lo + hi) >> 1; if (caps[m].g.s <= t) { k = m; lo = m + 1; } else hi = m - 1; }
    const cur = k >= 0 && t < caps[k].g.e ? caps[k] : null;
    if (capShown !== cur) { if (capShown) capShown.c.style.display = 'none'; if (cur) cur.c.style.display = 'flex'; capShown = cur; }
    if (!cur) return;
    const p = Math.min(1, (t - cur.g.s) / .16), e = 1 - Math.pow(1 - p, 2);
    cur.b.style.transform = 'translateY(' + (14 * (1 - e)).toFixed(1) + 'px) scale(' + (.97 + .03 * e).toFixed(3) + ')';
    let on = -1; cur.g.w.forEach((w, i) => { if (w[1] <= t) on = i; });
    if (on !== cur.on) { cur.spans.forEach((s, i) => { s.style.color = i === on ? '#ffd23f' : '#ffffff'; }); cur.on = on; }
  }

  /* ---------------- scene helpers ---------------- */
  const ENTER = ['up', 'left', 'zoom', 'right', 'clip', 'flip'];
  function enter(tgt, kind, at) {
    const v = { up: { y: 120, opacity: 0 }, left: { x: -260, opacity: 0 }, right: { x: 260, opacity: 0 },
      zoom: { scale: .82, opacity: 0 }, clip: { clipPath: 'inset(0 100% 0 0)', opacity: 1 }, flip: { rotationX: -70, opacity: 0, transformPerspective: 1400, transformOrigin: '50% 100%' } }[kind];
    const to = { x: 0, y: 0, scale: 1, opacity: 1, rotationX: 0, clipPath: 'inset(0 0% 0 0)', duration: .6, ease: 'power3.out' };
    tl.fromTo(tgt, v, to, at);
  }
  function scene(item) {
    const s = el('div', 'scene', root); gsap.set(s, { opacity: 0 });
    tl.set(s, { opacity: 1 }, item.start);
    tl.to(s, { opacity: 0, duration: .25, ease: 'power1.in' }, item.end - .25);
    tl.set(s, { display: 'none' }, item.end + .01);
    return s;
  }
  function drift(tgt, a, b) { tl.fromTo(tgt, { scale: 1 }, { scale: 1.035, duration: Math.max(.5, b - a), ease: 'none' }, a); }
  const at = (item, frac) => item.start + .25 + (item.end - item.start - .6) * frac;

  /* ---------------- visuals ---------------- */
  const V = {};
  V.headline = (item, st, v) => {
    const k = el('div', 'kicker abs', st, esc(v.kicker || 'NEWS')); gsap.set(k, { left: 0, top: 30 });
    el('div', 'counter', st, 'STORY ' + item.story_no + ' / ' + item.story_total);
    const h = box(st, 0, 130, 1600, 420, 'big'); h.style.display = 'flex'; h.style.alignItems = 'center';
    const inner = el('div', '', h); inner.style.width = '100%';
    const ws = words(inner, v.text);
    fit(h, 150, 64, 'headline');
    const bar = box(st, 0, 580, 420, 12, 'bar');
    tl.fromTo(k, { scale: 0, rotation: -8 }, { scale: 1, rotation: 0, duration: .45, ease: 'back.out(2.5)' }, item.start + .1);
    tl.fromTo(ws, { yPercent: 110 }, { yPercent: 0, duration: .55, ease: 'power4.out', stagger: .06 }, item.start + .25);
    tl.fromTo(bar, { scaleX: 0 }, { scaleX: 1, duration: .8, ease: 'power3.inOut' }, item.start + .5);
  };
  V.points = (item, st, v) => {
    const t = box(st, 0, 0, 1600, 100, 'big'); t.textContent = v.title; fit(t, 84, 44, 'points title');
    tl.fromTo(t, { x: -80, opacity: 0 }, { x: 0, opacity: 1, duration: .5, ease: 'power3.out' }, item.start + .05);
    v.items.forEach((txt, i) => {
      const c = box(st, 0, 140 + i * 175, 1600, 150, 'card pt');
      el('div', 'num', c, String(i + 1));
      const tx = el('div', 'txt', c, esc(txt)); fit(tx, 52, 30, 'point');
      tl.fromTo(c, { x: 1700, rotation: 2 }, { x: 0, rotation: 0, duration: .6, ease: 'power3.out' }, at(item, i / v.items.length * .7));
    });
  };
  V.name = (item, st, v) => {
    const av = box(st, 40, 110, 340, 340, 'avatar');
    av.innerHTML = '<svg width="190" height="190" viewBox="0 0 24 24" fill="rgba(255,255,255,.75)"><circle cx="12" cy="8" r="4.2"/><path d="M3.5 21c.8-4.6 4.2-7 8.5-7s7.7 2.4 8.5 7z"/></svg>';
    const ring = box(st, 0, 70, 420, 420, 'ring');
    const r = el('div', 'role abs ' + (v.role === 'ACTOR' ? 'ACTOR' : 'CHARACTER'), st, v.role === 'ACTOR' ? 'THE ACTOR' : 'THE CHARACTER'); gsap.set(r, { left: 500, top: 100 });
    const n = box(st, 500, 170, 1100, 190, 'big'); n.textContent = v.name; fit(n, 170, 70, 'name');
    const l = box(st, 500, 380, 1100, 150); l.style.fontWeight = 700; l.style.lineHeight = 1.2; l.textContent = v.line; fit(l, 52, 30, 'name line');
    tl.fromTo(av, { scale: 0 }, { scale: 1, duration: .6, ease: 'back.out(1.8)' }, item.start + .05);
    tl.fromTo(ring, { scale: .6, opacity: 0 }, { scale: 1, opacity: .7, duration: .6 }, item.start + .15);
    tl.to(ring, { rotation: 120, duration: item.end - item.start, ease: 'none' }, item.start);
    tl.fromTo(r, { x: -40, opacity: 0 }, { x: 0, opacity: 1, duration: .4 }, item.start + .25);
    tl.fromTo(n, { clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0% 0 0)', duration: .7, ease: 'power3.inOut' }, item.start + .35);
    tl.fromTo(l, { y: 30, opacity: 0 }, { y: 0, opacity: 1, duration: .5 }, item.start + .8);
  };
  V.stat = (item, st, v) => {
    const burst = box(st, 800 - 300, 20, 600, 600); burst.style.borderRadius = '50%';
    burst.style.background = 'radial-gradient(circle, rgba(255,255,255,.16) 0%, transparent 70%)';
    const val = box(st, 100, 60, 1400, 380, 'big'); val.style.textAlign = 'center'; val.style.color = 'var(--y)';
    val.style.display = 'flex'; val.style.alignItems = 'center'; val.style.justifyContent = 'center';
    val.textContent = v.value; fit(val, 330, 120, 'stat value');
    const lab = box(st, 150, 470, 1300, 150); lab.style.textAlign = 'center'; lab.style.fontWeight = 800; lab.style.lineHeight = 1.15;
    lab.textContent = v.label; fit(lab, 64, 34, 'stat label');
    const m = String(v.value).match(/^(\D*)(\d{1,6})(.*)$/);
    if (m) { const o = { n: 0 }, target = parseInt(m[2], 10);
      tl.fromTo(o, { n: 0 }, { n: target, duration: .9, ease: 'power2.out', onUpdate: () => { val.textContent = m[1] + Math.round(o.n) + m[3]; } }, item.start + .15); }
    tl.fromTo(val, { scale: .3, opacity: 0 }, { scale: 1, opacity: 1, duration: .6, ease: 'back.out(2)' }, item.start + .1);
    tl.fromTo(burst, { scale: 0 }, { scale: 1.4, duration: 1.2, ease: 'power2.out' }, item.start + .1);
    tl.fromTo(lab, { y: 40, opacity: 0 }, { y: 0, opacity: 1, duration: .5 }, item.start + .55);
  };
  V.versus = (item, st, v) => {
    const t = box(st, 0, 0, 1600, 100, 'big'); t.style.textAlign = 'center'; t.textContent = v.title; fit(t, 80, 44, 'versus title');
    const L = box(st, 0, 200, 690, 380, 'side card'), R = box(st, 910, 200, 690, 380, 'side glass');
    const lt = el('div', 't', L, esc(v.left)), rt = el('div', 't', R, esc(v.right));
    fit(lt, 84, 40, 'versus left'); fit(rt, 84, 40, 'versus right');
    const vs = box(st, 715, 305, 170, 170, 'vs'); vs.textContent = 'VS';
    tl.fromTo(t, { y: -40, opacity: 0 }, { y: 0, opacity: 1, duration: .45 }, item.start + .05);
    tl.fromTo(L, { x: -900 }, { x: 0, duration: .6, ease: 'power3.out' }, item.start + .2);
    tl.fromTo(R, { x: 900 }, { x: 0, duration: .6, ease: 'power3.out' }, at(item, .3));
    tl.fromTo(vs, { scale: 0, rotation: -180 }, { scale: 1, rotation: 0, duration: .6, ease: 'back.out(2)' }, at(item, .3) + .35);
  };
  V.timeline = (item, st, v) => {
    const n = v.steps.length, gap = 1600 / n;
    const line = box(st, gap / 2, 300, 1600 - gap, 8, 'bar'); line.style.background = 'rgba(255,255,255,.35)';
    tl.fromTo(line, { scaleX: 0 }, { scaleX: 1, duration: (item.end - item.start) * .6, ease: 'none' }, item.start + .2);
    v.steps.forEach((s, i) => {
      const x = gap / 2 + i * gap;
      const node = box(st, x - 28, 276, 56, 56, 'node');
      const lab = box(st, x - Math.min(180, gap / 2 - 10), i % 2 ? 360 : 60, Math.min(360, gap - 20), 190, 'step');
      if (!(i % 2)) lab.style.alignItems = 'flex-end';
      lab.textContent = s; fit(lab, 44, 26, 'timeline step');
      const a = item.start + .2 + (item.end - item.start) * .6 * (i / Math.max(1, n - 1));
      tl.fromTo(node, { scale: 0 }, { scale: 1, duration: .4, ease: 'back.out(3)' }, a);
      tl.fromTo(lab, { y: i % 2 ? 30 : -30, opacity: 0 }, { y: 0, opacity: 1, duration: .45 }, a + .1);
    });
  };
  V.quote = (item, st, v) => {
    const q = box(st, 0, 20, 150, 130);
    q.innerHTML = '<svg width="150" height="130" viewBox="0 0 150 130"><path fill="currentColor" d="M0 130V72C0 30 22 6 62 0l6 18C46 26 36 42 35 62h30v68zm82 0V72c0-42 22-66 62-72l6 18c-22 8-32 24-33 44h30v68z"/></svg>';
    q.style.color = 'var(--acc)';
    const t = box(st, 180, 60, 1400, 400); t.style.fontWeight = 800; t.style.lineHeight = 1.2; t.style.display = 'flex'; t.style.alignItems = 'center';
    const inner = el('div', '', t); inner.style.width = '100%';
    const ws = words(inner, v.text); fit(t, 76, 36, 'quote');
    const by = box(st, 180, 500, 1400, 70); by.style.fontWeight = 700; by.style.color = 'var(--acc)'; by.textContent = '— ' + v.by; fit(by, 44, 26, 'quote by');
    tl.fromTo(q, { scale: 0, rotation: -30 }, { scale: 1, rotation: 0, duration: .5, ease: 'back.out(2)' }, item.start + .05);
    tl.fromTo(ws, { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: .3, stagger: Math.min(.12, (item.end - item.start) * .5 / ws.length) }, item.start + .2);
    tl.fromTo(by, { x: -40, opacity: 0 }, { x: 0, opacity: 1, duration: .5 }, at(item, .6));
  };

  /* ---------------- items ---------------- */
  let sceneNo = 0, hudShown = false;
  function showHud(t) { if (hudShown) return; hudShown = true; tl.to([brand, date, prog], { opacity: 1, duration: .6 }, t); }

  function intro(item) {
    const s = scene(item);
    applyTheme(null, 0, .01);
    const logo = el('div', 'logo-big', s); logo.innerHTML = D.series.split('').map(c => '<span>' + (c === ' ' ? '&nbsp;' : esc(c)) + '</span>').join('');
    const sub = el('div', 'abs', s, esc(D.date.toUpperCase())); Object.assign(sub.style, { left: 0, right: 0, top: '570px', textAlign: 'center', fontWeight: 800, fontSize: '44px', letterSpacing: '12px' });
    const ln = box(s, 660, 545, 600, 10, 'bar');
    const L = item.logo_end;
    tl.fromTo(logo.children, { y: -300, opacity: 0, rotation: () => rnd() * 40 - 20 }, { y: 0, opacity: 1, rotation: 0, duration: .6, ease: 'back.out(1.6)', stagger: .04 }, .1);
    tl.fromTo(ln, { scaleX: 0 }, { scaleX: 1, duration: .6, ease: 'power3.inOut' }, .9);
    tl.fromTo(sub, { opacity: 0, letterSpacing: '40px' }, { opacity: 1, letterSpacing: '12px', duration: .8 }, 1.1);
    tl.to([logo, sub, ln], { y: -520, scale: .5, opacity: 0, duration: .6, ease: 'power3.in' }, L - .5);
    showHud(L - .2);
    // title + shows covered + teasers
    const st = box(s, 160, 150, 1600, 700);
    const title = box(st, 0, 0, 1600, 190, 'big'); title.textContent = item.title; fit(title, 120, 60, 'intro title');
    const chips = box(st, 0, 210, 1600, 90); chips.style.whiteSpace = 'nowrap';
    const cs = item.shows.map(sh => { const c = el('span', 'chip', chips, esc(sh)); c.style.background = THEME(sh)[2]; return c; });
    tl.fromTo(title, { clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0% 0 0)', duration: .7, ease: 'power3.inOut' }, L);
    tl.fromTo(cs, { y: 40, opacity: 0 }, { y: 0, opacity: 1, duration: .4, stagger: .12, ease: 'back.out(2)' }, L + .5);
    item.teases.forEach((t, i) => {
      const r = box(st, 0, 340 + i * 118, 1600, 104, 'glass tease');
      el('div', 'n', r, String(i + 1));
      const tx = el('div', 't', r, esc(t)); fit(tx, 44, 28, 'tease');
      tl.fromTo(r, { x: 1700 }, { x: 0, duration: .55, ease: 'power3.out' }, L + 1 + (item.end - L - 2) * (i / item.teases.length));
    });
  }

  function chapter(item) {
    const s = scene(item);
    const [c0, c1, acc] = THEME(item.show);
    s.style.setProperty('--sacc', acc);
    const g = el('div', 'sting', s);
    const p3 = el('div', 'panel p3', g), p2 = el('div', 'panel p2', g), p1 = el('div', 'panel p1', g);
    const nx = el('div', 'next', g, 'NEXT UP');
    const nm = el('div', 'name', g); nm.innerHTML = item.show.split('').map(c => '<span>' + (c === ' ' ? '&nbsp;' : esc(c)) + '</span>').join('');
    let size = 230; nm.style.fontSize = size + 'px'; while (nm.scrollWidth > 1800 && size > 100) { size -= 6; nm.style.fontSize = size + 'px'; }
    const a = item.start, d = item.end - item.start;
    tl.fromTo(p3, { xPercent: -110 }, { xPercent: 0, duration: .45, ease: 'power3.inOut' }, a);
    tl.fromTo(p2, { xPercent: -110 }, { xPercent: 0, duration: .45, ease: 'power3.inOut' }, a + .08);
    tl.fromTo(p1, { xPercent: -110 }, { xPercent: 0, duration: .45, ease: 'power3.inOut' }, a + .16);
    const stripe = box(g, 0, 700, 1920, 14); stripe.style.background = 'var(--ink)';
    tl.fromTo(stripe, { scaleX: 0, transformOrigin: '0 50%' }, { scaleX: 1, duration: .6, ease: 'power3.out' }, a + .55);
    tl.to(stripe, { opacity: 0, duration: .2 }, a + d - .5);
    tl.fromTo(nx, { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: .4 }, a + .45);
    tl.fromTo(nm.children, { yPercent: 120, opacity: 0 }, { yPercent: 0, opacity: 1, duration: .5, ease: 'back.out(1.7)', stagger: .035 }, a + .45);
    tl.to(nm, { scale: 1.06, duration: d, ease: 'none' }, a + .45);
    applyTheme(item.show, a + .5, .3);
    tl.to([p3, p2, p1], { xPercent: 110, duration: .45, ease: 'power3.inOut', stagger: .07 }, a + d - .55);
    tl.to([nm, nx], { opacity: 0, duration: .25 }, a + d - .5);
  }

  function sceneItem(item) {
    const s = scene(item);
    const st = box(s, 160, 160, 1600, 660, 'stage');
    const inner = box(st, 0, 0, 1600, 660);
    V[item.visual.type](item, inner, item.visual);
    enter(inner, ENTER[sceneNo++ % ENTER.length], item.start);
    drift(st, item.start, item.end);
    if (item.sources && item.sources.length) el('div', 'src', s, 'Source: ' + esc(item.sources.join(', ')));
  }

  function outro(item) {
    const s = scene(item);
    const st = box(s, 160, 150, 1600, 700);
    const q = box(st, 0, 0, 1600, 220, 'big'); q.style.textAlign = 'center'; q.style.display = 'flex'; q.style.alignItems = 'center'; q.style.justifyContent = 'center';
    q.textContent = item.question; fit(q, 110, 50, 'outro question');
    const cols = ['var(--acc)', 'var(--y)'];
    const ps = item.poll.map((p, i) => { const c = box(st, i ? 860 : 20, 270, 720, 200, 'poll'); c.style.background = cols[i];
      el('div', 'l', c, i ? 'B' : 'A'); const t = el('div', 't', c, esc(p)); fit(t, 72, 34, 'poll'); return c; });
    const cm = box(st, 0, 510, 1600, 70); Object.assign(cm.style, { textAlign: 'center', fontWeight: 800, fontSize: '44px', letterSpacing: '4px' });
    cm.innerHTML = 'VOTE IN THE COMMENTS &#8595;';
    tl.fromTo(q, { scale: .7, opacity: 0 }, { scale: 1, opacity: 1, duration: .6, ease: 'back.out(1.6)' }, item.start + .1);
    tl.fromTo(ps[0], { x: -900 }, { x: 0, duration: .6, ease: 'power3.out' }, item.start + .5);
    tl.fromTo(ps[1], { x: 900 }, { x: 0, duration: .6, ease: 'power3.out' }, item.start + .65);
    tl.fromTo(cm, { opacity: 0 }, { opacity: 1, duration: .4, yoyo: true, repeat: 5 }, item.start + 1.2);
    // subscribe end card
    const a = item.sub_at;
    tl.to(st, { y: -120, opacity: 0, duration: .5, ease: 'power3.in' }, a - .5);
    const end = box(s, 0, 0, 1920, 1080);
    const subb = el('div', 'sub abs', end, '<svg width="56" height="56" viewBox="0 0 24 24" fill="#fff"><path d="M10 15l5.2-3L10 9v6zm11.6-7.8c.4 1.5.4 4.8.4 4.8s0 3.3-.4 4.8c-.2.8-.9 1.5-1.7 1.7C18.4 19 12 19 12 19s-6.4 0-7.9-.4c-.8-.2-1.5-.9-1.7-1.7C2 15.3 2 12 2 12s0-3.3.4-4.8c.2-.8.9-1.5 1.7-1.7C5.6 5 12 5 12 5s6.4 0 7.9.4c.8.2 1.5.9 1.7 1.8z"/></svg><span>SUBSCRIBE</span>');
    gsap.set(subb, { left: 960, top: 400, xPercent: -50 });
    const nxt = box(end, 0, 600, 1920, 80); Object.assign(nxt.style, { textAlign: 'center', fontWeight: 800, fontSize: '50px', letterSpacing: '6px' });
    nxt.textContent = 'NEXT CATCH-UP IN 2 DAYS';
    const cur = el('div', 'abs', end, '<svg class="cursor" viewBox="0 0 24 24" fill="#fff" stroke="#000" stroke-width="1.2"><path d="M4 2l16 10-7 1.5L16.5 21l-3 1.3-3.4-7.5L4 19z"/></svg>');
    gsap.set(cur, { left: 0, top: 0 });
    gsap.set(end, { opacity: 0 });
    tl.to(end, { opacity: 1, duration: .3 }, a);
    tl.fromTo(subb, { scale: 0 }, { scale: 1, duration: .6, ease: 'back.out(2)' }, a + .1);
    tl.fromTo(cur, { x: 1500, y: 900 }, { x: 1080, y: 450, duration: .9, ease: 'power2.inOut' }, a + .6);
    tl.to(cur, { scale: .8, duration: .1, yoyo: true, repeat: 1 }, a + 1.5);
    tl.to(subb, { scale: .93, duration: .1, yoyo: true, repeat: 1 }, a + 1.5);
    const sp = subb.querySelector('span'); sp.innerHTML = '<i style="font-style:normal">SUBSCRIBE</i><i style="font-style:normal;display:none">SUBSCRIBED</i>';
    tl.set(subb, { backgroundColor: '#3a3f55' }, a + 1.6);
    tl.set(sp.children[0], { display: 'none' }, a + 1.6);
    tl.set(sp.children[1], { display: 'inline' }, a + 1.6);
    tl.fromTo(nxt, { y: 40, opacity: 0 }, { y: 0, opacity: 1, duration: .5 }, a + 1.9);
  }

  D.items.forEach(it => ({ intro, chapter, scene: sceneItem, outro })[it.kind](it));
  tl.set({}, {}, T);   // timeline length = video length

  /* ---------------- thumbnail ---------------- */
  function thumbnail() {
    const th = D.thumb, [c0, c1, acc] = THEME(th.show);
    root.style.display = 'none';
    document.body.style.width = '1280px'; document.body.style.height = '720px';
    const t = el('div', '', document.body); t.id = 'thumb'; t.style.display = 'block';
    const b = el('div', 'tbg', t); b.style.background = 'radial-gradient(110% 100% at 25% 30%, ' + c0 + ' 0%, ' + c1 + ' 75%)';
    const sh = el('div', 'tshow', t); sh.style.background = acc;
    el('div', 'tbig', t, '!');
    const nm = el('div', 'tshowname', t, esc(th.show)); fit(nm, 96, 48, 'thumb show');
    el('div', 'tbadge', t, esc(D.series.toUpperCase()));
    const tx = el('div', 'ttext', t); const inner = el('div', '', tx, esc(th.text)); inner.style.width = '100%';
    fit(tx, 150, 60, 'thumb text');
    el('div', 'tsub', t, esc(th.sub || D.date));
  }

  window.TOTAL = T;
  window.seek = t => { tl.seek(t, false); drawCaptions(t); };
  window.OVERFLOW = overflow;
  window.thumbnail = () => { thumbnail(); return overflow; };
  window.READY = true;
}
Promise.all([document.fonts.load('100px Anton'), document.fonts.load('800 40px Inter'), document.fonts.load('600 40px Inter')]).then(build);
