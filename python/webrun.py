"""What the server (app.py of BioPINN_web) does for one request, for use inside the browser: read the image, run the
analysis, and return the map, the segmentation check, the per-cell table and the summary numbers.
Called from static/worker.js. The analysis itself is the unchanged biopinn package."""
import datetime
import io
import json
import math
import os

import numpy as np
from PIL import Image
from skimage.draw import polygon2mask

from biopinn import __version__
from biopinn.analysis import analyse, analyse_cells, ensemble, load_cells
from biopinn.imageio import open_image, pixel_size_um, to_grey
from biopinn.render import cells_csv, p_fluid_map, segmentation_check
from biopinn.segment import normalise

MAX_PIXELS = 8_000_000          # about 2800 x 2800
MODEL_ID = "biopinn_cumulative.npz, 15-network ensemble"


def number(p, name, default, lo, hi):
    try:
        v = float(p.get(name, default))
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number")
    if not lo <= v <= hi:
        raise ValueError(f"{name} must be between {lo} and {hi}")
    return v


def inspect(data):
    """Size, stored pixel size and a PNG preview of an image most browsers cannot show (TIFF)."""
    im = open_image(io.BytesIO(data), MAX_PIXELS)
    um, source = pixel_size_um(im)
    buf = io.BytesIO()
    Image.fromarray((normalise(to_grey(im)) * 255).astype(np.uint8)).save(buf, format="PNG", compress_level=1)
    return dict(pixel_um=um, pixel_source=source, pages=getattr(im, "n_frames", 1), preview=buf.getvalue())


def download_header(st, image_name, shape, roi_points):
    """Lines describing exactly how a result was made (written into the CSV and the PNG map)."""
    seg = ("ready-made cells from the .mat file (no segmentation)" if st["source"] == "cells" else
           f"smoothing {st['sigma']} px, seed depth {st['h']}, cell area {st['min_area']:g}-{st['max_area']:g} px^2, "
           f"boundaries {'bright' if st['bright_membranes'] else 'dark'}")
    return [f"BioPINN web {__version__} (in-browser version) - Biophysics-Informed Neural Network for Epithelial "
            "Tissue Fluidization",
            f"model: {MODEL_ID}",
            f"made: {datetime.datetime.now().isoformat(timespec='seconds')}",
            f"image: {image_name} ({shape[1]} x {shape[0]} px), colour channel: {st['channel']}",
            f"pixel size: {st['pixel_um']:g} um/px; radius R: {st['radius_um']:.3f} um = {st['radius_px']:.1f} px"
            + (f" (automatic: median neighbourhood of {st['radius_cells']} cells)" if st.get("radius_auto") else ""),
            f"segmentation: {seg}",
            f"region: {'outline with %d points' % roi_points if roi_points else 'whole image'}",
            "cite: S. Islam et al., BioPINN (see the About page of the website)"]


def run(data, image_name, params, cells=None):
    """data: bytes of the image file; params: JSON text with the settings of the page; cells: bytes of the
    .cells.npz file of an example with ready-made cells (used instead of segmenting the image)."""
    p = json.loads(params)
    channel = p.get("channel", "all")
    if channel not in ("all", "red", "green", "blue"):
        raise ValueError("unknown channel")
    auto_r = bool(p.get("radius_auto"))
    kw = dict(radius_um=None if auto_r else number(p, "radius_um", 10.0, 0.1, 500),
              pixel_um=number(p, "pixel_um", 1.0, 0.001, 100),
              sigma=number(p, "sigma", 1.0, 0, 10), h=number(p, "h", 0.05, 0.001, 1),
              min_area=number(p, "min_area", 8, 0, 1e6), max_area=number(p, "max_area", 2000, 1, 1e8),
              bright_membranes=p.get("membranes", "bright") == "bright")
    pts = p.get("roi") or []
    img = to_grey(open_image(io.BytesIO(data), MAX_PIXELS), channel)
    roi = polygon2mask(img.shape, np.array([[y, x] for x, y in pts], dtype=float)) if len(pts) >= 3 else None
    if not auto_r and kw["radius_um"] / kw["pixel_um"] > 0.25 * max(img.shape):
        raise ValueError("The radius is larger than a quarter of the image; please use a smaller radius.")
    if cells is not None:
        res = analyse_cells(*load_cells(io.BytesIO(cells)), radius_um=kw["radius_um"], pixel_um=kw["pixel_um"], roi=roi)
    else:
        res = analyse(img, roi=roi, **kw)
    if len(res["q"]) == 0:
        raise ValueError("No cells were found. Try other segmentation settings or a different region.")
    st = res["settings"]
    if auto_r and st["radius_px"] > 0.25 * max(img.shape):
        raise ValueError(f"The automatic radius ({st['radius_px']:.0f} px) is larger than a quarter of the "
                         "image: the cells are too large for this image (or the segmentation failed).")
    header = download_header(dict(st, channel=channel), os.path.basename(image_name), img.shape,
                             len(pts) if len(pts) >= 3 else 0)
    map_png = p_fluid_map(img, res, meta={"Software": f"BioPINN web {__version__} (in-browser version)",
                                          "Description": "\n".join(header)})
    pf, edge, q = res["p_fluid"], res["edge"], res["q"]
    ok, used = np.isfinite(pf), np.isfinite(q) & ~edge
    median_q = float(np.nanmedian(q[~edge])) if (~edge).any() else None
    stats = dict(n_cells=int(len(pf)), n_with_p=int(ok.sum()), n_edge=int(edge.sum()),
                 mean_p=float(np.mean(pf[ok])) if ok.any() else None,
                 frac_fluid=float(np.mean(pf[ok] > 0.5)) if ok.any() else None,
                 median_q=median_q if median_q is not None and math.isfinite(median_q) else None,
                 median_hood=float(np.median(res["n_in_hood"][used] if used.any() else res["n_in_hood"])),
                 radius_px=float(st["radius_px"]), radius_um=float(st["radius_um"]),
                 radius_auto=bool(st.get("radius_auto")), radius_cells=st.get("radius_cells"), source=st["source"],
                 seconds=round(sum(res["timing"].values()), 1))
    return dict(map=map_png, check=segmentation_check(img, res), csv=cells_csv(res, header), stats=json.dumps(stats))


ensemble()                      # load the networks once at start
