const id = location.hash.slice(1);
const $stage = document.getElementById("stage");
const $spread = document.createElement("div");
$spread.className = "spread";
$stage.append($spread);
const $hud = document.getElementById("hud");
const $counter = document.getElementById("counter");
const $ocrState = document.getElementById("ocr-state");

let book = null;
let spreads = [];
let cur = 0; // index into spreads
let zoom = 1, panX = 0, panY = 0, W = 0, H = 0; // spread size at zoom 1, top-left on screen
const ocrCache = new Map(); // page -> data
const pref = {
  get(k, d) { try { return JSON.parse(localStorage.getItem("bms." + k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem("bms." + k, JSON.stringify(v)); } catch {} },
};
let mode = pref.get("mode", 1);
let shift = pref.get("shift:" + id, true); // cover alone on the first spread

function buildSpreads() {
  const pages = book.pages;
  spreads = [];
  if (mode === 1) {
    pages.forEach((_, i) => spreads.push([i]));
    return;
  }
  const wide = (i) => pages[i].w > pages[i].h;
  let i = 0;
  if (shift && pages.length) spreads.push([i++]);
  while (i < pages.length) {
    if (wide(i) || i + 1 >= pages.length || wide(i + 1)) spreads.push([i++]);
    else { spreads.push([i, i + 1]); i += 2; }
  }
}

function spreadOf(page) {
  return Math.max(0, spreads.findIndex((s) => s.includes(page)));
}

function layout() {
  const nodes = [...$spread.children];
  if (!nodes.length) return;
  const vw = innerWidth, vh = innerHeight;
  const ratios = spreads[cur].map((p) => book.pages[p].w / book.pages[p].h);
  const h = Math.min(vh, vw / ratios.reduce((a, b) => a + b, 0));
  nodes.forEach((n, k) => {
    const pg = book.pages[spreads[cur][k]];
    n.style.height = h + "px";
    n.style.width = h * ratios[k] + "px";
    n.style.setProperty("--s", h / pg.h);
  });
  W = h * ratios.reduce((a, b) => a + b, 0);
  H = h;
  clampPan();
}

// Keep the spread on screen: centered on an axis where it fits, edge-to-edge where it doesn't.
function clampPan() {
  const vw = innerWidth, vh = innerHeight, w = W * zoom, h = H * zoom;
  panX = w <= vw ? (vw - w) / 2 : Math.min(0, Math.max(vw - w, panX));
  panY = h <= vh ? (vh - h) / 2 : Math.min(0, Math.max(vh - h, panY));
  $spread.style.transform = `translate(${panX}px, ${panY}px) scale(${zoom})`;
}

function zoomAt(cx, cy, z) {
  z = Math.max(1, Math.min(5, z));
  panX = cx - ((cx - panX) * z) / zoom;
  panY = cy - ((cy - panY) * z) / zoom;
  zoom = z;
  clampPan();
}

function textBox(b, pg) {
  const [x1, y1, x2, y2] = b.box;
  const d = document.createElement("div");
  d.className = "tb" + (b.vertical ? " v" : "");
  d.style.left = (x1 / pg.w) * 100 + "%";
  d.style.top = (y1 / pg.h) * 100 + "%";
  d.style.width = ((x2 - x1) / pg.w) * 100 + "%";
  d.style.height = ((y2 - y1) / pg.h) * 100 + "%";
  d.style.minWidth = d.style.width;
  d.style.minHeight = d.style.height;
  d.style.fontSize = `calc(var(--s) * ${Math.max(b.font_size, 12)}px)`;
  for (const line of b.lines) {
    const p = document.createElement("p");
    p.textContent = line;
    d.append(p);
  }
  return d;
}

async function fetchOcr(page) {
  if (ocrCache.has(page)) return ocrCache.get(page);
  const r = await fetch(`/api/books/${id}/ocr/${page}`);
  if (r.status !== 200) return null;
  const data = await r.json();
  ocrCache.set(page, data);
  return data;
}

async function fillOcr(page, layer) {
  const data = await fetchOcr(page);
  if (!layer.isConnected) return;
  if (!data) {
    setTimeout(() => fillOcr(page, layer), 2500);
    return;
  }
  const pg = book.pages[page];
  layer.replaceChildren(...data.blocks.map((b) => textBox(b, pg)));
}

// dir >= 0 lands on the top-right corner (where a page starts), dir < 0 on the bottom-left.
function show(dir = 1) {
  const pages = spreads[cur];
  $spread.replaceChildren(...pages.map((p) => {
    const wrap = document.createElement("div");
    wrap.className = "page";
    const img = document.createElement("img");
    img.src = `/api/books/${id}/pages/${p}`;
    img.draggable = false;
    const layer = document.createElement("div");
    layer.className = "ocr";
    wrap.append(img, layer);
    fillOcr(p, layer);
    return wrap;
  }));
  panX = dir >= 0 ? -Infinity : Infinity;
  panY = dir >= 0 ? Infinity : -Infinity;
  layout();

  const first = pages[0] + 1, last = pages[pages.length - 1] + 1;
  $counter.textContent = (first === last ? first : `${first}–${last}`) + " / " + book.pages.length;
  document.getElementById("mode-1").classList.toggle("on", mode === 1);
  document.getElementById("mode-2").classList.toggle("on", mode === 2);
  document.getElementById("shift").style.display = mode === 2 ? "" : "none";

  // preload the next spread
  for (const p of spreads[cur + 1] || []) new Image().src = `/api/books/${id}/pages/${p}`;
  saveProgress(pages[0]);
}

let saveTimer;
function saveProgress(page) {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    fetch(`/api/books/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ progress: page }),
    });
  }, 300);
}

function go(delta) {
  const next = Math.max(0, Math.min(spreads.length - 1, cur + delta));
  if (next !== cur) { cur = next; show(delta); }
}

function setMode(m) {
  const page = spreads[cur][0];
  mode = m;
  pref.set("mode", m);
  buildSpreads();
  cur = spreadOf(page);
  show();
}

// ---- input ----------------------------------------------------------------

document.getElementById("mode-1").onclick = () => setMode(1);
document.getElementById("mode-2").onclick = () => setMode(2);
document.getElementById("shift").onclick = () => {
  shift = !shift;
  pref.set("shift:" + id, shift);
  setMode(2);
};

addEventListener("keydown", (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  switch (e.key) {
    case "ArrowLeft": case "PageDown": case " ": go(1); break;
    case "ArrowRight": case "PageUp": go(-1); break;
    case "Home": cur = 0; show(); break;
    case "End": cur = spreads.length - 1; show(); break;
    case "+": case "=": zoomAt(innerWidth / 2, innerHeight / 2, zoom * 1.25); break;
    case "-": zoomAt(innerWidth / 2, innerHeight / 2, zoom / 1.25); break;
    case "0": zoomAt(0, 0, 1); break;
    case "Escape": location.href = "/"; return;
    default: return;
  }
  e.preventDefault();
});

// Right-to-left: the left side of the screen moves forward.
$stage.addEventListener("click", (e) => {
  if (e.target.closest(".tb")) return;
  if (String(getSelection())) return;
  if (e.clientX < innerWidth * 0.5) go(1);
  else go(-1);
});

// Pinch zooms (Chrome reports it as ctrl+wheel). Two-finger scrolling pans when zoomed in.
// A horizontal swipe turns the page, unless it starts where there is still room to pan.
// One swipe fires a burst of wheel events (plus momentum), so decide once per burst.
let burst = null, burstQuiet;
addEventListener("wheel", (e) => {
  e.preventDefault();
  if (e.ctrlKey) {
    zoomAt(e.clientX, e.clientY, zoom * Math.exp(-e.deltaY * 0.01));
    return;
  }
  clearTimeout(burstQuiet);
  burstQuiet = setTimeout(() => { burst = null; }, 200);

  const horiz = Math.abs(e.deltaX) > Math.abs(e.deltaY);
  if (!burst) {
    const roomLeft = panX < -0.5, roomRight = panX > innerWidth - W * zoom + 0.5;
    const canPan = horiz ? (e.deltaX < 0 ? roomLeft : roomRight) : H * zoom > innerHeight;
    burst = { mode: canPan ? "pan" : horiz ? "flip" : "none", sum: 0, done: false };
  }
  if (burst.mode === "pan") {
    panX -= e.deltaX;
    panY -= e.deltaY;
    clampPan();
  } else if (burst.mode === "flip" && !burst.done && horiz) {
    burst.sum += e.deltaX;
    if (Math.abs(burst.sum) < 40) return;
    burst.done = true;
    // Fingers moving right (negative deltaX) pull the left page in: forward in RTL.
    go(burst.sum < 0 ? 1 : -1);
  }
}, { passive: false });

let hudTimer;
addEventListener("mousemove", (e) => {
  if (e.clientY < 60) {
    $hud.classList.add("show");
    clearTimeout(hudTimer);
  } else if ($hud.classList.contains("show") && !hudTimer) {
    hudTimer = setTimeout(() => { $hud.classList.remove("show"); hudTimer = null; }, 600);
  }
});

addEventListener("resize", layout);
addEventListener("hashchange", () => location.reload());

async function pollOcr() {
  const r = await fetch(`/api/books`);
  if (!r.ok) return;
  const { books, ocr } = await r.json();
  const b = books.find((x) => x.id === id);
  if (!b) return;
  $ocrState.textContent =
    ocr.state === "error" ? "ocr error" :
    ocr.state === "loading" ? "loading ocr…" :
    b.ocr < b.total ? `ocr ${b.ocr} / ${b.total}` : "";
}

async function init() {
  const r = await fetch(`/api/books/${id}`);
  if (!r.ok) { location.href = "/"; return; }
  book = await r.json();
  document.title = book.title;
  document.getElementById("title").textContent = book.series && book.series !== book.title
    ? `${book.series} — ${book.title}` : book.title;
  buildSpreads();
  cur = spreadOf(book.progress || 0);
  show();
  pollOcr();
  setInterval(() => { if (!document.hidden) pollOcr(); }, 5000);
}

init();
