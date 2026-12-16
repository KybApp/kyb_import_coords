"""Run with the QGIS Python launcher: python-qgis -m unittest discover -s tests."""

import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.gui import QgsMapCanvas, QgsMessageBar
from qgis.PyQt.QtCore import QPoint, Qt
from qgis.PyQt.QtTest import QTest
from qgis.PyQt.QtWidgets import QDialog, QMainWindow, QTreeWidget

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
dialog = importlib.import_module(f"{ROOT.name}.dialog")


class Interface:
    def __init__(self):
        self.canvas = QgsMapCanvas()
        self.canvas.resize(640, 480)
        self.canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
        self.canvas.setExtent(QgsRectangle(-10000, -10000, 10000, 10000))
        self.bar = QgsMessageBar()

    def mainWindow(self):
        return None

    def mapCanvas(self):
        return self.canvas

    def messageBar(self):
        return self.bar


class PreviewImportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QgsApplication([], True)
        cls.app.initQgis()

    def setUp(self):
        self.iface = Interface()
        with patch.object(dialog.ImportDialog, "_load_settings"):
            self.ui = dialog.ImportDialog(self.iface)
        settings = patch.object(self.ui, "_save_settings")
        settings.start()
        self.addCleanup(settings.stop)
        self.ui.crs_widget.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
        self.ui.show()
        self.app.processEvents()

    def tearDown(self):
        self.ui.map_canvas.stopRendering()
        self.iface.canvas.stopRendering()
        self.ui.deleteLater()
        self.iface.canvas.deleteLater()
        QgsProject.instance().clear()
        self.app.processEvents()

    def select_geometry(self, name):
        label = dialog.tr("KYB", name)
        index = self.ui.geom_combo.findText(label)
        self.assertGreaterEqual(index, 0, name)
        self.ui.geom_combo.setCurrentIndex(index)

    def insert(self, modifier=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(self.ui.preview, Qt.Key.Key_Insert, modifier)

    def test_note_and_keyboard_insertion(self):
        self.assertEqual(
            self.ui.minimum_points_note.objectName(), self.ui.crs_warning.objectName()
        )
        for name, minimum in (
            ("Линия", 2),
            ("Мультилиния", 2),
            ("Полигон", 3),
            ("Многоконтурный полигон", 3),
        ):
            with self.subTest(name=name):
                self.ui.on_clear()
                self.select_geometry(name)
                self.insert()
                self.assertEqual(self.ui.preview.rowCount(), 1)
                self.assertFalse(self.ui.minimum_points_note.isHidden())
                self.assertTrue(
                    self.ui.minimum_points_note.text().endswith(str(minimum))
                )
                first = self.ui.rows[0]
                self.insert(Qt.KeyboardModifier.ControlModifier)
                self.assertIs(self.ui.rows[0], first)
                if minimum == 3:
                    self.assertFalse(self.ui.minimum_points_note.isHidden())
                    self.insert()
                self.assertEqual(len(self.ui.rows), minimum)
                self.assertTrue(self.ui.minimum_points_note.isHidden())
                self.ui._preview_delete_row(self.ui.preview.currentRow())
                self.assertFalse(self.ui.minimum_points_note.isHidden())
                self.assertFalse(self.ui.full_extent_button.isEnabled())
        self.select_geometry("Точка")
        self.assertTrue(self.ui.minimum_points_note.isHidden())

    def test_existing_layer_hint(self):
        layer = QgsVectorLayer("Point?crs=EPSG:4326", "points", "memory")
        QgsProject.instance().addMapLayer(layer)
        self.select_geometry("Полигон")
        warning = self.ui.existing_layer_warning
        self.assertTrue(warning.isHidden())

        self.ui.rb_existing_layer.setChecked(True)
        expected = dialog.tr(
            "ImportDialog", "Проверьте тип геометрии или создайте новый слой..."
        )
        self.assertFalse(warning.isHidden())
        self.assertEqual(warning.text(), expected)
        self.ui.on_import()
        self.assertEqual(warning.text(), expected)

        self.select_geometry("Точка")
        self.assertEqual(self.ui.layer_combo.currentData(), layer.id())
        self.assertTrue(warning.isHidden())
        self.select_geometry("Полигон")
        self.assertFalse(warning.isHidden())
        self.ui.rb_new_layer.setChecked(True)
        self.assertTrue(warning.isHidden())

    def set_coordinates(self, pairs):
        for row, pair in enumerate(pairs):
            for col, value in enumerate(pair, 2):
                visible = self.ui._preview_map.index((0, row))
                self.ui.preview.item(visible, col).setText(str(value))

    def test_full_extent_and_incomplete_polygon(self):
        self.select_geometry("Полигон")
        self.insert()
        self.insert()
        self.insert()
        self.set_coordinates([(10, 20), (11, 20)])
        self.assertFalse(self.ui.full_extent_button.isEnabled())
        self.assertEqual(self.ui.preview.rowCount(), 3)
        self.set_coordinates([(10, 20), (11, 20), (10, 21)])
        self.assertTrue(self.ui.full_extent_button.isEnabled())
        self.assertFalse(self.ui.full_extent_button.icon().isNull())
        original = self.ui.map_canvas.extent()
        main = self.iface.canvas.extent()
        self.ui.map_canvas.setExtent(QgsRectangle(50, 50, 60, 60))
        self.ui.full_extent_button.click()
        self.assertEqual(self.ui.map_canvas.extent(), original)
        self.assertEqual(self.iface.canvas.extent(), main)
        self.ui.on_clear()
        self.assertFalse(self.ui.full_extent_button.isEnabled())

    def test_full_extent_button_padding(self):
        canvas = self.ui.map_canvas
        button = self.ui.full_extent_button
        for width in (1240, 1450):
            self.ui.resize(width, 820)
            self.app.processEvents()
            origin = button.mapTo(canvas.parentWidget(), QPoint()) - canvas.pos()
            self.assertEqual(origin.y(), 10)
            self.assertEqual(canvas.width() - origin.x() - button.width(), 10)

    def test_file_selector_reserves_space_for_data(self):
        folder = "C:/" + "/".join(["very-long-folder-name"] * 15)

        def inspect(selector):
            selector.show()
            self.app.processEvents()
            tree = selector.findChild(QTreeWidget)
            self.assertGreaterEqual(selector.minimumWidth(), 960)
            visible_data = tree.viewport().width() - tree.columnViewportPosition(1)
            self.assertGreaterEqual(visible_data, 350)
            group = tree.topLevelItem(0)
            self.assertEqual(group.toolTip(0), folder)
            self.assertEqual(group.child(0).text(1), "11, 22, 33")
            selector.hide()
            return QDialog.DialogCode.Accepted

        with patch.object(QDialog, "exec", inspect):
            selected = self.ui._show_file_list_dialog(
                [(f"{folder}/data.csv", "data")],
                "Files",
                "File",
                lambda _: "11, 22, 33",
            )
        self.assertEqual(selected, ["data"])

    def test_single_point_import_in_a_different_map_crs(self):
        self.select_geometry("Точка")
        self.insert()
        self.set_coordinates([(10, 20)])
        self.ui.layer_name_edit.setText("regression point")
        with patch.object(self.ui, "_check_crs", return_value=True):
            self.ui.on_import()
        (layer,) = QgsProject.instance().mapLayersByName("regression point")
        self.assertEqual(layer.featureCount(), 1)
        point = next(layer.getFeatures()).geometry().asPoint()
        transform = QgsCoordinateTransform(
            layer.crs(),
            self.iface.canvas.mapSettings().destinationCrs(),
            QgsProject.instance(),
        )
        extent = self.iface.canvas.extent()
        self.assertTrue(extent.contains(transform.transform(point)), extent.toString())

    def test_rejected_provider_write(self):
        provider = Mock()
        provider.addFeatures.return_value = (False, [])
        layer = Mock()
        layer.dataProvider.return_value = provider
        self.assertFalse(self.ui._fill_layer(layer, [QgsFeature()]))
        layer.updateExtents.assert_not_called()

    def test_geopackage_round_trip_and_save_error(self):
        self.select_geometry("Точка")
        self.insert()
        self.set_coordinates([(10, 20)])
        self.ui.layer_name_edit.setText("saved point")
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir, "points.gpkg")
            self.ui.cb_save_file.setChecked(True)
            self.ui.save_path_edit.setText(str(path.parent / "missing" / path.name))
            with patch.object(dialog, "_msg_critical") as error:
                self.ui.on_import()
            error.assert_called_once()
            self.assertFalse(QgsProject.instance().mapLayers())
            self.ui.save_path_edit.setText(str(path))
            self.ui.on_import()
            (layer,) = QgsProject.instance().mapLayersByName("saved point")
            self.assertEqual(layer.providerType(), "ogr")
            self.assertEqual(layer.featureCount(), 1)
            QgsProject.instance().clear()

    def test_spatial_table_rejects_insert(self):
        self.ui._is_spatial_input = True
        self.insert()
        self.assertFalse(self.ui.data_blocks)
        self.assertFalse(self.ui._manual_entry)

    def test_non_finite_coordinates_are_rejected(self):
        self.insert()
        for value in ("nan", "inf", "-inf", "1e9999"):
            with self.subTest(value=value):
                self.set_coordinates([(value, 20)])
                self.assertFalse(self.ui.full_extent_button.isEnabled())
                self.assertEqual(self.ui.preview.rowCount(), 1)
                with self.assertRaises(ValueError):
                    self.ui._get_xy(self.ui.rows[0])

    def test_plugin_lifecycle(self):
        plugin_module = importlib.import_module(ROOT.name)
        main_window = QMainWindow()
        iface = Mock()
        iface.mainWindow.return_value = main_window
        plugin = plugin_module.classFactory(iface)
        plugin.initGui()
        try:
            iface.addPluginToMenu.assert_called_once()
            self.assertIn(plugin.action, plugin.toolbar.actions())
        finally:
            plugin.unload()
        iface.removePluginMenu.assert_called_once()
        self.assertNotIn(plugin.action, plugin.toolbar.actions())
