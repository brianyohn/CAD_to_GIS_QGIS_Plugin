# -*- coding: utf-8 -*-
"""Load written outputs into the current QGIS project, inside one layer group.

Requested by users: many converted layers mixed into the existing layer list
were hard to manage. Layers are now placed in a group named after the CAD file
(at the top of the Layers panel), points above lines above polygons.
QGIS-only: call from the main thread.
"""
from __future__ import annotations

import os
import logging
from typing import Iterable, List, Optional, Tuple

from qgis.core import QgsProject, QgsVectorLayer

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
                _configure_line_layer(v, show_vertices=show_vertices, enable_3d=enable_3d)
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


def _configure_line_layer(layer: QgsVectorLayer, *, show_vertices: bool, enable_3d: bool):
    renderer = layer.renderer()
    symbol = renderer.symbol() if renderer is not None and hasattr(renderer, "symbol") else None
    if symbol is None:
        return

    if show_vertices:
        try:
            from qgis.core import QgsMarkerLineSymbolLayer, QgsMarkerSymbol
            line_symbol = symbol.clone()
            marker_line = QgsMarkerLineSymbolLayer.create({"placement": "vertex", "rotate": "0"})
            marker = QgsMarkerSymbol.createSimple({
                "name": "circle",
                "size": "1.6",
                "color": symbol.color().name(),
                "outline_color": symbol.color().name(),
                "outline_width": "0.25",
            })
            marker_line.setSubSymbol(marker)
            line_symbol.appendSymbolLayer(marker_line)
            renderer.setSymbol(line_symbol)
        except Exception:
            _log.warning("Could not enable vertex markers on layer %s", layer.name(), exc_info=True)

    if enable_3d:
        try:
            from qgis._3d import QgsLine3DSymbol, QgsPhongMaterialSettings, QgsVectorLayer3DRenderer
            line_3d = QgsLine3DSymbol()
            material = QgsPhongMaterialSettings()
            material.setDiffuse(symbol.color())
            line_3d.setMaterial(material)
            line_3d.setWidth(float(symbol.width()))
            layer.setRenderer3D(QgsVectorLayer3DRenderer(line_3d))
        except Exception:
            _log.warning("Could not configure 3D line visualization on layer %s",
                         layer.name(), exc_info=True)


def default_group_name(cad_path: str) -> str:
    return os.path.splitext(os.path.basename(cad_path or ""))[0] or "CAD to GIS"
