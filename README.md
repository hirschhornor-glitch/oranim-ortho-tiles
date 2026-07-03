# oranim-ortho-tiles

Web-Mercator (EPSG:3857) XYZ mirror of the **Jerusalem municipality quarterly
orthophoto**, clipped to the Oranim district, for use as a Leaflet basemap in
[oranim-map](https://github.com/hirschhornor-glitch/oranim-map).

Why this exists: the muni tile caches (`gisviewer …/Ortho{MM}{YYYY}`) are
EPSG:2039-only and the server refuses dynamic reprojection, so they cannot be
consumed directly by a Web-Mercator Leaflet map. `build_ortho_tiles.py` warps
them (pure Python — numpy/pyproj/Pillow) into a standard `tiles/{z}/{x}/{y}.jpg`
pyramid, zoom 12–18 (~0.6 m/px), ~4k tiles ≈ 100 MB.

- Served from the `gh-pages` branch:
  `https://hirschhornor-glitch.github.io/oranim-ortho-tiles/tiles/{z}/{x}/{y}.jpg`
- `quarter.json` records which quarter is published.
- The monthly Action probes for a new quarter and rebuilds only when one
  appears; each publish is a single orphan commit (rolling latest quarter —
  older quarters remain available on the muni server, viewable in the app's
  "תצ"א רבעונית" compare tool).

צילומים: © עיריית ירושלים.
