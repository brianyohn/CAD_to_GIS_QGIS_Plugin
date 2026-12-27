# -*- coding: utf-8 -*-
"""Load written outputs into the current QGIS project, inside one layer group.

Requested by users: many converted layers mixed into the existing layer list
were hard to manage. Layers are now placed in a group named after the CAD file
(at the top of the Layers panel), points above lines above polygons.
QGIS-only: call from the main thread.
"""
from __future__ import annotations

import logging
import os
from typing import Iterable, List, Optional, Tuple

from qgis.core import QgsLineSymbol, QgsProject, QgsVectorLayer

_log = logging.getLogger(__name__)
_GEOM_ORDER = {"POINT": 0, "LINE": 1, "POLYGON": 2}


def _unique_group_name(root, base: str) -> str:
    name, i = base, 2
    while root.findGroup(name) is not None:
        name = f"{base} ({i})"
        i += 1
    return name


def load_outputs(written: Iterable[dict], driver: str, group_name: Optional[str] = None,
                 use_group: bool = True, show_vertices: bool = False,
                 enable_3d: bool = True) -> Tuple[List[QgsVectorLayer], Optional[str]]:
    """Add written layers to the project.

    written:    write_outputs() result dicts ({"path", "layer", "geom", ...})
    driver:     "GPKG" or "ESRI Shapefile"
    group_name: group label (default: name of the CAD file is passed by the caller);
                an existing group with the same name is kept and a numbered one is added
    use_group:  False -> old behaviour (layers added at the top level)
    enable_3d:  retained for compatibility; 3D styling is embedded in GPKG layer_styles
                at write time. Shapefile outputs do not receive embedded 3D styling.

    Returns (loaded layers, name of the group actually created or None).
    """
    project = QgsProject.instance()
    items = sorted(written or [], key=lambda w: (_GEOM_ORDER.get(str(w.get("geom", "")).upper(), 9),
                                                 str(w.get("layer", "")).lower()))
    layers: List[QgsVectorLayer] = []
    for w in items:
        path, name = w.get("path"), w.get("layer")
        if not path or not name:
            continue
        is_gpkg = str(driver).upper() == "GPKG" or str(path).lower().endswith(".gpkg")
        uri = f"{path}|layername={name}" if is_gpkg else path
        v = QgsVectorLayer(uri, str(name), "ogr")
        if v is not None and v.isValid():
            if str(w.get("geom", "")).upper() == "LINE":
                _configure_line_layer(v, show_vertices=show_vertices)
            layers.append(v)
    if not layers:
        return layers, None

    if not use_group:
        for v in reversed(layers):          # each one goes on top -> points end up on top
            project.addMapLayer(v)
        return layers, None

    root = project.layerTreeRoot()
    gname = _unique_group_name(root, group_name or "CAD to GIS")
    group = root.insertGroup(0, gname)
    for v in layers:
        project.addMapLayer(v, False)      # register only, do not add to the tree root
        group.addLayer(v)
    group.setExpanded(True)
    return layers, gname


def _configure_line_layer(layer: QgsVectorLayer, *, show_vertices: bool):
    renderer = layer.renderer()
    symbol = renderer.symbol() if renderer is not None and hasattr(renderer, "symbol") else None
    if not isinstance(symbol, QgsLineSymbol):
        return

    color = _line_symbol_color(symbol)
    if show_vertices:
        if color is None:
            _log.warning("Could not enable vertex markers on layer %s: no valid line color",
                         layer.name())
        else:
            try:
                from qgis.core import QgsMarkerLineSymbolLayer, QgsMarkerSymbol
                line_symbol = symbol.clone()
                marker_line = QgsMarkerLineSymbolLayer.create({"placement": "vertex", "rotate": "0"})
                marker = QgsMarkerSymbol.createSimple({
                    "name": "circle",
                    "size": "1.6",
                    "color": color.name(),
                    "outline_color": color.name(),
                    "outline_width": "0.25",
                })
                marker_line.setSubSymbol(marker)
                line_symbol.appendSymbolLayer(marker_line)
                renderer.setSymbol(line_symbol)
            except Exception:
                _log.warning("Could not enable vertex markers on layer %s", layer.name(), exc_info=True)


def _line_symbol_color(symbol):
    color_getter = getattr(symbol, "color", None)
    if not callable(color_getter):
        return None

    try:
        color = color_getter()
        from qgis.PyQt.QtGui import QColor
        if not isinstance(color, QColor):
            original_color = color
            try:
                color = QColor(color)
            except (TypeError, ValueError):
                name_getter = getattr(original_color, "name", None)
                if not callable(name_getter):
                    return None
                color = QColor(name_getter())
            if not color.isValid():
                name_getter = getattr(original_color, "name", None)
                if callable(name_getter):
                    color = QColor(name_getter())
        return color if color.isValid() else None
    except (ImportError, TypeError, ValueError):
        return None


def default_group_name(cad_path: str) -> str:
    return os.path.splitext(os.path.basename(cad_path or ""))[0] or "CAD to GIS"
