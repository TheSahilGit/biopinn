"""Reading uploaded images: PNG, JPG and TIFF (8/16/32-bit, first page), and the pixel size stored in TIFFs.

Pixel size is read from (in this order)
  OME-TIFF   PhysicalSizeX (+ PhysicalSizeXUnit) in the OME-XML description
  ImageJ     XResolution with "unit=micron" (or um, nm, mm) in the ImageJ description (Fiji "Set Scale")
  TIFF       XResolution with ResolutionUnit = cm (or inch), only when it is clearly a microscope scale
PNG and JPG carry no reliable scale (their dpi is a printing setting), so they give none.
"""
import re

import numpy as np
from PIL import Image

UNIT_UM = {"micron": 1.0, "microns": 1.0, "um": 1.0, "µm": 1.0, "μm": 1.0, "\\u00b5m": 1.0, "nm": 1e-3,
           "nanometer": 1e-3, "mm": 1e3, "millimeter": 1e3, "cm": 1e4, "m": 1e6}


def open_image(fileobj, max_pixels):
    """PIL image (first page / frame); raises ValueError for unreadable or too large images."""
    try:
        im = Image.open(fileobj)                 # reads only the header: the size is known before decoding
    except Exception:
        raise ValueError("This file could not be read as an image. Please use PNG, JPG or TIFF.")
    if im.width * im.height > max_pixels:
        raise ValueError(f"Image too large ({im.width} x {im.height}). Please crop it to at most "
                         f"{max_pixels / 1e6:.0f} million pixels.")
    try:
        im.seek(0)
        im.load()
    except Exception:
        raise ValueError("This image could not be decoded (unsupported compression or format).")
    return im


def to_grey(im, channel="all"):
    """2-D float32 array from any PIL mode; channel: all (mean of R, G, B), red, green or blue."""
    mode = im.mode
    if mode in ("P", "PA", "CMYK", "YCbCr", "LAB", "HSV"):
        im, mode = im.convert("RGB"), "RGB"
    elif mode in ("1", "LA", "La"):
        im, mode = im.convert("L"), "L"
    a = np.asarray(im)
    if a.ndim == 3:
        a = a[..., :3].astype(np.float32)
        return a.mean(axis=2) if channel == "all" else a[..., {"red": 0, "green": 1, "blue": 2}[channel]]
    return a.astype(np.float32)


def _unit_um(unit):
    """Micrometres per unit, or None. The micro sign is often mangled (e.g. "?m", "\xb5m"), so any other single
    character before "m" is read as micro."""
    u = unit.strip().strip('"').lower()
    if u in UNIT_UM:
        return UNIT_UM[u]
    if len(u) == 2 and u[1] == "m" and u[0] not in "nmckd":
        return 1.0
    return None


def _ratio(v):
    try:
        if isinstance(v, tuple):
            return float(v[0]) / float(v[1]) if len(v) == 2 else float(v[0])
        return float(v)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def pixel_size_um(im):
    """(micrometres per pixel, where it came from) or (None, None)."""
    if im.format != "TIFF" or not hasattr(im, "tag_v2"):
        return None, None
    tags = im.tag_v2
    desc = tags.get(270, "") or ""
    if isinstance(desc, bytes):
        desc = desc.decode("utf-8", "replace")
    m = re.search(r'PhysicalSizeX="([0-9.eE+-]+)"', desc)
    if m:
        unit = re.search(r'PhysicalSizeXUnit="([^"]+)"', desc)
        f = _unit_um(unit.group(1) if unit else "µm")
        if f:
            return _plausible(float(m.group(1)) * f, "OME-TIFF metadata")
    xres = _ratio(tags.get(282))
    if desc.startswith("ImageJ"):
        unit = re.search(r"^unit=(.+)$", desc, re.M)
        f = _unit_um(unit.group(1)) if unit else None
        if f and xres:
            return _plausible(f / xres, "ImageJ / Fiji scale")
        return None, None
    res_unit = tags.get(296)
    if xres and res_unit in (2, 3):
        um = (25400.0 if res_unit == 2 else 1e4) / xres
        if um < 10:                               # 72 or 300 dpi etc. are printing settings, not a scale
            return _plausible(um, "TIFF resolution tags")
    return None, None


def _plausible(um, source):
    return (round(um, 6), source) if 1e-4 < um < 100 else (None, None)
