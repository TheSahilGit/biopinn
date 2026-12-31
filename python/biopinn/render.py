"""Images for the website: the P_fluid map and a segmentation check, as PNG bytes."""
import io
import numpy as np
from PIL import Image, ImageDraw
from PIL.PngImagePlugin import PngInfo

from .colormap import VIRIDIS
from .segment import normalise


def _png(arr, meta=None):
    """PNG bytes; meta: {key: text} stored as PNG text chunks (e.g. software version and settings)."""
    buf = io.BytesIO()
    info = None
    if meta:
        info = PngInfo()
        for k, v in meta.items():
            info.add_itxt(k, str(v))
    Image.fromarray(arr).save(buf, format="PNG", optimize=False, pnginfo=info)
    return buf.getvalue()


def _grey_rgb(img, brightness):
    g = (normalise(img) * 255 * brightness).astype(np.uint8)
    return np.repeat(g[..., None], 3, axis=2)


def p_fluid_map(img, res, alpha=0.88, meta=None):
    """Cells coloured by P_fluid (viridis, 0 = solid, 1 = fluid) over the dimmed image; boundaries dark;
    a white circle of the neighbourhood radius in the lower-left corner."""
    lab, p = res["lab"], res["p_fluid"]
    base = _grey_rgb(img, 0.45).astype(np.float32)
    ok = np.isfinite(p)
    colours = np.zeros((len(p), 3), np.float32)
    colours[ok] = VIRIDIS[np.clip((p[ok] * 255).round().astype(int), 0, 255)]
    if lab is not None:                                   # cells from the segmentation: paint their pixels
        lut = np.zeros((len(p) + 1, 3), np.float32)
        has = np.zeros(len(p) + 1, bool)
        lut[1:], has[1:] = colours, ok
        m = has[lab]
        base[m] = (1 - alpha) * base[m] + alpha * lut[lab][m]
        out = Image.fromarray(base.astype(np.uint8))
    else:                                                 # ready-made cells: fill their polygons
        out = Image.fromarray(base.astype(np.uint8))
        layer = out.copy()
        d = ImageDraw.Draw(layer)
        for poly, c, good in zip(res["polys"], colours.astype(int), ok):
            if good and poly is not None and len(poly) >= 3:
                d.polygon([tuple(v) for v in poly], fill=tuple(c), outline=(30, 30, 30))
        out = Image.blend(out, layer, alpha)
    R = res["settings"]["radius_px"]
    H, W = img.shape[:2]
    if 4 * R < min(H, W):
        d = ImageDraw.Draw(out)
        cx, cy = 1.5 * R + 6, H - 1.5 * R - 6
        d.ellipse([cx - R, cy - R, cx + R, cy + R], outline=(255, 255, 255), width=max(1, int(min(H, W) / 400)))
    return _png(np.asarray(out), meta)


def segmentation_check(img, res):
    """The image with each cell's polygon drawn: yellow = used for q, grey = edge cell (left out of the
    histograms) or no valid polygon."""
    out = Image.fromarray(_grey_rgb(img, 0.9))
    d = ImageDraw.Draw(out)
    w = max(1, int(min(img.shape[:2]) / 700))
    for poly, edge, q in zip(res["polys"], res["edge"], res["q"]):
        if poly is None:
            continue
        col = (150, 150, 150) if (edge or not np.isfinite(q)) else (255, 210, 0)
        pts = [tuple(v) for v in poly] + [tuple(poly[0])]
        d.line(pts, fill=col, width=w)
    return _png(np.asarray(out))


def cells_csv(res, header=()):
    """One row per cell: id, centre (px), q, edge flag, cells in neighbourhood, P_fluid.
    header: lines written first as '# ...' comments (version, settings); pandas: read_csv(..., comment="#")."""
    rows = [f"# {h}" for h in header] + ["cell_id,x_px,y_px,q,edge_cell,cells_in_neighbourhood,P_fluid"]
    for i, ((x, y), q, e, n, p) in enumerate(zip(res["centres"], res["q"], res["edge"], res["n_in_hood"], res["p_fluid"])):
        rows.append(f"{i + 1},{x:.1f},{y:.1f},{q:.4f},{int(e)},{n},{p:.4f}")
    return "\n".join(rows) + "\n"
