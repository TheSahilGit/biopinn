// Runs BioPINN (Python, compiled to WebAssembly with Pyodide) inside the visitor's browser, off the page's main thread.
// Messages in:  {id, cmd: "load" | "inspect" | "run", data: ArrayBuffer, name, params, cells}
// Messages out: {progress: 0..1} while loading, then {id, ok, result | error}
import { loadPyodide } from "../pyodide/pyodide.mjs";
import { DOWNLOAD_BYTES, PACKAGES, BUILD } from "./build.js?v=ee8fa2ef9a";

const HERE = new URL(".", import.meta.url), PYODIDE = new URL("../pyodide/", HERE).href;

// count the downloaded bytes, to show the progress of the first (large) download
const plainFetch = self.fetch.bind(self);
let got = 0, shown = -1;
function count(n) {
  got += n;
  const p = Math.min(1, got / DOWNLOAD_BYTES), pct = Math.floor(100 * p);
  if (pct !== shown) { shown = pct; self.postMessage({ progress: p }); }
}
self.fetch = async (...args) => {
  const r = await plainFetch(...args);
  if (!r.ok || !r.body) return r;
  const body = r.body.pipeThrough(new TransformStream({ transform(c, ctl) { count(c.byteLength); ctl.enqueue(c); } }));
  return new Response(body, { status: r.status, statusText: r.statusText, headers: r.headers });
};

let py = null, ready = null;
async function load() {
  py = await loadPyodide({ indexURL: PYODIDE });
  await py.loadPackage(PACKAGES, { messageCallback() {}, errorCallback(m) { console.error(m); } });
  const zip = await self.fetch(new URL(`biopinn.zip?v=${BUILD}`, HERE));
  if (!zip.ok) throw new Error(`biopinn.zip: HTTP ${zip.status}`);
  py.unpackArchive(await zip.arrayBuffer(), "zip", { extractDir: "/app" });
  py.runPython("import sys; sys.path.insert(0, '/app')");
  return py.pyimport("webrun");              // also loads the 15 networks
}

function call(fn, ...args) {
  const res = fn(...args), out = res.toJs({ dict_converter: Object.fromEntries });
  res.destroy();
  return out;
}

self.onmessage = async ({ data: m }) => {
  try {
    ready = ready || load();
    const web = await ready;
    let result = null;
    if (m.cmd !== "load") {
      const bytes = py.toPy(new Uint8Array(m.data));
      result = m.cmd === "inspect" ? call(web.inspect, bytes) : call(web.run, bytes, m.name, JSON.stringify(m.params),
        m.cells ? py.toPy(new Uint8Array(m.cells)) : undefined);
    }
    self.postMessage({ id: m.id, ok: true, result });
  } catch (e) {
    // Python errors arrive as a traceback; ValueErrors are messages meant for the visitor
    const last = String(e.message || e).trim().split("\n").pop();
    const value = last.match(/^ValueError: (.*)$/), memory = /MemoryError|out of memory|memory access|allocat/i.test(last);
    if (!value) console.error(e);
    self.postMessage({ id: m.id, ok: false, fatal: !py || memory || e.name === "RuntimeError",
      error: value ? value[1] : memory ? "Your browser ran out of memory. Please crop the image or use a computer with more memory."
        : `Analysis failed: ${last}` });
  }
};
