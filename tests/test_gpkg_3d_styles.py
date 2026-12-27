import os
import sqlite3
import tempfile
import unittest
import xml.etree.ElementTree as ET

from services.gpkg_3d_styles import qml_single_line, write_gpkg_line_styles


class Gpkg3DStylesTests(unittest.TestCase):
    def test_qml_contains_2d_and_3d_line_symbols(self):
        qml = qml_single_line("Main", width_2d=1.5, width_3d=5.0, rgb=(60, 120, 180))

        self.assertIn('<renderer-3d type="vector"', qml)
        self.assertIn('alt-binding="vertex"', qml)
        self.assertIn('width="5"', qml)
        self.assertIn('diffuse="60,120,180,255"', qml)
        self.assertIn('<layer class="SimpleLine"', qml)
        self.assertIn('line_width_unit" type="QString" value="MM"', qml)
        self.assertIn('line_width" type="QString" value="1.5"', qml)
        self.assertEqual(ET.fromstring(qml).tag, "qgis")

    def test_creates_styles_table_when_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            gpkg_path = os.path.join(temp_dir, "styles.gpkg")
            with sqlite3.connect(gpkg_path) as connection:
                connection.execute(
                    "CREATE TABLE gpkg_contents (table_name TEXT, data_type TEXT)"
                )
                connection.execute(
                    """CREATE TABLE gpkg_geometry_columns (
                        table_name TEXT, column_name TEXT
                    )"""
                )
                connection.execute(
                    "INSERT INTO gpkg_geometry_columns VALUES ('roads', 'geom')"
                )

            self.assertEqual(write_gpkg_line_styles(gpkg_path, ["roads"]), 1)

            with sqlite3.connect(gpkg_path) as connection:
                row = connection.execute(
                    "SELECT useAsDefault FROM layer_styles WHERE f_table_name='roads'"
                ).fetchone()
                self.assertEqual(row[0], 1)

    def test_write_replaces_defaults_and_skips_unknown_layers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            gpkg_path = os.path.join(temp_dir, "styles.gpkg")
            with sqlite3.connect(gpkg_path) as connection:
                connection.execute(
                    """CREATE TABLE gpkg_contents (
                        table_name TEXT PRIMARY KEY, data_type TEXT NOT NULL,
                        identifier TEXT, description TEXT, last_change DATETIME,
                        srs_id INTEGER
                    )"""
                )
                connection.execute(
                    """CREATE TABLE gpkg_geometry_columns (
                        table_name TEXT, column_name TEXT, geometry_type_name TEXT,
                        srs_id INTEGER, z TINYINT, m TINYINT
                    )"""
                )
                connection.executemany(
                    "INSERT INTO gpkg_contents (table_name, data_type) VALUES (?, ?)",
                    (("roads", "features"), ("parcels", "features")),
                )
                connection.executemany(
                    """INSERT INTO gpkg_geometry_columns
                       (table_name, column_name, geometry_type_name, srs_id, z, m)
                       VALUES (?, ?, 'LINESTRING', 4326, 1, 0)""",
                    (("roads", "geom"), ("parcels", "shape")),
                )
                connection.execute(
                    """CREATE TABLE layer_styles (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        f_table_catalog TEXT, f_table_schema TEXT,
                        f_table_name TEXT, f_geometry_column TEXT,
                        styleName TEXT, styleQML TEXT, styleSLD TEXT,
                        useAsDefault BOOLEAN, description TEXT,
                        owner TEXT, ui TEXT
                    )"""
                )
                connection.execute(
                    """INSERT INTO layer_styles
                       (f_table_name, f_geometry_column, styleName, styleQML, useAsDefault)
                       VALUES ('roads', 'geom', 'old', 'old-style', 1)"""
                )

            count = write_gpkg_line_styles(gpkg_path, ["roads", "parcels", "missing"])

            self.assertEqual(count, 2)
            with sqlite3.connect(gpkg_path) as connection:
                rows = connection.execute(
                    """SELECT f_table_name, f_geometry_column, styleQML, useAsDefault
                       FROM layer_styles ORDER BY f_table_name"""
                ).fetchall()
                self.assertEqual([row[0] for row in rows], ["parcels", "roads"])
                self.assertEqual({row[1] for row in rows}, {"geom", "shape"})
                self.assertTrue(all(row[3] == 1 for row in rows))
                self.assertTrue(all("<renderer-3d" in row[2] for row in rows))
                self.assertEqual(
                    connection.execute(
                        "SELECT data_type FROM gpkg_contents WHERE table_name='layer_styles'"
                    ).fetchone()[0],
                    "attributes",
                )


if __name__ == "__main__":
    unittest.main()
