"""Cells -> P_fluid per cell.

From an image (analyse):
  1. segment the cells (segment.segment) and build each cell's polygon through its junctions
  2. shape factor q = perimeter / sqrt(area) per cell; cells at the edge of the segmented region are left out
     of the histograms
From ready-made cells (analyse_cells; used for the Drosophila examples, read from .mat files):
  the polygons and q values are given; all cells are used, as in the paper's pipeline.
Then for both:
  3. neighbourhood of a cell = all cells whose centre lies within R of its centre (the cell included);
     R = None (automatic): the R at which the median neighbourhood holds AUTO_CELLS (50) cells; tissues with
     fewer than 3 x 50 cells get a third of their cells (at least AUTO_MIN_CELLS), so the map still varies
  4. P_fluid of the neighbourhood from the 15-network ensemble (model.Ensemble)
"""
import os
import time
import numpy as np
from scipy.spatial import cKDTree

from .model import Ensemble
from .segment import segment, polygons, shape_factor

MODEL_PATH = os.path.join(os.path.dirname(__file__), "..", "model", "biopinn_cumulative.npz")
_ENSEMBLE = None
AUTO_CELLS = 50            # automatic R: cells per neighbourhood (median)
AUTO_MIN_CELLS = 10        # ... but for small tissues at least this many (or all cells if fewer)


def ensemble():
    global _ENSEMBLE
    if _ENSEMBLE is None:
        _ENSEMBLE = Ensemble(MODEL_PATH)
    return _ENSEMBLE


def _predict(centres, q, use, radius_px):
    hoods = cKDTree(centres).query_ball_point(centres, radius_px) if len(centres) else []
    groups = [q[[j for j in h if use[j]]] for h in hoods]
    return ensemble().predict(groups), np.array([len(g) for g in groups])


def auto_target(n):
    """Cells per neighbourhood aimed at when n cells are available: 50, or a third of them for small tissues."""
    return n if n <= AUTO_MIN_CELLS else max(AUTO_MIN_CELLS, min(AUTO_CELLS, n // 3))


def auto_radius_px(centres, use):
    """(R in px, target number of cells): the smallest R at which the median cell has the target number of
    used cells (itself included) within R."""
    pts = np.asarray(centres, float)[np.asarray(use, bool)]
    if len(pts) < 2:
        raise ValueError("Too few complete cells were found to choose the radius automatically.")
    k = auto_target(len(pts))
    tree = cKDTree(pts)
    lo, hi = 0.0, float(np.hypot(*np.ptp(pts, axis=0))) + 1.0     # at hi every cell sees all cells
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if np.median(tree.query_ball_point(pts, mid, return_length=True)) >= k:
            hi = mid
        else:
            lo = mid
    return hi, k


def analyse(img, radius_um=10.0, pixel_um=1.0, roi=None, **seg_kw):
    """From an image. Returns a dict: lab (label image), polys, edge, centres (px), q, p_fluid (per cell, NaN
    where no neighbour has a valid q), n_in_hood, timings and the settings used."""
    t0 = time.time()
    lab = segment(img, roi=roi, **seg_kw)
    t1 = time.time()
    polys, edge, centres = polygons(lab)
    q = np.array([shape_factor(p) for p in polys])
    use = np.isfinite(q) & ~edge
    auto = radius_um is None
    R_px, k = auto_radius_px(centres, use) if auto else (radius_um / pixel_um, None)
    p, n = _predict(centres, q, use, R_px)
    return dict(lab=lab, polys=polys, edge=edge, centres=centres, q=q, p_fluid=p, n_in_hood=n,
                settings=dict(radius_um=R_px * pixel_um, radius_auto=auto, radius_cells=k, pixel_um=pixel_um, radius_px=R_px,
                              source="image", **seg_kw),
                timing=dict(segment=t1 - t0, cells=time.time() - t1))


def analyse_cells(polys, q, centres, radius_um=10.0, pixel_um=1.0, roi=None):
    """From ready-made cells (polygons in px, q, centres in px). roi: optional boolean mask; cells whose centre
    lies outside it are dropped. radius_um=None: automatic radius."""
    t0 = time.time()
    if roi is not None:
        H, W = roi.shape
        cx = np.clip(centres[:, 0].round().astype(int), 0, W - 1)
        cy = np.clip(centres[:, 1].round().astype(int), 0, H - 1)
        keep = roi[cy, cx]
        polys, q, centres = [p for p, k in zip(polys, keep) if k], q[keep], centres[keep]
    auto = radius_um is None
    R_px, k = auto_radius_px(centres, np.isfinite(q)) if auto else (radius_um / pixel_um, None)
    p, n = _predict(centres, q, np.isfinite(q), R_px)
    return dict(lab=None, polys=polys, edge=np.zeros(len(q), bool), centres=centres, q=q, p_fluid=p, n_in_hood=n,
                settings=dict(radius_um=R_px * pixel_um, radius_auto=auto, radius_cells=k, pixel_um=pixel_um, radius_px=R_px,
                              source="cells"),
                timing=dict(cells=time.time() - t0))


def load_cells(path):
    """Ready-made cells saved by tools/make_examples.py: (polygons, q, centres)."""
    d = np.load(path)
    xy, off = d["xy"], d["offsets"]
    polys = [xy[off[i]:off[i + 1]] for i in range(len(off) - 1)]
    return polys, d["q"], d["centres"]
