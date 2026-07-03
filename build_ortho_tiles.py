# -*- coding: utf-8 -*-
"""
build_ortho_tiles.py — Web-Mercator mirror of the Jerusalem muni quarterly
orthophoto, Oranim district only.

The muni tile caches (gisviewer …/Ortho{MM}{YYYY}/MapServer) are EPSG:2039
(ITM) only and the server refuses dynamic reprojection, so they cannot be
used as a Leaflet basemap directly. This script warps them to a standard
XYZ (EPSG:3857) pyramid, pure Python (numpy+pyproj+Pillow — no GDAL):

  for every target 3857 tile (z12–18) intersecting the Oranim bbox:
    project the 256×256 pixel-center grid to ITM, sample the matching
    muni LOD (nearest-neighbor, source res ≈ target res), save as JPEG.

Source tiles are cached on disk (cache/) so re-runs and LOD reuse are cheap.
Output: tiles/{z}/{x}/{y}.jpg  (~4k tiles, ~100MB per quarter, rolling —
each quarterly run REPLACES the pyramid; history stays on the muni server).

Usage:  python build_ortho_tiles.py [OrthoMMYYYY]
        (no arg → auto-detect the newest quarter)
"""
import io, json, math, os, sys, time, urllib.request

import numpy as np
from PIL import Image
from pyproj import Transformer

BASE = "https://gisviewer.jerusalem.muni.il/arcgis/rest/services/{}/MapServer"
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
OUT = os.path.join(HERE, "tiles")

# Oranim district bbox (WGS84) — matches oranim-app parcel_centroids meta
LNG0, LAT0, LNG1, LAT1 = 35.134465, 31.718685, 35.234807, 31.781668
Z_MIN, Z_MAX = 12, 18

# Muni tile scheme (EPSG:2039): origin + resolution per LOD (m/px), 256px
ORIGIN_X, ORIGIN_Y = 205000.0, 645000.0
LOD_RES = [67.73346880027094, 33.86673440013547, 16.933367200067735,
           8.466683600033868, 4.233341800016934, 2.116670900008467,
           1.0583354500042335, 0.5291677250021167, 0.26458386250105836,
           0.13229193125052918, 0.06614596562526459, 0.033072982812632296]

WM = 20037508.342789244  # Web-Mercator half-world
T_3857_2039 = Transformer.from_crs(3857, 2039, always_xy=True)
T_4326_3857 = Transformer.from_crs(4326, 3857, always_xy=True)


def newest_quarter():
    import datetime
    found = None
    for year in range(2025, datetime.date.today().year + 2):
        for mm in ("03", "06", "09", "12"):
            name = f"Ortho{mm}{year}"
            try:
                req = urllib.request.Request(BASE.format(name) + "?f=json",
                                             headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=20) as r:
                    if json.loads(r.read()).get("tileInfo"):
                        found = name
            except Exception:
                pass
    return found


_missing = set()


def src_tile(service, lod, row, col):
    """Fetch (with disk cache) one muni ITM tile as an RGB numpy array."""
    key = f"{service}_{lod}_{row}_{col}"
    path = os.path.join(CACHE, key + ".jpg")
    if key in _missing:
        return None
    if not os.path.exists(path):
        os.makedirs(CACHE, exist_ok=True)
        url = BASE.format(service) + f"/tile/{lod}/{row}/{col}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
            Image.open(io.BytesIO(data)).convert("RGB").save(path, quality=90)
            time.sleep(0.03)  # be polite to the muni server
        except Exception:
            _missing.add(key)
            return None
    try:
        return np.asarray(Image.open(path).convert("RGB"))
    except Exception:
        _missing.add(key)
        return None


def build_target_tile(service, z, x, y, lod):
    """Warp one 3857 tile from the muni ITM cache. Returns PIL Image or None."""
    size = 2 * WM / (2 ** z)
    xmin = -WM + x * size
    ymax = WM - y * size
    px = xmin + (np.arange(256) + 0.5) * size / 256
    py = ymax - (np.arange(256) + 0.5) * size / 256
    gx, gy = np.meshgrid(px, py)
    ix, iy = T_3857_2039.transform(gx, gy)          # ITM coords per pixel
    res = LOD_RES[lod]
    # global source pixel indices
    spx = ((ix - ORIGIN_X) / res).astype(np.int64)
    spy = ((ORIGIN_Y - iy) / res).astype(np.int64)
    out = np.zeros((256, 256, 3), dtype=np.uint8)
    filled = False
    # The ITM↔mercator rotation over Jerusalem is <1°, so the overlapped
    # source tiles form a small axis-aligned range (typically 2×2–3×3).
    for tr in range(int(spy.min() // 256), int(spy.max() // 256) + 1):
        for tc in range(int(spx.min() // 256), int(spx.max() // 256) + 1):
            mask = (spy // 256 == tr) & (spx // 256 == tc)
            if not mask.any():
                continue
            arr = src_tile(service, lod, tr, tc)
            if arr is None:
                continue
            out[mask] = arr[spy[mask] % 256, spx[mask] % 256]
            filled = True
    return Image.fromarray(out) if filled else None


def lod_for_z(z, lat_mid):
    """Smallest-work LOD whose resolution ~matches the tile's ground res."""
    tres = (2 * WM / (2 ** z) / 256) * math.cos(math.radians(lat_mid))
    for i, r in enumerate(LOD_RES):
        if r <= tres * 1.15:
            return i
    return len(LOD_RES) - 1


def main():
    service = sys.argv[1] if len(sys.argv) > 1 else newest_quarter()
    if not service:
        raise SystemExit("no ortho quarter found")
    print("building from", service)
    os.makedirs(CACHE, exist_ok=True)
    x0, y0 = T_4326_3857.transform(LNG0, LAT0)
    x1, y1 = T_4326_3857.transform(LNG1, LAT1)
    lat_mid = (LAT0 + LAT1) / 2
    n_out = 0
    t0 = time.time()
    for z in range(Z_MIN, Z_MAX + 1):
        size = 2 * WM / (2 ** z)
        tx0 = int((x0 + WM) // size); tx1 = int((x1 + WM) // size)
        ty0 = int((WM - y1) // size); ty1 = int((WM - y0) // size)
        lod = lod_for_z(z, lat_mid)
        n = (tx1 - tx0 + 1) * (ty1 - ty0 + 1)
        print(f"z{z}: {n} tiles (source LOD {lod}, {LOD_RES[lod]:.2f} m/px)")
        for x in range(tx0, tx1 + 1):
            d = os.path.join(OUT, str(z), str(x))
            os.makedirs(d, exist_ok=True)
            for y in range(ty0, ty1 + 1):
                img = build_target_tile(service, z, x, y, lod)
                if img is not None:
                    img.save(os.path.join(d, f"{y}.jpg"), quality=82)
                    n_out += 1
    with open(os.path.join(HERE, "quarter.json"), "w", encoding="utf-8") as f:
        json.dump({"service": service,
                   "built_at": time.strftime("%Y-%m-%d")}, f)
    print(f"done: {n_out} tiles in {int(time.time()-t0)}s "
          f"(source fetches cached under cache/)")


if __name__ == "__main__":
    main()
