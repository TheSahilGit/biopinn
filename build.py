#!/usr/bin/env python3
"""Build the website into docs/ (the folder GitHub Pages serves). Needs Python 3.9+ and jinja2.
    python3 build.py        run it after every change in templates/, static/, examples/ or python/
The first run downloads Pyodide (about 40 MB) into docs/pyodide/; every file is checked against its SHA-256."""
import datetime
import hashlib
import json
import os
import re
import shutil
import urllib.request
import zipfile

import jinja2

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "docs")
HOME = "https://biopinn.iith.ac.in"            # the permanent address, named on every page and in the citation
POLICY_UPDATED = "28 December 2026"            # date on the privacy and terms pages; change when they change
CREATORS = [dict(name="Sahil Islam", url="https://sites.google.com/view/sahilislam/home"),
            dict(name="Anupam Gupta", url="https://sites.google.com/phy.iith.ac.in/agupta/"),
            dict(name="Mohd. Suhail Rizvi", url="https://people.iith.ac.in/suhailr/")]

PYODIDE = "314.0.8"
CORE = {   # file: SHA-256
    "pyodide.mjs": "1bb8cc14f9405aaa7cd4e00c12edd0a8539de9cc026618d6ee5a9663f367dc70",
    "pyodide.asm.mjs": "22514b8be6980e28a02c8b1d6387ce8dfe666fc4edf8d547cff5dce29ff4d972",
    "pyodide.asm.wasm": "e14d49ceca9b4a0e274ea918f3a898de2d3880b6e5573a6cfe1a2267ecc70329",
    "python_stdlib.zip": "2bd3394a145bfbbe5bbc9d9d6ab9136abbb986c6fef6c142b3a2962227aa5c28",
    "pyodide-lock.json": "5dc2fc119108bc148c7457dc86e7675b5c87e1cafd420b9c34c1eaef7b36c010",
}
# only what biopinn uses; scikit-image also lists networkx, imageio, matplotlib ..., which are not needed here
PACKAGES = ["numpy", "scipy", "scikit-image", "pillow", "packaging", "lazy-loader"]


def path(*p):
    return os.path.join(HERE, *p)


def read(*p, mode="r"):
    with open(path(*p), mode) as f:
        return f.read()


def write(name, data):
    os.makedirs(os.path.dirname(os.path.join(OUT, name)), exist_ok=True)
    with open(os.path.join(OUT, name), "wb") as f:
        f.write(data.encode() if isinstance(data, str) else data)


def fetch(name, sha256):
    """One Pyodide file into docs/pyodide/ (kept if it is there and correct)."""
    target = os.path.join(OUT, "pyodide", name)
    if os.path.exists(target):
        with open(target, "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() == sha256:
                return
    print("downloading", name, flush=True)
    with urllib.request.urlopen(f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE}/full/{name}", timeout=120) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise SystemExit(f"{name}: wrong checksum, not used")
    write(f"pyodide/{name}", data)


def pyodide():
    """Pyodide with a package list cut down to PACKAGES. Returns the number of bytes a visitor downloads for it."""
    for name, sha in CORE.items():
        if name != "pyodide-lock.json":
            fetch(name, sha)
    full = path("tools", f"pyodide-lock-{PYODIDE}.json")       # the original list, kept for its checksums
    with open(full, "rb") as f:
        raw = f.read()
    if hashlib.sha256(raw).hexdigest() != CORE["pyodide-lock.json"]:
        raise SystemExit(f"{full}: wrong checksum")
    lock = json.loads(raw)
    lock["packages"] = {k: dict(lock["packages"][k], depends=[d for d in lock["packages"][k]["depends"]
                                                              if d.replace("_", "-") in PACKAGES]) for k in PACKAGES}
    for p in lock["packages"].values():
        fetch(p["file_name"], p["sha256"])
    write("pyodide/pyodide-lock.json", json.dumps(lock))
    wanted = set(CORE) | {p["file_name"] for p in lock["packages"].values()}
    for f in os.listdir(os.path.join(OUT, "pyodide")):         # files of an earlier Pyodide version
        if f not in wanted:
            os.remove(os.path.join(OUT, "pyodide", f))
    return sum(os.path.getsize(os.path.join(OUT, "pyodide", f)) for f in wanted if not f.endswith(".mjs"))


def python_zip():
    """python/ (biopinn, model, webrun.py) as docs/static/biopinn.zip; the same content gives the same file."""
    target = os.path.join(OUT, "static", "biopinn.zip")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    files = sorted(os.path.relpath(os.path.join(r, f), path("python")) for r, _, fs in os.walk(path("python"))
                   for f in fs if f.endswith((".py", ".npz")))
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.writestr(zipfile.ZipInfo(f, (2026, 1, 1, 0, 0, 0)), read("python", f, mode="rb"), zipfile.ZIP_DEFLATED)
    return os.path.getsize(target)


def examples():
    out = []
    for f in sorted(os.listdir(path("examples"))):
        if f.endswith(".png"):
            m = json.loads(read("examples", f[:-4] + ".json"))
            group, _, short = m["title"].partition(", ")
            out.append(dict(m, file=f, group=group, short=short, cells=m.get("cells", "")))
            if m.get("cells"):
                write(f"examples/{m['cells']}", read("examples", m["cells"], mode="rb"))
            write(f"examples/{f}", read("examples", f, mode="rb"))
    return sorted(out, key=lambda e: (e["group"], e.get("order", 0)))


def bibtex(version, year):
    return "\n".join(["@misc{biopinn_web,",
                      "  author       = {Islam, Sahil and others},",
                      "  title        = {{BioPINN}: Biophysics-Informed Neural Network for Epithelial Tissue Fluidization},",
                      "  howpublished = {Web application, Indian Institute of Technology Hyderabad},",
                      f"  version      = {{{version}}},", f"  year         = {{{year}}},", f"  url          = {{{HOME}}},", "}"])


def main():
    today = datetime.date.today()
    version = re.search(r'__version__ = "([^"]+)"', read("python", "biopinn", "__init__.py")).group(1)
    for d in ("static", "examples"):                           # start clean (docs/pyodide is kept)
        shutil.rmtree(os.path.join(OUT, d), ignore_errors=True)
    total = pyodide() + python_zip()
    h = hashlib.sha256()                                       # changes with the content: browsers then reload it
    for f in ("app.js", "about.js", "worker.js", "style.css"):
        h.update(read("static", f, mode="rb"))
    with open(os.path.join(OUT, "static", "biopinn.zip"), "rb") as f:
        h.update(f.read())
    build = h.hexdigest()[:10]
    for f in ("about.js", "style.css"):
        write(f"static/{f}", read("static", f))
    for f in ("app.js", "worker.js"):
        write(f"static/{f}", read("static", f).replace('"./build.js"', f'"./build.js?v={build}"'))
    write("static/build.js", f"// written by build.py\nexport const BUILD = {json.dumps(build)};\n"
                             f"export const DOWNLOAD_BYTES = {total};\nexport const PACKAGES = {json.dumps(PACKAGES)};\n")
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(path("templates")), autoescape=True,
                             undefined=jinja2.StrictUndefined)
    info = dict(creators=CREATORS, updated=POLICY_UPDATED, site_updated=f"{today.day} {today:%B %Y}", year=today.year,
                version=version, build=build, home=HOME, mb=round(total / 1e6), examples=examples(),
                bibtex=bibtex(version, today.year))
    for p in ("index", "about", "privacy", "terms"):
        write(f"{p}.html", env.get_template(f"{p}.html").render(page=p, **info))
    write(".nojekyll", "")                                     # serve the files as they are
    size = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(OUT) for f in fs)
    print(f"docs/ built: BioPINN {version}, build {build}, {size / 1e6:.0f} MB; first visit downloads {total / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
