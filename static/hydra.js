const still = matchMedia('(prefers-reduced-motion: reduce)').matches;

// Latar: aliran heksa jatuh dan perintah pelacakan yang mengetik sendiri. 12 bingkai per detik supaya ringan.
(function cyber() {
  const LINES = ['$ dig +short NS target.id', '$ curl -sSI https://target.id', 'HTTP/2 200  server: cloudflare', 'GET /deposit HTTP/2',
    'sha256(favicon.ico) = 9f2c41e07ab3...', 'TLS SAN: *.target.id', '$ whois target.id | grep Registrar', 'A 203.0.113.24  ttl 300',
    "match = seed.assets & site.assets", 'if tracker in seed.features:', '    cluster.add(host)', 'crt.sh?q=target.id  200 OK',
    '301 -> https://mirror.target.id/', 'phash distance: 3', 'asn = lookup("203.0.113.24")', 'gtag("config", "G-XXXXXXX")'];
  const HEX = '0123456789abcdef', pick = s => s[Math.random() * s.length | 0];
  const canvas = document.createElement('canvas'), ctx = canvas.getContext('2d');
  canvas.className = 'cyber';
  canvas.setAttribute('aria-hidden', 'true');
  document.body.prepend(canvas);
  let w, h, streams, typed, last = 0;

  // Baris perintah hanya mengetik di ruang kosong, tidak di belakang teks atau kotak.
  function place() {
    const boxes = [...document.querySelectorAll('h1,h2,main p,label,.top,.entry,.meta,.stats,.progress,.map,.panel,.hunt,.past,.site,.filter,.logs,.graph,.empty,summary')].map(e => e.getBoundingClientRect());
    const text = pick(LINES), len = text.length * 7.3 + 10, t = -Math.random() * 40;
    for (let i = 0; i < 12; i++) {
      const x = Math.random() * Math.max(8, w - len), y = 90 + Math.random() * (h - 110);
      if (!boxes.some(b => x < b.right + 8 && x + len > b.left - 8 && y - 14 < b.bottom + 4 && y + 5 > b.top - 4)) return {text, x, y, t};
    }
    return {text: '', x: 0, y: -50, t};  // penuh: coba lagi nanti
  }

  function size() {
    if (w === innerWidth && Math.abs(h - innerHeight) < 120) return;  // bilah alamat ponsel muncul/hilang: abaikan
    w = canvas.width = innerWidth;
    h = canvas.height = innerHeight;
    streams = Array.from({length: Math.ceil(w / 58)}, (_, i) => ({x: i * 58 + 12, y: Math.random() * h * 1.4, v: 3 + Math.random() * 6,
      chars: Array.from({length: 8 + Math.random() * 10 | 0}, () => pick(HEX) + pick(HEX))}));
    typed = Array.from({length: w < 700 ? 3 : 7}, place);
    for (const l of typed) l.t = Math.random() * 60;
    draw();
  }

  function step() {
    for (const s of streams) {
      s.y += s.v;
      s.chars[Math.random() * s.chars.length | 0] = pick(HEX) + pick(HEX);
      if (s.y - s.chars.length * 18 > h) s.y = -Math.random() * 200;
    }
    typed.forEach((l, i) => { if (++l.t > l.text.length + 60) typed[i] = place(); });
  }

  function draw() {
    ctx.clearRect(0, 0, w, h);
    ctx.font = '13px ui-monospace, Consolas, monospace';
    for (const s of streams) s.chars.forEach((c, i) => {
      ctx.globalAlpha = (i ? .15 : .42) * (1 - i / s.chars.length);
      ctx.fillStyle = i ? '#3ecf94' : '#8df0c1';
      ctx.fillText(c, s.x, s.y - i * 18);
    });
    ctx.fillStyle = '#8df0c1';
    for (const l of typed) {
      if (l.t < 0) continue;
      const over = l.t - l.text.length;  // selesai mengetik: diam sebentar lalu memudar
      ctx.globalAlpha = .34 * Math.min(1, Math.max(0, (60 - over) / 20));
      ctx.fillText(l.text.slice(0, l.t) + (over < 0 || l.t % 10 < 5 ? '\u2588' : ''), l.x, l.y);
    }
  }

  size();
  addEventListener('resize', size);
  if (!still) requestAnimationFrame(function loop(now) {
    if (now - last > 80) { last = now; step(); draw(); }
    requestAnimationFrame(loop);
  });
})();

// Naga: rahang membuka bergiliran, partikel api keluar dari titik .mouth tiap kepala.
function sprite(color) {
  const c = document.createElement('canvas');
  c.width = c.height = 64;
  const x = c.getContext('2d'), g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
  g.addColorStop(0, `rgba(${color},1)`);
  g.addColorStop(.35, `rgba(${color},.5)`);
  g.addColorStop(1, `rgba(${color},0)`);
  x.fillStyle = g;
  x.fillRect(0, 0, 64, 64);
  return c;
}
const HEAT = ['255,240,190', '255,190,70', '255,120,25', '220,50,15', '110,20,10'].map(sprite);

function dragon(el) {
  const canvas = el.querySelector('canvas'), ctx = canvas.getContext('2d');
  const heads = [...el.querySelectorAll('.head')].map(h => ({jaw: h.querySelector('.jaw'), mouth: h.querySelector('.mouth')}));
  const period = 4.2, burst = 2.3;
  let parts = [], last = 0, seen = true, box, clock = 0, sway = [];

  function size() {
    box = canvas.getBoundingClientRect();
    canvas.width = box.width;  // api memang kabur, resolusi 1x cukup
    canvas.height = box.height;
    draw();  // mengubah ukuran menghapus isi kanvas
  }

  function step(dt) {
    clock += dt;
    for (const a of sway) a.currentTime += dt * 1000;
    let fresh = false;
    heads.forEach((h, i) => {
      const p = (clock + 1 + i * period / 3) % period;
      const want = !el.classList.contains('asleep') && p < burst ? Math.min(1, p / .3, (burst - p) / .3) : 0;
      const open = h.open = Math.max(want, (h.open || 0) - dt * 3);
      if (open !== h.drawn) h.jaw.setAttribute('transform', `rotate(${4 + open * 27} 0 4)`);
      h.drawn = open;
      if (want < .6) return;
      if (!fresh) { box = canvas.getBoundingClientRect(); fresh = true; }
      const m = h.mouth.getScreenCTM(), k = Math.hypot(m.a, m.b);
      const ox = m.e - box.left, oy = m.f - box.top;
      for (let n = Math.round(dt * 190 + Math.random()); n > 0; n--) {
        const a = Math.atan2(m.b, m.a) + (Math.random() - .5) * .5, v = k * (210 + Math.random() * 190);
        const ember = Math.random() < .07;
        parts.push({x: ox, y: oy, vx: Math.cos(a) * v, vy: Math.sin(a) * v, t: 0, k, ember,
          life: ember ? 1.3 : .5 + Math.random() * .4, r: k * (ember ? 2.5 : 10 + Math.random() * 11)});
      }
    });
    for (const q of parts) {
      q.t += dt;
      q.vy -= q.k * 190 * dt;
      q.vx *= 1 - .9 * dt;
      q.x += q.vx * dt;
      q.y += q.vy * dt;
    }
    parts = parts.filter(q => q.t < q.life);
  }

  function draw() {
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.globalCompositeOperation = 'lighter';
    for (const q of parts) {
      const a = q.t / q.life, r = q.ember ? q.r * (1 - a * .6) : q.r * (.55 + a * 2.1);
      ctx.globalAlpha = (1 - a) * (q.ember ? 1 : .55);
      ctx.drawImage(HEAT[q.ember ? 1 : Math.min(4, a * 5.2 | 0)], q.x - r, q.y - r, r * 2, r * 2);
    }
  }

  size();
  new ResizeObserver(size).observe(canvas);
  if (still) {  // tanpa gerak: satu bingkai api yang diam
    for (let i = 0; i < 50; i++) step(1 / 60);
    return draw();
  }
  new IntersectionObserver(e => { seen = e[0].isIntersecting; }).observe(el);
  // Goyangan SVG ikut digerakkan dari sini: seluruh naga digambar ulang 20x per detik, bukan 60x.
  sway = el.querySelector('svg').getAnimations({subtree: true}).filter(a => a instanceof CSSAnimation);
  sway.forEach(a => a.pause());
  requestAnimationFrame(function loop(now) {
    if (!el.isConnected) return;
    if (now - last < 45) return requestAnimationFrame(loop);
    if (seen) {
      step(Math.min(.05, (now - last) / 1000 || 0));
      draw();
    }
    last = now;
    requestAnimationFrame(loop);
  });
}
document.querySelectorAll('.dragon').forEach(dragon);

// Graf koneksi: simpul mengisi lingkaran secara merata (pola biji bunga matahari), cahaya berjalan di sepanjang garis.
function graph(el) {
  const canvas = el.querySelector('canvas'), ctx = canvas.getContext('2d');
  const COLOR = {seed: '#8df0c1', Kuat: '#3ecf94', Sedang: '#ffc55c'};
  // Pola tetap, sengaja tidak mengikuti riwayat pemeriksaan.
  const nodes = Array.from({length: 26}, (_, i) => ({level: i < 3 ? 'seed' : i % 4 ? 'Kuat' : 'Sedang'}));
  const links = nodes.map((_, i) => [i, i < 3 ? (i + 1) % 3 : i % 3]).concat(nodes.slice(6).map((_, i) => [i + 3, i + 6]));
  nodes.forEach((n, i) => {
    const far = Math.sqrt(i / Math.max(1, nodes.length - 1));  // 0 = pusat, 1 = tepi lingkaran
    n.hx = Math.cos(i * 2.39996) * far;
    n.hy = Math.sin(i * 2.39996) * far;
    n.x = n.y = 0;
    n.r = n.level === 'seed' ? 11 : 5;
    n.near = new Set([i]);
  });
  links.forEach(([a, b]) => { nodes[a].near.add(b); nodes[b].near.add(a); });
  let w, h, dpr, last = 0, time = 0, seen = true, hover = -1, pulses = [];

  function size() {
    dpr = Math.min(devicePixelRatio || 1, 2);
    w = canvas.clientWidth;
    h = canvas.clientHeight;
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    draw();  // mengubah ukuran menghapus isi kanvas
  }

  function step(dt) {
    time += dt;
    const R = Math.min(w, h) / 2 - 34, ease = 1 - Math.exp(-dt * 2.5);  // sisa tepi: ruang ayunan
    nodes.forEach((n, i) => {
      if (i === hover) return;
      n.x += (n.hx * R + Math.sin(time * .7 + i * 1.9) * 6 - n.x) * ease;
      n.y += (n.hy * R + Math.cos(time * .6 + i * 2.7) * 6 - n.y) * ease;
    });
    if (links.length && Math.random() < dt * 12) {
      const l = links[Math.random() * links.length | 0];
      pulses.push({l: Math.random() < .5 ? l : [l[1], l[0]], t: 0});
    }
    for (const p of pulses) p.t += dt / 1.1;
    for (const p of pulses) if (p.t >= 1) nodes[p.l[1]].hit = 1;
    pulses = pulses.filter(p => p.t < 1);
    for (const n of nodes) n.hit = Math.max(0, (n.hit || 0) - dt * 1.6);
  }

  function draw() {
    ctx.setTransform(dpr, 0, 0, dpr, w / 2 * dpr, h / 2 * dpr);
    ctx.clearRect(-w / 2, -h / 2, w, h);
    const near = hover < 0 ? null : nodes[hover].near;
    for (const [i, j] of links) {
      const on = hover === i || hover === j;
      ctx.globalAlpha = near ? (on ? .95 : .08) : .55;
      ctx.lineWidth = on ? 2 : 1.4;
      ctx.strokeStyle = COLOR[nodes[i].level === 'seed' ? nodes[j].level : nodes[i].level] || '#7d9187';
      ctx.beginPath();
      ctx.moveTo(nodes[i].x, nodes[i].y);
      ctx.lineTo(nodes[j].x, nodes[j].y);
      ctx.stroke();
    }
    ctx.fillStyle = '#fff';
    for (const {l: [i, j], t} of pulses) {
      const a = nodes[i], b = nodes[j];
      for (let k = 0; k < 6; k++) {
        const q = Math.max(0, t - k * .025);
        ctx.globalAlpha = (near && hover !== i && hover !== j ? .1 : .9) * (1 - k / 6);
        ctx.beginPath();
        ctx.arc(a.x + (b.x - a.x) * q, a.y + (b.y - a.y) * q, 2.4 - k * .3, 0, 7);
        ctx.fill();
      }
    }
    nodes.forEach((n, i) => {
      const dim = near && !near.has(i);
      ctx.fillStyle = COLOR[n.level] || '#7d9187';
      ctx.globalAlpha = dim ? .06 : .16 + (n.hit || 0) * .3;
      ctx.beginPath();
      ctx.arc(n.x, n.y, n.r * (2 + (n.hit || 0)), 0, 7);
      ctx.fill();
      ctx.globalAlpha = dim ? .25 : 1;
      ctx.beginPath();
      ctx.arc(n.x, n.y, n.r, 0, 7);
      ctx.fill();
    });
    ctx.globalAlpha = 1;
  }

  canvas.addEventListener('pointermove', e => {
    const b = canvas.getBoundingClientRect(), x = e.clientX - b.left - w / 2, y = e.clientY - b.top - h / 2;
    let best = 22;
    hover = -1;
    nodes.forEach((n, i) => {
      const d = Math.hypot(n.x - x, n.y - y);
      if (d < best) { best = d; hover = i; }
    });
    if (still) draw();
  });
  canvas.addEventListener('pointerleave', () => { hover = -1; if (still) draw(); });

  size();
  new ResizeObserver(size).observe(canvas);
  if (still) {
    for (let i = 0; i < 400; i++) step(1 / 60);
    pulses = [];
    return draw();
  }
  new IntersectionObserver(e => { seen = e[0].isIntersecting; }).observe(el);
  requestAnimationFrame(function loop(now) {
    if (seen) {
      step(Math.min(.05, (now - last) / 1000 || 0));
      draw();
    }
    last = now;
    requestAnimationFrame(loop);
  });
}
document.querySelectorAll('.graph').forEach(graph);

document.querySelector('form[action="/run"]')?.addEventListener('submit', e => {
  const b = e.target.querySelector('button');
  b.textContent = 'Memulai...';
  b.disabled = true;
});
document.querySelectorAll('.del').forEach(f => f.addEventListener('submit', e => {
  if (!confirm(`Hapus ${f.dataset.name}? Dossier, klaim, dan screenshot-nya ikut terhapus permanen.`)) e.preventDefault();
}));
addEventListener('pageshow', e => { if (e.persisted) location.reload(); });

// Run berjalan: ganti isi [data-live] saja supaya animasi naga tidak terputus; muat ulang saat selesai.
const offline = document.querySelector('.offline');
if (offline) (async function poll() {
  await new Promise(r => setTimeout(r, 2500));
  if (document.hidden) return poll();  // tab di belakang: tidak perlu mengambil data
  try {
    const res = await fetch(location.href, {cache: 'no-store'});
    if (!res.ok) throw new Error(res.status);
    const next = new DOMParser().parseFromString(await res.text(), 'text/html');
    const done = !next.querySelector('.offline');
    if (done && !next.querySelector('.dragon.asleep')) return location.reload();
    for (const el of document.querySelectorAll('[data-live]')) {
      const n = next.querySelector(`[data-live="${el.dataset.live}"]`);
      if (!n || n.innerHTML === el.innerHTML) continue;
      const bar = el.querySelector('.bar span'), to = n.querySelector('.bar span');
      if (bar && to) {  // simpan lebar lama agar bar bergeser halus
        const width = to.style.width;
        to.style.width = bar.style.width;
        el.replaceChildren(...n.childNodes);
        el.offsetWidth;
        el.querySelector('.bar span').style.width = width;
      } else el.replaceChildren(...n.childNodes);
      if (el.matches('.logs')) el.scrollTop = el.scrollHeight;
    }
    offline.hidden = true;
    if (done) {  // naga tertidur dulu, baru hasilnya dibuka
      document.querySelector('.dragon').classList.add('asleep');
      document.querySelector('.bar span').style.width = '100%';
      document.querySelector('.progress-text').lastElementChild.textContent = '100%';
      document.querySelector('[data-live="stage"] h2').textContent = 'Pelacakan selesai';
      document.querySelector('[data-live="last"]').textContent = 'Naganya tertidur. Hasil segera dibuka.';
      await new Promise(r => setTimeout(r, 4500));
      return location.reload();
    }
  } catch {
    offline.hidden = false;
  }
  poll();
})();
