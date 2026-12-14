const $lib = document.getElementById("lib");
const $status = document.getElementById("status");
let books = [];
let editing = null;
let busy = false;

function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "style") e.style.cssText = v;
    else e.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) e.append(k);
  return e;
}

async function load() {
  const r = await fetch("/api/books");
  const data = await r.json();
  books = data.books;
  if (!busy) {
    const s = data.ocr.state;
    $status.textContent =
      s === "loading" ? "loading ocr model…" :
      s === "error" ? "ocr error: " + data.ocr.error : "";
  }
  if (!editing) render();
}

function render() {
  $lib.replaceChildren();
  if (!books.length) {
    $lib.append(el("div", { class: "empty" },
      el("p", {}, "Nothing here yet."),
      el("p", { class: "muted" },
        "Add a PDF, EPUB, MOBI/AZW3, CBZ/ZIP, CBR/RAR or a folder of images. " +
        "Drag them onto this page or use the links above. Text is recognized in the background; " +
        "hover a speech bubble to see it.")));
    return;
  }

  const groups = new Map();
  for (const b of books) {
    const key = b.series || b.title;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(b);
  }
  const recent = (list) => Math.max(...list.map((b) => b.opened || b.added));
  const order = [...groups.entries()].sort((a, b) => recent(b[1]) - recent(a[1]));
  const coll = new Intl.Collator(undefined, { numeric: true });

  for (const [name, list] of order) {
    list.sort((a, b) => coll.compare(a.title, b.title));
    $lib.append(el("section", { class: "series" },
      el("h2", {}, name, el("span", {}, list.length > 1 ? `${list.length} volumes` : "")),
      el("div", { class: "grid" }, ...list.map(volume))));
  }
}

function volume(b) {
  const read = b.progress > 0 ? b.progress + 1 : 0;
  const pct = b.total ? (read / b.total) * 100 : 0;
  const meta = el("div", { class: "meta" },
    el("span", {}, read ? `${read} / ${b.total}` : `${b.total} p`),
    b.ocr < b.total ? el("span", {}, `ocr ${Math.floor((b.ocr / b.total) * 100)}%`) : null,
    el("button", { onclick: () => { editing = b.id; render(); } }, "edit"));

  const node = el("div", { class: "vol" },
    el("a", { class: "cover", href: `read.html#${b.id}` },
      el("img", { src: `/api/books/${b.id}/pages/0`, loading: "lazy", alt: "" })),
    el("div", { class: "bar" }, el("i", { style: `width:${pct}%` })),
    el("div", { class: "name", title: b.title }, b.title),
    meta);

  if (editing === b.id) node.append(editForm(b));
  return node;
}

function editForm(b) {
  const title = el("input", { type: "text", value: b.title });
  const series = el("input", { type: "text", value: b.series });
  const done = () => { editing = null; load(); };
  const save = async () => {
    await fetch(`/api/books/${b.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: title.value, series: series.value }),
    });
    done();
  };
  let armed = false;
  const del = el("button", {
    class: "del",
    onclick: async () => {
      if (!armed) { armed = true; del.textContent = "really delete?"; return; }
      await fetch(`/api/books/${b.id}`, { method: "DELETE" });
      done();
    },
  }, "delete");
  const form = el("div", { class: "edit" },
    el("label", {}, "title"), title,
    el("label", {}, "series"), series,
    el("div", { class: "row" },
      el("button", { onclick: save }, "save"),
      el("button", { onclick: done }, "cancel"),
      del));
  form.addEventListener("keydown", (e) => { if (e.key === "Enter") save(); if (e.key === "Escape") done(); });
  return form;
}

// ---- upload ---------------------------------------------------------------

function upload(items) {
  if (!items.length) return;
  const fd = new FormData();
  for (const { file, path } of items) {
    fd.append("files", file, file.name);
    fd.append("paths", path);
  }
  busy = true;
  const xhr = new XMLHttpRequest();
  xhr.open("POST", "/api/books");
  xhr.upload.onprogress = (e) => {
    if (e.lengthComputable) $status.textContent = `uploading ${Math.floor((e.loaded / e.total) * 100)}%`;
  };
  xhr.upload.onload = () => { $status.textContent = "processing…"; };
  xhr.onloadend = () => {
    busy = false;
    let res = {};
    try { res = JSON.parse(xhr.responseText); } catch {}
    const n = (res.created || []).length;
    const errs = res.errors || (xhr.status ? [] : ["upload failed"]);
    $status.textContent = [n ? `added ${n}` : "", ...errs].filter(Boolean).join(" · ");
    load();
  };
  xhr.send(fd);
}

for (const id of ["pick-files", "pick-folder"]) {
  const input = document.getElementById(id);
  input.addEventListener("change", () => {
    upload([...input.files].map((f) => ({ file: f, path: f.webkitRelativePath || f.name })));
    input.value = "";
  });
}

// Dropped folders have to be walked by hand.
async function walk(entry, prefix, out) {
  if (entry.isFile) {
    const file = await new Promise((ok, no) => entry.file(ok, no));
    out.push({ file, path: prefix + file.name });
  } else if (entry.isDirectory) {
    const reader = entry.createReader();
    let batch;
    do {
      batch = await new Promise((ok, no) => reader.readEntries(ok, no));
      for (const e of batch) await walk(e, prefix + entry.name + "/", out);
    } while (batch.length);
  }
}

let depth = 0;
addEventListener("dragenter", (e) => { e.preventDefault(); depth++; document.body.classList.add("dragging"); });
addEventListener("dragleave", () => { if (--depth <= 0) { depth = 0; document.body.classList.remove("dragging"); } });
addEventListener("dragover", (e) => e.preventDefault());
addEventListener("drop", async (e) => {
  e.preventDefault();
  depth = 0;
  document.body.classList.remove("dragging");
  const entries = [...e.dataTransfer.items].map((i) => i.webkitGetAsEntry?.()).filter(Boolean);
  const out = [];
  if (entries.length) for (const en of entries) await walk(en, "", out);
  else for (const f of e.dataTransfer.files) out.push({ file: f, path: f.name });
  upload(out);
});

load();
setInterval(() => { if (!document.hidden) load(); }, 4000);
