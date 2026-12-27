"""Build and embed QGIS line styles in a GeoPackage using only the stdlib."""
from __future__ import annotations

import hashlib
import sqlite3
import uuid
from typing import Iterable, Tuple
from xml.sax.saxutils import quoteattr


def _line_color(layer_name: str) -> Tuple[int, int, int]:
    """Use TopoPro's MD5-derived readable color fallback for each written layer name."""
    digest = hashlib.md5(str(layer_name).encode("utf-8")).digest()
    return tuple(60 + value % 180 for value in digest[:3])


def _color_string(rgb: Tuple[int, int, int]) -> str:
    return ",".join(str(channel) for channel in rgb) + ",255"


def _line_symbol_2d(name: str, rgb: Tuple[int, int, int], width: float) -> str:
    color = _color_string(rgb)
    return (
        f'<symbol type="line" name={quoteattr(str(name))} alpha="1" '
        'clip_to_extent="1" force_rhr="0" is_animated="0" frame_rate="10" '
        'enabled="1" lock_symbol="0">'
        '<layer class="SimpleLine" enabled="1" pass="0" locked="0">'
        '<Option type="Map">'
        f'<Option name="line_color" type="QString" value="{color}"/>'
        f'<Option name="line_width" type="QString" value="{width:g}"/>'
        '<Option name="line_width_unit" type="QString" value="MM"/>'
        '<Option name="line_style" type="QString" value="solid"/>'
        '<Option name="joinstyle" type="QString" value="round"/>'
        '<Option name="capstyle" type="QString" value="round"/>'
        '<Option name="offset" type="QString" value="0"/>'
        '<Option name="use_custom_dash" type="QString" value="0"/>'
        '<Option name="draw_inside_polygon" type="QString" value="0"/>'
        '<Option name="ring_filter" type="QString" value="0"/>'
        '</Option></layer></symbol>'
    )


def _line_symbol_3d(rgb: Tuple[int, int, int], width: float) -> str:
    color = _color_string(rgb)
    return (
        '<symbol type="line" material_type="simpleline">'
        f'<data alt-clamping="absolute" alt-binding="vertex" simple-lines="1" '
        f'width="{width:g}" extrusion-height="0" offset="0"/>'
        f'<material ambient="{color}" diffuse="{color}" '
        'specular="255,255,255,255" shininess="0" opacity="1"/>'
        '<ddp><Option type="Map"/></ddp></symbol>'
    )


def qml_single_line(
    layer_name: str,
    width_2d: float = 1.5,
    width_3d: float = 5.0,
    rgb: Tuple[int, int, int] | None = None,
) -> str:
    """Return a QGIS single-line QML style with 2-D and 3-D renderers."""
    color = rgb or _line_color(layer_name)
    layer_id = uuid.uuid4().hex
    return (
        '<!DOCTYPE qgis PUBLIC \'http://mrcc.com/qgis.dtd\' \'SYSTEM\'>'
        '<qgis version="3.40.0" styleCategories="Symbology|Symbology3D">'
        f'<renderer-3d type="vector" layer="{layer_id}">'
        '<vector-layer-3d-tiling zoom-levels-count="3" show-bounding-boxes="0"/>'
        f'{_line_symbol_3d(color, width_3d)}</renderer-3d>'
        '<renderer-v2 type="singleSymbol" symbollevels="0" enableorderby="0">'
        f'<symbols>{_line_symbol_2d("0", color, width_2d)}</symbols>'
        '<rotation/><sizescale/></renderer-v2></qgis>'
    )


def _ensure_layer_styles_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """CREATE TABLE IF NOT EXISTS layer_styles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            f_table_catalog TEXT(256),
            f_table_schema TEXT(256),
            f_table_name TEXT(256),
            f_geometry_column TEXT(256),
            styleName TEXT(30),
            styleQML TEXT,
            styleSLD TEXT,
            useAsDefault BOOLEAN,
            description TEXT,
            owner TEXT(30),
            ui TEXT(30),
            update_time DATETIME DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
        )"""
    )
    contents_columns = {
        row[1] for row in connection.execute("PRAGMA table_info(gpkg_contents)")
    }
    exists = connection.execute(
        "SELECT 1 FROM gpkg_contents WHERE table_name = ?", ("layer_styles",)
    ).fetchone()
    if not exists:
        values = {
            "table_name": "layer_styles",
            "data_type": "attributes",
            "identifier": "layer_styles",
            "description": "QGIS layer styles",
        }
        columns = [column for column in values if column in contents_columns]
        if "table_name" not in columns or "data_type" not in columns:
            raise sqlite3.DatabaseError("gpkg_contents is missing required columns")
        connection.execute(
            "INSERT INTO gpkg_contents "
            f"({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
            [values[column] for column in columns],
        )


def write_gpkg_line_styles(
    gpkg_path: str,
    line_layers: Iterable[str],
    width_2d: float = 1.5,
    width_3d: float = 5.0,
) -> int:
    """Replace default line styles in a GeoPackage; unknown layers are skipped."""
    with sqlite3.connect(gpkg_path) as connection:
        _ensure_layer_styles_table(connection)
        geometry_columns = {
            table_name: geometry_column
            for table_name, geometry_column in connection.execute(
                "SELECT table_name, column_name FROM gpkg_geometry_columns"
            )
        }
        styled = 0
        for layer_name in dict.fromkeys(str(name) for name in line_layers):
            geometry_column = geometry_columns.get(layer_name)
            if geometry_column is None:
                continue
            qml = qml_single_line(layer_name, width_2d=width_2d, width_3d=width_3d)
            connection.execute(
                "DELETE FROM layer_styles WHERE f_table_name = ?", (layer_name,)
            )
            connection.execute(
                """INSERT INTO layer_styles (
                    f_table_catalog, f_table_schema, f_table_name,
                    f_geometry_column, styleName, styleQML, styleSLD,
                    useAsDefault, description, owner, ui
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "", "", layer_name, geometry_column, layer_name, qml, "",
                    1, "Embedded default CAD line style", "", "",
                ),
            )
            styled += 1
        return styled
