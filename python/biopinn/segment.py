"""Cell segmentation of a membrane-stained epithelium image, and cell polygons through the junctions.

segment(): smooth, normalise, find one seed per cell (regional minima deeper than h), watershed with
1-pixel boundary lines, drop regions that are too small or too large (background, merged cells).
polygons(): the corners of each cell are the junctions -- boundary pixels where three or more cells
meet; each cell's polygon runs through its junctions in angular order around the cell centre. This
matches the Drosophila data used for BioPINN (cells as polygons through their vertices, 4-7 per cell).
"""
import numpy as np
from scipy import ndimage as ndi
from skimage import filters, morphology, segmentation, measure


def normalise(img):
    """Grey image as float in [0, 1] (1st-99.8th percentile stretched)."""
    img = np.asarray(img, dtype=np.float32)
    lo, hi = np.percentile(img, [1, 99.8])
    return np.clip((img - lo) / max(hi - lo, 1e-6), 0, 1)


def segment(img, roi=None, sigma=1.0, h=0.05, min_area=8, max_area=2000, bright_membranes=True):
    """Label image (0 = boundary line or outside), one label per cell.
    img: 2-D grey image; roi: optional boolean mask of the region to analyse;
    sigma: smoothing (px); h: seed depth (fraction of the intensity range);
    min_area / max_area: allowed cell area (px^2); bright_membranes: False for dark membranes on bright cells."""
    g = normalise(img)
    if not bright_membranes:
        g = 1.0 - g
    g = filters.gaussian(g, sigma=sigma) if sigma > 0 else g
    seeds = measure.label(morphology.h_minima(g, h))
    if roi is not None:
        seeds[~roi] = 0
    lab = segmentation.watershed(g, seeds, mask=roi, watershed_line=True)
    areas = np.bincount(lab.ravel())
    bad = (areas < min_area) | (areas > max_area)
    bad[0] = False
    lab[bad[lab]] = 0
    lab, _, _ = segmentation.relabel_sequential(lab)
    return lab


def _neighbour_labels(lab):
    """[9, H, W] labels of each pixel and its 8 neighbours (0 outside the image)."""
    p = np.pad(lab, 1)
    H, W = lab.shape
    return np.stack([p[1 + dy:1 + dy + H, 1 + dx:1 + dx + W] for dy in (-1, 0, 1) for dx in (-1, 0, 1)])


def polygons(lab):
    """For each cell label 1..n: polygon vertices (k x 2 array of x, y, in px) through its junctions,
    whether the cell lies at the edge of the segmented region (it touches the outside / removed regions),
    and its centre (mean of the vertices, as in the Drosophila pipeline; pixel centroid if < 3 vertices)."""
    n = int(lab.max())
    nb = _neighbour_labels(lab)                       # [9, H, W]
    line = lab == 0
    ys, xs = np.nonzero(line)
    L = nb[:, ys, xs].T                               # [m, 9] labels around each boundary-line pixel
    L = np.sort(L, axis=1)
    distinct = (np.diff(L, axis=1) != 0) & (L[:, 1:] > 0)
    n_cells = distinct.sum(axis=1) + (L[:, 0] > 0)
    # a line pixel touches the outside if the outside (label 0 that is not line) is around it: approximate by
    # "0 among neighbours that are not themselves line pixels" -> checked via the edge mask below
    is_junction = n_cells >= 3
    jmask = np.zeros_like(line)
    jmask[ys[is_junction], xs[is_junction]] = True
    comp, ncomp = ndi.label(jmask, structure=np.ones((3, 3)))
    # vertex positions = centroid of each junction cluster; cells around each cluster
    cy, cx = np.array(ndi.center_of_mass(jmask, comp, range(1, ncomp + 1))).T if ncomp else (np.array([]), np.array([]))
    jy, jx = ys[is_junction], xs[is_junction]
    jc = comp[jy, jx] - 1
    Lj = L[is_junction]
    pairs = set()
    for c, row in zip(jc, Lj):
        for v in np.unique(row[row > 0]):
            pairs.add((int(v), int(c)))
    verts = [[] for _ in range(n + 1)]
    for cell, c in pairs:
        verts[cell].append(c)
    # edge cells: touch pixels outside the segmented region (outside roi / removed regions) or the image border
    outside = ndi.binary_opening(lab == 0, structure=np.ones((3, 3)))     # thick zero areas, not 1-px lines
    outside |= np.pad(np.zeros((lab.shape[0] - 2, lab.shape[1] - 2), bool), 1, constant_values=True)
    near_out = ndi.binary_dilation(outside, structure=np.ones((3, 3)), iterations=2)
    edge = np.zeros(n + 1, bool)
    edge[np.unique(lab[near_out & (lab > 0)])] = True
    pix_c = np.array(ndi.center_of_mass(np.ones_like(lab), lab, range(1, n + 1))) if n else np.zeros((0, 2))
    out_poly, centres = [], np.zeros((n, 2))
    for i in range(1, n + 1):
        vs = verts[i]
        if len(vs) >= 3:
            P = np.column_stack([cx[vs], cy[vs]])
            c = P.mean(axis=0)
            P = P[np.argsort(np.arctan2(P[:, 1] - c[1], P[:, 0] - c[0]))]
            out_poly.append(P)
            centres[i - 1] = c
        else:
            out_poly.append(None)
            centres[i - 1] = pix_c[i - 1][::-1]
    return out_poly, edge[1:], centres


def shape_factor(poly):
    """q = perimeter / sqrt(area) of a polygon (k x 2); NaN if degenerate."""
    if poly is None or len(poly) < 3:
        return np.nan
    x, y = poly[:, 0], poly[:, 1]
    A = 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))
    P = np.hypot(np.diff(np.r_[x, x[0]]), np.diff(np.r_[y, y[0]])).sum()
    return P / np.sqrt(A) if A > 0 else np.nan
