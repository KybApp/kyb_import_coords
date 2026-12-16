# KYB_import_coords — плагин импорта пространственных данных для QGIS.
# Copyright (C) 2026 Шершавин Д.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.

# -*- coding: utf-8 -*-
"""
Диалог импорта координат в QGIS.

Главное окно плагина: загрузка данных из файла/буфера, автоопределение
формата координат и разделителя, предпросмотр в таблице и на карте,
сборка векторных слоёв и сохранение в GeoPackage.

Совместимость: QGIS 3.28+ и 4.x. Qt5 и Qt6 отличаются путями
к некоторым константам — все такие места собраны в блоке
совместимости ниже.
"""

import csv
import math
import os
import re
import zipfile
from collections import Counter

from qgis.PyQt.QtCore import (
    QEvent,
    QItemSelection,
    QItemSelectionModel,
    QRectF,
    Qt,
    QUrl,
)
from qgis.PyQt.QtGui import (
    QBrush,
    QColor,
    QDesktopServices,
    QFont,
    QPainter,
    QPen,
)

# ---------- Qt: виджеты и утилиты ----------
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .i18n import tr

# QVariant есть в PyQt5 (QGIS 3.x), но удалён в PyQt6 (QGIS 4.x).
# В PyQt6 эквивалент — QMetaType.Type.*.
try:
    from qgis.PyQt.QtCore import QVariant

    T_STRING = QVariant.String
    T_DOUBLE = QVariant.Double
    T_INT = QVariant.Int
except (ImportError, AttributeError):
    from qgis.PyQt.QtCore import QMetaType

    T_STRING = QMetaType.Type.QString
    T_DOUBLE = QMetaType.Type.Double
    T_INT = QMetaType.Type.Int

# ---------- QGIS: работа со слоями, геометрией, стилями ----------
from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsFeature,
    QgsFeatureSink,
    QgsField,
    QgsFillSymbol,
    QgsGeometry,
    QgsMarkerSymbol,
    QgsMessageLog,
    QgsPalLayerSettings,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsSettings,
    QgsTextFormat,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
    QgsWkbTypes,
)
from qgis.gui import QgsMapCanvas, QgsProjectionSelectionWidget, QgsRubberBand

# ---------- Qt-константы (scoped enums, PyQt5 5.15+ / PyQt6) ----------
_QPAINTER_ANTIALIASING = QPainter.RenderHint.Antialiasing
_QT_HORIZONTAL = Qt.Orientation.Horizontal
_QT_VERTICAL = Qt.Orientation.Vertical
_QT_CUSTOM_CONTEXT_MENU = Qt.ContextMenuPolicy.CustomContextMenu
_QT_ALIGN_LEFT_BOTTOM = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom
_QT_ALIGN_LEFT_TOP = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
_QT_COLOR_ALPHA = QColorDialog.ColorDialogOption.ShowAlphaChannel

_QT_BTN_OK = QDialogButtonBox.StandardButton.Ok
_QT_BTN_CANCEL = QDialogButtonBox.StandardButton.Cancel
_QT_BTN_ROLE_RESET = QDialogButtonBox.ButtonRole.ResetRole
_QT_ITEM_EDITABLE = Qt.ItemFlag.ItemIsEditable
_QEVENT_MOUSE_PRESS = QEvent.Type.MouseButtonPress
_QT_RIGHT_BUTTON = Qt.MouseButton.RightButton
_QT_KEY_INSERT = Qt.Key.Key_Insert
_QT_KEY_C = Qt.Key.Key_C
_QT_KEY_UP = Qt.Key.Key_Up
_QT_KEY_DOWN = Qt.Key.Key_Down
_QT_CONTROL_MODIFIER = Qt.KeyboardModifier.ControlModifier
_QT_SELECT_FLAG = QItemSelectionModel.SelectionFlag.Select

# ---------- QGIS-константы (scoped enums, QGIS 3.28+ / 4.x) ----------
_QgsWkbTypesType_Point = QgsWkbTypes.Type.Point
_QgsWkbTypesType_LineString = QgsWkbTypes.Type.LineString
_QgsWkbTypesType_MultiLineString = QgsWkbTypes.Type.MultiLineString
_QgsWkbTypesType_Polygon = QgsWkbTypes.Type.Polygon
_QgsWkbTypesType_MultiPolygon = QgsWkbTypes.Type.MultiPolygon

_QgsWkbTypesGeom_Point = QgsWkbTypes.GeometryType.PointGeometry
_QgsWkbTypesGeom_Line = QgsWkbTypes.GeometryType.LineGeometry
_QgsWkbTypesGeom_Polygon = QgsWkbTypes.GeometryType.PolygonGeometry

_QMessageBox_Yes = QMessageBox.StandardButton.Yes
_QMessageBox_No = QMessageBox.StandardButton.No

_QgsVectorFileWriter_Action = (
    QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
)
_QgsVectorFileWriter_Error = QgsVectorFileWriter.WriterError.NoError

_QColor_HexArgb = QColor.NameFormat.HexArgb

# ============================================================
# КОНСТАНТЫ
# ============================================================

DELIMS = {
    "авто": None,
    "таб": "\t",
    "запятая": ",",
    "точка с запятой": ";",
    "пробел": " ",
}

ENCODINGS = ["UTF-8", "CP1251", "UTF-16"]
GEOMS = ["Точка", "Линия", "Мультилиния", "Полигон", "Многоконтурный полигон"]
ORDERS = ["Широта, Долгота", "Долгота, Широта"]
AXES = ["Север, Восток", "Восток, Север"]
POLY_STYLES = ["Контур", "Заливка", "Контур + заливка"]
VNUM_MODES = ["Авто (по объектам)", "Авто (сквозная)", "Из колонки"]

GEOM_URI = {
    "Точка": "Point",
    "Линия": "LineString",
    "Мультилиния": "MultiLineString",
    "Полигон": "Polygon",
    "Многоконтурный полигон": "MultiPolygon",
}
GEOM_WKB = {
    "Точка": _QgsWkbTypesType_Point,
    "Линия": _QgsWkbTypesType_LineString,
    "Мультилиния": _QgsWkbTypesType_MultiLineString,
    "Полигон": _QgsWkbTypesType_Polygon,
    "Многоконтурный полигон": _QgsWkbTypesType_MultiPolygon,
}

HMS_RE = re.compile(
    r'^(-?\d+(?:[.,]\d+)?)°(\d+(?:[.,]\d+)?)[\'′](\d+(?:[.,]\d+)?)["″]$'
)

# Ручной ввод ГГММСС через пробел: "55 36 23.589".
HMS_SPACE_RE = re.compile(
    r"^\s*(-?\d+(?:[.,]\d+)?)[\s]+(\d+(?:[.,]\d+)?)[\s]+(\d+(?:[.,]\d+)?)\s*$"
)

FMT_DECIMAL = "decimal"
FMT_HMS_ONE = "hms_one"
FMT_HMS_THREE = "hms_three"

# В Qt5 (QGIS 3.x) — QComboBox.AdjustToContents.
# В Qt6 (QGIS 4.x) — QComboBox.SizeAdjustPolicy.AdjustToContents.
# Пробуем новый путь, при неудаче — старый.
COL_COMBO_POLICY = QComboBox.SizeAdjustPolicy.AdjustToContents
COL_COMBO_MIN_CHARS = 12

NUM_MIN = 2
NUM_RATIO_MIN = 0.4

# Сколько вершин показывать от каждого объекта.
# Остальные сворачиваются в строку «... ещё N скрыто ...».
MAX_VERTICES_PER_OBJECT = 80

# Сколько объектов показывать в таблице предпросмотра.
# Остальные строки сворачиваются в «... скрыто строк: N ...».
MAX_PREVIEW_OBJECTS = 100

SUPPORTED_FILE_EXT = {
    ".csv",
    ".txt",
    ".tab",
    ".xls",
    ".xlsx",
    ".ods",
    ".shp",
    ".geojson",
    ".json",
    ".kml",
    ".gpkg",
}

SETTINGS_PREFIX = "KYB_import_coords/"

# Стиль красной рамки для полей с ошибкой. Держим в одном месте,
# чтобы визуально все проблемные поля выглядели одинаково.
ERROR_STYLE_QLE = "QLineEdit { border: 2px solid #cc0000; background: #fff5f5; }"
ERROR_STYLE_FRAME = (
    "QFrame#crs_frame { border: 2px solid #cc0000; border-radius: 3px; }"
)
ERROR_STYLE_COMBO = "QComboBox { border: 2px solid #cc0000; background: #fff5f5; }"


# ============================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================================


def _num(s):
    """Приводит строку к float.

    Принимает запятую как десятичный разделитель.
    Возвращает None, если значение не является числом.

    Пример:
        _num("55,72") -> 55.72
        _num("abc")   -> None
    """
    if s is None:
        return None
    s = str(s).strip().replace(",", ".")
    if not s:
        return None
    try:
        value = float(s)
    except (ValueError, TypeError):
        return None
    return value if math.isfinite(value) else None


def _is_num_or_hms(c):
    """Проверяет, похоже ли значение на число или на ГМС."""
    c = str(c).strip()
    if not c:
        return False
    if _num(c) is not None:
        return True
    v, _ = parse_hms_one(c)
    return v is not None


def _hms_to_dec(d, mi, s):
    """Переводит градусы-минуты-секунды в десятичные градусы.

    Параметры:
        d  — целые градусы (отрицательные для W/S)
        mi — минуты (0..59.999)
        s  — секунды (0..59.999)

    Возвращает (значение, None) или (None, 'сообщение об ошибке').
    """
    if mi >= 60:
        return None, tr("KYB", "минуты = {value} (должны быть < 60)").format(value=mi)
    if s >= 60:
        return None, tr("KYB", "секунды = {value} (должны быть < 60)").format(value=s)
    sign = -1 if d < 0 else 1
    return sign * (abs(d) + mi / 60.0 + s / 3600.0), None


def parse_hms_one(text):
    """Разбирает ГМС в формате одной ячейки.

    Пример корректного значения: 55°43'28.05" или 55°43'28,05"
    Пробелы внутри ГМС не допускаются.
    """
    text = (text or "").strip()
    m = HMS_RE.match(text)
    if not m:
        example = "55°43'28.05\"  " + tr("KYB", "или") + "  55\t43\t28.05"
        return None, tr("KYB", "не похоже на ГМС. Пример: {example}").format(
            example=example
        )
    d = _num(m.group(1))
    mi = _num(m.group(2))
    s = _num(m.group(3))
    if d is None or mi is None or s is None:
        return None, tr("KYB", "не число внутри ГМС")
    val, err = _hms_to_dec(d, mi, s)
    # Сохраняем знак при «-0°» (в float -0.0 не < 0).
    if val is not None and m.group(1).strip().startswith("-"):
        val = -abs(val)
    return val, err


def _hms_canonical(d_text, m_text, s_text):
    """Собирает каноническую строку ГГММСС вида 55°36'23.589".

    Возвращает строку или None, если минуты/секунды вне диапазона.
    Секунды не округляются — остаются как введены (запятая → точка).
    """
    d = _num(d_text)
    mi = _num(m_text)
    s = _num(s_text)
    if d is None or mi is None or s is None:
        return None
    _val, err = _hms_to_dec(d, mi, s)
    if err is not None:
        return None

    sign = "-" if str(d_text).strip().startswith("-") else ""
    deg_abs = abs(d)
    if float(deg_abs).is_integer():
        deg_str = str(int(deg_abs))
    else:
        deg_str = str(deg_abs).replace(",", ".")
    if float(mi).is_integer():
        min_str = f"{int(mi):02d}"
    else:
        min_str = str(mi).replace(",", ".")
    sec_str = str(s_text).strip().replace(",", ".")
    return f"{sign}{deg_str}°{min_str}'{sec_str}\""


def normalize_hms_input(text):
    """Нормализует ручной ввод ГГММСС к виду 55°36'23.589".

    Принимает:
        • "55 36 23.589" — через пробел (или табы);
        • "55°36'23,589\"" — уже с символами.
    Возвращает нормализованную строку или None, если значение
    некорректно (тогда ячейку оставляем как есть для исправления).
    """
    text = (text or "").strip()
    if not text:
        return None
    m = HMS_RE.match(text)
    if m:
        return _hms_canonical(m.group(1), m.group(2), m.group(3))
    m = HMS_SPACE_RE.match(text)
    if m:
        return _hms_canonical(m.group(1), m.group(2), m.group(3))
    return None


def _parse_decimal_or_hms(text):
    """Единый разбор координаты: число или ГМС (по содержимому ячейки).

    Порядок: сначала пробуем как число (десятичные), затем как ГМС
    (с символами градусов/минут/секунд или через пробел).

    Возвращает (float, None) или (None, сообщение об ошибке).
    Настройка отображения координат здесь не участвует — она влияет
    только на результирующие колонки.
    """
    text = (text or "").strip()
    if not text:
        return None, tr("KYB", "пустое значение")
    v = _num(text)
    if v is not None:
        return v, None
    canon = normalize_hms_input(text)
    if canon is not None:
        return parse_hms_one(canon)
    return None, tr("KYB", "не похоже на координату")


def _parse_coord_value(text):
    """Числовое значение координаты из ячейки (десятичное или ГМС).

    Возвращает float или None. Используется для проверки единиц
    по введённым вручную значениям.
    """
    v, _err = _parse_decimal_or_hms(text)
    return v


_ID_HEADER_TOKENS = {"номер", "no", "id", "n", "индекс", "порядок"}
_X_HEADER_TOKENS = {"x", "lon", "lng", "longitude", "долгота", "восток", "east"}
_Y_HEADER_TOKENS = {"y", "lat", "latitude", "широта", "север", "north"}


def _header_coord_role(name):
    """Роль колонки по заголовку: 'x', 'y', 'id' или None."""
    text = str(name).strip().lower().replace("ё", "е")
    tokens = set(re.findall(r"[a-zа-я0-9]+", text))
    has_x = bool(tokens & _X_HEADER_TOKENS)
    has_y = bool(tokens & _Y_HEADER_TOKENS)
    if has_x and not has_y:
        return "x"
    if has_y and not has_x:
        return "y"
    if "№" in text or tokens & _ID_HEADER_TOKENS:
        return "id"
    return None


def _looks_like_counter_col(sample, j):
    """Похожа ли колонка на счётчик (целые 1, 2, 3, ... подряд)."""
    nums = []
    for r in sample[:30]:
        if j >= len(r):
            continue
        v = _num(r[j])
        if v is None or not float(v).is_integer():
            return False
        nums.append(int(v))
    if len(nums) < 3:
        return False
    return all(nums[i + 1] == nums[i] + 1 for i in range(len(nums) - 1))


def _first_data_line(text, max_lines=50):
    """Возвращает первую строку текста, где удалось распознать пару
    координат (пропуская заголовки и пустые строки).

    Используется в окне выбора файлов из ZIP, чтобы показать пример
    данных. Возвращает строку как в файле или None.
    """
    if not text:
        return None
    count = 0
    for raw_line in text.splitlines():
        if count >= max_lines:
            break
        line = raw_line.strip()
        if not line:
            continue
        count += 1
        # Разбиваем строку по возможным разделителям.
        for delim in ("\t", ";", ","):
            cells = line.split(delim) if delim in line else None
            if cells is None:
                continue
            nums = [c.strip() for c in cells if c.strip()]
            # Ищем пару подряд идущих числовых/ГМС значений.
            coord_hits = [c for c in nums if _parse_coord_value(c) is not None]
            if len(coord_hits) >= 2:
                return line
        # Пробельное разделение (ГМС через пробел / несколько колонок).
        nums = line.split()
        coord_hits = [c for c in nums if _parse_coord_value(c) is not None]
        if len(coord_hits) >= 2:
            return line
    return None


def _delim_display(name):
    return tr("KYB", name)


def _delim_key(display_text):
    for key in DELIMS:
        if _delim_display(key) == display_text:
            return key
    return "авто"


def _geom_display(name):
    return tr("KYB", name)


def _geom_key(display_text):
    for key in GEOMS:
        if _geom_display(key) == display_text:
            return key
    return GEOMS[0]


def _poly_style_key(display_text):
    for key in POLY_STYLES:
        if tr("KYB", key) == display_text:
            return key
    return POLY_STYLES[0]


def _order_key(display_text):
    for key in ORDERS:
        if tr("KYB", key) == display_text:
            return key
    return ORDERS[0]


def _axes_key(display_text):
    for key in AXES:
        if tr("KYB", key) == display_text:
            return key
    return AXES[0]


def _vnum_mode_key(display_text):
    for key in VNUM_MODES:
        if tr("KYB", key) == display_text:
            return key
    return VNUM_MODES[0]


def _fmt_labels():
    return {
        FMT_DECIMAL: tr("KYB", "Десятичные"),
        FMT_HMS_ONE: tr("KYB", "ГМС в одной колонке"),
        FMT_HMS_THREE: tr("KYB", "ГМС в трёх колонках"),
    }


def _apply_polygon_style(
    layer, style_name, outline_color=None, outline_width=None, fill_color=None
):
    """Задаёт стиль полигона: контур, заливка или оба.

    Параметры:
        layer          — QgsVectorLayer с полигональной геометрией.
        style_name     — одна из строк POLY_STYLES.
        outline_color  — QColor обводки (или None — чёрный).
        outline_width  — толщина обводки в pt (или None — 0.5).
        fill_color     — QColor заливки (или None — серый 128).

    Значения по умолчанию рассчитаны на обычный вид в проекте,
    где стиль превью (ярко-красный) не нужен.
    """
    oc = outline_color or QColor(0, 0, 0, 255)
    ow = outline_width if outline_width is not None else 0.5
    fc = fill_color or QColor(150, 150, 150, 128)

    label_outline = tr("KYB", "Контур")
    label_fill = tr("KYB", "Заливка")

    if style_name == label_outline:
        props = {
            "style": "no",
            "outline_style": "solid",
            "outline_color": oc.name(_QColor_HexArgb),
            "outline_width": str(ow),
        }
    elif style_name == label_fill:
        props = {
            "style": "solid",
            "color": fc.name(_QColor_HexArgb),
            "outline_style": "no",
        }
    else:
        props = {
            "style": "solid",
            "color": fc.name(_QColor_HexArgb),
            "outline_style": "solid",
            "outline_color": oc.name(_QColor_HexArgb),
            "outline_width": str(ow),
        }

    symbol = QgsFillSymbol.createSimple(props)
    layer.renderer().setSymbol(symbol)
    layer.triggerRepaint()


def _enable_number_labels(layer, color="0,0,0,255", size=9):
    """Включает подписи по атрибуту 'num' на слое.

    Параметры:
        layer — QgsVectorLayer с полем 'num'
        color — цвет текста 'R,G,B,A'
        size  — размер шрифта в пунктах

    Обязательно вызываем setLabelsEnabled(True) после setLabeling —
    иначе в некоторых сборках QGIS подписи не отображаются.
    """
    settings = QgsPalLayerSettings()
    settings.fieldName = "num"
    settings.isExpression = False
    try:
        settings.enabled = True
    except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
        _log_ignored_exception(e, "некритичная ошибка")

    fmt = QgsTextFormat()
    fmt.setSize(size)
    try:
        fmt.setColor(QColor(color))
    except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
        _log_ignored_exception(e, "некритичная ошибка")
    settings.setFormat(fmt)

    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    layer.setLabelsEnabled(True)
    layer.triggerRepaint()


def _extend(rect, bb):
    """Расширяет прямоугольник rect до охвата bb.

    Отдельная функция, потому что combineExtentWith мутирует объект,
    а в цикле по геометриям удобнее работать без мутации.
    """
    r = QgsRectangle(rect)
    r.combineExtentWith(bb)
    return r


def _geom_area_m2(geom, units):
    """Считает площадь геометрии в квадратных метрах.

    Параметры:
        geom  — QgsGeometry (полигон или мультиполигон)
        units — 'degrees' или 'meters'

    Логика:
        - для метровых СК — geom.area() уже в м²;
        - для градусных — переводим по Web Mercator: площадь
          в градусах² умножаем на (R·π/180)² и на cos(φ) центроида,
          компенсируя искажение проекции. Это приближение верно
          для небольших объектов (км-масштаб).

    Возвращает float в м² (0.0 при ошибке).
    """
    try:
        if units == "degrees":
            R = 6378137.0
            deg2m = R * math.pi / 180.0
            c = geom.centroid().asPoint()
            cos_lat = math.cos(math.radians(c.y()))
            return geom.area() * (deg2m**2) * cos_lat
        return geom.area()
    except (ValueError, TypeError, AttributeError, RuntimeError):
        return 0.0


def _geom_length_m(geom, units):
    """Считает длину/периметр геометрии в метрах.

    Параметры:
        geom  — QgsGeometry
        units — 'degrees' или 'meters'

    Логика:
        - для метровых СК — geom.length() уже в м;
        - для градусных — идём по сегментам, каждый переводим
          через R·cos(φ)·π/180 для долготы и R·π/180 для широты,
          складываем по теореме Пифагора.

    Возвращает float в м (0.0 при ошибке).
    """
    try:
        if units != "degrees":
            return geom.length()

        R = 6378137.0
        deg2m = R * math.pi / 180.0

        if geom.isMultipart():
            total = 0.0
            for part in geom.asGeometryCollection():
                total += _geom_length_m(part, units)
            return total

        pts = list(geom.vertices())
        total = 0.0
        for i in range(len(pts) - 1):
            p1, p2 = pts[i], pts[i + 1]
            lat_c = math.radians((p1.y() + p2.y()) / 2.0)
            dx = (p2.x() - p1.x()) * deg2m * math.cos(lat_c)
            dy = (p2.y() - p1.y()) * deg2m
            total += math.hypot(dx, dy)
        return total
    except (ValueError, TypeError, AttributeError, RuntimeError):
        return 0.0


def _log_ignored_exception(e, context=""):
    """Логирует ошибку, которую мы решили проигнорировать."""
    msg = f"Проигнорирована ошибка {context}: {type(e).__name__} - {e}"
    QgsMessageLog.logMessage(msg, "KYB_import_coords", Qgis.MessageLevel.Warning)


def _msg_warning(parent, title, text):
    msg = QMessageBox(parent)
    msg.setIcon(QMessageBox.Icon.Warning)
    msg.setWindowTitle(title)
    msg.setText(text)
    msg.setStandardButtons(QMessageBox.StandardButton.Ok)
    msg.button(QMessageBox.StandardButton.Ok).setText(tr("KYB", "OK"))
    msg.exec()


def _msg_critical(parent, title, text):
    msg = QMessageBox(parent)
    msg.setIcon(QMessageBox.Icon.Critical)
    msg.setWindowTitle(title)
    msg.setText(text)
    msg.setStandardButtons(QMessageBox.StandardButton.Ok)
    msg.button(QMessageBox.StandardButton.Ok).setText(tr("KYB", "OK"))
    msg.exec()


def _msg_question(parent, title, text, buttons, default_button):
    msg = QMessageBox(parent)
    msg.setIcon(QMessageBox.Icon.Question)
    msg.setWindowTitle(title)
    msg.setText(text)
    msg.setStandardButtons(buttons)
    msg.setDefaultButton(default_button)

    if buttons & QMessageBox.StandardButton.Yes:
        b = msg.button(QMessageBox.StandardButton.Yes)
        if b:
            b.setText(tr("KYB", "Да"))
    if buttons & QMessageBox.StandardButton.No:
        b = msg.button(QMessageBox.StandardButton.No)
        if b:
            b.setText(tr("KYB", "Нет"))

    return msg.exec()


def _get_theme_icon(icon_name):
    """Получает встроенную иконку QGIS по имени.

    Совместимость:
        QGIS 3.x — QgsApplication.getThemeIcon().
        QGIS 4.x — QgsApplication.themeIcon().
    """
    try:
        return QgsApplication.themeIcon(icon_name)
    except AttributeError:
        return QgsApplication.getThemeIcon(icon_name)


class ColorButton(QPushButton):
    """Кнопка для выбора цвета.

    Показывает текущий цвет квадратиком. По клику открывает
    QColorDialog с поддержкой альфа-канала. Хранит QColor и умеет
    отдавать его наружу.
    """

    def __init__(self, color, parent=None):
        super().__init__(parent)
        self._color = QColor(color)
        self.setFixedSize(64, 24)
        self._update_style()
        self.clicked.connect(self._choose)

    def color(self):
        """Возвращает текущий QColor."""
        return QColor(self._color)

    def set_color(self, color):
        """Устанавливает QColor и обновляет вид кнопки."""
        self._color = QColor(color)
        self._update_style()

    def _update_style(self):
        r = self._color.red()
        g = self._color.green()
        b = self._color.blue()
        a = self._color.alpha()
        self.setStyleSheet(
            f"QPushButton {{ background-color: rgba({r},{g},{b},{a}); "
            f"border: 1px solid #888888; border-radius: 3px; }}"
        )
        self.setText("")

    def _choose(self):
        """Открывает QColorDialog и возвращает выбранный цвет.

        Важно: диалогу задаём родителя на уровне окна (self.window()),
        а не самой кнопки. Иначе ColorButton-стиль
        ('QPushButton { background-color: ... }') наследуется
        диалогом и красит все его кнопки в цвет кнопки-родителя.

        Дополнительно обнуляем stylesheet у самого диалога —
        на случай, если верхний QSS окна задаёт что-то для кнопок.
        """
        parent = self.window()
        dlg = QColorDialog(self._color, parent)
        dlg.setWindowTitle(tr("ColorButton", "Выбор цвета"))
        dlg.setOption(_QT_COLOR_ALPHA, True)
        dlg.setStyleSheet("")  # снимаем унаследованный стиль

        if dlg.exec():
            self._color = dlg.currentColor()
            self._update_style()


class DisplaySettingsDialog(QDialog):
    """Диалог настроек отображения объектов на превью-карте.

    Пользователь настраивает цвета и размеры для:
        • точек (превью + spatial);
        • линий;
        • полигонов — контур, толщина, заливка;
        • подписей — цвет и размер текста номеров и площадей.

    Настройки сохраняются в QgsSettings с префиксом
    KYB_import_coords/display/ и восстанавливаются при следующем
    запуске. Диалог модальный — при закрытии изменения уже
    применены к превью-карте.

    Стиль полигона («Контур» / «Заливка» / «Контур + заливка»)
    задаётся отдельным комбобоксом и здесь не переопределяется —
    здесь только цвета и толщины.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("DisplaySettingsDialog", "Настройки отображения"))
        self.setMinimumWidth(440)
        self._build_ui()
        self._load_from_settings()

    def _build_ui(self):
        root = QVBoxLayout(self)
        ctx = "DisplaySettingsDialog"

        # --- Точки ---
        gb_pt = QGroupBox(tr(ctx, "Точки"))
        g_pt = QGridLayout(gb_pt)
        self.pt_color = ColorButton(QColor(230, 0, 0, 220))
        self.pt_size = QSpinBox()
        self.pt_size.setRange(1, 50)
        self.pt_size.setSuffix(" px")
        g_pt.addWidget(QLabel(tr(ctx, "Цвет:")), 0, 0)
        g_pt.addWidget(self.pt_color, 0, 1)
        g_pt.addWidget(QLabel(tr(ctx, "Размер:")), 1, 0)
        g_pt.addWidget(self.pt_size, 1, 1)
        root.addWidget(gb_pt)

        # --- Линии ---
        gb_ln = QGroupBox(tr(ctx, "Линии"))
        g_ln = QGridLayout(gb_ln)
        self.ln_color = ColorButton(QColor(20, 160, 60, 255))
        self.ln_width = QSpinBox()
        self.ln_width.setRange(1, 20)
        self.ln_width.setSuffix(" px")
        g_ln.addWidget(QLabel(tr(ctx, "Цвет:")), 0, 0)
        g_ln.addWidget(self.ln_color, 0, 1)
        g_ln.addWidget(QLabel(tr(ctx, "Толщина:")), 1, 0)
        g_ln.addWidget(self.ln_width, 1, 1)
        root.addWidget(gb_ln)

        # --- Полигоны ---
        gb_pg = QGroupBox(tr(ctx, "Полигоны"))
        g_pg = QGridLayout(gb_pg)
        self.pg_out_color = ColorButton(QColor(230, 0, 0, 220))
        self.pg_out_width = QSpinBox()
        self.pg_out_width.setRange(0, 20)
        self.pg_out_width.setSuffix(" px")
        self.pg_fill_color = ColorButton(QColor(230, 0, 0, 50))
        g_pg.addWidget(QLabel(tr(ctx, "Цвет контура:")), 0, 0)
        g_pg.addWidget(self.pg_out_color, 0, 1)
        g_pg.addWidget(QLabel(tr(ctx, "Толщина контура:")), 1, 0)
        g_pg.addWidget(self.pg_out_width, 1, 1)
        g_pg.addWidget(QLabel(tr(ctx, "Цвет заливки:")), 2, 0)
        g_pg.addWidget(self.pg_fill_color, 2, 1)
        root.addWidget(gb_pg)

        # --- Подписи ---
        gb_lb = QGroupBox(tr(ctx, "Подписи"))
        g_lb = QGridLayout(gb_lb)
        self.lb_num_color = ColorButton(QColor(180, 0, 0, 255))
        self.lb_num_size = QSpinBox()
        self.lb_num_size.setRange(4, 30)
        self.lb_num_size.setSuffix(" pt")
        self.lb_area_color = ColorButton(QColor(0, 60, 160, 255))
        self.lb_area_size = QSpinBox()
        self.lb_area_size.setRange(4, 30)
        self.lb_area_size.setSuffix(" pt")
        g_lb.addWidget(QLabel(tr(ctx, "Цвет номеров:")), 0, 0)
        g_lb.addWidget(self.lb_num_color, 0, 1)
        g_lb.addWidget(QLabel(tr(ctx, "Размер номеров:")), 1, 0)
        g_lb.addWidget(self.lb_num_size, 1, 1)
        g_lb.addWidget(QLabel(tr(ctx, "Цвет площадей:")), 2, 0)
        g_lb.addWidget(self.lb_area_color, 2, 1)
        g_lb.addWidget(QLabel(tr(ctx, "Размер площадей:")), 3, 0)
        g_lb.addWidget(self.lb_area_size, 3, 1)
        root.addWidget(gb_lb)

        # --- Кнопки ---
        bb = QDialogButtonBox(_QT_BTN_OK | _QT_BTN_CANCEL)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        btn_reset = bb.addButton(tr(ctx, "Сбросить"), _QT_BTN_ROLE_RESET)
        btn_reset.clicked.connect(self._reset_defaults)
        # Явно задаём текст, чтобы не зависеть от системных qtbase_*.qm
        bb.button(_QT_BTN_OK).setText(tr("KYB", "OK"))
        bb.button(_QT_BTN_CANCEL).setText(tr("KYB", "Отмена"))
        root.addWidget(bb)

    def _load_from_settings(self):
        """Читает настройки отображения из QgsSettings.

        Читает только цвета и размеры. Настройки формата координат
        и точности вынесены в отдельный диалог PrecisionSettingsDialog.
        """
        s = QgsSettings()
        pre = SETTINGS_PREFIX + "display/"

        def get_color(key, default):
            v = s.value(pre + key, "", type=str)
            if not v:
                return QColor(default)
            parts = v.split(",")
            if len(parts) != 4:
                return QColor(default)
            try:
                return QColor(
                    int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3])
                )
            except (ValueError, IndexError, TypeError):
                return QColor(default)

        # Дефолты: точки синие, линии зелёные, полигон — красный
        # контур с розовой полупрозрачной заливкой.
        self.pt_color.set_color(get_color("point_color", "#005adeff"))
        self.pt_size.setValue(s.value(pre + "point_size", 6, type=int))
        self.ln_color.set_color(get_color("line_color", "#14a03cff"))
        self.ln_width.setValue(s.value(pre + "line_width", 2, type=int))
        self.pg_out_color.set_color(get_color("poly_outline_color", "#e60000dc"))
        self.pg_out_width.setValue(s.value(pre + "poly_outline_width", 2, type=int))
        self.pg_fill_color.set_color(get_color("poly_fill_color", "#e6000032"))
        self.lb_num_color.set_color(get_color("num_label_color", "#b40000ff"))
        self.lb_num_size.setValue(s.value(pre + "num_label_size", 10, type=int))
        self.lb_area_color.set_color(get_color("area_label_color", "#003ca0ff"))
        self.lb_area_size.setValue(s.value(pre + "area_label_size", 10, type=int))

    def _reset_defaults(self):
        """Возвращает все значения к дефолтным.

        Дефолты соответствуют исходному виду превью до того,
        как пользователь что-либо менял: синие точки, зелёные
        линии, красный контур и розовая заливка полигонов.
        """
        self.pt_color.set_color(QColor(0, 90, 230, 255))
        self.pt_size.setValue(6)
        self.ln_color.set_color(QColor(20, 160, 60, 255))
        self.ln_width.setValue(2)
        self.pg_out_color.set_color(QColor(230, 0, 0, 220))
        self.pg_out_width.setValue(2)
        self.pg_fill_color.set_color(QColor(230, 0, 0, 50))
        self.lb_num_color.set_color(QColor(180, 0, 0, 255))
        self.lb_num_size.setValue(10)
        self.lb_area_color.set_color(QColor(0, 60, 160, 255))
        self.lb_area_size.setValue(10)

    @staticmethod
    def _color_to_str(c):
        return f"{c.red()},{c.green()},{c.blue()},{c.alpha()}"

    def accept(self):
        """Сохраняет настройки в QgsSettings и закрывает диалог."""
        s = QgsSettings()
        pre = SETTINGS_PREFIX + "display/"
        try:
            s.setValue(
                pre + "area_label_color", self._color_to_str(self.lb_area_color.color())
            )
            s.setValue(pre + "area_label_size", self.lb_area_size.value())
            s.setValue(pre + "line_color", self._color_to_str(self.ln_color.color()))
            s.setValue(pre + "line_width", self.ln_width.value())
            s.setValue(
                pre + "poly_outline_color",
                self._color_to_str(self.pg_out_color.color()),
            )
            s.setValue(pre + "poly_outline_width", self.pg_out_width.value())
            s.setValue(
                pre + "poly_fill_color", self._color_to_str(self.pg_fill_color.color())
            )
            s.setValue(
                pre + "num_label_color", self._color_to_str(self.lb_num_color.color())
            )
            s.setValue(pre + "num_label_size", self.lb_num_size.value())
            s.setValue(
                pre + "area_label_color", self._color_to_str(self.lb_area_color.color())
            )
            s.setValue(pre + "area_label_size", self.lb_area_size.value())
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")
        super().accept()


# ============================================================
# ДИАЛОГ
# ============================================================
class PrecisionSettingsDialog(QDialog):
    """Диалог настроек формата и точности отображения координат.

    Отдельный от настроек цветов. Пользователь настраивает:
        • формат градусов — десятичные или ГГММСС;
        • точность десятичных градусов;
        • точность секунд в ГГММСС;
        • точность метров.

    Сохраняется в QgsSettings под префиксом KYB_import_coords/display/.
    Изменения применяются сразу после нажатия «OK».
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(
            tr("PrecisionSettingsDialog", "Формат и точность координат")
        )
        self.setMinimumWidth(400)
        self._build_ui()
        self._load_from_settings()

    def _build_ui(self):
        root = QVBoxLayout(self)
        ctx = "PrecisionSettingsDialog"

        gb_fmt = QGroupBox(tr(ctx, "Формат координат"))
        g_fmt = QGridLayout(gb_fmt)

        g_fmt.addWidget(QLabel(tr(ctx, "Широта/Долгота:")), 0, 0)
        self.coord_format = QComboBox()
        self.coord_format.addItems(
            [
                tr(ctx, "Десятичные"),
                tr(ctx, "ГГММСС"),
            ]
        )
        self.coord_format.currentIndexChanged.connect(self._update_precision_enabled)
        g_fmt.addWidget(self.coord_format, 0, 1)

        g_fmt.addWidget(
            QLabel(tr(ctx, "Знаков после запятой (градусы):")),
            1,
            0,
        )
        self.deg_precision = QSpinBox()
        self.deg_precision.setRange(1, 15)
        g_fmt.addWidget(self.deg_precision, 1, 1)

        g_fmt.addWidget(
            QLabel(tr(ctx, "Знаков после запятой (секунды):")),
            2,
            0,
        )
        self.dms_seconds_precision = QSpinBox()
        self.dms_seconds_precision.setRange(1, 6)
        g_fmt.addWidget(self.dms_seconds_precision, 2, 1)

        g_fmt.addWidget(
            QLabel(tr(ctx, "Знаков после запятой (метры):")),
            3,
            0,
        )
        self.meters_precision = QSpinBox()
        self.meters_precision.setRange(0, 6)
        g_fmt.addWidget(self.meters_precision, 3, 1)

        self.fmt_hint = QLabel(
            tr(
                ctx,
                "Для прямоугольных координат (метры) формат ГГММСС не применяется.",
            )
        )
        self.fmt_hint.setObjectName("hint_label")
        self.fmt_hint.setWordWrap(True)
        g_fmt.addWidget(self.fmt_hint, 4, 0, 1, 2)

        root.addWidget(gb_fmt)

        # --- Настройки таблицы предпросмотра ---
        gb_tbl = QGroupBox(tr(ctx, "Настройки таблицы"))
        g_tbl = QGridLayout(gb_tbl)

        g_tbl.addWidget(
            QLabel(tr(ctx, "Максимум строк на объект:")),
            0,
            0,
        )
        self.preview_max_vertices = QSpinBox()
        self.preview_max_vertices.setRange(1, 100000)
        self.preview_max_vertices.setSingleStep(10)
        g_tbl.addWidget(self.preview_max_vertices, 0, 1)

        g_tbl.addWidget(
            QLabel(tr(ctx, "Максимум объектов в предпросмотре:")),
            1,
            0,
        )
        self.preview_max_objects = QSpinBox()
        self.preview_max_objects.setRange(1, 100000)
        self.preview_max_objects.setSingleStep(10)
        g_tbl.addWidget(self.preview_max_objects, 1, 1)

        tbl_hint = QLabel(
            tr(
                ctx,
                "Ограничения действуют только на таблицу предпросмотра. "
                "Карта и импорт используют все данные.",
            )
        )
        tbl_hint.setObjectName("hint_label")
        tbl_hint.setWordWrap(True)
        g_tbl.addWidget(tbl_hint, 2, 0, 1, 2)

        root.addWidget(gb_tbl)

        bb = QDialogButtonBox(_QT_BTN_OK | _QT_BTN_CANCEL)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        btn_reset = bb.addButton(tr(ctx, "Сбросить"), _QT_BTN_ROLE_RESET)
        btn_reset.clicked.connect(self._reset_defaults)
        # Явно задаём текст, чтобы не зависеть от системных qtbase_*.qm
        bb.button(_QT_BTN_OK).setText(tr("KYB", "OK"))
        bb.button(_QT_BTN_CANCEL).setText(tr("KYB", "Отмена"))
        root.addWidget(bb)

    def _update_precision_enabled(self):
        dms_label = tr("PrecisionSettingsDialog", "ГГММСС")
        is_dms = self.coord_format.currentText() == dms_label
        self.dms_seconds_precision.setEnabled(is_dms)
        self.deg_precision.setEnabled(not is_dms)

    def _load_from_settings(self):
        s = QgsSettings()
        pre = SETTINGS_PREFIX + "display/"

        fmt = s.value(pre + "coord_format", "decimal", type=str)
        target = tr(
            "PrecisionSettingsDialog",
            "ГГММСС" if fmt == "dms" else "Десятичные",
        )
        idx = self.coord_format.findText(target)
        if idx >= 0:
            self.coord_format.setCurrentIndex(idx)

        self.deg_precision.setValue(s.value(pre + "deg_precision", 8, type=int))
        self.dms_seconds_precision.setValue(
            s.value(pre + "dms_seconds_precision", 3, type=int)
        )
        self.meters_precision.setValue(s.value(pre + "meters_precision", 3, type=int))
        self.preview_max_vertices.setValue(
            s.value(pre + "preview_max_vertices", MAX_VERTICES_PER_OBJECT, type=int)
        )
        self.preview_max_objects.setValue(
            s.value(pre + "preview_max_objects", MAX_PREVIEW_OBJECTS, type=int)
        )
        self._update_precision_enabled()

    def _reset_defaults(self):
        self.coord_format.setCurrentIndex(0)
        self.deg_precision.setValue(8)
        self.dms_seconds_precision.setValue(3)
        self.meters_precision.setValue(3)
        self.preview_max_vertices.setValue(MAX_VERTICES_PER_OBJECT)
        self.preview_max_objects.setValue(MAX_PREVIEW_OBJECTS)
        self._update_precision_enabled()

    def accept(self):
        s = QgsSettings()
        pre = SETTINGS_PREFIX + "display/"
        try:
            dms_label = tr("PrecisionSettingsDialog", "ГГММСС")
            fmt = "dms" if self.coord_format.currentText() == dms_label else "decimal"
            s.setValue(pre + "coord_format", fmt)
            s.setValue(pre + "deg_precision", self.deg_precision.value())
            s.setValue(
                pre + "dms_seconds_precision", self.dms_seconds_precision.value()
            )
            s.setValue(pre + "meters_precision", self.meters_precision.value())
            s.setValue(pre + "preview_max_vertices", self.preview_max_vertices.value())
            s.setValue(pre + "preview_max_objects", self.preview_max_objects.value())
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")
        super().accept()


class ScaleBarWidget(QWidget):
    """Простая масштабная линейка в стиле QGIS.

    Рисует полоску с 2 сегментами (тёмный + светлый) и подписями
    «0», «середина», «конец единица». Значения берёт у канвы при
    каждом пересчёте — метод update_scale().

    Ограничение: только метры и километры. Градусные канвы
    подписываются в метрах приблизительно (для географических СК
    это будет неточно, но приемлемо для ориентировки).
    """

    def __init__(self, canvas, parent=None):
        super().__init__(parent)
        self.canvas = canvas
        self._text = "0"
        self._mid = ""
        self._end = ""
        self.setFixedHeight(42)
        self.setMinimumWidth(160)
        self._temp_layer = None

    def update_scale(self):
        """Пересчитывает подписи по текущему масштабу канвы.

        Два режима:
        - проекционные СК (метры) — используем canvas.scale()
          и переводим в метры на пиксель через DPI;
        - географические СК (градусы) — считаем по Web Mercator,
        как в веб-картах: метры на градус долготы на широте φ
        равны R * cos(φ) * π/180, где R = 6378137.

        Подбор «круглой» длины и разбиение на два сегмента — общее
        для обоих режимов.
        """
        import math

        m_per_px = 0.0

        # Если у канвы ещё нет экстента (только что открыли плагин,
        # нет данных) — линейку не показываем вообще.
        try:
            ext = self.canvas.extent()
            if ext.isEmpty() or ext.width() == 0 or ext.height() == 0:
                self._text = self._mid = self._end = ""
                self.update()
                return
        except (AttributeError, RuntimeError):
            self._text = self._mid = self._end = ""
            self.update()
            return

        # --- Определяем тип СК канвы ---
        try:
            crs = self.canvas.mapSettings().destinationCrs()
        except (AttributeError, RuntimeError):
            crs = None

        is_geographic = crs is not None and crs.isGeographic()

        if is_geographic:
            # Web Mercator: пересчёт градусов в метры на широте центра.
            try:
                extent = self.canvas.extent()
                lat_c = extent.center().y()
                deg_per_px = self.canvas.mapUnitsPerPixel()

                # R — радиус Земли в Web Mercator (EPSG:3857).
                R = 6378137.0
                m_per_deg = R * math.cos(math.radians(lat_c)) * math.pi / 180.0
                m_per_px = deg_per_px * m_per_deg
            except (ValueError, TypeError, AttributeError, RuntimeError):
                m_per_px = 0.0
        else:
            # Проекционные СК — канва возвращает знаменатель масштаба.
            try:
                scale = self.canvas.scale()
            except (ValueError, TypeError, AttributeError, RuntimeError):
                scale = 0
            if scale and scale > 0:
                # 1 px ≈ scale / 3779 м (при 96 dpi).
                m_per_px = scale / 3779.0

        if not m_per_px or m_per_px <= 0:
            self._text = self._mid = self._end = ""
            self.update()
            return

        # Защита от мусорных значений при неинициализированной канве:
        # если на пиксель приходится больше 10 км — это явно ошибка,
        # а не реальный масштаб. Линейку не показываем.
        if m_per_px > 10000:
            self._text = self._mid = self._end = ""
            self.update()
            return

        # Ширина доступной полоски.
        width_px = max(self.width() - 12, 60)
        total_m = m_per_px * width_px

        # Округляем до «круглого» числа: 1, 2, 5 × 10^n.
        nice = _nice_round(total_m)
        self._total_m = nice

        if nice >= 1000:
            # nice — в метрах, а _fmt_km ждёт километры.
            # Делим на 1000 до вызова.
            km = nice / 1000.0
            unit_km = tr("ScaleBarWidget", "км")
            self._text = "0"
            self._mid = _fmt_km(km / 2.0)
            self._end = _fmt_km(km) + " " + unit_km
        else:
            unit_m = tr("ScaleBarWidget", "м")
            self._text = "0"
            self._mid = _fmt_m(nice / 2.0)
            self._end = _fmt_m(nice) + " " + unit_m

        self.update()

    def paintEvent(self, event):
        """Рисует полоску и подписи."""
        if not self._end:
            return

        p = QPainter(self)
        p.setRenderHint(_QPAINTER_ANTIALIASING)

        w = self.width()
        h = self.height()
        # Все размеры уменьшены вдвое — линейка компактнее.
        bar_y = h - 10
        bar_h = 3
        bar_x = 6
        # Справа оставляем запас под самую длинную подпись
        # («10 000 км»). 60 px хватает с избытком.
        bar_w = w - 66
        half_w = bar_w / 2.0

        # Полоски: левая — тёмная, правая — светлая.
        p.setPen(QPen(QColor(60, 60, 60), 1))
        p.setBrush(QBrush(QColor(60, 60, 60)))
        p.drawRect(QRectF(bar_x, bar_y, half_w, bar_h))

        p.setBrush(QBrush(QColor(255, 255, 255)))
        p.drawRect(QRectF(bar_x + half_w, bar_y, half_w, bar_h))

        # Вертикальные засечки по краям и в середине.
        p.setPen(QPen(QColor(60, 60, 60), 1))
        p.drawLine(int(bar_x), int(bar_y - 2), int(bar_x), int(bar_y + bar_h + 2))
        p.drawLine(
            int(bar_x + half_w),
            int(bar_y - 2),
            int(bar_x + half_w),
            int(bar_y + bar_h + 2),
        )
        p.drawLine(
            int(bar_x + bar_w),
            int(bar_y - 2),
            int(bar_x + bar_w),
            int(bar_y + bar_h + 2),
        )

        # Подписи.
        p.setPen(QPen(QColor(40, 40, 40), 1))
        font = QFont()
        font.setPointSize(8)
        p.setFont(font)

        fm = p.fontMetrics()
        text_y = bar_y - 8

        p.drawText(
            int(bar_x - fm.horizontalAdvance(self._text) / 2), int(text_y), self._text
        )
        p.drawText(
            int(bar_x + half_w - fm.horizontalAdvance(self._mid) / 2),
            int(text_y),
            self._mid,
        )
        p.drawText(
            int(bar_x + bar_w - fm.horizontalAdvance(self._end) / 2),
            int(text_y),
            self._end,
        )


def _nice_round(v):
    """Округляет число до «круглого»: 1, 2, 5 × 10^n."""
    if v <= 0:
        return 1
    import math

    exp = math.floor(math.log10(v))
    base = v / (10**exp)
    if base < 1.5:
        nice = 1
    elif base < 3.5:
        nice = 2
    elif base < 7.5:
        nice = 5
    else:
        nice = 10
    return nice * (10**exp)


def _fmt_m(v):
    """Форматирует метры с пробелами между разрядами.

    Пример:
        _fmt_m(500)     -> '500'
        _fmt_m(1500)    -> '1 500'
        _fmt_m(10000)   -> '10 000'
    """
    n = round(v)
    s = str(n)
    # Вставляем пробел каждые 3 цифры справа налево.
    parts = []
    while len(s) > 3:
        parts.insert(0, s[-3:])
        s = s[:-3]
    parts.insert(0, s)
    return " ".join(parts)


def _fmt_km(v):
    """Форматирует километры: 2, 2.5, 10, 100.

    Дробное значение оставляем с одной цифрой после запятой —
    для линейки больше не нужно.
    """
    if v == int(v):
        return _fmt_m(int(v))  # тот же формат с пробелами
    return f"{v:.1f}".replace(".", ",")


class ImportDialog(QDialog):
    """Главное окно плагина."""

    def __init__(self, iface):
        """Инициализация окна.

        Параметры:
            iface — QgisInterface. Нужен для доступа к главному окну
                    и строке состояния QGIS.
        """
        super().__init__(iface.mainWindow())
        self.iface = iface
        self.setWindowTitle(tr("ImportDialog", "Импорт данных"))
        self.resize(1240, 820)
        self.setAcceptDrops(True)

        # Состояние данных.
        self.blocks = []
        self.data_blocks = []
        self.rows = []
        self.headers = []
        self.detected_format = FMT_DECIMAL
        self._source_text = ""
        # Исходники многофайловой загрузки: список («text», имя, текст) и
        # («blocks», имя, блоки). Нужны для переразбора при смене
        # разделителя (как _source_text для одного файла).
        self._multi_sources = []
        self._temp_layer = None
        self._saved_vnum_col = ""
        # Признак ручного ввода данных (строки добавлены через контекстное
        # меню / Insert). В этом режиме исходные колонки — «№», «Имя вершины»
        # и координаты — создаются автоматически.
        self._manual_entry = False
        # Список временных слоёв превью (номера, площади). Живут
        # только пока открыто окно.
        self._preview_layers = []
        self._preview_extent = None
        # Накопитель общей площади для индикатора в углу карты.
        self._total_area_m2 = 0.0

        # Пространственный вход (Shapefile / GeoJSON / KML).
        # Когда открыт такой файл, spatial_data заполняется списком:
        #   [{'name': 'Точки', 'wkb': _QgsWkbTypesType_Point,
        #     'layer': QgsVectorLayer, 'features': [...]}, ...]
        # Пустой список = работаем с текстовым входом.
        self.spatial_data = []
        self._is_spatial_input = False

        # Карта соответствия строк таблицы предпросмотра и данных.
        # Элемент — либо None (серая строка-разделитель между блоками),
        # либо (индекс_блока, индекс_строки) в self.data_blocks.
        self._preview_map = []

        # Была ли попытка импорта без имени слоя. Нужно, чтобы плашка
        # имени не светилась с самого начала, а появлялась только когда
        # пользователь нажал «Импортировать» с пустым полем.
        self._name_warn_shown = False

        # Выделение в таблице до правого клика. Нужно потому что Qt
        # при правом клике сбрасывает выделение до одной ячейки -
        # и "Копировать" копировало только ее. Здесь сохраняем
        # выделение до того, как Qt его сбросит.
        self._selection_before_menu = []

        # Общая стилизация окна: карточки QGroupBox и жёлтые плашки.
        # Настройки отображения — цвета и размеры. Загружаются
        # из QgsSettings, могут быть изменены через диалог «⚙».
        # Используются и на превью-карте, и при импорте слоя.
        self.display_settings = {}
        self._load_display_settings()

        # Общая стилизация окна: карточки QGroupBox и жёлтые плашки.
        self.setStyleSheet(self._global_qss())

        self._build_ui()
        self._init_map_canvas()
        # Обновлять линейку при любом изменении экстента карты.
        self.map_canvas.extentsChanged.connect(self._update_scale_label)
        self._load_settings()
        self._update_options_visibility()
        self._update_axis_labels()
        self._connect_column_signals()

    def _load_display_settings(self):
        """Читает настройки отображения из QgsSettings.

        Заполняет self.display_settings словарём QColor и int.
        Вызывается один раз при старте окна.
        """
        s = QgsSettings()
        pre = SETTINGS_PREFIX + "display/"

        def col(key, default):
            v = s.value(pre + key, "", type=str)
            if not v:
                return QColor(default)
            parts = v.split(",")
            if len(parts) != 4:
                return QColor(default)
            try:
                return QColor(
                    int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3])
                )
            except (ValueError, IndexError, TypeError):
                return QColor(default)

        # Дефолты — исходный вид превью: синие точки, зелёные линии,

        # красный контур полигона, розовая заливка.
        self.display_settings = {
            "point_color": col("point_color", "#005adeff"),
            "point_size": s.value(pre + "point_size", 6, type=int),
            "line_color": col("line_color", "#14a03cff"),
            "line_width": s.value(pre + "line_width", 2, type=int),
            "poly_outline_color": col("poly_outline_color", "#e60000dc"),
            "poly_outline_width": s.value(pre + "poly_outline_width", 2, type=int),
            "poly_fill_color": col("poly_fill_color", "#e6000032"),
            "num_label_color": col("num_label_color", "#b40000ff"),
            "num_label_size": s.value(pre + "num_label_size", 10, type=int),
            "area_label_color": col("area_label_color", "#003ca0ff"),
            "area_label_size": s.value(pre + "area_label_size", 10, type=int),
            # Формат координат и точность.
            "coord_format": s.value(pre + "coord_format", "decimal", type=str),
            "deg_precision": s.value(pre + "deg_precision", 8, type=int),
            "dms_seconds_precision": s.value(
                pre + "dms_seconds_precision", 3, type=int
            ),
            "meters_precision": s.value(pre + "meters_precision", 3, type=int),
            # Лимиты таблицы предпросмотра.
            "max_vertices_per_object": s.value(
                pre + "preview_max_vertices", MAX_VERTICES_PER_OBJECT, type=int
            ),
            "max_objects_preview": s.value(
                pre + "preview_max_objects", MAX_PREVIEW_OBJECTS, type=int
            ),
        }

    def _max_vertices_per_object(self):
        """Максимум строк на один объект в таблице предпросмотра."""
        try:
            v = int(
                self.display_settings.get(
                    "max_vertices_per_object", MAX_VERTICES_PER_OBJECT
                )
            )
        except (TypeError, ValueError):
            v = MAX_VERTICES_PER_OBJECT
        return v if v > 0 else MAX_VERTICES_PER_OBJECT

    def _max_objects_preview(self):
        """Максимум объектов в таблице предпросмотра."""
        try:
            v = int(
                self.display_settings.get("max_objects_preview", MAX_PREVIEW_OBJECTS)
            )
        except (TypeError, ValueError):
            v = MAX_PREVIEW_OBJECTS
        return v if v > 0 else MAX_PREVIEW_OBJECTS

    def _open_display_dialog(self):
        """Открывает диалог настроек отображения.

        После закрытия перечитывает настройки, применяет новые
        цвета к превью-карте и перестраивает таблицу — чтобы
        формат координат (десятичный / ГГММСС) и точность
        отобразились сразу.
        """
        dlg = DisplaySettingsDialog(self)
        result = dlg.exec()
        if result:
            self._load_display_settings()
            self._init_map_canvas_colors()
            # Перестраиваем таблицу — формат координат мог поменяться.
            if self._is_spatial_input:
                self._fill_spatial_preview_table()
            elif self.rows:
                self._fill_preview()
            self._update_map_preview()

    def _open_precision_dialog(self):
        """Открывает диалог настроек формата и точности координат.

        После закрытия перечитывает настройки и перестраивает таблицу,
        чтобы новый формат (десятичный / ГГММСС) сразу отобразился.
        """
        dlg = PrecisionSettingsDialog(self)
        result = dlg.exec()
        if result:
            self._load_display_settings()
            if self._is_spatial_input:
                self._fill_spatial_preview_table()
            elif self.rows:
                self._fill_preview()

    def _init_map_canvas_colors(self):
        """Применяет текущие настройки к резиновым лентам превью.

        Отдельный метод — потому что вызывается и при старте,
        и после смены настроек.
        """
        ds = self.display_settings
        try:
            self.rb_point.setColor(ds["point_color"])
            self.rb_point.setWidth(ds["point_size"] // 3)  # шаг ~3 px
            self.rb_line.setColor(ds["line_color"])
            self.rb_line.setWidth(ds["line_width"])
            self.rb_vertex.setColor(QColor(0, 90, 230, 255))
            self.rb_vertex.setWidth(5)
            self.rb_vertex.setIconSize(6)
            self._apply_poly_preview_style()
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")

    def _global_qss(self):
        """Возвращает таблицу стилей для окна.

        Стилизует:
            - QGroupBox — карточки с заголовками;
            - QLabel#warning_label — жёлтые inline-плашки.

        Всё остальное — на усмотрение темы QGIS.
        """
        return """
        QGroupBox {
            border: 1px solid #cfcfcf;
            border-radius: 6px;
            margin-top: 12px;
            padding: 6px 6px 6px 6px;
            font-weight: bold;
        }
        QGroupBox::title {
            subcontrol-origin: margin;
            subcontrol-position: top left;
            left: 12px;
            padding: 0 4px;
            color: #444444;
        }
        QLabel#warning_label {
            background-color: #fff3cd;
            border: 1px solid #ffeeba;
            border-radius: 4px;
            color: #856404;
            padding: 8px;
        }
        QLabel#hint_label {
            color: #666666;
            font-weight: normal;
        }
        """

    # --------------------------------------------------------
    # Drag & Drop
    # --------------------------------------------------------
    def dragEnterEvent(self, event):
        """Принимаем только перетаскивание файлов."""
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event):
        """Берём первый URL из сброшенного файла и грузим его."""
        urls = event.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            if path:
                self._load_file(path)
        event.acceptProposedAction()

    # --------------------------------------------------------
    # Построение интерфейса
    # --------------------------------------------------------
    def _build_ui(self):
        """Собирает все виджеты окна."""
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # ---------- Горизонтальный сплиттер: слева левая панель, справа превью ----------
        main_split = QSplitter(_QT_HORIZONTAL)

        # === Левая колонка (в QScrollArea) ===
        # === Правая колонка — карточки (без QScrollArea) ===
        # QScrollArea не сжимает содержимое ниже sizeHint — из-за этого
        # кнопки уходили за границу. Обычный QWidget сжимается вместе
        # с панелью, и всё влезает.
        left_scroll = QWidget()
        left_layout = QVBoxLayout(left_scroll)
        left_layout.setContentsMargins(0, 0, 6, 0)
        left_layout.setSpacing(10)

        left_layout.addWidget(self._block_source())
        left_layout.addWidget(self._block_structure())
        left_layout.addWidget(self._block_geometry())
        left_layout.addWidget(self._block_result())
        left_layout.addStretch(1)

        # === Правая колонка: вертикальный сплиттер таблица + карта ===
        right_split = QSplitter(_QT_VERTICAL)

        # Предпросмотр данных
        preview_block = QWidget()
        pb_layout = QVBoxLayout(preview_block)
        pb_layout.setContentsMargins(0, 0, 0, 0)
        pb_layout.addWidget(QLabel(tr("ImportDialog", "Просмотр данных:")))
        self.preview = QTableWidget()
        self.preview.setContextMenuPolicy(_QT_CUSTOM_CONTEXT_MENU)
        self.preview.customContextMenuRequested.connect(self._on_preview_context_menu)

        # Ловим правку ячеек — иначе ввод в новую строку не попадал
        # в self.data_blocks и карта не перерисовывалась.
        self.preview.itemChanged.connect(self._on_preview_item_changed)

        # Перехватываем правый клик до Qt, чтобы не потерять выделение.
        self.preview.viewport().installEventFilter(self)

        # Перехватываем Ctrl+C: QTableWidget по умолчанию копирует
        # только текущую ячейку, минуя _preview_copy.
        self.preview.installEventFilter(self)
        pb_layout.addWidget(self.preview, 1)
        self.minimum_points_note = QLabel()
        self.minimum_points_note.setObjectName("warning_label")
        self.minimum_points_note.setWordWrap(True)
        self.minimum_points_note.hide()
        pb_layout.addWidget(self.minimum_points_note)

        # Карта + масштабная линейка в левом нижнем углу.
        map_block = QWidget()
        mb_layout = QVBoxLayout(map_block)
        mb_layout.setContentsMargins(0, 0, 0, 0)
        mb_layout.addWidget(QLabel(tr("ImportDialog", "Карта:")))

        canvas_holder = QWidget()
        grid = QGridLayout(canvas_holder)
        grid.setContentsMargins(0, 0, 0, 0)

        self.map_canvas = QgsMapCanvas()
        self.map_canvas.setMinimumSize(300, 200)
        grid.addWidget(self.map_canvas, 0, 0)

        self.scale_bar = ScaleBarWidget(self.map_canvas)
        grid.addWidget(self.scale_bar, 0, 0, _QT_ALIGN_LEFT_BOTTOM)

        # Индикатор общей площади — в левом верхнем углу карты.
        self.total_area_label = QLabel("")
        self.total_area_label.setStyleSheet(
            "background: rgba(255, 255, 255, 220); "
            "border: 1px solid #cccccc; border-radius: 3px; "
            "padding: 4px 8px; font-weight: bold; color: #222222;"
        )
        self.total_area_label.setVisible(False)
        grid.addWidget(self.total_area_label, 0, 0, _QT_ALIGN_LEFT_TOP)

        self.full_extent_button = QToolButton()
        self.full_extent_button.setIcon(
            QgsApplication.getThemeIcon("/mActionZoomFullExtent.svg")
        )
        full_extent_text = tr("ImportDialog", "Полный охват")
        self.full_extent_button.setToolTip(full_extent_text)
        self.full_extent_button.setAccessibleName(full_extent_text)
        self.full_extent_button.setEnabled(False)
        self.full_extent_button.clicked.connect(self._zoom_to_preview_extent)
        button_holder = QWidget()
        button_layout = QHBoxLayout(button_holder)
        button_layout.setContentsMargins(0, 10, 10, 0)
        button_layout.addWidget(self.full_extent_button)
        grid.addWidget(
            button_holder,
            0,
            0,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
        )

        mb_layout.addWidget(canvas_holder, 1)

        right_split.addWidget(preview_block)
        right_split.addWidget(map_block)
        right_split.setStretchFactor(0, 3)
        right_split.setStretchFactor(1, 2)
        right_split.setSizes([400, 300])

        # Порядок: слева предпросмотр (таблица + карта), справа карточки.
        main_split.addWidget(right_split)  # превью — слева
        main_split.addWidget(left_scroll)  # карточки — справа
        # Растягивается только превью. Карточки держат свою ширину
        # и при сжатии окна не ужимаются первыми.
        main_split.setStretchFactor(0, 1)
        main_split.setStretchFactor(1, 0)
        right_split.setMinimumWidth(300)
        left_scroll.setMinimumWidth(520)
        main_split.setSizes([560, 720])

        root.addWidget(main_split, 1)

        # ---------- Полоса прогресса загрузки ----------
        self.progress_label = QLabel("")
        self.progress_label.setVisible(False)
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setMaximumHeight(14)
        root.addWidget(self.progress_label)
        root.addWidget(self.progress_bar)

        # ---------- Нижние кнопки ----------
        row_btn = QHBoxLayout()
        self.btn_help = QPushButton(tr("ImportDialog", "Справка"))
        self.btn_help.clicked.connect(self.on_help)
        row_btn.addWidget(self.btn_help)

        self.btn_clear = QPushButton(tr("ImportDialog", "Очистить данные"))
        self.btn_clear.clicked.connect(self.on_clear)
        row_btn.addWidget(self.btn_clear)
        row_btn.addStretch(1)

        btn_ok = QPushButton(tr("ImportDialog", "Импортировать"))
        btn_ok.clicked.connect(self.on_import)
        row_btn.addWidget(btn_ok)

        btn_cancel = QPushButton(tr("ImportDialog", "Отмена"))
        btn_cancel.clicked.connect(self.reject)
        row_btn.addWidget(btn_cancel)
        root.addLayout(row_btn)

    # --------------------------------------------------------
    # Блок «Источник данных»
    # --------------------------------------------------------
    def _block_source(self):
        """Файл, кнопка «Из буфера», выбор СК и плашка-предупреждение."""
        ctx = "ImportDialog"
        box = QGroupBox(tr(ctx, "Источник данных"))
        lay = QVBoxLayout(box)

        # Файл: поле тянется по ширине, кнопки фиксированы.
        row_file = QHBoxLayout()
        row_file.addWidget(QLabel(tr(ctx, "Файл:")))
        self.file_edit = QLineEdit()
        self.file_edit.setAcceptDrops(False)
        self.file_edit.setPlaceholderText(tr(ctx, "Перетащите файл или нажмите «...»"))
        self.file_edit.setMinimumWidth(80)
        row_file.addWidget(self.file_edit, 1)
        btn_browse = QPushButton("...")
        btn_browse.setFixedWidth(32)
        btn_browse.clicked.connect(self.on_browse)
        row_file.addWidget(btn_browse)
        btn_clip = QPushButton(tr(ctx, "Из буфера"))
        btn_clip.setMinimumWidth(90)
        btn_clip.clicked.connect(self.on_clipboard)
        row_file.addWidget(btn_clip)
        lay.addLayout(row_file)

        # Исходная СК во фрейме для подсветки, растягивается по ширине.
        row_crs = QHBoxLayout()
        row_crs.addWidget(QLabel(tr(ctx, "Исходная СК:")))
        self.crs_frame = QFrame()
        self.crs_frame.setObjectName("crs_frame")
        f_layout = QHBoxLayout(self.crs_frame)
        f_layout.setContentsMargins(0, 0, 0, 0)
        self.crs_widget = QgsProjectionSelectionWidget()
        self.crs_widget.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
        self.crs_widget.setMinimumWidth(80)
        self.crs_widget.crsChanged.connect(self._on_crs_changed)
        f_layout.addWidget(self.crs_widget)
        row_crs.addWidget(self.crs_frame, 1)
        lay.addLayout(row_crs)

        # Inline-плашка про СК. Скрыта по умолчанию.
        self.crs_warning = QLabel("")
        self.crs_warning.setObjectName("warning_label")
        self.crs_warning.setWordWrap(True)
        self.crs_warning.setVisible(False)
        lay.addWidget(self.crs_warning)

        return box

    # --------------------------------------------------------
    # Блок «Структура»
    # --------------------------------------------------------
    def _block_structure(self):
        """Формат, заголовки, строки, кодировка, разделитель, порядок, координаты.

        Порядок блоков:
            1. Формат + Заголовки + Нач./Кон. строка.
            2. Кодировка + Разделитель + Порядок.
            3. Координаты (Коорд.1 / Коорд.2) — последними, потому что
               пользователь сначала видит параметры разбора, а потом
               уже привязку колонок.
        """
        ctx = "ImportDialog"
        box = QGroupBox(tr(ctx, "Структура"))
        lay = QVBoxLayout(box)

        # --- 1. Формат + Заголовки + Нач./Кон. строка — одной строкой ---
        row_fmt = QHBoxLayout()
        self.format_label = QLabel(tr(ctx, "Формат: —"))
        row_fmt.addWidget(self.format_label)

        row_fmt.addSpacing(15)
        self.headers_label = QLabel(tr(ctx, "Заголовки: —"))
        self.headers_label.setObjectName("hint_label")
        row_fmt.addWidget(self.headers_label)

        row_fmt.addSpacing(10)
        self.start_label = QLabel(tr(ctx, "Нач. строка:"))
        row_fmt.addWidget(self.start_label)
        self.start_line = QSpinBox()
        self.start_line.setMinimum(1)
        self.start_line.setValue(1)
        self.start_line.setMaximumWidth(70)
        self.start_line.valueChanged.connect(self._rebuild_from_raw)
        row_fmt.addWidget(self.start_line)

        row_fmt.addSpacing(10)
        self.end_label = QLabel(tr(ctx, "Кон. строка:"))
        row_fmt.addWidget(self.end_label)
        self.end_line = QSpinBox()
        self.end_line.setMinimum(0)
        self.end_line.setValue(0)
        self.end_line.setMaximumWidth(70)
        self.end_line.valueChanged.connect(self._rebuild_from_raw)
        row_fmt.addWidget(self.end_line)
        self.end_hint_label = QLabel(tr(ctx, "(0 = до конца)"))
        row_fmt.addWidget(self.end_hint_label)
        row_fmt.addStretch(1)

        # Кнопка-шестерёнка: настройки формата и точности координат.
        self.btn_precision = QPushButton("⚙")
        self.btn_precision.setFixedWidth(32)
        self.btn_precision.setToolTip(tr(ctx, "Формат и точность координат"))
        self.btn_precision.clicked.connect(self._open_precision_dialog)
        row_fmt.addWidget(self.btn_precision)
        lay.addLayout(row_fmt)

        # --- 2. Кодировка + Разделитель + Порядок ---
        row_kd = QHBoxLayout()
        self.enc_label = QLabel(tr(ctx, "Кодировка:"))
        row_kd.addWidget(self.enc_label)
        self.enc = QComboBox()
        self.enc.addItems(ENCODINGS)
        row_kd.addWidget(self.enc)

        row_kd.addSpacing(15)
        self.delim_label = QLabel(tr(ctx, "Разделитель:"))
        row_kd.addWidget(self.delim_label)
        self.delim = QComboBox()
        self.delim.addItems([_delim_display(k) for k in DELIMS])
        self.delim.currentIndexChanged.connect(self._reload_from_source)
        row_kd.addWidget(self.delim)

        row_kd.addSpacing(15)
        self.order_label = QLabel(tr(ctx, "Порядок:"))
        row_kd.addWidget(self.order_label)
        self.order_combo = QComboBox()
        self.order_combo.addItems([tr("KYB", o) for o in ORDERS])
        self.order_combo.currentIndexChanged.connect(self._on_axes_changed)
        row_kd.addWidget(self.order_combo)

        # Оси — тот же смысл, что Порядок, но для метров.
        # Стоит рядом, чтобы переключатель не «прыгал» при смене СК.
        row_kd.addSpacing(15)
        self.axes_label = QLabel(tr(ctx, "Оси:"))
        row_kd.addWidget(self.axes_label)
        self.axes_combo = QComboBox()
        self.axes_combo.addItems([tr("KYB", a) for a in AXES])
        self.axes_combo.currentIndexChanged.connect(self._on_axes_changed)
        row_kd.addWidget(self.axes_combo)

        row_kd.addStretch(1)
        lay.addLayout(row_kd)

        # --- 3. Координаты ---
        self.coord_stack = QStackedWidget()
        self.coord_stack.addWidget(self._page_decimal())
        self.coord_stack.addWidget(self._page_hms_one())
        self.coord_stack.addWidget(self._page_hms_three())
        lay.addWidget(self.coord_stack)

        # --- 3. Нумерация вершин ---
        row_vnum = QHBoxLayout()
        self.vnum_mode_label = QLabel(tr(ctx, "Нумерация вершин:"))
        row_vnum.addWidget(self.vnum_mode_label)

        self.vnum_mode_combo = QComboBox()
        self.vnum_mode_combo.addItems([tr("KYB", v) for v in VNUM_MODES])
        self.vnum_mode_combo.currentIndexChanged.connect(self._on_vnum_mode_changed)
        row_vnum.addWidget(self.vnum_mode_combo)

        self.vnum_col_label = QLabel(tr(ctx, "Колонка:"))
        self.vnum_col_label.setVisible(False)
        row_vnum.addWidget(self.vnum_col_label)

        self.vnum_col_combo = QComboBox()
        self.vnum_col_combo.addItem("—")
        self.vnum_col_combo.setVisible(False)
        row_vnum.addWidget(self.vnum_col_combo)

        row_vnum.addStretch(1)
        lay.addLayout(row_vnum)

        self.vnum_warning = QLabel("")
        self.vnum_warning.setObjectName("warning_label")
        self.vnum_warning.setWordWrap(True)
        self.vnum_warning.setVisible(False)
        lay.addWidget(self.vnum_warning)

        return box

    # --------------------------------------------------------
    # Блок «Геометрия»
    # --------------------------------------------------------
    def _block_geometry(self):
        """Тип геометрии, стиль полигона, чекбоксы вершин и нумерации."""
        ctx = "ImportDialog"
        box = QGroupBox(tr(ctx, "Геометрия"))
        lay = QVBoxLayout(box)

        row = QHBoxLayout()
        row.addWidget(QLabel(tr(ctx, "Геометрия:")))
        self.geom_combo = QComboBox()
        self.geom_combo.addItems([_geom_display(g) for g in GEOMS])
        self.geom_combo.currentIndexChanged.connect(self._on_geom_changed)
        row.addWidget(self.geom_combo)

        row.addSpacing(15)
        self.poly_style_label = QLabel(tr(ctx, "Стиль:"))
        row.addWidget(self.poly_style_label)
        self.poly_style = QComboBox()
        self.poly_style.addItems([tr("KYB", s) for s in POLY_STYLES])
        self.poly_style.currentIndexChanged.connect(self._on_preview_option_changed)
        row.addWidget(self.poly_style)

        # Распорка занимает всё свободное место,
        # прижимая шестерёнку к правому краю.
        row.addStretch(1)

        # Кнопка-шестерёнка — открывает диалог настроек отображения.
        self.btn_display = QPushButton("⚙")
        self.btn_display.setFixedWidth(32)
        self.btn_display.setToolTip(tr(ctx, "Настройки отображения"))
        self.btn_display.clicked.connect(self._open_display_dialog)
        row.addWidget(self.btn_display)

        lay.addLayout(row)

        row2 = QHBoxLayout()
        self.cb_vertices = QCheckBox(tr(ctx, "Точки по углам"))
        self.cb_vertices.stateChanged.connect(self._on_preview_option_changed)
        row2.addWidget(self.cb_vertices)

        row2.addSpacing(15)
        self.cb_numbering = QCheckBox(tr(ctx, "Нумерация точек и углов"))
        self.cb_numbering.stateChanged.connect(self._on_preview_option_changed)
        row2.addWidget(self.cb_numbering)
        row2.addStretch(1)
        lay.addLayout(row2)

        return box

    # --------------------------------------------------------
    # Блок «Результат»
    # --------------------------------------------------------
    def _block_result(self):
        """Имя слоя / выбор существующего слоя и опция сохранения в GeoPackage + плашка про имя."""
        ctx = "ImportDialog"
        box = QGroupBox(tr(ctx, "Результат"))
        lay = QVBoxLayout(box)

        # Радиокнопки: Новый слой / Существующий слой
        row_target = QHBoxLayout()
        self.rb_new_layer = QRadioButton(tr(ctx, "Новый слой"))
        self.rb_new_layer.setChecked(True)
        self.rb_new_layer.toggled.connect(self._on_layer_target_toggled)
        row_target.addWidget(self.rb_new_layer)

        self.rb_existing_layer = QRadioButton(tr(ctx, "Существующий слой"))
        self.rb_existing_layer.toggled.connect(self._on_layer_target_toggled)
        row_target.addWidget(self.rb_existing_layer)
        row_target.addStretch(1)
        lay.addLayout(row_target)

        # Имя нового слоя
        row_name = QHBoxLayout()
        row_name.addWidget(QLabel(tr(ctx, "Имя слоя:")))
        self.layer_name_edit = QLineEdit()
        self.layer_name_edit.setPlaceholderText(tr(ctx, "Например: точки_съёмки"))
        self.layer_name_edit.textChanged.connect(self._on_layer_name_changed)
        row_name.addWidget(self.layer_name_edit, 1)
        lay.addLayout(row_name)

        # Выбор существующего слоя
        self.lbl_existing_layer = QLabel(tr(ctx, "Слой:"))
        self.layer_combo = QComboBox()
        self.layer_combo.setEditable(False)
        self.layer_combo.setMinimumWidth(150)
        self.layer_combo.currentIndexChanged.connect(self._on_existing_layer_changed)
        row_existing = QHBoxLayout()
        row_existing.addWidget(self.lbl_existing_layer)
        row_existing.addWidget(self.layer_combo, 1)
        row_existing.addStretch(1)

        self.layer_combo_frame = QFrame()
        self.layer_combo_frame.setFrameShape(QFrame.Shape.NoFrame)
        self.layer_combo_frame.setLayout(row_existing)
        self.layer_combo_frame.setVisible(False)
        lay.addWidget(self.layer_combo_frame)

        # Inline-плашка про имя. Скрыта по умолчанию.
        self.name_warning = QLabel(
            tr(ctx, "Введите имя слоя — без него импорт невозможен.")
        )
        self.name_warning.setObjectName("warning_label")
        self.name_warning.setWordWrap(True)
        self.name_warning.setVisible(False)
        lay.addWidget(self.name_warning)

        # Inline-плашка про ошибку существующего слоя. Скрыта по умолчанию.
        self.existing_layer_warning = QLabel()
        self.existing_layer_warning.setObjectName("warning_label")
        self.existing_layer_warning.setWordWrap(True)
        self.existing_layer_warning.setVisible(False)
        lay.addWidget(self.existing_layer_warning)

        row_save = QHBoxLayout()
        self.cb_save_file = QCheckBox(tr(ctx, "Сохранить в файл (GeoPackage):"))
        row_save.addWidget(self.cb_save_file)
        row_save.addStretch(1)
        lay.addLayout(row_save)

        row_path = QHBoxLayout()
        self.save_path_edit = QLineEdit()
        self.save_path_edit.setPlaceholderText(tr(ctx, "Путь к .gpkg"))
        self.save_path_edit.setMinimumWidth(80)
        row_path.addWidget(self.save_path_edit, 1)
        btn_save_browse = QPushButton("...")
        btn_save_browse.setFixedWidth(32)
        btn_save_browse.clicked.connect(self.on_browse_save)
        row_path.addWidget(btn_save_browse)
        lay.addLayout(row_path)

        return box

    def _connect_column_signals(self):
        """Подписывает выпадашки колонок на пересборку превью."""
        combos = [
            self.x_combo,
            self.y_combo,
            self.c1_combo,
            self.c2_combo,
            self.c1d,
            self.c1m,
            self.c1s,
            self.c2d,
            self.c2m,
            self.c2s,
            self.vnum_col_combo,
        ]
        for c in combos:
            c.currentIndexChanged.connect(self._on_column_changed)

    # --------------------------------------------------------
    # Обработчики интерфейса
    # --------------------------------------------------------
    def _on_column_changed(self):
        """Смена колонки → обновить таблицу и карту."""
        if not self.rows:
            return
        self._fill_preview()
        self._update_map_preview()

    def _on_vnum_mode_changed(self):
        """Показывает/прячет выбор колонки и обновляет таблицу."""
        mode = self.vnum_mode_combo.currentText()
        is_col = _vnum_mode_key(mode) == "Из колонки"
        self.vnum_col_label.setVisible(is_col)
        self.vnum_col_combo.setVisible(is_col)
        self.vnum_warning.setVisible(False)
        if self.rows:
            self._fill_preview()
            self._update_map_preview()

    def _validate_vnum(self):
        """Проверяет выбранный режим нумерации вершин.

        Возвращает True, если всё в порядке, и False — если режим
        «Из колонки» выбран, но колонка не указана или содержит пустые
        значения. В этом случае показывает жёлтую плашку.
        """
        if self._manual_entry:
            # В ручном вводе номер вершины берётся из колонки «Имя вершины»,
            # поэтому режим «Из колонки» неприменим.
            self.vnum_warning.setVisible(False)
            return True

        if _vnum_mode_key(self.vnum_mode_combo.currentText()) != "Из колонки":
            self.vnum_warning.setVisible(False)
            return True

        col_idx = self._col_index(self.vnum_col_combo)
        if col_idx < 0:
            self.vnum_warning.setText(
                tr(
                    "ImportDialog",
                    "Выбран режим «Из колонки», но колонка не указана.",
                )
            )
            self.vnum_warning.setVisible(True)
            return False

        empty_found = False
        for block in self.data_blocks:
            for row in block:
                val = self._cell(row, col_idx).strip()
                if not val:
                    empty_found = True
                    break
            if empty_found:
                break

        if empty_found:
            self.vnum_warning.setText(
                tr(
                    "ImportDialog",
                    "В выбранной колонке есть пустые значения. "
                    "Выберите другую колонку или режим.",
                )
            )
            self.vnum_warning.setVisible(True)
            return False

        self.vnum_warning.setVisible(False)
        return True

    def _get_vertex_number(self, row, local_vnum, global_vnum):
        """Возвращает строковый номер вершины по текущему режиму."""
        if self._manual_entry:
            # В режиме ручного ввода подпись вершины — это «Имя вершины»
            # (вторая исходная колонка). По умолчанию оно равно номеру,
            # но пользователь может его отредактировать.
            return self._cell(row, 1).strip()
        key = _vnum_mode_key(self.vnum_mode_combo.currentText())
        if key == "Авто (по объектам)":
            return str(local_vnum)
        elif key == "Авто (сквозная)":
            return str(global_vnum)
        else:
            col_idx = self._col_index(self.vnum_col_combo)
            if col_idx >= 0:
                return self._cell(row, col_idx).strip()
            return ""

    def _on_preview_option_changed(self):
        """Переключение стиля/чекбоксов обновляет превью-карту."""
        self._update_map_preview()

    def _on_axes_changed(self):
        """Смена порядка осей → обновить подписи и перерисовать всё."""
        self._update_axis_labels()
        if not self.rows:
            return
        self._fill_preview()
        self._update_map_preview()

    def _on_geom_changed(self):
        """Смена типа геометрии → обновить видимость опций и превью."""
        self._update_options_visibility()
        self._refresh_existing_layers()
        if self.rows and not self._is_spatial_input:
            self._fill_preview()
        self._update_map_preview()

    def _on_crs_changed(self):
        """Смена СК: убрать ошибку, обновить предупреждение, перерисовать."""
        self._clear_crs_error()
        try:
            self.map_canvas.setDestinationCrs(self.crs_widget.crs())
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")
        self._update_crs_warning()
        # В режиме ручного ввода СК задаёт подписи и порядок колонок —
        # перестраиваем таблицу, чтобы заголовки/значения обновились.
        if self._manual_entry:
            self._fill_preview()
        self._update_map_preview()

    def _on_layer_name_changed(self):
        """Ввод в поле имени: убрать красную подсветку и жёлтую плашку."""
        self.layer_name_edit.setStyleSheet("")

    def _on_layer_target_toggled(self):
        """Переключение «Новый слой» / «Существующий слой»."""
        new_active = self.rb_new_layer.isChecked()
        self.layer_name_edit.setEnabled(new_active)
        self.layer_combo_frame.setVisible(not new_active)
        self._clear_layer_name_error()
        if new_active:
            self._clear_existing_layer_error()
        else:
            self._refresh_existing_layers()

    def _on_existing_layer_changed(self):
        """Выбор существующего слоя из комбобокса."""
        pass

    def _refresh_existing_layers(self):
        """Обновляет список существующих слоёв в комбобоксе.

        Показывает только слои, совместимые с текущим типом геометрии.
        Если подходящих слоёв нет — показывает текст-заглушку.
        """
        ctx = "ImportDialog"
        geom_key = _geom_key(self.geom_combo.currentText())
        wkb = GEOM_WKB[geom_key]

        self.layer_combo.blockSignals(True)
        self.layer_combo.clear()

        project = QgsProject.instance()
        all_layers = project.mapLayers().values()

        compatible_layers = []
        for layer in all_layers:
            if not isinstance(layer, QgsVectorLayer):
                continue

            layer_wkb = layer.wkbType()
            if not self._geom_compatible(wkb, layer_wkb):
                continue

            compatible_layers.append(layer)

        if not compatible_layers:
            self.layer_combo.addItem(tr(ctx, "Подходящий слой отсутствует"), None)
        else:
            for layer in compatible_layers:
                layer_crs = layer.crs()
                display_name = layer.name()
                # Помечаем слои с несовпадающей СК
                if not layer_crs.authid() == self.crs_widget.crs().authid():
                    display_name += f" ⚠ ({layer_crs.authid()})"
                self.layer_combo.addItem(display_name, layer.id())

        self.layer_combo.blockSignals(False)
        self._clear_existing_layer_error()

    @staticmethod
    def _geom_compatible(import_wkb, layer_wkb):
        """Проверяет, совместим ли тип геометрии слоя с импортируемым типом.

        Совместимость:
          Point           → Point
          LineString      → LineString, MultiLineString
          MultiLineString → LineString, MultiLineString
          Polygon         → Polygon, MultiPolygon
          MultiPolygon    → Polygon, MultiPolygon
        """
        if import_wkb == layer_wkb:
            return True

        # LineString <-> MultiLineString
        line_types = {_QgsWkbTypesType_LineString, _QgsWkbTypesType_MultiLineString}
        if import_wkb in line_types and layer_wkb in line_types:
            return True

        # Polygon <-> MultiPolygon
        poly_types = {_QgsWkbTypesType_Polygon, _QgsWkbTypesType_MultiPolygon}
        if import_wkb in poly_types and layer_wkb in poly_types:
            return True

        return False

    def _clear_layer_name_error(self):
        """Снимает красную подсветку с поля имени слоя."""
        self.layer_name_edit.setStyleSheet("")

    def _show_existing_layer_error(self, message):
        """Показывает плашку про ошибку существующего слоя."""
        self.existing_layer_warning.setText(message)
        self.existing_layer_warning.setVisible(True)
        self.layer_combo.setStyleSheet(ERROR_STYLE_COMBO)

    def _clear_existing_layer_error(self):
        """Снимает ошибку и показывает подсказку, если список пуст."""
        no_compatible_layer = (
            not self.rb_new_layer.isChecked() and self.layer_combo.currentData() is None
        )
        if no_compatible_layer:
            self.existing_layer_warning.setText(
                tr("ImportDialog", "Проверьте тип геометрии или создайте новый слой...")
            )
        self.existing_layer_warning.setVisible(no_compatible_layer)
        self.layer_combo.setStyleSheet("")

    def _clear_crs_error(self):
        """Снимает красную подсветку с блока выбора СК."""
        self.crs_frame.setStyleSheet("")

    # --------------------------------------------------------
    # Плашки-предупреждения (inline)
    # --------------------------------------------------------
    def _update_crs_warning(self):
        """Обновляет inline-плашку про СК.

        Плашка показывается, если данные и выбранная СК не согласованы
        по единицам: градусы против метровой СК или наоборот.
        Невалидную СК тут не подсвечиваем — её ловим при импорте.
        """
        if not self.rows:
            self.crs_warning.setVisible(False)
            return

        crs = self.crs_widget.crs()
        if not crs.isValid():
            self.crs_warning.setVisible(False)
            return

        if self._manual_entry:
            # Единицы определяем по введённым значениям, а не по выбранной СК.
            units = self._detect_units_manual()
            if units is None:
                self.crs_warning.setVisible(False)
                return
        else:
            units = self._current_units()
        mismatch = False
        if (
            units == "degrees"
            and not crs.isGeographic()
            or units == "meters"
            and crs.isGeographic()
        ):
            mismatch = True

        if mismatch:
            self.crs_warning.setText(
                tr(
                    "ImportDialog",
                    "⚠ Внимание: данные и выбранная СК не согласованы по единицам.\n"
                    "Возможно, выбрана неверная исходная СК. Проверьте выбор.",
                )
            )
            self.crs_warning.setVisible(True)
        else:
            self.crs_warning.setVisible(False)

    def _show_name_warning(self):
        """Показывает плашку про пустое имя слоя."""
        self.name_warning.setVisible(True)
        self._name_warn_shown = True

    # --------------------------------------------------------
    # Управление видимостью опций
    # --------------------------------------------------------
    def _update_options_visibility(self):
        """Прячет опции, не применимые к текущему входу.

        Для пространственного файла скрываем всё, что относится
        к разбору текста: разделитель, кодировку, строки, порядок,
        оси, координаты, тип геометрии. Оставляем только то, что
        имеет смысл: стиль полигона, точки по углам, нумерацию.
        """
        is_spatial = self._is_spatial_input

        # --- Прячем текстовые опции ---
        try:
            for w in (
                self.format_label,
                self.headers_label,
                self.start_label,
                self.start_line,
                self.end_label,
                self.end_line,
                self.end_hint_label,
                self.enc_label,
                self.enc,
                self.delim_label,
                self.delim,
                self.order_label,
                self.order_combo,
                self.axes_label,
                self.axes_combo,
                self.coord_stack,
                self.vnum_mode_label,
                self.vnum_mode_combo,
                self.vnum_col_label,
                self.vnum_col_combo,
                self.vnum_warning,
                self.btn_precision,
            ):
                if w is not None:
                    w.setVisible(not is_spatial)
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")

        if not is_spatial:
            self._on_vnum_mode_changed()

        # --- Геометрия ---
        if is_spatial:
            # Тип геометрии определяется файлом, менять не даём.
            self.geom_combo.setEnabled(False)
        else:
            self.geom_combo.setEnabled(True)

        # --- Стиль и чекбоксы ---
        if is_spatial:
            has_poly = any(
                p["wkb"] == _QgsWkbTypesType_Polygon
                or p["wkb"] == _QgsWkbTypesType_MultiPolygon
                for p in self.spatial_data
            )
            self.poly_style_label.setVisible(has_poly)
            self.poly_style.setVisible(has_poly)
            self.cb_vertices.setVisible(True)
            self.cb_numbering.setVisible(True)
        else:
            geom = _geom_key(self.geom_combo.currentText())
            is_point = geom == "Точка"
            show_poly = geom in ("Полигон", "Многоконтурный полигон")
            self.poly_style_label.setVisible(show_poly)
            self.poly_style.setVisible(show_poly)
            self.cb_vertices.setVisible(not is_point)
            self.cb_numbering.setVisible(True)
            self._update_axis_visibility()
            self._refresh_existing_layers()

    def _update_axis_visibility(self):
        """Показывает только нужный переключатель порядка координат.

        Для градусов и ГМС — широта/долгота. Для метров — север/восток.
        """
        units = self._current_units()
        is_hms = self.detected_format in (FMT_HMS_ONE, FMT_HMS_THREE)

        show_order = is_hms or (units == "degrees")
        show_axes = (units == "meters") and (self.detected_format == FMT_DECIMAL)

        self.order_label.setVisible(show_order)
        self.order_combo.setVisible(show_order)
        self.axes_label.setVisible(show_axes)
        self.axes_combo.setVisible(show_axes)

    def _axis_labels(self):
        """Возвращает две подписи координат в порядке колонок."""
        units = self._current_units()
        if units == "degrees":
            if _order_key(self.order_combo.currentText()).startswith("Широта"):
                return [
                    tr("KYB", "Широта"),
                    tr("KYB", "Долгота"),
                ]
            else:
                return [
                    tr("KYB", "Долгота"),
                    tr("KYB", "Широта"),
                ]
        else:
            if _axes_key(self.axes_combo.currentText()).startswith("Восток"):
                return [
                    tr("KYB", "Восток"),
                    tr("KYB", "Север"),
                ]
            else:
                return [
                    tr("KYB", "Север"),
                    tr("KYB", "Восток"),
                ]

    def _update_axis_labels(self):
        """Обновляет подписи всех полей координат.

        Для метров — «Север:» / «Восток:» или наоборот.
        Для градусов и ГМС — «Широта:» / «Долгота:» или наоборот.

        Обновляются сразу три страницы QStackedWidget — чтобы при
        переключении формата подписи были согласованы.
        """
        labels = self._axis_labels()
        # Десятичные (метры или градусы).
        self.x_label.setText(labels[0] + ":")
        self.y_label.setText(labels[1] + ":")
        # ГМС в одной колонке.
        self.c1_label.setText(labels[0] + ":")
        self.c2_label.setText(labels[1] + ":")
        # ГМС в трёх колонках.
        self.c1h_label.setText(labels[0] + ":")
        self.c2h_label.setText(labels[1] + ":")

    def _fmt_value(self, v):
        """Форматирует координату для показа в таблице.

        Зависит от единиц и настроек отображения:
            • градусы + «Десятичные» — deg_precision знаков;
            • градусы + «ГГММСС» — градусы°минуты'секунды.ссс";
            • метры — meters_precision знаков.

        Округление — только визуальное. В слой уходит полное
        значение исходной координаты.
        """
        ds = self.display_settings
        units = self._current_units()

        if units == "degrees":
            fmt = ds.get("coord_format", "decimal")
            if fmt == "dms":
                sec_prec = ds.get("dms_seconds_precision", 3)
                return self._to_dms(v, sec_prec)
            prec = ds.get("deg_precision", 8)
            return f"{v:.{prec}f}"

        prec = ds.get("meters_precision", 3)
        return f"{v:.{prec}f}"

    def _to_dms(self, v, sec_prec=3):
        """Переводит десятичные градусы в формат ГГ°ММ'СС.ссс".

        Параметры:
            v         — значение в градусах (может быть отрицательным).
            sec_prec  — число знаков после запятой у секунд.

        Возвращает строку. Пример при sec_prec=3:
            55.72445833  → 55°43'28.050"
            -0.5         → -0°30'00.000"

        Форматирование:
            • градусы — как есть (без ведущего нуля);
            • минуты — всегда 2 знака (02d);
            • секунды — всегда 2 знака до запятой + sec_prec после.
              Пример: 5.0 секунд → «05.000», а не «5.000».

        Особое внимание — округлению: если секунды после округления
        превращаются в 60.000, они переносятся в минуты; если минуты
        становятся 60 — в градусы. Иначе получилось бы «45°12'60.000"».
        """
        sign = "-" if v < 0 else ""
        v = abs(v)

        deg = int(v)
        rem = (v - deg) * 60.0
        minutes = int(rem)
        seconds = (rem - minutes) * 60.0

        # Округляем секунды с учётом переносов вверх.
        seconds = round(seconds, sec_prec)
        if seconds >= 60.0:
            seconds -= 60.0
            minutes += 1
        if minutes >= 60:
            minutes -= 60
            deg += 1

        # Форматируем секунды с ведущим нулём.
        # Общая ширина: 2 знака до запятой + 1 точка + sec_prec после.
        width = 3 + sec_prec
        sec_str = f"{seconds:0{width}.{sec_prec}f}"

        return f"{sign}{deg}°{minutes:02d}'{sec_str}\""

    # --------------------------------------------------------
    # Страницы QStackedWidget — по одной на формат координат
    # --------------------------------------------------------
    def _page_decimal(self):
        """Страница для десятичных координат: два поля — X и Y."""
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        self.x_combo, self.x_label = self._add_col_combo(
            h, tr("ImportDialog", "Север:")
        )
        self.y_combo, self.y_label = self._add_col_combo(
            h, tr("ImportDialog", "Восток:")
        )
        h.addStretch(1)
        return w

    def _page_hms_one(self):
        """Страница для ГМС в одной колонке: два поля.

        Подписи — Широта/Долгота, обновляются по выбранному порядку.
        Ссылки на подписи сохраняются как self.c1_label / self.c2_label —
        чтобы _update_axis_labels мог их менять.
        """
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        self.c1_combo, self.c1_label = self._add_col_combo(
            h, tr("ImportDialog", "Широта:")
        )
        self.c2_combo, self.c2_label = self._add_col_combo(
            h, tr("ImportDialog", "Долгота:")
        )
        h.addStretch(1)
        return w

    def _page_hms_three(self):
        """Страница для ГМС в трёх колонках: 6 полей (гр, мин, сек ×2).

        Надписи «Коорд.1:» / «Коорд.2:» сохранены как
        self.c1h_label / self.c2h_label — их тоже переключает
        _update_axis_labels на Широта/Долгота по выбранному порядку.
        """
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)

        self.c1h_label = QLabel(tr("ImportDialog", "Широта:"))
        h.addWidget(self.c1h_label)
        self.c1d, _ = self._add_col_combo(h, "")
        h.addWidget(QLabel("°"))
        self.c1m, _ = self._add_col_combo(h, "")
        h.addWidget(QLabel("'"))
        self.c1s, _ = self._add_col_combo(h, "")
        h.addWidget(QLabel('"'))

        h.addSpacing(15)

        self.c2h_label = QLabel(tr("ImportDialog", "Долгота:"))
        h.addWidget(self.c2h_label)
        self.c2d, _ = self._add_col_combo(h, "")
        h.addWidget(QLabel("°"))
        self.c2m, _ = self._add_col_combo(h, "")
        h.addWidget(QLabel("'"))
        self.c2s, _ = self._add_col_combo(h, "")
        h.addWidget(QLabel('"'))

        h.addStretch(1)
        return w

    def _add_col_combo(self, layout, label):
        """Добавляет в layout подпись + комбобокс выбора колонки."""
        lbl = QLabel(label)
        layout.addWidget(lbl)
        combo = QComboBox()
        combo.addItem("—")
        combo.setSizeAdjustPolicy(COL_COMBO_POLICY)
        combo.setMinimumContentsLength(COL_COMBO_MIN_CHARS)
        combo.setMaximumWidth(200)
        layout.addWidget(combo)
        return combo, lbl

    # --------------------------------------------------------
    # Настройки через QgsSettings
    # --------------------------------------------------------
    def _load_settings(self):
        """Восстанавливает последние значения полей окна.

        Все ключи лежат под префиксом SETTINGS_PREFIX. Если настройки
        ещё не сохранялись или повреждены — берутся значения по умолчанию.
        """
        s = QgsSettings()
        try:
            v = s.value(SETTINGS_PREFIX + "delim", "авто", type=str)
            i = self.delim.findText(_delim_display(v))
            if i >= 0:
                self.delim.setCurrentIndex(i)

            v = s.value(SETTINGS_PREFIX + "encoding", "UTF-8", type=str)
            i = self.enc.findText(v)
            if i >= 0:
                self.enc.setCurrentIndex(i)

            v = s.value(SETTINGS_PREFIX + "geometry", "Точка", type=str)
            i = self.geom_combo.findText(_geom_display(v))
            if i >= 0:
                self.geom_combo.setCurrentIndex(i)

            authid = s.value(SETTINGS_PREFIX + "crs", "EPSG:4326", type=str)
            crs = QgsCoordinateReferenceSystem(authid)
            if crs.isValid():
                self.crs_widget.setCrs(crs)

            v = s.value(SETTINGS_PREFIX + "poly_style", "Контур", type=str)
            i = self.poly_style.findText(v)
            if i >= 0:
                self.poly_style.setCurrentIndex(i)

            v = s.value(SETTINGS_PREFIX + "order", ORDERS[0], type=str)
            i = self.order_combo.findText(v)
            if i >= 0:
                self.order_combo.setCurrentIndex(i)

            v = s.value(SETTINGS_PREFIX + "axes", AXES[0], type=str)
            i = self.axes_combo.findText(v)
            if i >= 0:
                self.axes_combo.setCurrentIndex(i)

            self.cb_numbering.setChecked(
                s.value(SETTINGS_PREFIX + "numbering", False, type=bool)
            )
            self.cb_vertices.setChecked(
                s.value(SETTINGS_PREFIX + "vertices", False, type=bool)
            )

            self.save_path_edit.setText(
                s.value(SETTINGS_PREFIX + "save_path", "", type=str)
            )
            self.cb_save_file.setChecked(
                s.value(SETTINGS_PREFIX + "save_enabled", False, type=bool)
            )

            v = s.value(SETTINGS_PREFIX + "vnum_mode", "Авто (по объектам)", type=str)
            i = self.vnum_mode_combo.findText(tr("KYB", v))
            if i >= 0:
                self.vnum_mode_combo.setCurrentIndex(i)

            self._saved_vnum_col = s.value(SETTINGS_PREFIX + "vnum_col", "", type=str)

        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")

    def _save_settings(self):
        """Сохраняет текущие значения полей в QgsSettings."""
        s = QgsSettings()
        try:
            s.setValue(SETTINGS_PREFIX + "delim", _delim_key(self.delim.currentText()))
            s.setValue(SETTINGS_PREFIX + "encoding", self.enc.currentText())
            s.setValue(
                SETTINGS_PREFIX + "geometry",
                _geom_key(self.geom_combo.currentText()),
            )
            s.setValue(SETTINGS_PREFIX + "crs", self.crs_widget.crs().authid())
            s.setValue(
                SETTINGS_PREFIX + "poly_style",
                _poly_style_key(self.poly_style.currentText()),
            )
            s.setValue(
                SETTINGS_PREFIX + "order",
                _order_key(self.order_combo.currentText()),
            )
            s.setValue(
                SETTINGS_PREFIX + "axes",
                _axes_key(self.axes_combo.currentText()),
            )
            s.setValue(SETTINGS_PREFIX + "numbering", self.cb_numbering.isChecked())
            s.setValue(SETTINGS_PREFIX + "vertices", self.cb_vertices.isChecked())
            s.setValue(SETTINGS_PREFIX + "save_path", self.save_path_edit.text())
            s.setValue(SETTINGS_PREFIX + "save_enabled", self.cb_save_file.isChecked())
            s.setValue(
                SETTINGS_PREFIX + "vnum_mode",
                _vnum_mode_key(self.vnum_mode_combo.currentText()),
            )
            s.setValue(SETTINGS_PREFIX + "vnum_col", self.vnum_col_combo.currentText())
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")

    def done(self, result):
        """Перехват закрытия окна.

        Перед закрытием сохраняем настройки и чистим превью-карту,
        чтобы не оставлять временные объекты на канве QGIS.
        """
        self._save_settings()
        self._clear_rubber()
        self._clear_temp_layer()
        super().done(result)

    # --------------------------------------------------------
    # Превью-карта
    # --------------------------------------------------------
    def _init_map_canvas(self):
        """Готовит превью-карту и резиновые ленты для рисования.

        Отдельные ленты под разные типы геометрии: точки, линии,
        полигоны и вершины.
        """
        self.map_canvas.setCanvasColor(QColor(255, 255, 255))
        try:
            self.map_canvas.enableAntiAliasing(True)
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")
        try:
            self.map_canvas.setDestinationCrs(self.crs_widget.crs())
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")

        self.rb_point = QgsRubberBand(self.map_canvas, _QgsWkbTypesGeom_Point)
        self.rb_line = QgsRubberBand(self.map_canvas, _QgsWkbTypesGeom_Line)
        self.rb_poly = QgsRubberBand(self.map_canvas, _QgsWkbTypesGeom_Polygon)
        self.rb_vertex = QgsRubberBand(self.map_canvas, _QgsWkbTypesGeom_Point)

        self.rb_point.setColor(QColor(0, 90, 230, 255))
        self.rb_line.setColor(QColor(20, 160, 60, 255))
        self.rb_point.setWidth(2)
        self.rb_line.setWidth(2)

        # Синий — угловые точки.
        self.rb_vertex.setColor(QColor(0, 90, 230, 255))
        self.rb_vertex.setWidth(5)
        self.rb_vertex.setIconSize(6)

    def _clear_rubber(self):
        """Стирает всё нарисованное на превью-карте."""
        self._preview_extent = None
        self.full_extent_button.setEnabled(False)
        self._total_area_m2 = 0.0
        self.total_area_label.hide()
        try:
            self.rb_point.reset(_QgsWkbTypesGeom_Point)
            self.rb_line.reset(_QgsWkbTypesGeom_Line)
            self.rb_poly.reset(_QgsWkbTypesGeom_Polygon)
            self.rb_vertex.reset(_QgsWkbTypesGeom_Point)
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")

    def _clear_temp_layer(self):
        """Убирает все временные слои превью с карты.

        ВАЖНО: setLayers([]) вызывается всегда, а не только когда
        _temp_layer установлен. Иначе слои площадей (они кладутся
        в _preview_layers, но не в _temp_layer) остаются на канве.
        """
        self._preview_layers = []
        try:
            self.map_canvas.setLayers([])
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")
        self._temp_layer = None

    def _apply_poly_preview_style(self):
        """Применяет стиль полигона и текущие настройки отображения.

        Логика:
            • Контур          — обводка цвета poly_outline_color,
                                заливка прозрачная;
            • Заливка         — обводка прозрачная,
                                заливка poly_fill_color;
            • Контур + заливка — обе части.

        Толщина контура — poly_outline_width.
        """
        ds = self.display_settings
        style = _poly_style_key(self.poly_style.currentText())

        outline_color = ds.get("poly_outline_color", QColor(230, 0, 0, 220))
        outline_width = ds.get("poly_outline_width", 2)
        fill_color = ds.get("poly_fill_color", QColor(230, 0, 0, 50))

        if style == "Контур":
            self.rb_poly.setColor(outline_color)
            self.rb_poly.setFillColor(QColor(0, 0, 0, 0))
            self.rb_poly.setWidth(outline_width)
        elif style == "Заливка":
            self.rb_poly.setColor(QColor(0, 0, 0, 0))
            self.rb_poly.setFillColor(fill_color)
            self.rb_poly.setWidth(0)
        else:  # 'Контур + заливка'
            self.rb_poly.setColor(outline_color)
            self.rb_poly.setFillColor(fill_color)
            self.rb_poly.setWidth(outline_width)

    def _update_scale_label(self):
        """Обновляет масштабную линейку под текущий экстент карты."""
        try:
            self.scale_bar.update_scale()
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")

    def _update_map_preview(self):
        """Перерисовывает превью-карту.

        Рисует геометрию, вершины (если включено), номера и подписи
        площадей для полигонов. Обновляет индикатор общей площади
        в левом верхнем углу.
        """
        if self.rb_point is None:
            return
        self._clear_rubber()
        self._clear_temp_layer()
        # Для пространственного входа — своя логика отрисовки.
        if self._is_spatial_input:
            self._update_spatial_map_preview()
            return

        if not self.data_blocks:
            self.map_canvas.refresh()
            return

        parsed_blocks = []
        for block in self.data_blocks:
            pblock = []
            for row in block:
                try:
                    x, y = self._get_xy(row)
                    pblock.append((x, y, row))
                except ValueError:
                    continue
            if pblock:
                parsed_blocks.append(pblock)

        if not parsed_blocks:
            self.map_canvas.refresh()
            return

        geom_name = _geom_key(self.geom_combo.currentText())
        wkb = GEOM_WKB[geom_name]
        is_point = wkb == _QgsWkbTypesType_Point
        is_poly = wkb in (_QgsWkbTypesType_Polygon, _QgsWkbTypesType_MultiPolygon)
        is_line = wkb in (_QgsWkbTypesType_LineString, _QgsWkbTypesType_MultiLineString)
        units = self._current_units()

        want_vertices = self.cb_vertices.isChecked() and not is_point
        want_numbering = self.cb_numbering.isChecked()

        self._apply_poly_preview_style()

        geoms = self._collect_geometries(wkb, parsed_blocks)
        rect = None

        if geoms:
            if is_point:
                rb = self.rb_point
            elif is_line:
                rb = self.rb_line
            else:
                rb = self.rb_poly

            for g in geoms:
                rb.addGeometry(g, None)
                bb = g.boundingBox()
                rect = QgsRectangle(bb) if rect is None else _extend(rect, bb)

        # --- Номера точек и углов ---
        # Сбор номеров: для точек — сами точки, для линий/полигонов — углы.
        _meta, row_vnum = self._calculate_meta(parsed_blocks, wkb)

        pts_data = []

        if is_point:
            if want_numbering:
                for bi, block in enumerate(parsed_blocks):
                    for ri, (x, y, row) in enumerate(block):
                        vnum_str = row_vnum.get(id(row), "?")
                        pts_data.append((vnum_str, QgsPointXY(x, y)))
        else:
            if want_vertices or want_numbering:
                for block in parsed_blocks:
                    pts_xyz = [(x, y, row) for x, y, row in block]
                    if is_poly:
                        subs = self._split_polygon_points(pts_xyz)
                    else:
                        subs = [pts_xyz]
                    for pts in subs:
                        for x, y, row in pts:
                            vnum_str = row_vnum.get(id(row), "?")
                            pts_data.append((vnum_str, QgsPointXY(x, y)))

        if (want_vertices or want_numbering) and not is_point and pts_data:
            for _n, pt in pts_data:
                self.rb_vertex.addPoint(pt)
                bb = QgsRectangle(pt.x(), pt.y(), pt.x(), pt.y())
                rect = bb if rect is None else _extend(rect, bb)

        if want_numbering and pts_data:
            self._make_number_layer(pts_data, self.crs_widget.crs())

        # --- Площади полигонов ---
        # --- Площади полигонов ---
        if is_poly and geoms:
            area_data = []
            total = 0.0
            for num, g in enumerate(geoms, 1):
                area_m2 = _geom_area_m2(g, units)
                total += area_m2
                c = self._label_anchor_for_poly(g)
                # Передаём отдельно: номер, текст площади, точку подписи.
                # HTML собирается внутри _make_area_label_layer.
                area_data.append((num, f"{area_m2:.2f}", c))

            if area_data:
                self._make_area_label_layer(area_data, self.crs_widget.crs())

            self._total_area_m2 = total
            self.total_area_label.setText(
                tr("ImportDialog", "Общая площадь: {area} м²").format(
                    area=f"{total:.2f}"
                )
            )
            self.total_area_label.setVisible(True)

        # Обновляем список слоёв на канве — номера и площади вместе.
        if self._preview_layers:
            self.map_canvas.setLayers(list(self._preview_layers))

        self._apply_map_extent(rect)

    def _apply_map_extent(self, rect):
        """Центрирует карту по охвату геометрии.

        У одной точки (или совпадающих/лежащих на одной прямой) охват
        имеет нулевую ширину или высоту — QgsRectangle.isEmpty() тогда
        True. В этом случае немного расширяем охват, чтобы карта
        отцентрировалась и точка была видна.
        """
        if rect is None or rect.isNull() or not rect.isFinite():
            self.map_canvas.refresh()
            return
        if rect.isEmpty():
            # Нулевой размер хотя бы по одной оси — добавляем отступ,
            # зависящий от единиц (градусы/метры).
            units = self._current_units()
            pad = 0.01 if units == "degrees" else 1.0
            rect = QgsRectangle(rect)
            rect.grow(pad)
        rect = QgsRectangle(rect)
        rect.scale(1.15)
        self._preview_extent = rect
        self.full_extent_button.setEnabled(True)
        self._zoom_to_preview_extent()

    def _zoom_to_preview_extent(self):
        if self._preview_extent is not None:
            self.map_canvas.setExtent(self._preview_extent)
            self.map_canvas.refresh()

    def _update_spatial_map_preview(self):
        """Рисует объекты из пространственного файла.

        Каждый тип — своим цветом:
            точки — синие кружки;
            линии — зелёные ломаные;
            полигоны — красные контуры с полупрозрачной заливкой.

        Стиль полигона учитывается: для полигонов берём цвет
        и заливку как в комбобоксе «Стиль». Нумерация и точки
        по углам рисуются как обычно.
        """
        self._clear_rubber()
        self._clear_temp_layer()

        if not self.spatial_data:
            self.map_canvas.refresh()
            return

        rect = None
        ds = self.display_settings
        colors = {
            _QgsWkbTypesGeom_Point: (
                ds.get("point_color", QColor(0, 90, 230, 255)),
                ds.get("point_size", 6),
            ),
            _QgsWkbTypesGeom_Line: (
                ds.get("line_color", QColor(20, 160, 60, 255)),
                ds.get("line_width", 2),
            ),
            _QgsWkbTypesGeom_Polygon: (
                ds.get("poly_outline_color", QColor(230, 0, 0, 220)),
                ds.get("poly_outline_width", 2),
            ),
        }

        want_vertices = self.cb_vertices.isChecked()
        want_numbering = self.cb_numbering.isChecked()

        num_points_data = []
        area_data = []
        num = 0

        for part in self.spatial_data:
            base = QgsWkbTypes.geometryType(part["wkb"])
            color, width = colors.get(base, (QColor(0, 0, 0, 255), 2))

            # --- Рисуем геометрию ---
            if base == _QgsWkbTypesGeom_Point:
                self.rb_point.setColor(color)
                self.rb_point.setWidth(width)
                rb = self.rb_point
            elif base == _QgsWkbTypesGeom_Line:
                self.rb_line.setColor(color)
                self.rb_line.setWidth(width)
                rb = self.rb_line
            else:
                self._apply_poly_preview_style()
                rb = self.rb_poly

            for f in part["features"]:
                g = f.geometry()
                if g is None or g.isEmpty():
                    continue
                rb.addGeometry(g, None)
                bb = g.boundingBox()
                rect = QgsRectangle(bb) if rect is None else _extend(rect, bb)

            # --- Считаем номера, вершины, площади ---
            units = self._current_units()
            for f in part["features"]:
                g = f.geometry()
                if g is None or g.isEmpty():
                    continue

                num += 1

                if base == _QgsWkbTypesGeom_Point:
                    if want_numbering:
                        c = g.asPoint()
                        num_points_data.append((num, QgsPointXY(c)))
                else:
                    if want_vertices or want_numbering:
                        for vnum, v in enumerate(self._iter_vertices(g), 1):
                            num_points_data.append((vnum, v))
                            self.rb_vertex.addPoint(v)
                            bb = QgsRectangle(v.x(), v.y(), v.x(), v.y())
                            rect = bb if rect is None else _extend(rect, bb)

                    if base == _QgsWkbTypesGeom_Polygon:
                        area_m2 = _geom_area_m2(g, units)
                        self._total_area_m2 += area_m2
                        c = self._label_anchor_for_poly(g)
                        area_data.append((num, f"{area_m2:.2f}", c))

        # --- Слои подписей ---
        if want_numbering and num_points_data:
            self._make_number_layer(num_points_data, self.crs_widget.crs())
        if area_data:
            self._make_area_label_layer(area_data, self.crs_widget.crs())

        if self._preview_layers:
            self.map_canvas.setLayers(list(self._preview_layers))

        if self._total_area_m2 > 0:
            self.total_area_label.setText(
                tr("ImportDialog", "Общая площадь: {area} м²").format(
                    area=f"{self._total_area_m2:.2f}"
                )
            )
            self.total_area_label.setVisible(True)

        self._apply_map_extent(rect)

    def _iter_vertices(self, geom):
        """Идёт по всем вершинам геометрии, включая мульти-части.

        Возвращает QgsPointXY-точки по одной.
        """
        if geom.isMultipart():
            for part in geom.asGeometryCollection():
                for v in self._iter_vertices(part):
                    yield v
        else:
            for v in geom.vertices():
                yield QgsPointXY(v.x(), v.y())

    def _label_anchor_for_poly(self, geom):
        """Возвращает точку для подписи площади полигона.

        Для обычного полигона — центроид.
        Для мультиполигона центроид всей геометрии может лежать
        вне контуров. Тогда берём центроид самого крупного контура —
        чтобы подпись гарантированно оказалась внутри.

        Параметры:
            geom — QgsGeometry (Polygon или MultiPolygon).

        Возвращает QgsPointXY.
        """
        if not geom.isMultipart():
            return geom.centroid().asPoint()

        parts = geom.asGeometryCollection()
        if not parts:
            return geom.centroid().asPoint()

        biggest = max(parts, key=lambda p: p.area())
        return biggest.centroid().asPoint()

    def _make_area_label_layer(self, pts_data, crs):
        """Создаёт временный точечный слой для подписей площадей.

        Параметры:
            pts_data — список (номер_объекта, текст_площади, QgsPointXY).
                       Номер используется как нижний индекс: S₁, S₂, …
                       Точка — центроид объекта или крупнейшего контура.
            crs      — СК исходных данных.

        Слой не сохраняется на диск. Маркер прозрачный, видны
        только подписи. Единицы — м². Нижний индекс — через HTML-тег
        <sub>, поэтому у формата подписи включён setAllowHtmlFormatting.
        """
        layer = QgsVectorLayer(f"Point?crs={crs.authid()}", "preview_area", "memory")
        prov = layer.dataProvider()
        prov.addAttributes([QgsField("label", T_STRING)])
        layer.updateFields()

        feats = []
        area_unit = tr("ImportDialog", "м²")
        for num, area_text, pt in pts_data:
            # HTML-разметка: S с нижним индексом = площадь + единицы.
            label = f"S<sub>{num}</sub>={area_text} {area_unit}"
            f = QgsFeature(layer.fields())
            f.setGeometry(QgsGeometry.fromPointXY(pt))
            f.setAttributes([label])
            feats.append(f)
        prov.addFeatures(feats)
        layer.updateExtents()

        symbol = QgsMarkerSymbol.createSimple(
            {
                "name": "circle",
                "color": "0,0,0,0",
                "size": "0.1",
                "outline_style": "no",
            }
        )
        layer.renderer().setSymbol(symbol)

        # Подписи площадей — тёмно-синие, чуть крупнее номеров.
        settings = QgsPalLayerSettings()
        settings.fieldName = "label"
        settings.isExpression = False
        try:
            settings.enabled = True
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")

        ds = self.display_settings
        area_color = ds.get("area_label_color", QColor(0, 60, 160, 255))
        area_size = ds.get("area_label_size", 10)

        fmt = QgsTextFormat()
        fmt.setSize(area_size)
        try:
            fmt.setColor(area_color)
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")
        # Разрешаем HTML-разметку в подписи — иначе <sub> выведется
        # буквально как текст. Метод есть в QGIS 3.16+, у нас 3.44.
        try:
            fmt.setAllowHtmlFormatting(True)
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")
        settings.setFormat(fmt)
        layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
        layer.setLabelsEnabled(True)
        layer.triggerRepaint()

        self._preview_layers.append(layer)

    def _make_number_layer(self, pts_data, crs):
        """Создаёт временный точечный слой только для подписей номеров.

        Параметры:
            pts_data — список (номер, QgsPointXY)
            crs      — СК исходных данных

        Слой не добавляется в QgsProject и не сохраняется на диск.
        Маркер прозрачный, чтобы были видны только подписи.
        """
        layer = QgsVectorLayer(f"Point?crs={crs.authid()}", "preview_num", "memory")
        prov = layer.dataProvider()
        prov.addAttributes([QgsField("num", T_INT)])
        layer.updateFields()

        feats = []
        for num, pt in pts_data:
            f = QgsFeature(layer.fields())
            f.setGeometry(QgsGeometry.fromPointXY(pt))
            f.setAttributes([num])
            feats.append(f)
        prov.addFeatures(feats)
        layer.updateExtents()

        symbol = QgsMarkerSymbol.createSimple(
            {
                "name": "circle",
                "color": "0,0,0,0",
                "size": "0.1",
                "outline_style": "no",
            }
        )
        layer.renderer().setSymbol(symbol)

        ds = self.display_settings
        num_color = ds.get("num_label_color", QColor(180, 0, 0, 255))
        num_size = ds.get("num_label_size", 10)
        _enable_number_labels(
            layer,
            color=f"{num_color.red()},{num_color.green()},"
            f"{num_color.blue()},{num_color.alpha()}",
            size=num_size,
        )

        self._preview_layers.append(layer)
        self._temp_layer = layer

    def _collect_geometries(self, wkb, parsed_blocks):
        """Собирает список QgsGeometry без добавления в слой.

        Используется для превью-карты. Логика полностью совпадает
        с _build_features, чтобы превью было 1:1 с результатом импорта.
        """
        geoms = []
        is_poly = wkb in (_QgsWkbTypesType_Polygon, _QgsWkbTypesType_MultiPolygon)
        is_line = wkb in (_QgsWkbTypesType_LineString, _QgsWkbTypesType_MultiLineString)

        if wkb == _QgsWkbTypesType_Point:
            for block in parsed_blocks:
                for x, y, _row in block:
                    geoms.append(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
            return geoms

        for block in parsed_blocks:
            if not block:
                continue

            # Кортежи из (x, y, row) — чтобы _split_polygon_points
            # мог работать с ними и сохранять связь с исходной строкой.
            pts_xyz = [(x, y, row) for x, y, row in block]

            if is_poly:
                sub_groups = self._split_polygon_points(pts_xyz)
            else:
                sub_groups = [pts_xyz]

            for pts in sub_groups:
                if is_line and len(pts) < 2:
                    continue
                if is_poly and len(pts) < 3:
                    continue

                ring = [QgsPointXY(x, y) for x, y, _ in pts]
                if wkb == _QgsWkbTypesType_LineString:
                    g = QgsGeometry.fromPolylineXY(ring)
                elif wkb == _QgsWkbTypesType_MultiLineString:
                    g = QgsGeometry.fromMultiPolylineXY([ring])
                elif wkb == _QgsWkbTypesType_Polygon:
                    g = QgsGeometry.fromPolygonXY([ring])
                else:
                    g = QgsGeometry.fromMultiPolygonXY([[ring]])

                if not g.isEmpty():
                    geoms.append(g)

        return geoms

    # --------------------------------------------------------
    # Загрузка данных
    # --------------------------------------------------------
    def _blocks_has_headers(self, blocks):
        """Есть ли заголовок в первой строке переданных блоков."""
        if not blocks or not blocks[0]:
            return False
        first = blocks[0][0]
        data_all = list(blocks[0][1:])
        for b in blocks[1:]:
            data_all.extend(b)
        if not data_all:
            return False
        data_rows = data_all[:6]

        def count_num(r):
            return sum(1 for c in r if _is_num_or_hms(str(c)))

        def count_nonempty(r):
            return sum(1 for c in r if str(c).strip())

        if count_nonempty(first) == 0:
            return False
        data_num_counts = [count_num(r) for r in data_rows if count_nonempty(r) > 0]
        if not data_num_counts:
            return False
        avg_data = sum(data_num_counts) / len(data_num_counts)
        return count_num(first) < avg_data

    def _parse_text_any(self, text):
        """Разбирает текст, подбирая подходящий разделитель."""
        key = _delim_key(self.delim.currentText())
        if key == "авто":
            d = self._detect_delimiter(text)
        else:
            d = DELIMS.get(key) or "\t"
        blocks = self._parse_text(text, d)
        if blocks:
            ok, _, _, _ = self._looks_like_coords(blocks)
            if ok:
                return blocks
        for k in DELIMS:
            if k == key:
                continue
            dd = self._detect_delimiter(text) if k == "авто" else DELIMS.get(k)
            if not dd:
                continue
            b = self._parse_text(text, dd)
            if b:
                ok, _, _, _ = self._looks_like_coords(b)
                if ok:
                    return b
        return blocks

    def _detect_coord_columns(self, headers, has_headers, sample, ncols, has_deg):
        """Определяет колонки координат в одном файле.

        Возвращает (format, [индексы колонок]). Приоритет — заголовки
        X/Y (Новый X, Долгота, North...); колонки-счётчики (1, 2, 3...)
        и колонки-идентификаторы (Номер, №, id) координатами не считаются.
        """
        if has_deg:
            cols = []
            for j in range(ncols):
                ok = tot = 0
                for r in sample:
                    if j < len(r):
                        tot += 1
                        v, _e = parse_hms_one(r[j])
                        if v is not None:
                            ok += 1
                if tot and ok / tot >= 0.7:
                    cols.append(j)
            return FMT_HMS_ONE, cols[:2]

        num_cols = []
        for j in range(ncols):
            ok = tot = 0
            for r in sample:
                if j < len(r):
                    tot += 1
                    if _num(r[j]) is not None:
                        ok += 1
            if tot and ok / tot >= 0.7:
                num_cols.append(j)

        coord = list(num_cols)
        roles = {}
        if has_headers:
            for j in range(ncols):
                roles[j] = _header_coord_role(headers[j] if j < len(headers) else "")
            coord = [j for j in coord if roles.get(j) != "id"]
        coord = [j for j in coord if not _looks_like_counter_col(sample, j)]

        if has_headers:
            xh = [j for j in coord if roles.get(j) == "x"]
            yh = [j for j in coord if roles.get(j) == "y"]
            if xh and yh and xh[0] != yh[0]:
                return FMT_DECIMAL, [xh[0], yh[0]]

        if len(coord) >= 6 and sample:
            vals = [_num(self._cell(sample[0], c)) for c in coord[:6]]
            if all(v is not None for v in vals):
                _, m1, s1, _, m2, s2 = vals
                if 0 <= m1 < 60 and 0 <= s1 < 60 and 0 <= m2 < 60 and 0 <= s2 < 60:
                    return FMT_HMS_THREE, coord[:6]

        if len(coord) >= 2:
            return FMT_DECIMAL, coord[:2]
        return FMT_DECIMAL, []

    def _classify_coord_kind(self, fmt, coord_cols, sample):
        """Тип координат по значениям: 'degrees', 'meters' или 'unknown'."""
        if fmt in (FMT_HMS_ONE, FMT_HMS_THREE):
            return "degrees"
        max_abs = 0.0
        found = False
        for r in sample:
            for c in (coord_cols[0], coord_cols[1]):
                v = _parse_coord_value(self._cell(r, c))
                if v is None:
                    continue
                found = True
                if abs(v) > max_abs:
                    max_abs = abs(v)
        if not found:
            return "unknown"
        if max_abs <= 180:
            return "degrees"
        if max_abs >= 1000:
            return "meters"
        return "unknown"

    def _normalize_file_table(self, blocks):
        """Разбирает структуру одного файла для объединения.

        Значения строк не преобразуются — сохраняются как в файле.
        Возвращает dict (headers, blocks, format, coord_cols, kind,
        has_headers, structure) или None.
        """
        if not blocks:
            return None
        has_headers = self._blocks_has_headers(blocks)
        if has_headers:
            headers = [str(c) for c in blocks[0][0]]
            data_blocks = []
            for bi, b in enumerate(blocks):
                rows = list(b[1:]) if bi == 0 else list(b)
                if rows:
                    data_blocks.append(rows)
        else:
            ncols = max(len(r) for b in blocks for r in b)
            headers = [f"col{i + 1}" for i in range(ncols)]
            data_blocks = [list(b) for b in blocks]
        if not data_blocks:
            return None

        all_rows = [r for b in data_blocks for r in b]
        ncols = max(len(r) for r in all_rows)
        sample = all_rows[: min(20, len(all_rows))]

        has_deg = any("°" in str(c) for r in all_rows[:10] for c in r)
        fmt, coord_cols = self._detect_coord_columns(
            headers, has_headers, sample, ncols, has_deg
        )
        if len(coord_cols) < 2:
            return None

        kind = self._classify_coord_kind(fmt, coord_cols, sample)
        return {
            "headers": headers,
            "blocks": data_blocks,
            "format": fmt,
            "coord_cols": tuple(coord_cols),
            "kind": kind,
            "has_headers": has_headers,
            "structure": {
                "format": fmt,
                "kind": kind,
                "ncols": ncols,
                "coord_cols": tuple(coord_cols),
                "has_headers": has_headers,
                "headers": (
                    tuple(h.strip().lower() for h in headers) if has_headers else None
                ),
            },
        }

    def _multi_structure_problem(self, normalized):
        """Сравнивает структуру нескольких файлов.

        Возвращает None, если структура одинакова, иначе ключ причины:
        'format', 'units', 'columns', 'coord_pos', 'headers'.
        """
        if len(normalized) < 2:
            return None
        base = normalized[0][1]["structure"]
        for _label, n in normalized[1:]:
            sig = n["structure"]
            if sig["format"] != base["format"]:
                return "format"
            if sig["kind"] != base["kind"]:
                return "units"
            if sig["ncols"] != base["ncols"]:
                return "columns"
            if sig["coord_cols"] != base["coord_cols"]:
                return "coord_pos"
            if sig["has_headers"] != base["has_headers"] or (
                sig["headers"] != base["headers"]
            ):
                return "headers"
        return None

    def _structure_warning_text(self, normalized, problem):
        """Возвращает (заголовок, текст) предупреждения о разной структуре."""
        ctx = "ImportDialog"
        reasons = {
            "format": tr(ctx, "разный формат записи координат"),
            "units": tr(ctx, "разный тип координат (градусы / прямоугольные)"),
            "columns": tr(ctx, "разное число колонок"),
            "coord_pos": tr(ctx, "разное расположение колонок координат"),
            "headers": tr(ctx, "разные заголовки"),
        }
        kind_names = {
            "degrees": tr(ctx, "градусы"),
            "meters": tr(ctx, "метры"),
            "unknown": tr(ctx, "не определено"),
        }
        details = []
        for label, n in normalized:
            sig = n["structure"]
            line = tr(
                ctx,
                "• {file}: колонок — {cols}, координаты — {coords}, тип — {kind}",
            ).format(
                file=os.path.basename(label),
                cols=sig["ncols"],
                coords=", ".join(str(c + 1) for c in sig["coord_cols"]),
                kind=kind_names.get(sig["kind"], sig["kind"]),
            )
            details.append(line)
        msg = tr(
            ctx,
            "Невозможно загрузить файлы вместе: у них разная структура "
            "таблицы ({reason}).\n\n"
            "{details}\n\n"
            "Выберите файлы с одинаковой структурой или загрузите их "
            "по отдельности.",
        ).format(
            reason=reasons.get(problem, tr(ctx, "структура не совпадает")),
            details="\n".join(details),
        )
        return tr(ctx, "Разная структура файлов"), msg

    def _validate_multi_sources(self, sources):
        """Разбирает структуру файлов и проверяет совместимость.

        Возвращает (normalized, problem): problem — None или ключ причины.
        """
        normalized = []
        for label, blocks in sources:
            try:
                n = self._normalize_file_table(blocks)
            except Exception as e:  # noqa: BLE001
                _log_ignored_exception(e, f"ошибка разбора {label}")
                n = None
            if n:
                normalized.append((label, n))
        if not normalized:
            return [], None
        problem = self._multi_structure_problem(normalized)
        return normalized, problem

    def _apply_coord_combos(self, fmt, coord_cols):
        """Привязывает колонки координат к выпадашкам по формату."""
        if fmt == FMT_HMS_THREE:
            combos = [self.c1d, self.c1m, self.c1s, self.c2d, self.c2m, self.c2s]
            pairs = [(combos[k], coord_cols[k]) for k in range(min(6, len(coord_cols)))]
        elif fmt == FMT_HMS_ONE:
            pairs = [(self.c1_combo, coord_cols[0]), (self.c2_combo, coord_cols[1])]
        else:
            pairs = [(self.x_combo, coord_cols[0]), (self.y_combo, coord_cols[1])]
        for combo, col in pairs:
            combo.blockSignals(True)
            combo.setCurrentIndex(col + 1)
            combo.blockSignals(False)

    def _load_multi_sources(self, sources, multi_entries=None):
        """Объединяет несколько файлов в одну таблицу.

        Структуры файлов должны совпадать. Исходные колонки сохраняются
        в порядке и виде, как в файлах; границы файлов сохраняются.
        multi_entries — исходники файлов (тексты/блоки) для переразбора
        при смене разделителя.
        """
        ctx = "ImportDialog"
        normalized, problem = self._validate_multi_sources(sources)
        if not normalized:
            _msg_warning(
                self,
                tr(ctx, "Нет данных"),
                tr(ctx, "Не удалось разобрать координаты в выбранных файлах."),
            )
            return
        if problem is not None:
            title, msg = self._structure_warning_text(normalized, problem)
            _msg_warning(self, title, msg)
            return

        self._reset_before_load()
        self._multi_sources = list(multi_entries) if multi_entries else []

        first = normalized[0][1]
        headers = list(first["headers"])
        fmt = first["format"]
        coord_cols = list(first["coord_cols"])

        data_blocks = []
        for _label, n in normalized:
            for b in n["blocks"]:
                if b:
                    data_blocks.append([list(r) for r in b])

        self._source_text = ""
        self._manual_entry = False
        self.blocks = []
        self.headers = headers
        self.data_blocks = data_blocks
        self.rows = [r for b in data_blocks for r in b]
        self.detected_format = fmt

        self._fill_column_combos()
        self._apply_coord_combos(fmt, coord_cols)

        labels = _fmt_labels()
        units = self._current_units()
        units_text = tr("KYB", "градусы" if units == "degrees" else "метры")
        self.format_label.setText(
            tr(ctx, "Формат: {fmt} ({units})").format(fmt=labels[fmt], units=units_text)
        )
        self.headers_label.setText(
            tr(ctx, "Заголовки: есть")
            if first["has_headers"]
            else tr(ctx, "Заголовки: нет")
        )

        idx = {FMT_DECIMAL: 0, FMT_HMS_ONE: 1, FMT_HMS_THREE: 2}[fmt]
        self.coord_stack.setCurrentIndex(idx)
        self._update_axis_visibility()
        self._update_axis_labels()
        self._update_crs_warning()
        self._fill_preview()
        self._update_map_preview()

    def _zip_members(self, zf):
        """Список поддерживаемых файлов внутри ZIP (без системных)."""
        members = []
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if name.startswith("__MACOSX/") or name.startswith(".git/"):
                continue
            if name.startswith(".DS_Store"):
                continue
            if os.path.splitext(name)[1].lower() in SUPPORTED_FILE_EXT:
                members.append(name)
        members.sort()
        return members

    def _collect_entries(self, paths):
        """Список (отображаемое имя, ключ) для обычных файлов и файлов архивов.

        Ключ: ("local", path) или ("zipmember", zip_path, member).
        Отображаемое имя для файла архива — путь архива + путь внутри.
        """
        entries = []
        for path in paths:
            ext = os.path.splitext(path)[1].lower()
            if ext == ".zip":
                try:
                    with zipfile.ZipFile(path, "r") as zf:
                        members = self._zip_members(zf)
                except (zipfile.BadZipFile, OSError, RuntimeError):
                    continue
                for m in members:
                    entries.append((os.path.join(path, m), ("zipmember", path, m)))
            else:
                entries.append((path, ("local", path)))
        return entries

    def _entry_sample(self, key):
        """Первая строка данных для ключа (обычный файл или файл архива)."""
        kind = key[0]
        if kind == "local":
            return self._local_file_sample(key[1])
        if kind == "zipmember":
            zpath, member = key[1], key[2]
            ext = os.path.splitext(member)[1].lower()
            try:
                with zipfile.ZipFile(zpath, "r") as zf:
                    return self._zip_file_sample(zf, member, ext)
            except Exception:  # noqa: BLE001 — образец не критичен
                return ""
        return ""

    def _delete_temp(self, tmp_path):
        """Удаляет временный файл (ошибку игнорируем)."""
        try:
            os.unlink(tmp_path)
        except OSError:
            pass

    def _collect_sources_by_keys(self, keys):
        """Читает отмеченные ключи в источники (текст/Excel) и spatial.

        Ключи: ("local", path) или ("zipmember", zip_path, member).
        Возвращает (sources, spatial, entries):
            sources — [(имя, blocks)],
            spatial — список ключей пространственных файлов,
            entries — исходники для переразбора при смене разделителя:
                      («text», имя, текст) / («blocks», имя, blocks).
        """
        ctx = "ImportDialog"
        sources = []
        spatial = []
        entries = []
        total = len(keys)
        try:
            for idx, key in enumerate(keys, 1):
                name = (
                    os.path.basename(key[1])
                    if key[0] == "local"
                    else os.path.basename(key[2])
                )
                self._progress_show(
                    tr(ctx, "Файл {idx} из {total}: {file}").format(
                        idx=idx, total=total, file=name
                    ),
                    value=idx - 1,
                    maximum=total,
                )
                ext = os.path.splitext(name)[1].lower()
                if key[0] == "local":
                    path = key[1]
                    if ext in (".xls", ".xlsx", ".ods"):
                        blocks = self._read_excel_via_ogr(path)
                        if blocks:
                            sources.append((name, blocks))
                            entries.append(("blocks", name, blocks))
                    elif ext in (".csv", ".txt", ".tab"):
                        text = None
                        try:
                            with open(path, encoding=self._py_encoding()) as f:
                                text = f.read()
                        except (OSError, UnicodeDecodeError, LookupError):
                            try:
                                with open(path, "rb") as f:
                                    raw = f.read()
                                text = raw.decode("cp1251", errors="replace")
                            except OSError:
                                continue
                        blocks = self._parse_text_any(text) if text else None
                        if blocks:
                            sources.append((name, blocks))
                            entries.append(("text", name, text))
                    elif ext in (".shp", ".geojson", ".json", ".kml", ".gpkg"):
                        spatial.append(key)
                    continue

                zpath, member = key[1], key[2]
                try:
                    with zipfile.ZipFile(zpath, "r") as zf:
                        with zf.open(member) as f:
                            raw = f.read()
                except Exception as e:  # noqa: BLE001
                    _log_ignored_exception(e, f"не удалось прочитать {member}")
                    continue
                if ext in (".csv", ".txt", ".tab"):
                    try:
                        text = raw.decode(self._py_encoding())
                    except (UnicodeDecodeError, LookupError):
                        try:
                            text = raw.decode("cp1251")
                        except Exception:
                            text = raw.decode("utf-8", errors="replace")
                    blocks = self._parse_text_any(text)
                    if blocks:
                        sources.append((name, blocks))
                        entries.append(("text", name, text))
                elif ext in (".xls", ".xlsx", ".ods"):
                    import tempfile

                    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
                        tmp.write(raw)
                        tmp_path = tmp.name
                    try:
                        blocks = self._read_excel_via_ogr(tmp_path)
                    finally:
                        self._delete_temp(tmp_path)
                    if blocks:
                        sources.append((name, blocks))
                        entries.append(("blocks", name, blocks))
                elif ext in (".shp", ".geojson", ".json", ".kml", ".gpkg"):
                    spatial.append(key)
        finally:
            self._progress_hide()
        return sources, spatial, entries

    def _load_spatial_key(self, key):
        """Загружает пространственный файл (обычный или из архива)."""
        if key[0] == "local":
            self._load_file(key[1])
            return
        zpath, member = key[1], key[2]
        ext = os.path.splitext(member)[1].lower()
        import tempfile

        try:
            with zipfile.ZipFile(zpath, "r") as zf:
                with zf.open(member) as f:
                    raw = f.read()
        except Exception as e:  # noqa: BLE001
            _log_ignored_exception(e, f"не удалось прочитать {member}")
            return
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
            tmp.write(raw)
            tmp_path = tmp.name
        try:
            self._reset_before_load()
            self._load_spatial_file(tmp_path)
        finally:
            self._delete_temp(tmp_path)

    def _load_entries_unified(self, keys, prepared=None):
        """Загружает отмеченные файлы (обычные и из архивов) в одну таблицу."""
        ctx = "ImportDialog"
        names = [
            os.path.basename(k[1]) if k[0] == "local" else os.path.basename(k[2])
            for k in keys
        ]
        if names:
            self.file_edit.setText("; ".join(names))
        if prepared is not None:
            sources, spatial, entries = prepared
        else:
            sources, spatial, entries = self._collect_sources_by_keys(keys)
        if sources:
            self._progress_show(tr(ctx, "Подготовка предпросмотра…"))
            try:
                self._load_multi_sources(sources, multi_entries=entries)
            finally:
                self._progress_hide()
        elif spatial:
            self._load_spatial_key(spatial[0])

    def _run_entries_dialog_and_load(self, entries, title, info_text=None):
        """Диалог выбора файлов → проверка структуры → загрузка выбранного."""
        ctx = "ImportDialog"
        cache = {}

        def validate(selected):
            sources, spatial, entries = self._collect_sources_by_keys(selected)
            if not sources:
                cache["prepared"] = (sources, spatial, entries)
                return None
            normalized, problem = self._validate_multi_sources(sources)
            if not normalized:
                return (
                    tr(ctx, "Нет данных"),
                    tr(ctx, "Не удалось разобрать координаты в выбранных файлах."),
                )
            if problem is not None:
                return self._structure_warning_text(normalized, problem)
            cache["prepared"] = (sources, spatial, entries)
            return None

        selected = self._show_file_list_dialog(
            entries,
            title,
            tr(ctx, "Файл"),
            self._entry_sample,
            info_text=info_text,
            validate=validate,
        )
        if not selected:
            return
        self._load_entries_unified(selected, prepared=cache.get("prepared"))

    def on_browse(self):
        """Открывает диалог выбора файла(ов) и грузит выбранный(ые).

        Поддерживаются три группы форматов:
            • текстовые — .csv, .txt, .tab;
            • Excel — .xls, .xlsx, .ods (через GDAL/OGR);
            • пространственные — .shp, .geojson, .json, .kml, .gpkg;
            • архивы — .zip.

        Множественный выбор: пользователь может выделить несколько файлов
        (Ctrl/Shift/Click). Если выбран один файл — грузится как обычно.
        Если несколько (включая архивы) — открывается единый диалог выбора
        с деревом «файл/архив → файлы» и первой строкой данных.
        """
        ctx = "ImportDialog"
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            tr(ctx, "Файл"),
            "",
            tr(
                ctx,
                "Все поддерживаемые (*.csv *.txt *.tab *.xls *.xlsx *.ods "
                "*.shp *.geojson *.json *.kml *.gpkg *.zip);;"
                "Текстовые (*.csv *.txt *.tab);;"
                "Excel (*.xls *.xlsx *.ods);;"
                "Пространственные (*.shp *.geojson *.json *.kml *.gpkg);;"
                "Архивы (*.zip);;"
                "Все файлы (*.*)",
            ),
        )
        if not paths:
            return
        if len(paths) == 1:
            self._load_file(paths[0])
            return

        # Несколько файлов/архивов — единый диалог выбора (дерево
        # «файл/архив → файлы») с первой строкой данных и проверкой
        # структуры, затем объединение.
        entries = self._collect_entries(paths)
        if not entries:
            _msg_warning(
                self,
                tr(ctx, "Пусто"),
                tr(ctx, "Нет данных"),
            )
            return
        self._run_entries_dialog_and_load(
            entries,
            tr(ctx, "Выбор файлов"),
            info_text=tr(
                ctx, "Выбрано файлов: {count}. Отметьте те, которые нужно загрузить:"
            ).format(count=len(entries)),
        )

    def on_browse_save(self):
        """Открывает диалог сохранения .gpkg и проставляет путь."""
        ctx = "ImportDialog"
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr(ctx, "Сохранить в GeoPackage"),
            "",
            tr(ctx, "GeoPackage (*.gpkg)"),
        )
        if not path:
            return
        if not path.lower().endswith(".gpkg"):
            path += ".gpkg"
        self.save_path_edit.setText(path)
        self.cb_save_file.setChecked(True)

    def _progress_show(self, text="", value=None, maximum=None):
        """Показывает полосу прогресса внизу окна.

        value/maximum = None → бегущий индикатор (неизвестный объём).
        Иначе — заполненная полоса value из maximum.
        """
        self.progress_label.setText(text)
        self.progress_label.setVisible(bool(text))
        if value is None or maximum is None:
            self.progress_bar.setRange(0, 0)  # бегущий индикатор
        else:
            self.progress_bar.setRange(0, max(1, maximum))
            self.progress_bar.setValue(value)
        self.progress_bar.setVisible(True)
        QApplication.processEvents()

    def _progress_hide(self):
        """Скрывает полосу прогресса."""
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)

    def _load_file(self, path):
        """Читает файл и запускает разбор.

        По расширению определяем тип:
            • Excel (.xls/.xlsx/.ods) — через GDAL/OGR как таблица;
            • пространственные (.shp/.geojson/.json/.kml/.gpkg) —
              через OGR как готовая геометрия;
            • архивы (.zip) — распаковываем и загружаем;
            • всё остальное — как текстовый файл в выбранной кодировке.
        """
        ctx = "ImportDialog"

        ext = os.path.splitext(path)[1].lower()

        if ext == ".zip":
            # Сброс выполняется внутри _load_zip_file после проверки выбора.
            self.file_edit.setText(path)
            self._load_zip_file(path)
            return

        # Сбрасываем всё, что осталось от предыдущей загрузки.
        self._reset_before_load()

        self.file_edit.setText(path)

        self._progress_show(tr(ctx, "Чтение файла…"))
        try:
            if ext in (".xls", ".xlsx", ".ods"):
                self._load_excel_file(path)
                return

            if ext in (".shp", ".geojson", ".json", ".kml", ".gpkg"):
                self._load_spatial_file(path)
                return

            # Текстовый формат.
            try:
                with open(path, encoding=self._py_encoding()) as f:
                    text = f.read()
            except (OSError, UnicodeDecodeError, LookupError) as e:
                _msg_warning(
                    self,
                    tr(ctx, "Ошибка"),
                    tr(ctx, "Не удалось прочитать файл:\n{e}").format(e=e),
                )
                return
            self._progress_show(tr(ctx, "Подготовка предпросмотра…"))
            self._load_text(
                text,
                source=tr(ctx, "файл «{path}»").format(path=path),
            )
        finally:
            self._progress_hide()

    def on_clipboard(self):
        """Загружает текст из буфера обмена."""
        ctx = "ImportDialog"
        text = QApplication.clipboard().text()
        if not text.strip():
            _msg_warning(
                self,
                tr(ctx, "Пусто"),
                tr(ctx, "В буфере нет текста"),
            )
            return

        # Сбрасываем всё, что осталось от предыдущей загрузки,
        # включая spatial-состояние.
        self._reset_before_load()
        self.file_edit.clear()

        self._load_text(
            text,
            source=tr(ctx, "буфер обмена"),
        )

    def _reset_before_load(self):
        """Сбрасывает состояние перед загрузкой нового источника.

        Вызывается в самом начале любой загрузки — из файла или
        из буфера. Без этого возможна «смесь»: например, загрузили
        KML (spatial), потом из буфера (текст) — spatial_data
        остаётся висеть, карта рисует одно, таблица другое.

        Что сбрасываем:
            • блоки текста и заголовки;
            • сохранённый исходный текст;
            • признаки spatial-входа и его данные;
            • таблицу предпросмотра;
            • резиновые ленты и временные слои на карте.
        """
        self.blocks = []
        self.data_blocks = []
        self.rows = []
        self.headers = []
        self._source_text = ""
        self._multi_sources = []
        self._manual_entry = False

        self.spatial_data = []
        self._is_spatial_input = False

        self.preview.blockSignals(True)
        self.preview.clear()
        self.preview.setRowCount(0)
        self.preview.setColumnCount(0)
        self.minimum_points_note.hide()
        self.preview.blockSignals(False)

        self.format_label.setText(tr("ImportDialog", "Формат: —"))
        self.headers_label.setText(tr("ImportDialog", "Заголовки: —"))

        self._clear_rubber()
        self._clear_temp_layer()

        self._total_area_m2 = 0.0
        self.total_area_label.setVisible(False)
        self._selection_before_menu = []

        # Поле «Геометрия» возвращаем к доступному состоянию.
        try:
            self.geom_combo.setEnabled(True)
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")

    def on_help(self):
        """Открывает локальную справку (HELP.html или HELP_ru.html)."""
        s = QgsSettings()
        locale = s.value("locale/userLocale", "", type=str)
        lang = locale.split("_")[0] if "_" in locale else locale

        plugin_dir = os.path.dirname(__file__)
        filename = "HELP_ru.html" if lang == "ru" else "HELP.html"
        help_path = os.path.join(plugin_dir, filename)

        if os.path.exists(help_path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(help_path))
        else:
            # Запасной вариант: GitHub репозиторий
            QDesktopServices.openUrl(
                QUrl("https://github.com/KybApp/kyb_import_coords")
            )

    def on_clear(self):
        """Полностью очищает форму и превью."""
        self.file_edit.clear()
        self._source_text = ""
        self._multi_sources = []
        # Сбрасываем пространственный вход.
        self.spatial_data = []
        self._is_spatial_input = False
        self.geom_combo.setEnabled(True)
        self.blocks = []
        self.data_blocks = []
        self.rows = []
        self.headers = []
        self._manual_entry = False
        self._clear_layer_name_error()
        self._clear_crs_error()
        self.name_warning.setVisible(False)
        self._name_warn_shown = False
        self.crs_warning.setVisible(False)
        self._selection_before_menu = []

        self.preview.clear()
        self.preview.setRowCount(0)
        self.preview.setColumnCount(0)
        self.minimum_points_note.hide()
        self.format_label.setText(tr("ImportDialog", "Формат: —"))
        self.headers_label.setText(tr("ImportDialog", "Заголовки: —"))

        combos = [
            self.x_combo,
            self.y_combo,
            self.c1_combo,
            self.c2_combo,
            self.c1d,
            self.c1m,
            self.c1s,
            self.c2d,
            self.c2m,
            self.c2s,
        ]
        for c in combos:
            c.blockSignals(True)
            c.clear()
            c.addItem("—")
            c.blockSignals(False)
        self.coord_stack.setCurrentIndex(0)
        # Возвращаем видимость всех текстовых опций —
        # spatial-режим снят, обычная раскладка восстановлена.
        self._update_options_visibility()
        self._clear_rubber()
        self._clear_temp_layer()

        try:
            self.map_canvas.refresh()
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")

    def _py_encoding(self):
        """Возвращает имя кодировки Python для выбранного варианта."""
        e = self.enc.currentText()
        return {"UTF-8": "utf-8", "CP1251": "cp1251", "UTF-16": "utf-16"}.get(
            e, "utf-8"
        )

    def _current_delim(self):
        """Возвращает символ-разделитель с учётом режима 'авто'."""
        key = _delim_key(self.delim.currentText())
        if key == "авто":
            if self._source_text:
                return self._detect_delimiter(self._source_text)
            return "\t"
        return DELIMS.get(key) or "\t"

    def _detect_delimiter(self, text):
        """Автоопределение разделителя.

        Для каждого кандидата считаем число колонок в первых строках.
        Побеждает самый стабильный; при равной стабильности — тот, где
        больше числовых ячеек (чтобы десятичная запятая внутри чисел не
        принималась за разделитель колонок). Если ни один кандидат не дал
        ≥2 колонок, возвращается таб.
        """
        lines = [line for line in text.splitlines() if line.strip()][:15]
        if not lines:
            return "\t"

        candidates = ["\t", ",", ";", " "]
        best = "\t"
        best_score = None

        for d in candidates:
            counts = []
            num_cells = 0
            total_cells = 0
            for line in lines:
                if d == " ":
                    cells = line.split()
                else:
                    try:
                        cells = next(csv.reader([line], delimiter=d))
                    except (csv.Error, ValueError):
                        cells = []
                counts.append(len(cells))
                for c in cells:
                    c = str(c).strip().strip('"')
                    if c:
                        total_cells += 1
                        if _is_num_or_hms(c):
                            num_cells += 1

            multi = [c for c in counts if c > 1]
            if not multi:
                continue

            cnt = Counter(multi)
            top_count, top_freq = cnt.most_common(1)[0]
            consistency = top_freq / len(multi)
            num_ratio = num_cells / total_cells if total_cells else 0.0
            score = (consistency, num_ratio, top_count)

            if best_score is None or score > best_score:
                best_score = score
                best = d

        return best

    def _clean_cell(self, c):
        """Убирает обрамляющие двойные кавычки и пробелы.

        Нужно, чтобы строка из одной ячейки "" считалась пустой.
        """
        if c is None:
            return ""
        s = str(c).strip()
        while len(s) >= 2 and s[0] == '"' and s[-1] == '"':
            s = s[1:-1].strip()
        return s

    def _parse_text(self, text, delim):
        """Разбирает текст в блоки строк.

        Пустая строка = граница нового блока. Для пробела используется
        line.split(), чтобы двойные пробелы не давали пустых ячеек.
        """
        blocks = []
        current = []
        for line in text.splitlines():
            if delim == " ":
                cells = line.split()
            else:
                try:
                    cells = next(csv.reader([line], delimiter=delim))
                except (csv.Error, ValueError):
                    cells = [line]
            cells = [self._clean_cell(c) for c in cells]
            if any(c for c in cells):
                current.append(cells)
            else:
                if current:
                    blocks.append(current)
                    current = []
        if current:
            blocks.append(current)
        return blocks

    def _load_excel_file(self, path):
        """Читает Excel через GDAL/OGR и загружает как таблицу."""
        ctx = "ImportDialog"
        blocks = self._read_excel_via_ogr(path)
        if blocks is None:
            _msg_warning(
                self,
                tr(ctx, "Не удалось прочитать Excel"),
                tr(
                    ctx,
                    "Файл «{path}» не читается через GDAL/OGR.\n\n"
                    "Возможные причины:\n"
                    "  • файл повреждён или защищён паролем;\n"
                    "  • формат не поддерживается сборкой GDAL.\n\n"
                    "Откройте файл в Excel/LibreOffice и сохраните в .csv.",
                ).format(path=path),
            )
            return
        self._load_from_blocks(
            blocks,
            source=tr(ctx, "Excel «{path}»").format(path=path),
        )

    def _read_excel_via_ogr(self, path):
        """Читает первый непустой лист Excel через OGR.

        Возвращает список блоков (как _parse_text) или None при ошибке.
        Первая строка листа трактуется как заголовки — OGR иначе не умеет.
        """
        try:
            from osgeo import ogr
        except ImportError:
            return None

        try:
            ds = ogr.Open(path)
        except (RuntimeError, OSError):
            return None
        if ds is None:
            return None

        try:
            target_layer = None
            for i in range(ds.GetLayerCount()):
                layer = ds.GetLayer(i)
                if layer is not None and layer.GetFeatureCount() > 0:
                    target_layer = layer
                    break
            if target_layer is None:
                return None

            defn = target_layer.GetLayerDefn()
            field_count = defn.GetFieldCount()
            headers = [defn.GetFieldDefn(j).GetName() for j in range(field_count)]

            rows = [headers]
            target_layer.ResetReading()
            feat = target_layer.GetNextFeature()
            while feat is not None:
                row = []
                for j in range(field_count):
                    val = feat.GetField(j)
                    row.append("" if val is None else str(val))
                rows.append(row)
                feat = target_layer.GetNextFeature()
        finally:
            ds = None

        if len(rows) < 2:
            return None

        blocks = []
        current = []
        for r in rows[1:]:
            if any(str(c).strip() for c in r):
                current.append([str(c).strip() for c in r])
            else:
                if current:
                    blocks.append(current)
                    current = []
        if current:
            blocks.append(current)
        if not blocks:
            return None

        blocks[0].insert(0, headers)
        return blocks

    def _load_from_blocks(self, blocks, source=None):
        """Загружает уже разобранные блоки (например, из Excel).

        Разделитель не применяется — данные пришли готовыми.
        _source_text остаётся пустым, чтобы смена разделителя
        не пыталась пересобрать таблицу.
        """
        ctx = "ImportDialog"
        if source is None:
            source = tr(ctx, "данные")
        self._source_text = ""

        if not blocks:
            _msg_warning(
                self,
                tr(ctx, "Пусто"),
                tr(ctx, "Нет данных"),
            )
            return

        ok, num_cells, _nonempty_cells, total_rows = self._looks_like_coords(blocks)
        if not ok:
            _msg_warning(
                self,
                tr(ctx, "Не похоже на координаты"),
                tr(
                    ctx,
                    "Загруженные данные ({source}) не похожи на таблицу "
                    "с координатами.\n\n"
                    "Строк: {total_rows}\n"
                    "Из них чисел: {num_cells}\n\n"
                    "Проверьте, что в файле есть колонки с координатами.",
                ).format(
                    source=source,
                    total_rows=total_rows,
                    num_cells=num_cells,
                ),
            )
            return

        self.blocks = blocks
        self._rebuild_from_raw()

    def _load_spatial_file(self, path):
        """Загружает .shp/.geojson/.kml/.gpkg через GDAL/OGR.

        Файл НЕ добавляется в проект. Объекты разбиваются по типам
        геометрии и складываются в self.spatial_data. Пользователь
        видит превью-карту и таблицу, но в проект ничего не попадает,
        пока он не нажмёт «Импортировать».
        """
        ctx = "ImportDialog"
        parts = self._read_spatial_via_ogr(path)
        if not parts:
            _msg_warning(
                self,
                tr(ctx, "Не удалось прочитать файл"),
                tr(
                    ctx,
                    "Файл «{path}» не читается через GDAL/OGR.\n\n"
                    "Возможные причины:\n"
                    "  • файл повреждён;\n"
                    "  • это не пространственный файл;\n"
                    "  • формат не поддерживается сборкой GDAL.",
                ).format(path=path),
            )
            return

        self.spatial_data = parts
        self._is_spatial_input = True
        self._source_text = ""

        # СК файла — берём у первого слоя.
        try:
            self._spatial_crs = parts[0]["layer"].crs()
        except (KeyError, AttributeError, RuntimeError):
            self._spatial_crs = None

        # Подставляем реальный тип геометрии в поле «Геометрия».
        # Если типов несколько — ставим первый, пользователь увидит
        # остальные при импорте как отдельные слои.
        try:
            base = QgsWkbTypes.geometryType(parts[0]["wkb"])
            if base == _QgsWkbTypesGeom_Point:
                i = self.geom_combo.findText(_geom_display("Точка"))
            elif base == _QgsWkbTypesGeom_Line:
                i = self.geom_combo.findText(_geom_display("Линия"))
            else:
                i = self.geom_combo.findText(_geom_display("Полигон"))
            if i >= 0:
                self.geom_combo.setCurrentIndex(i)
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")

        # Нумерация углов и точки по углам для spatial-файла
        # смысла не имеют — сразу снимаем, чтобы не засорять
        # превью. Пользователь может включить их вручную.
        self.cb_vertices.setChecked(False)
        self.cb_numbering.setChecked(False)

        # Обновляем интерфейс.
        self._update_options_visibility()
        self._fill_spatial_preview_table()
        self._update_map_preview()

        total = sum(len(p["features"]) for p in parts)
        self.iface.messageBar().pushInfo(
            tr("ImportDialog", "Импорт"),
            tr(
                "ImportDialog",
                "Загружено объектов: {total} (слоёв по типам: {layers})",
            ).format(total=total, layers=len(parts)),
        )

    def _load_zip_file(self, path):
        """Загружает файлы из ZIP-архива (диалог выбора файлов).

        Поддерживаются все форматы: .csv, .txt, .xls, .xlsx, .ods,
        .shp, .geojson, .json, .kml, .gpkg.
        Системные файлы (.DS_Store, __MACOSX, .git) игнорируются.
        """
        ctx = "ImportDialog"
        try:
            with zipfile.ZipFile(path, "r") as zf:
                members = self._zip_members(zf)
        except zipfile.BadZipFile:
            _msg_warning(
                self,
                tr(ctx, "Ошибка"),
                tr(ctx, "Файл «{name}» не является корректным ZIP-архивом.").format(
                    name=os.path.basename(path)
                ),
            )
            return
        except Exception as e:  # noqa: BLE001
            _msg_warning(
                self,
                tr(ctx, "Ошибка"),
                tr(ctx, "Не удалось прочитать архив:\n{e}").format(e=e),
            )
            return

        if not members:
            _msg_warning(
                self,
                tr(ctx, "Пустой архив"),
                tr(
                    ctx,
                    "В архиве «{name}» нет поддерживаемых файлов.\n\n"
                    "Поддерживаемые форматы:\n"
                    "  • Текстовые: .csv, .txt, .tab\n"
                    "  • Excel: .xls, .xlsx, .ods\n"
                    "  • Пространственные: .shp, .geojson, .json, .kml, .gpkg",
                ).format(name=os.path.basename(path)),
            )
            return

        entries = [(os.path.join(path, m), ("zipmember", path, m)) for m in members]
        self._run_entries_dialog_and_load(
            entries,
            tr(ctx, "Выбор файлов из архива"),
            info_text=tr(
                ctx, "В архиве {count} файлов. Выберите те, которые нужно загрузить:"
            ).format(count=len(members)),
        )

    def _read_excel_sample(self, path):
        """Первая строка данных из Excel-файла (через OGR, первые записи)."""
        try:
            from osgeo import ogr
        except ImportError:
            return ""
        try:
            ds = ogr.Open(path)
        except (RuntimeError, OSError):
            return ""
        if ds is None:
            return ""
        lines = []
        try:
            layer = None
            for i in range(ds.GetLayerCount()):
                lay = ds.GetLayer(i)
                if lay is not None and lay.GetFeatureCount() > 0:
                    layer = lay
                    break
            if layer is None:
                return ""
            defn = layer.GetLayerDefn()
            n = defn.GetFieldCount()
            layer.ResetReading()
            for _ in range(30):
                feat = layer.GetNextFeature()
                if feat is None:
                    break
                row = []
                for j in range(n):
                    v = feat.GetField(j)
                    row.append("" if v is None else str(v))
                lines.append(";".join(row))
        finally:
            ds = None
        return _first_data_line("\n".join(lines)) or ""

    def _local_file_sample(self, path, ext=None):
        """Первая строка данных из локального файла (текст или Excel)."""
        if ext is None:
            ext = os.path.splitext(path)[1].lower()
        if ext in (".xls", ".xlsx", ".ods"):
            try:
                return self._read_excel_sample(path)
            except Exception as e:  # noqa: BLE001 — образец не критичен
                _log_ignored_exception(e, f"не удалось прочитать образец {path}")
                return ""
        if ext not in (".csv", ".txt", ".tab"):
            return ""
        try:
            with open(path, "rb") as f:
                chunk = f.read(8192)
            text = None
            for enc in (self._py_encoding(), "utf-8", "cp1251"):
                try:
                    text = chunk.decode(enc)
                    break
                except (UnicodeDecodeError, LookupError):
                    continue
            if text is None:
                text = chunk.decode("utf-8", errors="replace")
            return _first_data_line(text) or ""
        except Exception as e:  # noqa: BLE001 — образец не критичен
            _log_ignored_exception(e, f"не удалось прочитать образец {path}")
            return ""

    def _zip_file_sample(self, zf, filename, ext):
        """Возвращает строку-образец данных из файла в архиве."""
        if ext in (".csv", ".txt", ".tab"):
            try:
                with zf.open(filename) as f:
                    chunk = f.read(8192)
                text = None
                for enc in (self._py_encoding(), "utf-8", "cp1251"):
                    try:
                        text = chunk.decode(enc)
                        break
                    except (UnicodeDecodeError, LookupError):
                        continue
                if text is None:
                    text = chunk.decode("utf-8", errors="replace")
                return _first_data_line(text) or ""
            except Exception as e:  # noqa: BLE001 — образец не критичен
                _log_ignored_exception(e, f"не удалось прочитать образец {filename}")
                return ""
        if ext in (".xls", ".xlsx", ".ods"):
            import tempfile

            tmp_path = None
            try:
                with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
                    tmp.write(zf.read(filename))
                    tmp_path = tmp.name
                return self._read_excel_sample(tmp_path)
            except Exception as e:  # noqa: BLE001 — образец не критичен
                _log_ignored_exception(e, f"не удалось прочитать образец {filename}")
                return ""
            finally:
                if tmp_path:
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass
        return ""

    def _show_file_list_dialog(
        self,
        entries,
        title,
        col0_label,
        sample_getter,
        info_text=None,
        validate=None,
    ):
        """Универсальный диалог выбора файлов со строкой-образцом данных.

        entries — список кортежей (отображаемое_имя, ключ).
        validate(selected_keys) -> None или (заголовок, сообщение).
        Если проверка вернула предупреждение, оно показывается, а затем
        диалог открывается снова с теми же отметками файлов.
        """
        ctx = "ImportDialog"
        from qgis.PyQt.QtWidgets import (
            QDialog,
            QDialogButtonBox,
            QFrame,
            QHBoxLayout,
            QLabel,
            QVBoxLayout,
        )

        checked_state = {}

        while True:
            dialog = QDialog(self)
            dialog.setWindowTitle(title)
            dialog.setMinimumSize(960, 420)
            lay = QVBoxLayout(dialog)

            info_frame = QFrame()
            info_frame.setObjectName("info_frame")
            info_lay = QHBoxLayout(info_frame)
            info_lay.setContentsMargins(8, 8, 8, 8)
            info_label = QLabel(
                info_text
                if info_text is not None
                else tr(
                    ctx,
                    "В архиве {count} файлов. Выберите те, которые нужно загрузить:",
                ).format(count=len(entries))
            )
            info_label.setObjectName("hint_label")
            info_lay.addWidget(info_label, 1)
            lay.addWidget(info_frame)

            tree = QTreeWidget()
            tree.setHeaderLabels([col0_label, tr(ctx, "Первая строка данных")])
            tree.setRootIsDecorated(True)
            tree.setUniformRowHeights(True)

            files_by_folder = {}
            for display_name, key in entries:
                folder = os.path.dirname(display_name)
                files_by_folder.setdefault(folder, []).append((display_name, key))

            def _add_file_item(parent, display_name, key):
                sample = ""
                try:
                    sample = sample_getter(key) or ""
                except Exception:  # noqa: BLE001 — образец не критичен
                    sample = ""
                leaf = os.path.basename(display_name)
                item = QTreeWidgetItem([leaf, sample])
                item.setData(0, Qt.ItemDataRole.UserRole, key)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(0, checked_state.get(key, Qt.CheckState.Checked))
                if sample:
                    item.setToolTip(1, sample)
                parent.addChild(item)

            for folder in sorted(files_by_folder.keys()):
                if folder:
                    folder_item = QTreeWidgetItem([folder + "/", ""])
                    folder_item.setToolTip(0, folder)
                    folder_item.setFlags(
                        folder_item.flags() & ~Qt.ItemFlag.ItemIsSelectable
                    )
                    font = folder_item.font(0)
                    font.setBold(True)
                    folder_item.setFont(0, font)
                    tree.addTopLevelItem(folder_item)
                    for display_name, key in sorted(files_by_folder[folder]):
                        _add_file_item(folder_item, display_name, key)
                else:
                    for display_name, key in sorted(files_by_folder[folder]):
                        _add_file_item(tree, display_name, key)

            tree.expandAll()
            tree.setColumnWidth(0, 450)
            tree.header().setStretchLastSection(True)
            lay.addWidget(tree)

            btn_lay = QHBoxLayout()
            btn_select_all = QPushButton(tr(ctx, "Выбрать все"))
            btn_select_all.clicked.connect(
                lambda _checked=False, t=tree: self._set_all_checked_tree(t, True)
            )
            btn_deselect_all = QPushButton(tr(ctx, "Снять все"))
            btn_deselect_all.clicked.connect(
                lambda _checked=False, t=tree: self._set_all_checked_tree(t, False)
            )
            btn_lay.addWidget(btn_select_all)
            btn_lay.addWidget(btn_deselect_all)
            btn_lay.addStretch(1)
            lay.addLayout(btn_lay)

            btn_box = QDialogButtonBox(
                QDialogButtonBox.StandardButton.Ok
                | QDialogButtonBox.StandardButton.Cancel
            )
            btn_box.accepted.connect(dialog.accept)
            btn_box.rejected.connect(dialog.reject)
            lay.addWidget(btn_box)

            if dialog.exec() != QDialog.DialogCode.Accepted:
                dialog.deleteLater()
                return None

            selected = []

            def _collect(item, selected=selected):
                key = item.data(0, Qt.ItemDataRole.UserRole)
                state = item.checkState(0)
                if key:
                    checked_state[key] = state
                    if state == Qt.CheckState.Checked:
                        selected.append(key)
                for k in range(item.childCount()):
                    _collect(item.child(k))

            for i in range(tree.topLevelItemCount()):
                _collect(tree.topLevelItem(i))

            if not selected:
                dialog.deleteLater()
                return None
            dialog.deleteLater()
            if validate is not None:
                problem = validate(selected)
                if problem is not None:
                    _msg_warning(self, problem[0], problem[1])
                    continue
            return selected

    def _set_all_checked_tree(self, tree, checked):
        """Устанавливает состояние чекбоксов для всех файлов в дереве."""
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked

        def _walk(item):
            if item.data(0, Qt.ItemDataRole.UserRole) is not None:
                item.setCheckState(0, state)
            for k in range(item.childCount()):
                _walk(item.child(k))

        for i in range(tree.topLevelItemCount()):
            _walk(tree.topLevelItem(i))

    def _read_spatial_via_ogr(self, path):
        """Читает пространственный файл и разбивает объекты по типам.

        Возвращает список словарей:
            [{'name': 'Точки', 'wkb': _QgsWkbTypesType_Point,
              'layer': QgsVectorLayer, 'features': [QgsFeature, ...]}, ...]

        Один элемент = один тип геометрии. Если в файле точки + линии +
        полигоны, вернётся три элемента.

        Геометрия объектов приводится к одному типу (мульти-X остаётся
        мульти-X, одиночные X — одиночными).
        """
        try:
            import importlib

            importlib.import_module("osgeo.ogr")
            from qgis.core import (
                QgsFeature,
                QgsField,
                QgsGeometry,
                QgsVectorLayer,
                QgsWkbTypes,
            )
        except ImportError:
            return []

        # Открываем через QgsVectorLayer — так удобнее работать с полями,
        # объектами и геометрией.
        layer = QgsVectorLayer(path, "spatial_source", "ogr")
        if not layer.isValid():
            return []

        # Группируем объекты по базовому типу (Point/Line/Polygon).
        groups = {}  # base_type -> {'wkb': int, 'features': [...]}

        for f in layer.getFeatures():
            geom = f.geometry()
            if geom is None or geom.isEmpty():
                continue

            wkb = geom.wkbType()
            base = QgsWkbTypes.geometryType(wkb)
            # Сохраняем исходный (возможно, мульти-) тип,
            # чтобы при сборке слоя не упростить его.
            is_multi = QgsWkbTypes.isMultiType(wkb)

            if base not in groups:
                groups[base] = {"wkb": wkb, "features": [], "is_multi": is_multi}
            groups[base]["features"].append(f)
            # Если хоть один объект — мульти, тип группы остаётся мульти.
            if is_multi:
                groups[base]["is_multi"] = True

        if not groups:
            return []

        # Готовим по слою-обёртке на каждый тип. Атрибуты копируем
        # из исходного слоя — чтобы при импорте их можно было перенести.
        result = []
        source_fields = layer.fields()

        def type_name(wkb):
            base = QgsWkbTypes.geometryType(wkb)
            if base == _QgsWkbTypesGeom_Point:
                return tr("KYB", "Точки")
            if base == _QgsWkbTypesGeom_Line:
                return tr("KYB", "Линии")
            if base == _QgsWkbTypesGeom_Polygon:
                return tr("KYB", "Полигоны")
            return tr("KYB", "Объекты")

        for base, info in groups.items():
            name = type_name(info["wkb"])

            # Создаём memory-слой с СК источника и всеми полями
            # источника. Это не для проекта, а только как «держатель»
            # полей и геометрии.
            uri = f"{QgsWkbTypes.displayString(info['wkb'])}?crs={layer.crs().authid()}"
            holder = QgsVectorLayer(uri, name, "memory")
            hp = holder.dataProvider()
            hp.addAttributes([QgsField(f.name(), f.type()) for f in source_fields])
            holder.updateFields()

            new_feats = []
            for src in info["features"]:
                nf = QgsFeature(holder.fields())
                nf.setGeometry(QgsGeometry(src.geometry()))
                # Копируем атрибуты по индексам.
                attrs = []
                for i in range(len(source_fields)):
                    attrs.append(src[i])
                nf.setAttributes(attrs)
                new_feats.append(nf)

            result.append(
                {
                    "name": name,
                    "wkb": info["wkb"],
                    "layer": holder,
                    "features": new_feats,
                }
            )

        return result

    def _load_text(self, text, source=None):
        """Загружает текст и запускает разбор.

        Если текущий разделитель не даёт распознать данные как
        координаты — плагин пробует остальные разделители и, если
        находится подходящий, предлагает пользователю переключиться.

        Алгоритм:
            1. Парсим с текущим разделителем.
            2. Если получилось — работаем как обычно.
            3. Если нет — пробуем альтернативы в порядке:
               авто, таб, запятая, точка с запятой, пробел.
               Первый подходящий — кандидат на переключение.
            4. Спрашиваем пользователя: переключить?
            5. Согласен — меняем разделитель и парсим заново.
               Отказался — показываем исходное сообщение об ошибке.
        """
        ctx = "ImportDialog"
        if source is None:
            source = tr(ctx, "данные")

        self._source_text = text
        delim = self._current_delim()
        blocks = self._parse_text(text, delim)

        # Быстрый путь — текущий разделитель подошёл.
        if blocks:
            ok, _, _, _ = self._looks_like_coords(blocks)
            if ok:
                self.blocks = blocks
                self._rebuild_from_raw()
                return

        # Пробуем альтернативы.
        current_key = _delim_key(self.delim.currentText())
        all_keys = list(DELIMS.keys())
        candidates = [k for k in all_keys if k != current_key]

        best_key = None
        for key in candidates:
            if key == "авто":
                d = self._detect_delimiter(text)
            else:
                d = DELIMS.get(key)
            if d is None:
                continue

            b = self._parse_text(text, d)
            if not b:
                continue
            ok, _, _, _ = self._looks_like_coords(b)
            if ok:
                best_key = key
                break

        # Нашли альтернативу — спрашиваем пользователя.
        if best_key is not None:
            ans = _msg_question(
                self,
                tr(ctx, "Возможно, другой разделитель"),
                tr(
                    ctx,
                    "Текущий разделитель «{current}» не подходит "
                    "для этих данных.\n\n"
                    "С разделителем «{best}» данные распознаются "
                    "как координаты.\n\n"
                    "Переключить разделитель на «{best}»?",
                ).format(
                    current=_delim_display(current_key),
                    best=_delim_display(best_key),
                ),
                _QMessageBox_Yes | _QMessageBox_No,
                _QMessageBox_Yes,
            )

            if ans == _QMessageBox_Yes:
                # Меняем разделитель без вызова _reload_from_source —
                # он бы снова дёрнул парсинг и получилась рекурсия.
                self.delim.blockSignals(True)
                i = self.delim.findText(_delim_display(best_key))
                if i >= 0:
                    self.delim.setCurrentIndex(i)
                self.delim.blockSignals(False)

                new_delim = self._current_delim()
                new_blocks = self._parse_text(text, new_delim)
                if new_blocks:
                    self.blocks = new_blocks
                    self._rebuild_from_raw()
                    return

        # Ничего не подошло — стандартные сообщения об ошибке.
        if not blocks:
            _msg_warning(
                self,
                tr(ctx, "Пусто"),
                tr(ctx, "Нет данных"),
            )
            self._source_text = ""
            return

        ok, num_cells, nonempty_cells, total_rows = self._looks_like_coords(blocks)
        _msg_warning(
            self,
            tr(ctx, "Не похоже на координаты"),
            tr(
                ctx,
                "Загруженные данные ({source}) не похожи на таблицу "
                "с координатами.\n\n"
                "Строк: {total_rows}\n"
                "Непустых ячеек: {nonempty_cells}\n"
                "Из них чисел: {num_cells}\n\n"
                "Проверьте разделитель и кодировку.\n\n"
                "Ожидается таблица, где в каждой строке — точка, а в "
                "колонках — числа.\n\n"
                "Примеры:\n"
                "  55.7244\t36.3638\n"
                "  465457.47\t1305443.78\n"
                "  55°43'28.05\"\t36°21'49.94\"\n"
                "  55\t43\t28.05\t36\t21\t49.94",
            ).format(
                source=source,
                total_rows=total_rows,
                nonempty_cells=nonempty_cells,
                num_cells=num_cells,
            ),
        )
        self._source_text = ""

    def _clear_after_reparse(self):
        """Очищает таблицу и превью, если после переразбора нет данных."""
        self.blocks = []
        self.data_blocks = []
        self.rows = []
        self.headers = []
        self.preview.clear()
        self.preview.setRowCount(0)
        self.preview.setColumnCount(0)
        self.minimum_points_note.hide()
        self.format_label.setText(tr("ImportDialog", "Формат: —"))
        self.headers_label.setText(tr("ImportDialog", "Заголовки: —"))
        self._clear_rubber()
        self._clear_temp_layer()
        try:
            self.map_canvas.refresh()
        except Exception as e:  # noqa: BLE001 — слот не должен ронять плагин
            _log_ignored_exception(e, "некритичная ошибка")

    def _parse_text_with_key(self, text, key):
        """Текст → блоки строго выбранным разделителем (без автоподбора)."""
        if key == "авто":
            d = self._detect_delimiter(text)
        else:
            d = DELIMS.get(key) or "\t"
        return self._parse_text(text, d)

    def _reload_multi_sources_by_delimiter(self):
        """Переразбирает несколько файлов выбранным разделителем.

        Текстовые источники разбираются строго выбранным разделителем
        (режим «авто» — по каждому файлу отдельно), Excel-источники
        остаются как есть.
        """
        key = _delim_key(self.delim.currentText())
        entries = list(self._multi_sources)
        sources = []
        for kind, name, payload in entries:
            if kind == "text":
                blocks = self._parse_text_with_key(payload, key)
            else:
                blocks = payload
            if blocks:
                sources.append((name, blocks))
        if not sources:
            self._clear_after_reparse()
            return
        self._load_multi_sources(sources, multi_entries=entries)

    def _reload_from_source(self):
        """Пересобирает таблицу при смене разделителя из сохранённого текста."""
        if self._multi_sources:
            self._reload_multi_sources_by_delimiter()
            return
        if not self._source_text:
            return
        delim = self._current_delim()
        blocks = self._parse_text(self._source_text, delim)
        if not blocks:
            self._clear_after_reparse()
            return
        self.blocks = blocks
        self._rebuild_from_raw()

    def _looks_like_coords(self, blocks):
        """Проверка "похоже ли содержимое на координаты".

        Возвращает (ok, число_числовых_ячеек, число_непустых_ячеек, число_строк).
        Критерий: минимум NUM_MIN чисел и доля чисел среди непустых
        ячеек не ниже NUM_RATIO_MIN.
        """
        num_cells = 0
        nonempty_cells = 0
        total_rows = 0
        for block in blocks:
            for r in block:
                row_nonempty = 0
                for c in r:
                    if str(c).strip():
                        row_nonempty += 1
                        nonempty_cells += 1
                        if _is_num_or_hms(c):
                            num_cells += 1
                if row_nonempty > 0:
                    total_rows += 1

        if nonempty_cells == 0:
            return False, 0, 0, total_rows

        ok = num_cells >= NUM_MIN and num_cells / nonempty_cells >= NUM_RATIO_MIN
        return ok, num_cells, nonempty_cells, total_rows

    def _detect_headers(self):
        """Определяет, есть ли заголовки в первой строке.

        Логика: если чисел в первой строке заметно меньше, чем
        в среднем по первым строкам данных — считаем её заголовком.
        """
        if not self.blocks:
            return False
        first_block = self.blocks[0]
        if not first_block:
            return False
        first = first_block[0]

        data_all = list(first_block[1:])
        for b in self.blocks[1:]:
            data_all.extend(b)

        if not data_all:
            return False

        data_rows = data_all[:6]

        def count_num(r):
            return sum(1 for c in r if _is_num_or_hms(str(c)))

        def count_nonempty(r):
            return sum(1 for c in r if str(c).strip())

        f_ne = count_nonempty(first)
        if f_ne == 0:
            return False

        data_num_counts = [count_num(r) for r in data_rows if count_nonempty(r) > 0]
        if not data_num_counts:
            return False
        avg_data = sum(data_num_counts) / len(data_num_counts)

        f_num = count_num(first)
        return f_num < avg_data

    def _rebuild_from_raw(self):
        """Пересобирает всё после разбора.

        Что делает:
            - отделяет заголовки;
            - применяет диапазон строк;
            - сохраняет границы блоков;
            - определяет формат и единицы;
            - перестраивает колонки, подписи, таблицу, карту, плашку СК.
        """
        if not self.blocks:
            return

        has_headers = self._detect_headers()

        if has_headers:
            self.headers = list(self.blocks[0][0])
            data_blocks = []
            for bi, b in enumerate(self.blocks):
                if bi == 0:
                    bb = list(b[1:])
                    if bb:
                        data_blocks.append(bb)
                else:
                    data_blocks.append(list(b))
        else:
            n = max(len(r) for b in self.blocks for r in b)
            self.headers = [f"col{i + 1}" for i in range(n)]
            data_blocks = [list(b) for b in self.blocks]

        if has_headers:
            self.headers_label.setText(tr("ImportDialog", "Заголовки: есть"))
        else:
            self.headers_label.setText(tr("ImportDialog", "Заголовки: нет"))

        flat = []
        for bi, b in enumerate(data_blocks):
            for r in b:
                flat.append((bi, r))

        s = self.start_line.value() - 1
        e = self.end_line.value()
        flat = flat[s:e] if e > 0 else flat[s:]

        new_blocks = []
        cur_bi = None
        cur = []
        for bi, r in flat:
            if bi != cur_bi:
                if cur:
                    new_blocks.append(cur)
                cur = []
                cur_bi = bi
            cur.append(r)
        if cur:
            new_blocks.append(cur)

        self.data_blocks = new_blocks
        self.rows = [r for b in self.data_blocks for r in b]

        self.detected_format = self._detect_format()
        units = self._current_units()
        labels = _fmt_labels()
        units_text = tr("KYB", "градусы" if units == "degrees" else "метры")
        self.format_label.setText(
            tr("ImportDialog", "Формат: {fmt} ({units})").format(
                fmt=labels[self.detected_format], units=units_text
            )
        )

        idx = {FMT_DECIMAL: 0, FMT_HMS_ONE: 1, FMT_HMS_THREE: 2}[self.detected_format]
        self.coord_stack.setCurrentIndex(idx)

        self._fill_column_combos()
        self._auto_map_columns()
        self._update_axis_visibility()
        self._update_axis_labels()
        self._update_crs_warning()
        self._fill_preview()
        self._update_map_preview()

    def _cell(self, row, idx):
        """Безопасно берёт значение ячейки. Нет индекса — ''."""
        return row[idx] if 0 <= idx < len(row) else ""

    def _detect_format(self):
        """Определяет формат координат по данным.

        1. Есть '°' → ГМС в одной колонке.
        2. Шесть числовых колонок и валидные минуты/секунды → ГМС в трёх.
        3. Иначе — десятичные.
        """
        if not self.rows:
            return FMT_DECIMAL
        for r in self.rows[:10]:
            for cell in r:
                if "°" in str(cell):
                    return FMT_HMS_ONE

        num_cols = self._find_numeric_columns()
        if len(num_cols) >= 6:
            r = self.rows[0]
            vals = [_num(self._cell(r, c)) for c in num_cols[:6]]
            if all(v is not None for v in vals):
                _, m1, s1, _, m2, s2 = vals
                if 0 <= m1 < 60 and 0 <= s1 < 60 and 0 <= m2 < 60 and 0 <= s2 < 60:
                    return FMT_HMS_THREE
        return FMT_DECIMAL

    def _current_units(self):
        """Возвращает 'degrees' или 'meters'.

        Единицы определяются по содержимому данных, а не по настройке
        отображения — та влияет только на результирующие колонки (→).
        Для ручного ввода — по введённым значениям, при их отсутствии
        по типу СК. Для пространственного входа — по СК файла.
        Для ГМС — всегда градусы. Для десятичного текста — по модулю.
        """
        if self._manual_entry:
            units = self._detect_units_manual()
            if units is not None:
                return units
            crs = self.crs_widget.crs()
            if crs.isValid() and crs.isGeographic():
                return "degrees"
            return "meters"

        if self._is_spatial_input and self.spatial_data:
            crs = self.spatial_data[0]["layer"].crs()
            if crs and crs.isValid() and crs.isGeographic():
                return "degrees"
            return "meters"

        if self.detected_format in (FMT_HMS_ONE, FMT_HMS_THREE):
            return "degrees"
        return self._detect_units()

    def _manual_entry_coord_values(self):
        """Собирает введённые пары координат ручного ввода.

        Возвращает список кортежей (v1, v2) числовых значений.
        Пустые/некорректные пары пропускаются. Понимает десятичные
        числа и ГМС (с символами или через пробел).
        """
        result = []
        for block in self.data_blocks:
            for row in block:
                if len(row) < 4:
                    continue
                v1 = _parse_coord_value(str(row[2]))
                v2 = _parse_coord_value(str(row[3]))
                if v1 is not None and v2 is not None:
                    result.append((v1, v2))
        return result

    def _detect_units_manual(self):
        """Определяет единицы по введённым координатам ручного ввода.

        Возвращает 'degrees', 'meters' или None, если данных ещё нет.
        Порог — 180 (как в _detect_units): больше по модулю — метры.
        """
        pairs = self._manual_entry_coord_values()
        if not pairs:
            return None
        max_abs = 0.0
        for v1, v2 in pairs:
            max_abs = max(max_abs, abs(v1), abs(v2))
        return "degrees" if max_abs <= 180 else "meters"

    def _combo_col_index(self, combo):
        """Индекс колонки, если выпадашка синхронизирована с headers."""
        i = combo.currentIndex()
        if i <= 0:
            return -1
        col = i - 1
        if col >= len(self.headers):
            return -1
        if combo.itemText(i) != self.headers[col]:
            return -1
        return col

    def _detect_units(self):
        """Определяет единицы по величине чисел в первых строках.

        Порог — 180. Всё, что больше по модулю, уже не может быть
        широтой/долготой, значит метры. Если координатные колонки уже
        выбраны — проверяются именно они.
        """
        if not self.rows:
            return "meters"
        xi = self._combo_col_index(self.x_combo)
        yi = self._combo_col_index(self.y_combo)
        if xi >= 0 and yi >= 0:
            cols = [xi, yi]
        else:
            cols = self._find_numeric_columns()[:2]
        if not cols:
            return "meters"
        sample = self.rows[: min(20, len(self.rows))]
        max_abs = 0.0
        for r in sample:
            for j in cols:
                v = _num(self._cell(r, j))
                if v is not None and abs(v) > max_abs:
                    max_abs = abs(v)
        return "degrees" if max_abs <= 180 else "meters"

    def _find_numeric_columns(self):
        """Индексы колонок, где ≥70% значений — числа.

        Колонки-идентификаторы (Номер, №, id) и колонки-счётчики
        (целые 1, 2, 3, ... подряд) исключаются — это не координаты.
        """
        if not self.rows:
            return []
        n = max(len(r) for r in self.rows[:10])
        sample = self.rows[: min(10, len(self.rows))]
        cols = []
        for j in range(n):
            ok = tot = 0
            for r in sample:
                if j < len(r):
                    tot += 1
                    if _num(r[j]) is not None:
                        ok += 1
            if tot and ok / tot >= 0.7:
                cols.append(j)
        result = []
        for j in cols:
            if j < len(self.headers) and _header_coord_role(self.headers[j]) == "id":
                continue
            if _looks_like_counter_col(sample, j):
                continue
            result.append(j)
        return result

    def _find_hms_one_columns(self):
        """Индексы колонок, где ≥70% значений — валидные ГМС."""
        if not self.rows:
            return []
        n = max(len(r) for r in self.rows[:10])
        sample = self.rows[: min(10, len(self.rows))]
        cols = []
        for j in range(n):
            ok = tot = 0
            for r in sample:
                if j < len(r):
                    tot += 1
                    val, _ = parse_hms_one(r[j])
                    if val is not None:
                        ok += 1
            if tot and ok / tot >= 0.7:
                cols.append(j)
        return cols

    def _fill_column_combos(self):
        """Наполняет все выпадашки колонок актуальными именами."""
        combos = [
            self.x_combo,
            self.y_combo,
            self.c1_combo,
            self.c2_combo,
            self.c1d,
            self.c1m,
            self.c1s,
            self.c2d,
            self.c2m,
            self.c2s,
            self.vnum_col_combo,
        ]
        for c in combos:
            c.blockSignals(True)
            c.clear()
            c.addItem("—")
            for h in self.headers:
                c.addItem(h)
            c.blockSignals(False)
            c.setMinimumContentsLength(COL_COMBO_MIN_CHARS)
            c.setSizeAdjustPolicy(COL_COMBO_POLICY)
            c.view().setMinimumWidth(c.fontMetrics().horizontalAdvance("—" * 4))
            c.updateGeometry()
        # Восстанавливаем ранее выбранную колонку для номеров.
        if hasattr(self, "_saved_vnum_col") and self._saved_vnum_col:
            i = self.vnum_col_combo.findText(self._saved_vnum_col)
            if i >= 0:
                self.vnum_col_combo.setCurrentIndex(i)

    def _auto_map_columns(self):
        """Автоматически привязывает колонки по формату.

        Десятичные — первые две числовые колонки.
        ГМС одна — первые две колонки с валидными ГМС.
        ГМС три — шесть подряд числовых колонок.
        """
        if self.detected_format == FMT_DECIMAL:
            num = self._find_numeric_columns()
            if len(num) >= 2:
                self.x_combo.setCurrentIndex(num[0] + 1)
                self.y_combo.setCurrentIndex(num[1] + 1)

        elif self.detected_format == FMT_HMS_ONE:
            cols = self._find_hms_one_columns()
            if len(cols) >= 2:
                self.c1_combo.setCurrentIndex(cols[0] + 1)
                self.c2_combo.setCurrentIndex(cols[1] + 1)

        elif self.detected_format == FMT_HMS_THREE:
            num = self._find_numeric_columns()
            if len(num) >= 6:
                self.c1d.setCurrentIndex(num[0] + 1)
                self.c1m.setCurrentIndex(num[1] + 1)
                self.c1s.setCurrentIndex(num[2] + 1)
                self.c2d.setCurrentIndex(num[3] + 1)
                self.c2m.setCurrentIndex(num[4] + 1)
                self.c2s.setCurrentIndex(num[5] + 1)

    def _col_index(self, combo):
        """Индекс выбранной колонки. -1, если не выбрана."""
        i = combo.currentIndex()
        return i - 1 if i > 0 else -1

    def _get_xy(self, row):
        """Главная функция разбора одной строки.

        Возвращает пару в порядке QGIS:
            (east, north) — для метров,
            (lon, lat)    — для градусов.

        Возбуждает ValueError с понятным сообщением при любой проблеме.
        """
        fmt = self.detected_format
        ctx = "ImportDialog"

        # --- Десятичные ---
        if fmt == FMT_DECIMAL:
            xi = self._col_index(self.x_combo)
            yi = self._col_index(self.y_combo)
            if xi < 0 or yi < 0:
                raise ValueError(tr(ctx, "не выбраны колонки координат"))
            r1 = self._cell(row, xi)
            r2 = self._cell(row, yi)
            # Единый разбор по содержимому: число или ГМС (с символами /
            # через пробел). Настройка отображения здесь не участвует.
            v1, err1 = _parse_decimal_or_hms(r1)
            if v1 is None:
                raise ValueError(
                    tr(ctx, "Коорд.1 = {value}: {error}").format(value=r1, error=err1)
                )
            v2, err2 = _parse_decimal_or_hms(r2)
            if v2 is None:
                raise ValueError(
                    tr(ctx, "Коорд.2 = {value}: {error}").format(value=r2, error=err2)
                )

            units = self._current_units()
            if units == "degrees":
                if _order_key(self.order_combo.currentText()).startswith("Широта"):
                    lat, lon = v1, v2
                else:
                    lat, lon = v2, v1
                return lon, lat
            else:
                if _axes_key(self.axes_combo.currentText()).startswith("Восток"):
                    east, north = v1, v2
                else:
                    north, east = v1, v2
                return east, north

        # --- ГМС в одной колонке ---
        if fmt == FMT_HMS_ONE:
            i1 = self._col_index(self.c1_combo)
            i2 = self._col_index(self.c2_combo)
            if i1 < 0 or i2 < 0:
                raise ValueError(tr(ctx, "не выбраны колонки координат"))
            v1 = self._cell(row, i1)
            v2 = self._cell(row, i2)
            a, err = parse_hms_one(v1)
            if a is None:
                raise ValueError(
                    tr(ctx, "Коорд.1 = {value}: {error}").format(value=v1, error=err)
                )
            b, err = parse_hms_one(v2)
            if b is None:
                raise ValueError(
                    tr(ctx, "Коорд.2 = {value}: {error}").format(value=v2, error=err)
                )
            if _order_key(self.order_combo.currentText()).startswith("Широта"):
                lat, lon = a, b
            else:
                lat, lon = b, a
            return lon, lat

        # --- ГМС в трёх колонках ---
        if fmt == FMT_HMS_THREE:
            cols = [
                self._col_index(self.c1d),
                self._col_index(self.c1m),
                self._col_index(self.c1s),
                self._col_index(self.c2d),
                self._col_index(self.c2m),
                self._col_index(self.c2s),
            ]
            if any(c < 0 for c in cols):
                raise ValueError(tr(ctx, "не все колонки ГМС выбраны"))
            vals = [self._cell(row, c) for c in cols]
            nums = [_num(v) for v in vals]
            for i, v in enumerate(vals):
                if nums[i] is None:
                    raise ValueError(
                        tr(ctx, "Коорд.{n} = {value} — не число").format(
                            n=i + 1, value=v
                        )
                    )
            a, err = _hms_to_dec(nums[0], nums[1], nums[2])
            if a is None:
                raise ValueError(tr(ctx, "Коорд.1: {error}").format(error=err))
            b, err = _hms_to_dec(nums[3], nums[4], nums[5])
            if b is None:
                raise ValueError(tr(ctx, "Коорд.2: {error}").format(error=err))
            if _order_key(self.order_combo.currentText()).startswith("Широта"):
                lat, lon = a, b
            else:
                lat, lon = b, a
            return lon, lat

        raise ValueError(tr(ctx, "неизвестный формат координат"))

    def _display_values(self, east_or_lon, north_or_lat):
        """Приводит (east, north)/(lon, lat) к порядку отображения."""
        labels = self._axis_labels()
        units = self._current_units()
        if units == "degrees":
            lon, lat = east_or_lon, north_or_lat
            if labels[0] == tr("KYB", "Широта"):
                return lat, lon
            else:
                return lon, lat
        else:
            east, north = east_or_lon, north_or_lat
            if labels[0] == tr("KYB", "Север"):
                return north, east
            else:
                return east, north

    def _fill_spatial_preview_table(self):
        """Показывает объекты из пространственного файла в таблице.

        Одна строка = одна вершина. Объект идентифицируется
        колонкой «№» — строки с одинаковым номером принадлежат
        одному объекту.

        Колонки:
            № — номер объекта;
            №верш — номер вершины внутри объекта;
            Тип — Точка / Линия / Полигон;
            Коорд.1 / Коорд.2 — координаты вершины
                (Широта/Долгота или Север/Восток — по СК файла);
            Площадь / Периметр / Длина — заполняются только в
                первой строке объекта, чтобы не дублировать
                одно и то же значение в каждой вершине.

        Лимит вершин:
            Если у объекта больше MAX_VERTICES_PER_OBJECT вершин —
            показываются первые MAX_VERTICES_PER_OBJECT, а вместо
            остальных идёт серая строка «... скрыто вершин: N ...».
            Так видны все объекты, даже если один из них очень
            длинный. Полный набор вершин можно посмотреть после
            импорта в атрибутах слоя.

        Координаты показываются в порядке Y, X (как принято в
        геодезии), а не X, Y — так пользователю привычнее.
        """
        self.preview.blockSignals(True)
        self.preview.clearSpans()
        self.preview.clear()

        # Единицы и подписи колонок — по СК файла.
        ctx = "ImportDialog"
        crs = self.spatial_data[0]["layer"].crs()
        is_geo = crs.isGeographic() if crs and crs.isValid() else False
        if is_geo:
            c1_label = tr(ctx, "Широта")
            c2_label = tr(ctx, "Долгота")
        else:
            c1_label = tr(ctx, "Север")
            c2_label = tr(ctx, "Восток")

        headers = [
            tr(ctx, "№"),
            tr(ctx, "№верш"),
            tr(ctx, "Тип"),
            c1_label,
            c2_label,
            tr(ctx, "Площадь, м²"),
            tr(ctx, "Площадь, га"),
            tr(ctx, "Периметр/длина, м"),
        ]
        self.preview.setColumnCount(len(headers))
        self.preview.setHorizontalHeaderLabels(headers)

        units = self._current_units()

        # display — список строк для таблицы. Обычная строка — это
        # кортеж с данными. Строка-заглушка — ('skipped', count).
        display = []
        num = 0

        max_verts = self._max_vertices_per_object()
        max_objects = self._max_objects_preview()
        hidden_rows_total = 0
        shown_objects = 0

        for part in self.spatial_data:
            base = QgsWkbTypes.geometryType(part["wkb"])
            if base == _QgsWkbTypesGeom_Point:
                type_label = tr(ctx, "Точка")
            elif base == _QgsWkbTypesGeom_Line:
                type_label = tr(ctx, "Линия")
            else:
                type_label = tr(ctx, "Полигон")

            # Между группами разных типов (точки/линии/полигоны)
            # ставим серый разделитель, если это не первая группа.
            if display and shown_objects < max_objects:
                display.append(("divider",))

            for f in part["features"]:
                num += 1
                g = f.geometry()
                if g is None or g.isEmpty():
                    continue

                # Все вершины объекта плоским списком.
                verts = list(self._iter_vertices(g))
                if not verts:
                    continue

                if shown_objects >= max_objects:
                    hidden_rows_total += len(verts)
                    continue
                shown_objects += 1

                # Свойства объекта — считаем один раз.
                if base == _QgsWkbTypesGeom_Polygon:
                    area_m2 = _geom_area_m2(g, units)
                    area_ha = area_m2 / 10000.0
                    per_m = _geom_length_m(g, units)
                    props = (f"{area_m2:.2f}", f"{area_ha:.4f}", f"{per_m:.2f}")
                elif base == _QgsWkbTypesGeom_Line:
                    length_m = _geom_length_m(g, units)
                    props = ("", "", f"{length_m:.2f}")
                else:
                    props = ("", "", "")

                # Сколько вершин показывать и сколько скрыть.
                show_count = min(len(verts), max_verts)
                hidden = len(verts) - show_count

                for vi in range(show_count):
                    v = verts[vi]
                    c1_s = self._fmt_value(v.y())
                    c2_s = self._fmt_value(v.x())

                    if vi == 0:
                        # Первая вершина — с площадью и периметром.
                        display.append(
                            (
                                str(num),
                                "1",
                                type_label,
                                c1_s,
                                c2_s,
                                props[0],
                                props[1],
                                props[2],
                            )
                        )
                    else:
                        # Остальные вершины — только координаты.
                        display.append(
                            (str(num), str(vi + 1), type_label, c1_s, c2_s, "", "", "")
                        )

                # Если объект длинный — добавим строку-заглушку.
                if hidden > 0:
                    display.append(("skipped", hidden))

        if hidden_rows_total > 0:
            display.append(("skipped_total", hidden_rows_total))

        # --- Отрисовка ---
        self.preview.setRowCount(len(display))
        self.preview.setUpdatesEnabled(False)

        for i, row_data in enumerate(display):
            # Серая строка-разделитель между группами типов.
            if (
                isinstance(row_data, tuple)
                and len(row_data) == 1
                and row_data[0] == "divider"
            ):
                for j in range(len(headers)):
                    item = QTableWidgetItem("———")
                    item.setBackground(QColor(225, 225, 225))
                    self.preview.setItem(i, j, item)
                continue

            # Строка «... скрыто вершин: N ...».
            if (
                isinstance(row_data, tuple)
                and len(row_data) == 2
                and row_data[0] == "skipped"
            ):
                count = row_data[1]
                item = QTableWidgetItem(
                    tr(ctx, "... скрыто вершин: {count} ...").format(count=count)
                )
                item.setBackground(QColor(240, 240, 240))
                item.setForeground(QColor(120, 120, 120))
                self.preview.setItem(i, 0, item)
                self.preview.setSpan(i, 0, 1, len(headers))
                continue

            # Строка «... скрыто строк: N ...» (общий лимит предпросмотра).
            if (
                isinstance(row_data, tuple)
                and len(row_data) == 2
                and row_data[0] == "skipped_total"
            ):
                count = row_data[1]
                item = QTableWidgetItem(
                    tr(ctx, "... скрыто строк: {count} ...").format(count=count)
                )
                item.setBackground(QColor(240, 240, 240))
                item.setForeground(QColor(120, 120, 120))
                self.preview.setItem(i, 0, item)
                self.preview.setSpan(i, 0, 1, len(headers))
                continue

            # Обычная строка с данными.
            for j, val in enumerate(row_data):
                self.preview.setItem(i, j, QTableWidgetItem(str(val)))

        self.preview.setUpdatesEnabled(True)

        # Фиксированная ширина колонок — чтобы не тормозить
        # на больших объектах.
        for j in range(len(headers)):
            self.preview.setColumnWidth(j, 110)

        self.preview.blockSignals(False)

    def _fill_preview(self):
        """Обновляет таблицу предпросмотра (единый вид).

        Колонки: исходные | → № | → №верш | → Тип | → Коорд1 | → Коорд2 |
                 → Площадь м² | → Площадь га | → Периметр/длина м.

        Особенность:
            Показываются не все вершины, а не больше MAX_VERTICES_PER_OBJECT
            на каждый объект. Если вершин больше — вместо остальных
            выводится строка «... ещё N вершин скрыто ...».
        """
        self.preview.blockSignals(True)
        self.preview.clearSpans()
        self.preview.clear()

        # В режиме ручного ввода заголовки исходных колонок зависят от
        # текущей СК и порядка осей — пересобираем их при каждой отрисовке.
        if self._manual_entry:
            self.headers = self._manual_entry_headers()
            self._fill_column_combos()
            # Привязываем координатные колонки молча, чтобы не было рекурсии.
            self.x_combo.blockSignals(True)
            self.y_combo.blockSignals(True)
            self.x_combo.setCurrentIndex(3)
            self.y_combo.setCurrentIndex(4)
            self.x_combo.blockSignals(False)
            self.y_combo.blockSignals(False)

        valid_vnum = self._validate_vnum()

        parsed_blocks = []
        row_indexes = []
        for block in self.data_blocks:
            pblock = []
            indexes = []
            for ri, row in enumerate(block):
                try:
                    x, y = self._get_xy(row)
                except ValueError:
                    continue
                pblock.append((x, y, row))
                indexes.append(ri)
            parsed_blocks.append(pblock)
            row_indexes.append(indexes)

        wkb = GEOM_WKB[_geom_key(self.geom_combo.currentText())]
        parsed_meta, _ = self._calculate_meta(parsed_blocks, wkb)
        meta = {
            (bi, row_indexes[bi][ri]): info for (bi, ri), info in parsed_meta.items()
        }
        self._update_minimum_points_note(wkb)

        objects_data = self._build_objects_data(parsed_blocks, wkb)
        row_to_obj = {}
        for ob in objects_data:
            for r in ob["rows"]:
                row_to_obj[id(r)] = ob

        # --- Собираем объекты (группировка по obj_num) ---
        ordered_objects = []
        current_obj = []
        last_key = None

        for bi, block in enumerate(self.data_blocks):
            for ri in range(len(block)):
                obj_info = meta.get((bi, ri))
                # Строки без готовой геометрии всё равно нужны для редактирования.
                key = (bi, obj_info[0] if obj_info is not None else None)
                if current_obj and key != last_key:
                    ordered_objects.append(current_obj)
                    current_obj = []

                current_obj.append((bi, ri))
                last_key = key

        if current_obj:
            ordered_objects.append(current_obj)

        # --- Формируем display с лимитом вершин на объект ---
        display = []
        self._preview_map = []

        # Для точек разделители между объектами избыточны — каждая точка
        # является отдельным объектом, и "———" только забивает таблицу.
        is_point = wkb == _QgsWkbTypesType_Point

        max_verts = self._max_vertices_per_object()
        max_objects = self._max_objects_preview()

        hidden_rows_total = 0
        for i, obj_rows in enumerate(ordered_objects):
            if i >= max_objects:
                # Остальные объекты в таблицу не выводим — считаем их строки.
                hidden_rows_total += len(obj_rows)
                continue

            if (
                i > 0
                and not is_point
                and obj_rows[0] in meta
                and ordered_objects[i - 1][-1] in meta
            ):
                display.append(None)
                self._preview_map.append(None)

            if len(obj_rows) <= max_verts:
                for loc in obj_rows:
                    display.append(loc)
                    self._preview_map.append(loc)
            else:
                for loc in obj_rows[:max_verts]:
                    display.append(loc)
                    self._preview_map.append(loc)
                # Маркер пропуска. Хранится как спец-кортеж.
                display.append(("skipped", len(obj_rows) - max_verts))
                self._preview_map.append(None)

        if hidden_rows_total > 0:
            display.append(("skipped_total", hidden_rows_total))
            self._preview_map.append(None)

        ctx = "ImportDialog"
        labels = self._axis_labels()
        headers = list(self.headers) + [
            tr(ctx, "→ №"),
            tr(ctx, "→ №верш"),
            tr(ctx, "→ Тип"),
            tr(ctx, "→ {label}").format(label=labels[0]),
            tr(ctx, "→ {label}").format(label=labels[1]),
            tr(ctx, "→ Площадь, м²"),
            tr(ctx, "→ Площадь, га"),
            tr(ctx, "→ Периметр/длина, м"),
        ]
        self.preview.setColumnCount(len(headers))
        self.preview.setHorizontalHeaderLabels(headers)

        self.preview.setRowCount(len(display))
        self.preview.setUpdatesEnabled(False)

        for i, loc in enumerate(display):
            if loc is None:
                for j in range(len(headers)):
                    item = QTableWidgetItem("———")
                    item.setBackground(QColor(225, 225, 225))
                    self.preview.setItem(i, j, item)
                continue

            if isinstance(loc, tuple) and len(loc) == 2 and loc[0] == "skipped":
                count = loc[1]
                item = QTableWidgetItem(
                    tr(ctx, "... скрыто вершин: {count} ...").format(count=count)
                )
                item.setBackground(QColor(240, 240, 240))
                item.setForeground(QColor(120, 120, 120))
                self.preview.setItem(i, 0, item)
                self.preview.setSpan(i, 0, 1, len(headers))
                continue

            if isinstance(loc, tuple) and len(loc) == 2 and loc[0] == "skipped_total":
                count = loc[1]
                item = QTableWidgetItem(
                    tr(ctx, "... скрыто строк: {count} ...").format(count=count)
                )
                item.setBackground(QColor(240, 240, 240))
                item.setForeground(QColor(120, 120, 120))
                self.preview.setItem(i, 0, item)
                self.preview.setSpan(i, 0, 1, len(headers))
                continue

            bi, ri = loc
            row = self.data_blocks[bi][ri]

            for j in range(len(self.headers)):
                val = self._cell(row, j)
                item = QTableWidgetItem(str(val))
                if self._manual_entry and j == 0:
                    # «№» — счётчик, редактировать его нельзя.
                    item.setFlags(item.flags() & ~_QT_ITEM_EDITABLE)
                else:
                    item.setFlags(item.flags() | _QT_ITEM_EDITABLE)
                self.preview.setItem(i, j, item)

            try:
                e_or_lon, n_or_lat = self._get_xy(row)
                v1, v2 = self._display_values(e_or_lon, n_or_lat)

                if (bi, ri) not in meta:
                    obj_num, vnum_str, type_str = "—", "—", "—"
                elif valid_vnum:
                    obj_num, vnum_str, type_str = meta[(bi, ri)]
                else:
                    obj_num, vnum_str, type_str = "?", "?", "?"

                ob = row_to_obj.get(id(row))
                is_first = False
                if ob and ob["rows"] and ob["rows"][0] is row:
                    is_first = True

                area_m2_s = (
                    f"{ob.get('area_m2', 0):.2f}"
                    if is_first and "area_m2" in ob
                    else ""
                )
                area_ha_s = (
                    f"{ob.get('area_ha', 0):.4f}"
                    if is_first and "area_ha" in ob
                    else ""
                )
                length_s = (
                    f"{ob.get('perimeter_m', 0):.2f}"
                    if is_first and "perimeter_m" in ob
                    else ""
                )
                if is_first and "length_m" in ob:
                    length_s = f"{ob['length_m']:.2f}"

                items = [
                    QTableWidgetItem(str(obj_num)),
                    QTableWidgetItem(str(vnum_str)),
                    QTableWidgetItem(str(type_str)),
                    QTableWidgetItem(self._fmt_value(v1)),
                    QTableWidgetItem(self._fmt_value(v2)),
                    QTableWidgetItem(area_m2_s),
                    QTableWidgetItem(area_ha_s),
                    QTableWidgetItem(length_s),
                ]
                for j, item in enumerate(items):
                    item.setFlags(item.flags() & ~_QT_ITEM_EDITABLE)
                    self.preview.setItem(i, len(self.headers) + j, item)
            except (ValueError, TypeError, AttributeError, KeyError):
                for j in range(8):
                    item = QTableWidgetItem("—")
                    item.setFlags(item.flags() & ~_QT_ITEM_EDITABLE)
                    self.preview.setItem(i, len(self.headers) + j, item)

        self.preview.setUpdatesEnabled(True)

        # Ширина колонок — фиксированная, чтобы не тормозить на больших данных.
        for j in range(len(headers)):
            self.preview.setColumnWidth(j, 100)

        self.preview.blockSignals(False)

    def _update_minimum_points_note(self, wkb):
        minimum = 0
        if wkb in (_QgsWkbTypesType_LineString, _QgsWkbTypesType_MultiLineString):
            minimum = 2
        elif wkb in (_QgsWkbTypesType_Polygon, _QgsWkbTypesType_MultiPolygon):
            minimum = 3
        show = self._manual_entry and 0 < len(self.rows) < minimum
        if show:
            self.minimum_points_note.setText(
                tr(
                    "ImportDialog",
                    "При заданном типе геометрии минимальное количество точек: {count}",
                ).format(count=minimum)
            )
        self.minimum_points_note.setVisible(show)

    def eventFilter(self, obj, event):
        """Перехватывает правый клик и горячие клавиши в таблице превью.

        Правый клик: Qt сбрасывает выделение до одной ячейки — запоминаем
        его до сброса, чтобы «Копировать» из меню взяло сохранённое.

        Ctrl+C: QTableWidget по умолчанию копирует только текущую ячейку,
        игнорируя выделение. Перехватываем клавишу и вызываем
        _preview_copy — он работает с полным выделением.

        Insert: добавить строку выше.
        Ctrl+Insert: добавить строку ниже.
        Ctrl+↑: переместить выделенные строки вверх.
        Ctrl+↓: переместить выделенные строки вниз.
        """
        # Правый клик: сохранить выделение до сброса Qt
        if (
            obj is self.preview.viewport()
            and event.type() == _QEVENT_MOUSE_PRESS
            and event.button() == _QT_RIGHT_BUTTON
        ):
            sel = self.preview.selectionModel()
            if sel is not None:
                self._selection_before_menu = list(sel.selectedIndexes())

        # Обработка горячих клавиш (только если таблица не пуста)
        if obj is self.preview and event.type() == QEvent.Type.KeyPress:
            if self._is_spatial_input and event.key() == _QT_KEY_INSERT:
                return True  # Пространственный предпросмотр не редактируется.
            if not self.data_blocks:
                # Пустая таблица: Insert добавляет первую строку
                if event.key() == _QT_KEY_INSERT:
                    self._preview_add_row_to_empty_table()
                    return True
                return super().eventFilter(obj, event)

            # Получаем текущую ячейку
            index = self.preview.currentIndex()
            preview_row = index.row() if index.isValid() else -1

            is_data_row = (
                0 <= preview_row < len(self._preview_map)
                and self._preview_map[preview_row] is not None
            )

            if not is_data_row:
                return super().eventFilter(obj, event)

            bi, ri = self._preview_map[preview_row]

            # Ctrl+Insert: добавить строку ниже. Проверяем РАНЬШЕ простого
            # Insert — иначе Ctrl+Insert срабатывал бы как Insert.
            if (
                event.key() == _QT_KEY_INSERT
                and event.modifiers() & _QT_CONTROL_MODIFIER
            ):
                self._preview_add_row_below(bi, ri)
                return True

            # Insert: добавить строку выше
            if event.key() == _QT_KEY_INSERT:
                self._preview_add_row_above(bi, ri)
                return True

            # Ctrl+C: копировать выделенные ячейки
            if event.key() == _QT_KEY_C and event.modifiers() & _QT_CONTROL_MODIFIER:
                self._preview_copy()
                return True

            # Ctrl+↑: переместить выделенные строки вверх
            if event.key() == _QT_KEY_UP and event.modifiers() & _QT_CONTROL_MODIFIER:
                selected_rows = self._preview_get_selected_rows()
                if selected_rows:
                    block_rows = self._preview_get_block_rows(selected_rows)
                    if block_rows and block_rows[0][0] == block_rows[-1][0]:
                        self._preview_move_rows(block_rows[0][0], block_rows, -1)
                return True

            # Ctrl+↓: переместить выделенные строки вниз
            if event.key() == _QT_KEY_DOWN and event.modifiers() & _QT_CONTROL_MODIFIER:
                selected_rows = self._preview_get_selected_rows()
                if selected_rows:
                    block_rows = self._preview_get_block_rows(selected_rows)
                    if block_rows and block_rows[0][0] == block_rows[-1][0]:
                        self._preview_move_rows(block_rows[0][0], block_rows, 1)
                return True

        return super().eventFilter(obj, event)

    # --------------------------------------------------------
    # Контекстное меню таблицы предпросмотра
    # --------------------------------------------------------
    def _on_preview_context_menu(self, pos):
        """Показывает меню по правой кнопке в таблице предпросмотра.

        Пункты:
            Копировать       — выделенные ячейки в буфер (TSV).
            Добавить строку выше/ниже — вставить пустую строку.
            Переместить вверх/вниз — переместить выделенные строки.
            Удалить — удалить выделенные строки.

        Правки идут в self.data_blocks — источник данных. После
        изменения таблица и превью-карта пересобираются.
        """
        ctx = "ImportDialog"
        menu = QMenu(self)

        if self._is_spatial_input:
            act_copy = menu.addAction(
                _get_theme_icon("edit-copy"), tr(ctx, "Копировать")
            )
            if menu.exec(self.preview.viewport().mapToGlobal(pos)) == act_copy:
                self._preview_copy()
            return

        # --- Пустая таблица: только "Добавить строку" ---
        if not self.data_blocks:
            act_add = menu.addAction(
                _get_theme_icon("list-add"), tr(ctx, "Добавить строку")
            )
            act_add.setShortcut("Insert")
            chosen = menu.exec(self.preview.viewport().mapToGlobal(pos))
            if chosen == act_add:
                self._preview_add_row_to_empty_table()
            return

        # --- Таблица не пуста: полный набор ---
        index = self.preview.indexAt(pos)
        preview_row = index.row() if index.isValid() else -1

        is_data_row = (
            0 <= preview_row < len(self._preview_map)
            and self._preview_map[preview_row] is not None
        )

        # Получаем выделенные строки
        selected_rows = self._preview_get_selected_rows()
        has_selection = len(selected_rows) > 0

        # Получаем (bi, ri) для выделенных строк
        block_rows = self._preview_get_block_rows(selected_rows)
        has_block_rows = len(block_rows) > 0

        # Определяем, все ли строки из одного блока
        all_same_block = has_block_rows and block_rows[0][0] == block_rows[-1][0]

        # Проверяем смежность строк для операций перемещения и удаления
        contiguous = False
        if all_same_block and block_rows:
            contiguous, _, _ = self._preview_are_rows_contiguous(block_rows)

        # --- Пункты меню с иконками и горячими клавишами ---
        act_copy = menu.addAction(_get_theme_icon("edit-copy"), tr(ctx, "Копировать"))
        act_copy.setShortcut("Ctrl+C")
        menu.addSeparator()
        act_add_above = menu.addAction(
            _get_theme_icon("list-add"), tr(ctx, "Добавить строку выше")
        )
        act_add_above.setShortcut("Insert")
        act_add_below = menu.addAction(
            _get_theme_icon("list-add"), tr(ctx, "Добавить строку ниже")
        )
        act_add_below.setShortcut("Ctrl+Insert")
        menu.addSeparator()
        act_move_up = menu.addAction(
            _get_theme_icon("go-up"), tr(ctx, "Переместить вверх")
        )
        act_move_up.setShortcut("Ctrl+Up")
        act_move_down = menu.addAction(
            _get_theme_icon("go-down"), tr(ctx, "Переместить вниз")
        )
        act_move_down.setShortcut("Ctrl+Down")
        menu.addSeparator()
        act_del = menu.addAction(_get_theme_icon("edit-delete"), tr(ctx, "Удалить"))

        # --- Включение/выключение пунктов ---
        act_copy.setEnabled(has_selection)
        act_add_above.setEnabled(is_data_row)
        act_add_below.setEnabled(is_data_row)
        act_move_up.setEnabled(all_same_block and contiguous)
        act_move_down.setEnabled(all_same_block and contiguous)
        act_del.setEnabled(all_same_block and contiguous)

        chosen = menu.exec(self.preview.viewport().mapToGlobal(pos))
        if chosen is None:
            return

        # --- Обработка выбора ---
        if chosen == act_copy:
            self._preview_copy()

        elif chosen == act_add_above and is_data_row:
            bi, ri = self._preview_map[preview_row]
            self._preview_add_row_above(bi, ri)

        elif chosen == act_add_below and is_data_row:
            bi, ri = self._preview_map[preview_row]
            self._preview_add_row_below(bi, ri)

        elif chosen == act_move_up and all_same_block and contiguous:
            bi = block_rows[0][0]
            self._preview_move_rows(bi, block_rows, -1)

        elif chosen == act_move_down and all_same_block and contiguous:
            bi = block_rows[0][0]
            self._preview_move_rows(bi, block_rows, 1)

        elif chosen == act_del and all_same_block and contiguous:
            bi = block_rows[0][0]
            self._preview_delete_selected_rows(bi, block_rows)

    def _on_preview_item_changed(self, item):
        """Записывает отредактированное значение ячейки обратно в данные.
        ...
        """
        if item is None:
            return

        row = item.row()
        col = item.column()

        if col >= len(self.headers):
            return  # вычисленные колонки только для чтения

        # Колонка должна быть из исходных данных.
        if col < 0 or col >= len(self.headers):
            return

        # В режиме ручного ввода колонка «№» — счётчик, не редактируется.
        if self._manual_entry and col == 0:
            return

        if not (0 <= row < len(self._preview_map)):
            return
        loc = self._preview_map[row]
        if loc is None:
            return  # серая строка-разделитель

        bi, ri = loc
        if not (0 <= bi < len(self.data_blocks)):
            return
        if not (0 <= ri < len(self.data_blocks[bi])):
            return

        # Дополняем строку до длины шапки, если была короче.
        block_row = self.data_blocks[bi][ri]
        while len(block_row) <= col:
            block_row.append("")

        new_text = item.text()

        # Ручной ввод: если значение похоже на ГМС через пробел
        # (55 36 23.589), добавляем символы градусов/минут/секунд.
        # Распознаём по содержимому ячейки, независимо от настроек.
        if self._manual_entry and col in (2, 3):
            normalized = normalize_hms_input(new_text)
            if normalized is not None and normalized != new_text:
                new_text = normalized
                self.preview.blockSignals(True)
                item.setText(new_text)
                self.preview.blockSignals(False)

        block_row[col] = new_text

        # Плоский список строк — для _get_xy и повторных парсингов.
        self.rows = [r for b in self.data_blocks for r in b]

        # Обновляем предупреждение о СК и карту.
        self._update_crs_warning()
        # В режиме ручного ввода пересчитываем результирующие колонки (→).
        if self._manual_entry:
            self._fill_preview()
            self._focus_inserted_row(bi, ri, col)
        self._update_map_preview()

    def _preview_copy(self):
        """Копирует выделенные ячейки в буфер обмена.

        Собирает TSV-фрагмент (значения через таб, строки через
        перевод строки) — такой формат понимают Excel и LibreOffice.

        Использует сохранённое выделение (см. eventFilter): правый
        клик в Qt сбрасывает выделение до одной ячейки, поэтому
        копируем то, что было выделено до клика.
        """
        sel = self.preview.selectionModel()
        current = list(sel.selectedIndexes()) if sel is not None else []

        if len(self._selection_before_menu) > len(current):
            selected = self._selection_before_menu
        elif current:
            selected = current
        else:
            selected = self._selection_before_menu

        # Сбрасываем сохранённое — следующий цикл «выделил → копировал»
        # начнётся заново.
        self._selection_before_menu = []

        if not selected:
            return

        rows = sorted({i.row() for i in selected})
        cols = sorted({i.column() for i in selected})

        lines = []
        for r in rows:
            vals = []
            for c in cols:
                item = self.preview.item(r, c)
                vals.append(item.text() if item is not None else "")
            lines.append("\t".join(vals))

        QApplication.clipboard().setText("\n".join(lines))

    def _preview_add_row(self, preview_row):
        """Вставляет пустую строку после указанной.

        Новая строка содержит столько же пустых ячеек, сколько колонок
        в шапке. Данные в неё пользователь вводит вручную.
        """
        if not (0 <= preview_row < len(self._preview_map)):
            return
        loc = self._preview_map[preview_row]
        if loc is None:
            return

        bi, ri = loc
        empty = [""] * len(self.headers)
        self.data_blocks[bi].insert(ri + 1, empty)
        self._rebuild_after_edit()

    def _preview_delete_row(self, preview_row):
        """Удаляет указанную строку из данных.

        Если после удаления блок становится пустым — он тоже убирается,
        чтобы не создавать пустой объект на карте.
        """
        if not (0 <= preview_row < len(self._preview_map)):
            return
        loc = self._preview_map[preview_row]
        if loc is None:
            return

        bi, ri = loc
        if not (0 <= bi < len(self.data_blocks)):
            return
        if not (0 <= ri < len(self.data_blocks[bi])):
            return

        del self.data_blocks[bi][ri]
        if not self.data_blocks[bi]:
            del self.data_blocks[bi]

        self._rebuild_after_edit()

    # --------------------------------------------------------
    # Работа со строками: добавление, удаление, перемещение
    # --------------------------------------------------------

    def _preview_get_selected_rows(self):
        """Возвращает отсортированный список уникальных preview-строк
        из выделенных ячеек.

        Возвращает пустой список, если ничего не выделено.
        """
        sel = self.preview.selectionModel()
        if sel is None:
            return []
        selected = list(sel.selectedIndexes())
        if not selected:
            return []
        return sorted({i.row() for i in selected})

    def _preview_get_block_rows(self, preview_rows):
        """Преобразует preview-строки в список (bi, ri) кортежей.

        Пропускает разделители (None в _preview_map).
        Возвращает пустой список, если строки из разных блоков.
        """
        result = []
        bi = None
        for pr in preview_rows:
            if not (0 <= pr < len(self._preview_map)):
                continue
            loc = self._preview_map[pr]
            if loc is None:
                continue
            if bi is None:
                bi = loc[0]
            elif loc[0] != bi:
                # Строки из разных блоков — не перемещаем
                return []
            result.append(loc)
        return result

    def _preview_are_rows_contiguous(self, block_rows):
        """Проверяет, что строковые индексы ri идут подряд без разрывов.

        Возвращает (True, start_ri, end_ri) или (False, None, None).
        """
        if len(block_rows) < 2:
            return True, block_rows[0][1] if block_rows else None, None
        ris = [br[1] for br in block_rows]
        ris_sorted = sorted(ris)
        for i in range(1, len(ris_sorted)):
            if ris_sorted[i] != ris_sorted[i - 1] + 1:
                return False, None, None
        return True, ris_sorted[0], ris_sorted[-1]

    def _manual_entry_headers(self):
        """Заголовки исходных колонок для ручного ввода.

        № — номер по счётчику (read-only);
        Имя вершины — по умолчанию равно номеру (редактируется);
        далее две координаты в порядке текущих настроек осей/порядка.
        """
        ctx = "ImportDialog"
        labels = self._axis_labels()
        return [tr(ctx, "№"), tr(ctx, "Имя вершины"), labels[0], labels[1]]

    def _manual_entry_new_row(self):
        """Создаёт строку ручного ввода: пустые №, имя и координаты.

        № и имя вершины заполняются в _manual_entry_renumber(): № — по
        порядку, имя — по умолчанию равно номеру (если не задано).
        """
        return ["", "", "", ""]

    def _prepare_manual_entry_mode(self):
        """Включает режим ручного ввода: создаёт исходные колонки,
        привязывает координатные колонки и готовит счётчик номеров."""
        self._manual_entry = True
        # Ручной ввод всегда в десятичном формате (две колонки координат).
        self.detected_format = FMT_DECIMAL
        self.headers = self._manual_entry_headers()

        # Сначала наполняем списки колонок, затем привязываем координаты.
        self._fill_column_combos()
        self.x_combo.setCurrentIndex(3)  # колонка 2 (координата 1)
        self.y_combo.setCurrentIndex(4)  # колонка 3 (координата 2)

        self._update_axis_labels()
        self._update_axis_visibility()
        self._next_manual_vertex_number = 1

    def _manual_entry_renumber(self):
        """Перенумеровывает строки ручного ввода по порядку (1..N).

        Колонка «№» — сквозной счётчик в порядке следования строк.
        «Имя вершины» сохраняется, если заполнено пользователем;
        пустое имя получает значение номера по умолчанию.
        """
        n = 0
        for block in self.data_blocks:
            for row in block:
                n += 1
                while len(row) < 2:
                    row.append("")
                row[0] = str(n)
                if not str(row[1]).strip():
                    row[1] = str(n)
        self._next_manual_vertex_number = n + 1

    def _preview_add_row_to_empty_table(self):
        """Добавляет первую строку в пустую таблицу.

        В отличие от загрузки из буфера/файла, здесь исходные колонки
        создаются автоматически: №, Имя вершины и координаты. Данные
        затем проходят тот же механизм обработки, что и обычная загрузка.
        """
        self._prepare_manual_entry_mode()
        row = self._manual_entry_new_row()
        self.data_blocks.append([row])
        self._rebuild_after_edit()
        self._focus_inserted_row(0, 0, 2)

    def _preview_add_row_above(self, bi, ri):
        """Вставляет пустую строку ПЕРЕД указанной."""
        if self._manual_entry:
            row = self._manual_entry_new_row()
            self.data_blocks[bi].insert(ri, row)
        else:
            n_cols = max(len(self.headers), 2)
            empty = [""] * n_cols
            self.data_blocks[bi].insert(ri, empty)
        self._rebuild_after_edit()
        self._focus_inserted_row(bi, ri, 2 if self._manual_entry else 0)

    def _preview_add_row_below(self, bi, ri):
        """Вставляет пустую строку ПОСЛЕ указанной."""
        if self._manual_entry:
            row = self._manual_entry_new_row()
            self.data_blocks[bi].insert(ri + 1, row)
        else:
            n_cols = max(len(self.headers), 2)
            empty = [""] * n_cols
            self.data_blocks[bi].insert(ri + 1, empty)
        self._rebuild_after_edit()
        self._focus_inserted_row(bi, ri + 1, 2 if self._manual_entry else 0)

    def _focus_inserted_row(self, bi, ri, column):
        if (bi, ri) in self._preview_map:
            self.preview.setCurrentCell(self._preview_map.index((bi, ri)), column)
            self.preview.setFocus()

    def _preview_move_rows(self, bi, block_rows, direction):
        """Перемещает строки вверх (-1) или вниз (+1).

        Проверяет смежность. Несмежные строки просто игнорируются
        (пункт меню и горячие клавиши для них недоступны).
        """
        contiguous, start_ri, _end_ri = self._preview_are_rows_contiguous(block_rows)
        if not contiguous:
            return

        # Определяем диапазон строк для перемещения
        ris = sorted([br[1] for br in block_rows])
        start_ri = ris[0]
        end_ri = ris[-1]

        # Извлекаем строки
        rows_to_move = [self.data_blocks[bi][ri] for ri in ris]

        # Удаляем в обратном порядке
        for ri in reversed(ris):
            del self.data_blocks[bi][ri]

        # Определяем целевую позицию
        if direction == -1:
            # Вверх: цель — позиция перед start_ri
            target = max(0, start_ri - len(rows_to_move))
        else:
            # Вниз: цель — позиция после end_ri
            target = min(len(self.data_blocks[bi]), end_ri + 1)

        # Вставляем строки
        for row in rows_to_move:
            self.data_blocks[bi].insert(target, row)
            target += 1

        moved_ris = set(range(target - len(rows_to_move), target))
        self._rebuild_after_edit()
        # Возвращаем выделение и фокус на перемещённые строки, чтобы
        # можно было перемещать дальше (Ctrl+↑/↓) без повторного выбора.
        preview_rows = [
            i
            for i, loc in enumerate(self._preview_map)
            if loc is not None and loc[0] == bi and loc[1] in moved_ris
        ]
        self._preview_restore_selection(preview_rows)

    def _preview_restore_selection(self, preview_rows, current_col=0):
        """Выделяет указанные строки таблицы и ставит фокус на первую.

        Нужно после перестройки таблицы (перемещение строк), чтобы
        выделение и фокус не сбрасывались.
        """
        rows = [r for r in preview_rows if 0 <= r < self.preview.rowCount()]
        if not rows:
            return
        col_count = self.preview.columnCount()
        model = self.preview.model()
        sel = self.preview.selectionModel()
        self.preview.blockSignals(True)
        try:
            if model is not None and sel is not None and col_count > 0:
                sel.clearSelection()
                for r in rows:
                    tl = model.index(r, 0)
                    br = model.index(r, col_count - 1)
                    sel.select(QItemSelection(tl, br), _QT_SELECT_FLAG)
            col = current_col if 0 <= current_col < col_count else 0
            self.preview.setCurrentCell(rows[0], col)
        finally:
            self.preview.blockSignals(False)
        item = self.preview.item(rows[0], 0)
        if item is not None:
            self.preview.scrollToItem(item)
        self.preview.setFocus()

    def _preview_delete_selected_rows(self, bi, block_rows):
        """Удаляет выделенные строки из блока."""
        # Удаляем в обратном порядке, чтобы индексы не сбились
        for ri in sorted([br[1] for br in block_rows], reverse=True):
            if 0 <= ri < len(self.data_blocks[bi]):
                del self.data_blocks[bi][ri]

        # Если блок пуст — удаляем блок
        if not self.data_blocks[bi]:
            del self.data_blocks[bi]

        self._rebuild_after_edit()

    def _rebuild_after_edit(self):
        """Пересобирает таблицу и превью-карту после ручного редактирования.

        Полная пересборка через _rebuild_from_raw не делается: она бы
        сбросила ручную привязку колонок. Здесь достаточно обновить
        плоский список строк и перерисовать оба превью.
        В режиме ручного ввода строки перенумеровываются по порядку
        («Имя вершины» при этом сохраняется).
        """
        if self._manual_entry:
            self._manual_entry_renumber()
        self.rows = [r for b in self.data_blocks for r in b]
        self._update_crs_warning()
        self._fill_preview()
        self._update_map_preview()

    # --------------------------------------------------------
    # Проверка системы координат
    # --------------------------------------------------------
    def _check_crs(self):
        """Проверяет выбранную СК: валидность и согласованность единиц.

        Уровень 1 — СК разбирается QGIS. Блокирует импорт.
        Уровень 2 — единицы данных и тип СК не противоречат друг другу.
                    Предупреждение с возможностью продолжить.

        Возвращает True, если можно продолжать импорт, и False — если
        пользователь отказался или СК невалидна.
        """
        ctx = "ImportDialog"
        crs = self.crs_widget.crs()

        # --- Уровень 1: СК валидна ---
        if not crs.isValid():
            self.crs_frame.setStyleSheet(ERROR_STYLE_FRAME)
            _msg_warning(
                self,
                tr(ctx, "Неверная система координат"),
                tr(
                    ctx,
                    "Выбранная система координат не распознана QGIS.\n\n"
                    "Проверьте выбор исходной СК — откройте список и укажите "
                    "правильную. Если ваша СК отсутствует в списке, добавьте "
                    "её через «Настройки → Свои СК» и выберите здесь.",
                ),
            )
            return False

        # --- Уровень 2: согласованность единиц ---
        if self._manual_entry:
            units = self._detect_units_manual()
            if units is None:
                # Данных ещё нет — проверять нечего.
                return True
        else:
            units = self._current_units()
        crs_is_geographic = crs.isGeographic()

        warn = None
        if units == "degrees" and not crs_is_geographic:
            warn = tr(
                ctx,
                "Данные похожи на градусы (значения ≤ 180), "
                "а выбранная СК — проекционная (в метрах).\n\n"
                "Возможно, выбранная СК не подходит.\n\n"
                "Продолжить импорт?",
            )
        elif units == "meters" and crs_is_geographic:
            warn = tr(
                ctx,
                "Данные похожи на метры (значения > 180), "
                "а выбранная СК — географическая (в градусах).\n\n"
                "Возможно, выбранная СК не подходит.\n\n"
                "Продолжить импорт?",
            )

        if warn:
            ans = _msg_question(
                self,
                tr(ctx, "Проверьте систему координат"),
                warn,
                _QMessageBox_Yes | _QMessageBox_No,
                _QMessageBox_No,
            )
            if ans != _QMessageBox_Yes:
                self.crs_frame.setStyleSheet(ERROR_STYLE_FRAME)
                return False

        return True

    # --------------------------------------------------------
    # Импорт
    # --------------------------------------------------------
    def on_import(self):
        """Собирает слой(и) и добавляет их в проект."""
        ctx = "ImportDialog"

        # --- Выбор типа слоя ---
        use_existing = not self.rb_new_layer.isChecked()
        existing_layer = None
        crs = self.crs_widget.crs()

        if use_existing:
            idx = self.layer_combo.currentIndex()
            if idx < 0:
                self._clear_existing_layer_error()
                return
            layer_id = self.layer_combo.itemData(idx)
            if layer_id is None:
                # Выбран текст-заглушка "Подходящий слой отсутствует"
                self._clear_existing_layer_error()
                return
            existing_layer = QgsProject.instance().mapLayer(layer_id)
            if not existing_layer:
                self._show_existing_layer_error(
                    tr(
                        ctx,
                        "Выбранный слой не найден. Обновите список и выберите снова.",
                    )
                )
                return
            # Проверка СК: если не совпадает — показываем ошибку
            existing_crs = existing_layer.crs()
            if existing_crs.authid() != crs.authid():
                self._show_existing_layer_error(
                    tr(
                        ctx,
                        "СК слоя «{name}» ({authid}) отличается от исходной СК. Координаты могут быть некорректны.",
                    ).format(name=existing_layer.name(), authid=existing_crs.authid())
                )
                return
            layer_name = existing_layer.name()
        else:
            layer_name = self.layer_name_edit.text().strip()
            if not layer_name:
                self.layer_name_edit.setStyleSheet(ERROR_STYLE_QLE)
                self.layer_name_edit.setFocus()
                self._show_name_warning()
                return

        # Пространственный вход — своя ветка импорта.
        if self._is_spatial_input:
            self._import_spatial(layer_name)
            return

        if not self.data_blocks:
            _msg_warning(
                self,
                tr(ctx, "Нет данных"),
                tr(ctx, "Сначала загрузи данные из буфера или файла"),
            )
            return

        # --- Путь сохранения ---
        save_to_file = self.cb_save_file.isChecked()
        save_path = self.save_path_edit.text().strip()
        if save_to_file and not save_path:
            _msg_warning(
                self,
                tr(ctx, "Нет пути сохранения"),
                tr(
                    ctx,
                    "Укажите путь к .gpkg или снимите галочку «Сохранить в файл».",
                ),
            )
            return

        # --- Проверка СК (уровни 1 и 2) ---
        if not self._check_crs():
            return

        # Проверка нумерации вершин (если выбрано «Из колонки»).
        if not self._validate_vnum():
            return

        # --- Разбор строк ---
        errors = []
        parsed_blocks = []
        row_num = 0
        stop = False
        for block in self.data_blocks:
            pblock = []
            for row in block:
                row_num += 1
                try:
                    x, y = self._get_xy(row)
                    pblock.append((x, y, row))
                except ValueError as e:
                    errors.append((row_num, str(e)))
                    if len(errors) >= 10:
                        stop = True
                        break
            if stop:
                break
            parsed_blocks.append(pblock)

        if errors:
            msg = tr(ctx, "Найдены ошибки в данных:\n\n")
            for n, e in errors:
                msg += tr(ctx, "• Строка {n}: {e}\n").format(n=n, e=e)
            if len(errors) >= 10:
                msg += tr(ctx, "\n(показаны первые 10 ошибок)")
            msg += tr(
                ctx,
                "\n\nШаблоны координат:\n"
                "  • десятичные: 55.7244\t36.3638\n"
                "  • ГМС одной колонкой: 55°43'28.05\"\t36°21'49.94\"\n"
                "  • ГМС тремя колонками: 55\t43\t28.05\t36\t21\t49.94\n"
                "\nИсправьте исходные данные и загрузите заново.",
            )
            _msg_warning(self, tr(ctx, "Ошибки в данных"), msg)
            return

        if not any(parsed_blocks):
            _msg_warning(
                self,
                tr(ctx, "Пусто"),
                tr(ctx, "Не удалось построить ни одного объекта"),
            )
            return

        # --- Создание слоёв ---
        geom_key = _geom_key(self.geom_combo.currentText())
        wkb = GEOM_WKB[geom_key]
        uri_geom = GEOM_URI[geom_key]
        is_point = wkb == _QgsWkbTypesType_Point
        is_poly = wkb in (_QgsWkbTypesType_Polygon, _QgsWkbTypesType_MultiPolygon)

        want_vertices = self.cb_vertices.isChecked() and not is_point
        want_numbering = self.cb_numbering.isChecked()
        need_vertex_layer = (not is_point) and (want_vertices or want_numbering)

        if existing_layer:
            # Добавляем недостающие поля
            self._ensure_layer_fields(existing_layer, uri_geom)
            main_layer = existing_layer
        else:
            main_layer = self._make_layer(uri_geom, crs, layer_name)
        feats, vertex_points = self._build_features(main_layer, wkb, parsed_blocks)
        if not feats:
            if existing_layer:
                _msg_warning(
                    self,
                    tr(ctx, "Нет объектов для добавления"),
                    tr(ctx, "Не удалось построить ни одного объекта для добавления"),
                )
                return
            _msg_warning(
                self,
                tr(ctx, "Пусто"),
                tr(ctx, "Не удалось построить ни одного объекта"),
            )
            return

        # --- Добавление фичей ---
        if not self._fill_layer(main_layer, feats):
            _msg_critical(
                self, tr(ctx, "Ошибка"), self._feature_write_error(main_layer)
            )
            return
        final_main = main_layer

        if save_to_file:
            ok, err = self._save_layer_to_gpkg(main_layer, save_path, layer_name)
            if not ok:
                _msg_critical(
                    self,
                    tr(ctx, "Ошибка сохранения"),
                    tr(ctx, "Не удалось сохранить слой:\n{err}").format(err=err),
                )
                return
            loaded = QgsVectorLayer(
                f"{save_path}|layername={layer_name}", layer_name, "ogr"
            )
            if loaded.isValid():
                final_main = loaded

        ds = self.display_settings
        if is_poly:
            _apply_polygon_style(
                final_main,
                self.poly_style.currentText(),
                outline_color=ds.get("poly_outline_color", QColor(0, 0, 0, 255)),
                outline_width=ds.get("poly_outline_width", 2) * 0.5,
                fill_color=ds.get("poly_fill_color", QColor(150, 150, 150, 128)),
            )
        if is_point and want_numbering:
            num_color = ds.get("num_label_color", QColor(0, 0, 0, 255))
            _enable_number_labels(
                final_main,
                color=f"{num_color.red()},{num_color.green()},"
                f"{num_color.blue()},{num_color.alpha()}",
                size=ds.get("num_label_size", 10),
            )

        # --- Zoom к новым объектам ---
        if not existing_layer or final_main is not main_layer:
            QgsProject.instance().addMapLayer(final_main)
        if not existing_layer:
            self._zoom_to_imported_layer(final_main)
        else:
            final_main.triggerRepaint()

        # --- Слой вершин ---
        if need_vertex_layer and vertex_points:
            v_name = tr(ctx, "{name} — вершины").format(name=layer_name)
            v_layer = self._make_layer("Point", crs, v_name, vertex_only=True)
            v_feats = []
            for v_idx, pt in vertex_points:
                f = QgsFeature(v_layer.fields())
                f.setGeometry(QgsGeometry.fromPointXY(pt))
                f.setAttributes([v_idx, v_idx])
            if self._fill_layer(v_layer, v_feats):
                final_vertex = v_layer
                if save_to_file:
                    ok, err = self._save_layer_to_gpkg(v_layer, save_path, v_name)
                    if ok:
                        loaded = QgsVectorLayer(
                            f"{save_path}|layername={v_name}", v_name, "ogr"
                        )
                        if loaded.isValid():
                            final_vertex = loaded
                    else:
                        self.iface.messageBar().pushWarning(
                            tr(ctx, "Ошибка сохранения"),
                            tr(ctx, "Не удалось сохранить слой:\n{err}").format(
                                err=err
                            ),
                        )

                if want_numbering:
                    _enable_number_labels(final_vertex)
                QgsProject.instance().addMapLayer(final_vertex)
            else:
                self.iface.messageBar().pushWarning(
                    tr(ctx, "Ошибка"), self._feature_write_error(v_layer)
                )

        self.iface.messageBar().pushSuccess(
            tr(ctx, "Импорт"),
            tr(ctx, "Готово. Объектов: {count}").format(count=len(feats)),
        )
        self.accept()

    def _zoom_to_imported_layer(self, layer):
        canvas = self.iface.mapCanvas()
        rect = layer.extent()
        if rect.isNull() or not rect.isFinite():
            return
        target_crs = canvas.mapSettings().destinationCrs()
        if layer.crs() != target_crs and target_crs.isValid():
            transform = QgsCoordinateTransform(
                layer.crs(), target_crs, QgsProject.instance()
            )
            try:
                rect = transform.transformBoundingBox(rect)
            except QgsCsException as e:
                _log_ignored_exception(e, "приближение к импортированному слою")
                return
        if not rect.isNull() and rect.isFinite():
            canvas.zoomToFeatureExtent(rect)

    def _import_spatial(self, layer_name):
        """Импортирует объекты из пространственного файла.

        По каждому типу геометрии создаётся отдельный слой:
            <layer_name> — точки
            <layer_name> — линии
            <layer_name> — полигоны

        Все оригинальные атрибуты исходного файла переносятся в слой.
        Дополнительно добавляются наши расчётные поля:
            num, area_m2, area_ha, perimeter_m (для полигонов)
            num, length_m (для линий)
            num (для точек)
        """
        ctx = "ImportDialog"
        save_to_file = self.cb_save_file.isChecked()
        save_path = self.save_path_edit.text().strip()
        if save_to_file and not save_path:
            _msg_warning(
                self,
                tr(ctx, "Нет пути сохранения"),
                tr(
                    ctx,
                    "Укажите путь к .gpkg или снимите галочку «Сохранить в файл».",
                ),
            )
            return

        if not self.spatial_data:
            _msg_warning(
                self,
                tr(ctx, "Нет данных"),
                tr(ctx, "Сначала загрузи пространственный файл."),
            )
            return

        crs = self.spatial_data[0]["layer"].crs()
        units = self._current_units()
        added = 0
        errors = []

        ctx = "ImportDialog"
        suffix_map = {
            _QgsWkbTypesGeom_Point: tr(ctx, "точки"),
            _QgsWkbTypesGeom_Line: tr(ctx, "линии"),
            _QgsWkbTypesGeom_Polygon: tr(ctx, "полигоны"),
        }

        # Разделяем на выходные слои по каждому типу.
        for idx, part in enumerate(self.spatial_data, 1):
            base = QgsWkbTypes.geometryType(part["wkb"])
            suffix = suffix_map.get(base, tr(ctx, "слой{idx}").format(idx=idx))
            out_name = f"{layer_name} — {suffix}"

            # Источник полей — держатель из _read_spatial_via_ogr.
            src_layer = part["layer"]
            src_fields = src_layer.fields()

            # Итоговый memory-слой с СК источника.
            wkb_str = QgsWkbTypes.displayString(part["wkb"])
            uri = f"{wkb_str}?crs={crs.authid()}"
            out = QgsVectorLayer(uri, out_name, "memory")
            op = out.dataProvider()

            # Копируем исходные поля.
            op.addAttributes([QgsField(f.name(), f.type()) for f in src_fields])

            # Добавляем наши расчётные поля поверх.
            op.addAttributes([QgsField("num", T_INT)])
            if base == _QgsWkbTypesGeom_Polygon:
                op.addAttributes(
                    [
                        QgsField("area_m2", T_DOUBLE),
                        QgsField("area_ha", T_DOUBLE),
                        QgsField("perimeter_m", T_DOUBLE),
                    ]
                )
            elif base == _QgsWkbTypesGeom_Line:
                op.addAttributes([QgsField("length_m", T_DOUBLE)])
            out.updateFields()

            num_src = len(src_fields)
            new_feats = []
            num = 0
            for f in part["features"]:
                g = f.geometry()
                if g is None or g.isEmpty():
                    continue
                num += 1

                nf = QgsFeature(out.fields())
                nf.setGeometry(QgsGeometry(g))

                # Исходные атрибуты + наши в нужном порядке.
                attrs = [f[i] for i in range(num_src)]
                attrs.append(num)
                if base == _QgsWkbTypesGeom_Polygon:
                    area_m2 = _geom_area_m2(g, units)
                    per_m = _geom_length_m(g, units)
                    attrs.extend([area_m2, area_m2 / 10000.0, per_m])
                elif base == _QgsWkbTypesGeom_Line:
                    attrs.append(_geom_length_m(g, units))
                nf.setAttributes(attrs)
                new_feats.append(nf)

            if not new_feats:
                continue
            if not self._fill_layer(out, new_feats):
                errors.append(self._feature_write_error(out))
                continue

            ds = self.display_settings
            # Стиль полигона.
            if base == _QgsWkbTypesGeom_Polygon:
                _apply_polygon_style(
                    out,
                    self.poly_style.currentText(),
                    outline_color=ds.get("poly_outline_color", QColor(0, 0, 0, 255)),
                    outline_width=ds.get("poly_outline_width", 2) * 0.5,
                    fill_color=ds.get("poly_fill_color", QColor(150, 150, 150, 128)),
                )

            # Подписи номеров — если включена нумерация.
            if self.cb_numbering.isChecked():
                num_color = ds.get("num_label_color", QColor(0, 0, 0, 255))
                _enable_number_labels(
                    out,
                    color=f"{num_color.red()},{num_color.green()},"
                    f"{num_color.blue()},{num_color.alpha()}",
                    size=ds.get("num_label_size", 10),
                )
            # Сохранение в GeoPackage.
            final = out
            if save_to_file:
                ok, err = self._save_layer_to_gpkg(out, save_path, out_name)
                if ok:
                    loaded = QgsVectorLayer(
                        f"{save_path}|layername={out_name}", out_name, "ogr"
                    )
                    if loaded.isValid():
                        final = loaded
                else:
                    errors.append(
                        tr(ctx, "Не удалось сохранить слой:\n{err}").format(
                            err=f"{out_name}: {err}"
                        )
                    )
                    continue

            QgsProject.instance().addMapLayer(final)
            added += 1

        if errors:
            _msg_warning(self, tr(ctx, "Ошибка"), "\n".join(errors))
        if added == 0:
            if errors:
                return
            _msg_warning(
                self,
                tr(ctx, "Пусто"),
                tr(ctx, "Не удалось собрать ни одного слоя."),
            )
            return

        self.iface.messageBar().pushSuccess(
            tr(ctx, "Импорт"),
            tr(ctx, "Добавлено слоёв: {count}").format(count=added),
        )
        self._refresh_existing_layers()
        self.accept()

    def _ensure_layer_fields(self, layer, uri_geom):
        """Добавляет в слой недостающие поля для заданного типа геометрии.

        Если поле уже есть — не трогает.
        """
        prov = layer.dataProvider()
        existing_names = {f.name() for f in layer.fields()}

        fields_to_add = []

        if uri_geom in ("Polygon", "MultiPolygon"):
            for fname, ftype in [
                ("num", T_INT),
                ("z", T_DOUBLE),
                ("area_m2", T_DOUBLE),
                ("area_ha", T_DOUBLE),
                ("perimeter_m", T_DOUBLE),
            ]:
                if fname not in existing_names:
                    fields_to_add.append(QgsField(fname, ftype))
        elif uri_geom in ("LineString", "MultiLineString"):
            for fname, ftype in [
                ("num", T_INT),
                ("z", T_DOUBLE),
                ("length_m", T_DOUBLE),
            ]:
                if fname not in existing_names:
                    fields_to_add.append(QgsField(fname, ftype))
        else:
            for fname, ftype in [
                ("num", T_INT),
                ("z", T_DOUBLE),
            ]:
                if fname not in existing_names:
                    fields_to_add.append(QgsField(fname, ftype))

        if fields_to_add:
            prov.addAttributes(fields_to_add)
            layer.updateFields()

    def _make_layer(self, uri_geom, crs, name, vertex_only=False):
        """Создаёт пустой memory-слой с нужными атрибутами.

        Набор атрибутов зависит от типа геометрии:
            Point         — num, z
            LineString    — num, z, length_m
            Polygon/Multi — num, z, area_m2, area_ha, perimeter_m

        Слой вершин (vertex_only=True) получает только num и vertex.
        """
        uri = f"{uri_geom}?crs={crs.authid()}"
        layer = QgsVectorLayer(uri, name, "memory")
        prov = layer.dataProvider()

        if vertex_only:
            prov.addAttributes(
                [
                    QgsField("num", T_INT),
                    QgsField("vertex", T_STRING),  # поддерживает "A-12" и текст
                ]
            )
        elif uri_geom in ("Polygon", "MultiPolygon"):
            prov.addAttributes(
                [
                    QgsField("num", T_INT),
                    QgsField("z", T_DOUBLE),
                    QgsField("area_m2", T_DOUBLE),
                    QgsField("area_ha", T_DOUBLE),
                    QgsField("perimeter_m", T_DOUBLE),
                ]
            )
        elif uri_geom == "LineString":
            prov.addAttributes(
                [
                    QgsField("num", T_INT),
                    QgsField("z", T_DOUBLE),
                    QgsField("length_m", T_DOUBLE),
                ]
            )
        elif uri_geom == "MultiLineString":
            prov.addAttributes(
                [
                    QgsField("num", T_INT),
                    QgsField("z", T_DOUBLE),
                    QgsField("length_m", T_DOUBLE),
                ]
            )
        else:
            prov.addAttributes(
                [
                    QgsField("num", T_INT),
                    QgsField("z", T_DOUBLE),
                ]
            )

        layer.updateFields()
        return layer

    def _fill_layer(self, layer, feats):
        """Пакетно добавляет объекты в слой и обновляет охват."""
        prov = layer.dataProvider()
        ok, _ = prov.addFeatures(feats, QgsFeatureSink.Flag.RollBackOnErrors)
        if ok:
            layer.updateExtents()
        return ok

    def _feature_write_error(self, layer):
        return tr(
            "ImportDialog", "Не удалось записать объекты в слой «{name}»."
        ).format(name=layer.name())

    def _save_layer_to_gpkg(self, layer, path, layer_name):
        """Пишет слой в GeoPackage. Возвращает (успех, сообщение)."""
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName = "GPKG"
        options.layerName = layer_name
        if os.path.exists(path):
            options.actionOnExistingFile = _QgsVectorFileWriter_Action
        try:
            res = QgsVectorFileWriter.writeAsVectorFormatV3(
                layer, path, QgsProject.instance().transformContext(), options
            )
            err_code = res[0]
            if err_code != _QgsVectorFileWriter_Error:
                return False, str(res)
            return True, ""
        except Exception as e:  # noqa: BLE001 — QgsVectorFileWriter бросает всё
            return False, str(e)

    def _split_polygon_points(self, points):
        """Делит точки блока на подполигоны по повтору первой точки.

        points — список кортежей, где [0] и [1] — координаты.
        Возвращает список подсписков исходных кортежей.
        """
        groups = []
        current = []
        first_pt = None
        for item in points:
            x, y = item[0], item[1]
            pt = (round(x, 8), round(y, 8))
            if first_pt is None:
                first_pt = pt
                current = [item]
            elif pt == first_pt and len(current) >= 3:
                groups.append(current)
                current = []
                first_pt = None
            else:
                current.append(item)
        if len(current) >= 3:
            groups.append(current)
        return groups

    def _calculate_meta(self, parsed_blocks, wkb):
        """Вычисляет номера объектов и вершин для всех строк.

        Возвращает кортеж (meta, row_vnum):
            meta      — словарь (bi, ri) -> (obj_num, vnum_str, type_str)
            row_vnum  — словарь id(row) -> vnum_str
        """
        meta = {}
        row_vnum = {}
        obj_num = 1
        global_vnum = 1
        is_point = wkb == _QgsWkbTypesType_Point
        is_poly = wkb in (_QgsWkbTypesType_Polygon, _QgsWkbTypesType_MultiPolygon)
        is_line = wkb in (_QgsWkbTypesType_LineString, _QgsWkbTypesType_MultiLineString)

        for bi, block in enumerate(parsed_blocks):
            if not block:
                continue

            if is_point:
                for ri, (x, y, row) in enumerate(block):
                    vnum_str = self._get_vertex_number(row, 1, global_vnum)
                    meta[(bi, ri)] = (
                        obj_num,
                        vnum_str,
                        tr("KYB", "Точка"),
                    )
                    row_vnum[id(row)] = vnum_str
                    obj_num += 1
                    global_vnum += 1

            elif is_poly:
                # Для полигонов используем ту же разбивку, что и в _build_features.
                # Она отбрасывает замыкающие точки, поэтому они не попадут в meta.
                pts_xyz = [(x, y, row, ri) for ri, (x, y, row) in enumerate(block)]
                sub_groups = self._split_polygon_points(pts_xyz)

                for pts in sub_groups:
                    local_vnum = 1
                    for x, y, row, ri in pts:
                        vnum_str = self._get_vertex_number(row, local_vnum, global_vnum)
                        meta[(bi, ri)] = (
                            obj_num,
                            vnum_str,
                            tr("KYB", "Полигон"),
                        )
                        row_vnum[id(row)] = vnum_str
                        local_vnum += 1
                        global_vnum += 1
                    obj_num += 1

            elif is_line:
                local_vnum = 1
                for ri, (x, y, row) in enumerate(block):
                    vnum_str = self._get_vertex_number(row, local_vnum, global_vnum)
                    type_name = (
                        tr("KYB", "Мультилиния")
                        if wkb == _QgsWkbTypesType_MultiLineString
                        else tr("KYB", "Линия")
                    )
                    meta[(bi, ri)] = (
                        obj_num,
                        vnum_str,
                        type_name,
                    )
                    row_vnum[id(row)] = vnum_str
                    local_vnum += 1
                    global_vnum += 1
                obj_num += 1

        return meta, row_vnum

    def _build_objects_data(self, parsed_blocks, wkb):
        """Собирает объекты (как в _build_features) и считает их свойства.

        Возвращает список словарей:
            {'obj_num': int, 'geom': QgsGeometry, 'rows': [row, ...],
             'area_m2': float, 'area_ha': float, 'perimeter_m': float,
             'length_m': float}
        Нужен для отображения площади/длины в таблице без дублирования.
        """
        objects = []
        units = self._current_units()
        is_poly = wkb in (_QgsWkbTypesType_Polygon, _QgsWkbTypesType_MultiPolygon)
        is_line = wkb in (_QgsWkbTypesType_LineString, _QgsWkbTypesType_MultiLineString)

        if wkb == _QgsWkbTypesType_Point:
            for block in parsed_blocks:
                for x, y, row in block:
                    objects.append(
                        {
                            "obj_num": len(objects) + 1,
                            "geom": QgsGeometry.fromPointXY(QgsPointXY(x, y)),
                            "rows": [row],
                        }
                    )
            return objects

        obj_num = 0
        for block in parsed_blocks:
            if not block:
                continue
            pts_xyz = [(x, y, row) for x, y, row in block]

            if is_poly:
                sub_groups = self._split_polygon_points(pts_xyz)
            else:
                sub_groups = [pts_xyz]

            for pts in sub_groups:
                if is_line and len(pts) < 2:
                    continue
                if is_poly and len(pts) < 3:
                    continue

                ring = [QgsPointXY(x, y) for x, y, _ in pts]
                if wkb == _QgsWkbTypesType_LineString:
                    geom = QgsGeometry.fromPolylineXY(ring)
                elif wkb == _QgsWkbTypesType_MultiLineString:
                    geom = QgsGeometry.fromMultiPolylineXY([ring])
                elif is_poly:
                    geom = QgsGeometry.fromPolygonXY([ring])
                else:
                    geom = QgsGeometry.fromMultiPolygonXY([[ring]])

                if geom.isEmpty():
                    continue

                obj_num += 1
                ob = {"obj_num": obj_num, "geom": geom, "rows": [r for _, _, r in pts]}
                if is_poly:
                    a = _geom_area_m2(geom, units)
                    ob["area_m2"] = a
                    ob["area_ha"] = a / 10000.0
                    ob["perimeter_m"] = _geom_length_m(geom, units)
                elif is_line:
                    ob["length_m"] = _geom_length_m(geom, units)

                objects.append(ob)

        return objects

    def _build_features(self, layer, wkb, parsed_blocks):
        """Собирает объекты для основного слоя и список вершин."""
        feats = []
        vertex_points = []
        units = self._current_units()
        meta, row_vnum = self._calculate_meta(parsed_blocks, wkb)

        is_poly = wkb in (_QgsWkbTypesType_Polygon, _QgsWkbTypesType_MultiPolygon)
        is_line = wkb in (_QgsWkbTypesType_LineString, _QgsWkbTypesType_MultiLineString)

        if wkb == _QgsWkbTypesType_Point:
            for bi, block in enumerate(parsed_blocks):
                for ri, (x, y, row) in enumerate(block):
                    obj_num, _, _ = meta.get(
                        (bi, ri),
                        (1, "1", tr("KYB", "Точка")),
                    )
                    f = QgsFeature(layer.fields())
                    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
                    f.setAttributes([obj_num, None])
                    feats.append(f)
            return feats, vertex_points

        obj_num = 0
        for block in parsed_blocks:
            if not block:
                continue
            pts_xyz = [(x, y, row) for x, y, row in block]

            if is_poly:
                sub_groups = self._split_polygon_points(pts_xyz)
            else:
                sub_groups = [pts_xyz]

            for pts in sub_groups:
                if is_line and len(pts) < 2:
                    continue
                if is_poly and len(pts) < 3:
                    continue

                ring = [QgsPointXY(x, y) for x, y, _ in pts]
                if wkb == _QgsWkbTypesType_LineString:
                    geom = QgsGeometry.fromPolylineXY(ring)
                elif wkb == _QgsWkbTypesType_MultiLineString:
                    geom = QgsGeometry.fromMultiPolylineXY([ring])
                elif wkb == _QgsWkbTypesType_Polygon:
                    geom = QgsGeometry.fromPolygonXY([ring])
                else:
                    geom = QgsGeometry.fromMultiPolygonXY([[ring]])

                if geom.isEmpty():
                    continue

                obj_num += 1
                f = QgsFeature(layer.fields())

                if is_poly:
                    area_m2 = _geom_area_m2(geom, units)
                    perimeter_m = _geom_length_m(geom, units)
                    area_ha = area_m2 / 10000.0
                    f.setAttributes([obj_num, None, area_m2, area_ha, perimeter_m])
                elif is_line:
                    length_m = _geom_length_m(geom, units)
                    f.setAttributes([obj_num, None, length_m])
                else:
                    f.setAttributes([obj_num, None])

                f.setGeometry(geom)
                feats.append(f)

                for x, y, row in pts:
                    vnum_str = row_vnum.get(id(row), "?")
                    vertex_points.append((vnum_str, QgsPointXY(x, y)))

        return feats, vertex_points
