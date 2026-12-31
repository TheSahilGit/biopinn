// BioPINN web page (GitHub version): choose an image, optionally outline the tissue, analyse it in this browser
// (static/worker.js runs the Python code), show the result. The image never leaves the computer.
import { BUILD, DOWNLOAD_BYTES } from "./build.js?v=ee8fa2ef9a";
const $ = (id) => document.getElementById(id);
const canvas = $("canvas"), ctx = canvas.getContext("2d");
let image = null;          // HTMLImageElement shown on the canvas
let uploadFile = null;     // File chosen by the user (null when an example is used)
let exampleCells = "";     // file with the example's ready-made cells, if it has one
let exampleName = null;    // file name of the chosen example
let roi = [];              // outline points in image pixels [[x, y], ...]
let scale = 1;             // canvas pixels per image pixel
let exampleNote = "";     // shown for examples (e.g. where the cells come from)
const DEFAULTS = { radius_um: $("radius_um").value, pixel_um: $("pixel_um").value };   // page defaults (10, 1)

function setStatus(text, error = false, busy = false) {
  if (error) $("status").textContent = text;
  else $("status").innerHTML = (busy ? '<span class="spinner"></span>' : "") + text;
  $("status").classList.toggle("error", error);
}

// ---- the analysis engine (Python in a web worker); its download starts when the first image is chosen
const MB = Math.round(DOWNLOAD_BYTES / 1e6);
let worker = null, engineReady = null, onProgress = null, lastProgress = 0, nextId = 0;
const waiting = new Map();

function stopEngine(message) {           // after a crash: the next request starts a fresh one
  if (worker) worker.terminate();
  worker = null; engineReady = null;
  waiting.forEach(({ reject }) => reject(new Error(message)));
  waiting.clear();
}

function ask(cmd, extra = {}) {
  if (!worker) {
    worker = new Worker(new URL(`worker.js?v=${BUILD}`, import.meta.url), { type: "module" });
    worker.onmessage = ({ data: m }) => {
      if (m.progress !== undefined) { lastProgress = m.progress; if (onProgress) onProgress(m.progress); return; }
      const w = waiting.get(m.id);
      waiting.delete(m.id);
      if (m.ok) w.resolve(m.result); else w.reject(new Error(m.error));
      if (m.fatal) stopEngine(m.error);
    };
    worker.onerror = () => stopEngine("The analysis program could not be started. Please reload the page, or use a recent version of Chrome, Edge, Firefox or Safari.");
  }
  return new Promise((resolve, reject) => {
    waiting.set(++nextId, { resolve, reject });
    worker.postMessage({ id: nextId, cmd, ...extra });
  });
}

function loadEngine() {
  if (!engineReady) {
    engineReady = ask("load").catch((e) => {
      engineReady = null;
      throw new Error(/Failed to fetch|NetworkError|HTTP/i.test(e.message)
        ? "The analysis program could not be downloaded. Please check the internet connection and try again." : e.message);
    });
    engineReady.catch(() => {});         // reported when it is needed
  }
  return engineReady;
}

async function engineWithProgress() {    // wait for the engine, showing how much of it has been downloaded
  const show = (p) => setStatus(p < 1 ? `Loading the analysis program (about ${MB} MB, only on the first visit) … ${Math.floor(100 * p)} %`
    : "Starting the analysis program …", false, true);
  onProgress = show;
  show(lastProgress);
  try { await loadEngine(); } finally { onProgress = null; }
}

function showRadiusPx() {
  const auto = $("radius_auto").checked;
  $("radius_um").disabled = auto;
  if (auto) { $("radius-px").textContent = "R will be set so that a neighbourhood holds about 50 cells (fewer for small tissues)."; return; }
  const r = parseFloat($("radius_um").value), p = parseFloat($("pixel_um").value);
  $("radius-px").textContent = (r > 0 && p > 0) ? `R = ${(r / p).toFixed(1)} pixels in this image` : "";
}

function pixelNote(text) {
  $("pixel-note").textContent = text || "";
  $("pixel-note").hidden = !text;
}

function draw() {
  if (!image) return;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
  if (roi.length) {
    ctx.lineWidth = 2; ctx.strokeStyle = "#ffcc00"; ctx.fillStyle = "rgba(255, 204, 0, 0.12)";
    ctx.beginPath();
    roi.forEach(([x, y], i) => (i ? ctx.lineTo(x * scale, y * scale) : ctx.moveTo(x * scale, y * scale)));
    if (roi.length >= 3) { ctx.closePath(); ctx.fill(); }
    ctx.stroke();
    ctx.fillStyle = "#ffcc00";
    roi.forEach(([x, y]) => { ctx.beginPath(); ctx.arc(x * scale, y * scale, 3, 0, 2 * Math.PI); ctx.fill(); });
  }
  $("roi-info").textContent = roi.length >= 3 ? `outline: ${roi.length} points`
    : roi.length ? "click at least 3 points" : "no outline: whole image";
}

function loadImage(src) {
  const img = new Image();
  img.onload = () => {
    image = img;
    const maxW = Math.min(900, $("input").clientWidth - 40);
    scale = Math.min(1, maxW / img.naturalWidth);
    canvas.width = Math.round(img.naturalWidth * scale);
    canvas.height = Math.round(img.naturalHeight * scale);
    $("canvas-wrap").hidden = false;
    $("run").disabled = false;
    draw();
    loadEngine();                       // get the analysis program while the visitor looks at the settings
    setStatus(`Image: ${img.naturalWidth} × ${img.naturalHeight} pixels.` + (exampleNote ? ` Example: ${exampleNote}.` : ""));
  };
  img.onerror = () => setStatus("This image could not be shown in the browser. Please use PNG, JPG or TIFF.", true);
  img.src = src;
}

const SHOWN_BY_BROWSER = /^image\/(png|jpeg)$/;
const ACCEPTED = /\.(png|jpe?g|tiff?)$/i;

async function useFile(f) {
  if (!f) return;
  if (!SHOWN_BY_BROWSER.test(f.type) && !ACCEPTED.test(f.name)) { setStatus("Please choose a PNG, JPG or TIFF image.", true); return; }
  $("file-name").textContent = f.name;
  if (exampleName) {                     // coming from an example: back to the default settings
    $("radius_um").value = DEFAULTS.radius_um; $("pixel_um").value = DEFAULTS.pixel_um; showRadiusPx();
  }
  uploadFile = f; exampleName = null; exampleNote = ""; roi = []; pixelNote("");
  document.querySelectorAll(".example").forEach((b) => b.classList.remove("active"));
  const isTiff = /\.tiff?$/i.test(f.name) || f.type === "image/tiff";
  if (!isTiff) { loadImage(URL.createObjectURL(f)); return; }
  // TIFF: read by the Python code (16-bit, stored pixel size), which makes a preview the browser can show
  $("run").disabled = true;
  try {
    await engineWithProgress();
    setStatus("Reading the TIFF file …", false, true);
    const d = await ask("inspect", { data: await f.arrayBuffer() });
    if (uploadFile !== f) return;        // another image was chosen meanwhile
    const notes = [];
    if (d.pixel_um) { $("pixel_um").value = d.pixel_um; showRadiusPx(); notes.push(`Read from the file (${d.pixel_source}).`); }
    else notes.push("No pixel size stored in this file: please enter it.");
    if (d.pages > 1) notes.push(`The file has ${d.pages} pages; the first is used.`);
    pixelNote(notes.join(" "));
    loadImage(pngUrl(d.preview));
  } catch (err) {
    setStatus(err.message || String(err), true);
  }
}
$("file").addEventListener("change", (e) => useFile(e.target.files[0]));
["dragenter", "dragover"].forEach((ev) => $("dropzone").addEventListener(ev, (e) => {
  e.preventDefault(); $("dropzone").classList.add("over");
}));
["dragleave", "drop"].forEach((ev) => $("dropzone").addEventListener(ev, (e) => {
  e.preventDefault(); $("dropzone").classList.remove("over");
}));
$("dropzone").addEventListener("drop", (e) => useFile(e.dataTransfer.files[0]));

document.querySelectorAll(".example").forEach((btn) => btn.addEventListener("click", () => {
  document.querySelectorAll(".example").forEach((b) => b.classList.remove("active"));
  btn.classList.add("active");
  exampleName = btn.dataset.file; uploadFile = null; $("file-name").textContent = "";
  roi = JSON.parse(btn.dataset.roi || "[]");
  $("pixel_um").value = btn.dataset.pixel; $("radius_um").value = btn.dataset.radius; $("channel").value = "all"; $("membranes").value = "bright";
  $("radius_auto").checked = false; pixelNote("");
  showRadiusPx();

  exampleNote = btn.dataset.note || ""; exampleCells = btn.dataset.cells || "";
  loadImage(`examples/${btn.dataset.file}`);
}));

canvas.addEventListener("click", (e) => {
  const r = canvas.getBoundingClientRect();
  const x = (e.clientX - r.left) * (canvas.width / r.width) / scale;
  const y = (e.clientY - r.top) * (canvas.height / r.height) / scale;
  roi.push([Math.round(x * 10) / 10, Math.round(y * 10) / 10]);
  draw();
});
$("undo").addEventListener("click", () => { roi.pop(); draw(); });
$("clear").addEventListener("click", () => { roi = []; draw(); });
["radius_um", "pixel_um"].forEach((id) => $(id).addEventListener("input", showRadiusPx));
$("radius_auto").addEventListener("change", showRadiusPx);

const pngUrl = (bytes) => URL.createObjectURL(new Blob([bytes], { type: "image/png" }));

$("run").addEventListener("click", async () => {
  const params = { roi: roi.length >= 3 ? roi : [], radius_auto: $("radius_auto").checked };
  ["radius_um", "pixel_um", "channel", "membranes", "sigma", "h", "min_area", "max_area"]
    .forEach((id) => { params[id] = $(id).value; });
  const file = uploadFile, example = exampleName, cellsFile = file ? "" : exampleCells;
  $("run").disabled = true;
  try {
    const getExample = async (name) => {
      const r = await fetch(`examples/${name}`);
      if (!r.ok) throw new Error("The example could not be loaded. Please try again.");
      return r.arrayBuffer();
    };
    const data = file ? await file.arrayBuffer() : await getExample(example);
    const cells = cellsFile ? await getExample(cellsFile) : null;
    await engineWithProgress();
    const big = image.naturalWidth * image.naturalHeight > 2e6;
    setStatus(`Finding cells and computing P<sub>fluid</sub> … (${big ? "a large image can take a minute or two" : "a few seconds"})`, false, true);
    const d = await ask("run", { data, cells, name: file ? file.name : `example ${example}`, params });
    showResult({ map: pngUrl(d.map), check: pngUrl(d.check), csv: d.csv, stats: JSON.parse(d.stats) });
    setStatus(`Done in ${JSON.parse(d.stats).seconds} s.`);
  } catch (err) {
    setStatus(err.message || String(err), true);
  } finally {
    $("run").disabled = false;
  }
});

let shownUrls = [];                      // free the previous result's images
function showResult(d) {
  const s = d.stats, pct = (v) => (v === null ? "–" : `${(100 * v).toFixed(0)} %`);
  const items = [
    [s.n_cells, "cells found"], [s.mean_p === null ? "–" : s.mean_p.toFixed(2), "mean P<sub>fluid</sub>"],
    [pct(s.frac_fluid), "cells with P<sub>fluid</sub> > 0.5"],
    [s.median_q === null ? "–" : s.median_q.toFixed(2), "median shape factor q"],
    [s.median_hood.toFixed(0), "cells per neighbourhood (median)"],
    [`${s.radius_um.toFixed(2)} µm`, `radius R = ${s.radius_px.toFixed(1)} px${s.radius_auto ? ` (automatic, aiming at ${s.radius_cells} cells)` : ""}`],
  ];
  $("stats").innerHTML = items.map(([v, l]) => `<div class="stat"><b>${v}</b><span>${l}</span></div>`).join("");
  $("check-caption").textContent = s.source === "cells"
    ? "Cells used: the ready-made outlines of this example (no segmentation of the image)."
    : "Segmentation check: the polygon of each cell. Yellow = used; grey = cell at the edge of the region (left out of the shape statistics).";
  shownUrls.forEach((u) => URL.revokeObjectURL(u));
  $("map").src = d.map; $("check").src = d.check;
  if (s.radius_auto) { $("radius_um").value = s.radius_um.toFixed(2); }   // shown (greyed) for reference
  $("dl-map").href = d.map;
  $("dl-csv").href = URL.createObjectURL(new Blob([d.csv], { type: "text/csv" }));
  shownUrls = [d.map, d.check, $("dl-csv").href];
  $("results").hidden = false;
  $("results").scrollIntoView({ behavior: "smooth", block: "start" });
}

showRadiusPx();

// link to an example: /?example=<file name>[&run=1] selects it (and runs it)
const params = new URLSearchParams(location.search);
const pre = params.get("example") && document.querySelector(`.example[data-file="${params.get("example")}"]`);
if (pre) {
  pre.click();
  if (params.get("run") === "1") {
    const wait = setInterval(() => { if (!$("run").disabled) { clearInterval(wait); $("run").click(); } }, 100);
  }
}
