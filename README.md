# BioPINN in the browser (GitHub Pages version)

**Biophysics-Informed Neural Network for Epithelial Tissue Fluidization**, by
[Sahil Islam](https://sites.google.com/view/sahilislam/home) et al., Indian Institute of Technology Hyderabad.

A website that turns a microscope image of an epithelium into a map of P<sub>fluid</sub>. There is no server: the
Python code runs inside the visitor's browser ([Pyodide](https://pyodide.org)), and images never leave their computer.
This is a temporary address; the permanent one will be https://biopinn.iith.ac.in.

## Try it on this computer

```bash
./preview.sh        # builds the site and serves it at http://127.0.0.1:8000/ ; Ctrl+C stops it
```

Opening `docs/index.html` directly as a file does not work; browsers need it served.

## Publish

1. Run `python3 build.py`, commit everything including `docs/`, and push to a **public** GitHub repository.
2. On GitHub: Settings > Pages > "Deploy from a branch", branch `main`, folder `/docs`.
3. After a minute or two the site is at `https://<user>.github.io/<repository>/`.

To change something, edit `templates/`, `static/`, `examples/` or `python/`, run `python3 build.py`, commit and push.
Do not edit `docs/` by hand: it is overwritten.

## Files

```
build.py            makes docs/ (needs Python 3.9+ and jinja2); downloads Pyodide the first time, checksums verified
preview.sh          build and try it locally
python/biopinn/     the analysis, unchanged from the server version (BioPINN_web)
python/model/       the 15 trained networks
python/webrun.py    one analysis: checks the settings, runs biopinn, returns images, table and summary
static/app.js       the page;  static/worker.js  runs Python in the background
templates/          the pages (index, about, privacy, terms)
examples/           example images and their settings; the Drosophila ones come with ready-made cells (.cells.npz)
tools/              Pyodide's package list, used for the checksums
docs/               the finished website
```

## Good to know

- The first analysis downloads about 40 MB; the browser normally keeps it for later visits.
- Images up to 8 million pixels. A 1000 x 1200 image takes several seconds; the largest take 1-2 minutes and about
  1.2 GB of memory, which can be too much for phones.
- Results equal those of the server version, except for colour JPGs with compressed colour, which the two
  versions decode differently. PNG and TIFF are best.

## Rights

The website, trained networks and example images may not be copied or redistributed without the creators' permission.
`docs/pyodide/` holds unmodified files of Pyodide ([source](https://github.com/pyodide/pyodide), Mozilla Public License
2.0), NumPy, SciPy, scikit-image, Pillow, packaging and lazy-loader, each under its own open-source licence (included in
the package files); only the package list `pyodide-lock.json` was shortened.
