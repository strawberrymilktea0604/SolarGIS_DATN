"""Shared QGIS helper functions for AOI boundary creation and panel grid generation."""

from __future__ import annotations

import math

from PyQt5.QtCore import QVariant
from qgis.core import (
    QgsFeature,
    QgsField,
    QgsFillSymbol,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.utils import iface


def create_padded_aoi(plant_label: str = "") -> None:
    """Tạo lớp vùng bao AOI (đóng hình thái học +20m / -19m giữ padding +1m) từ lớp 'modules'."""
    project = QgsProject.instance()
    layers = project.mapLayersByName("modules")
    if not layers:
        print("❌ Lỗi: Không tìm thấy lớp 'modules'!")
        return

    modules_layer = layers[0]
    geoms = [f.geometry() for f in modules_layer.getFeatures() if f.geometry() and not f.geometry().isEmpty()]
    union_geom = QgsGeometry.unaryUnion(geoms)

    dilated = union_geom.buffer(20.0, 8)
    closed = dilated.buffer(-19.0, 8)

    if closed.isMultipart():
        solid_parts = [QgsGeometry.fromPolygonXY([poly[0]]) for poly in closed.asMultiPolygon()]
        solid_geom = QgsGeometry.collectGeometry(solid_parts)
    else:
        poly = closed.asPolygon()
        solid_geom = QgsGeometry.fromPolygonXY([poly[0]])

    aoi_layer = QgsVectorLayer(f"Polygon?crs={modules_layer.crs().authid()}", "aoi_boundary", "memory")
    aoi_prov = aoi_layer.dataProvider()
    aoi_feat = QgsFeature()
    aoi_feat.setGeometry(solid_geom)
    aoi_prov.addFeatures([aoi_feat])
    aoi_layer.updateExtents()

    QgsProject.instance().addMapLayer(aoi_layer)
    suffix = f" cho {plant_label}" if plant_label else ""
    print(f"✅ Đã tạo lớp AOI{suffix} và hiển thị thành công lên bản đồ!")


def draw_panel_grid(panel_width: float, panel_height: float, num_rows: int) -> None:
    """Tạo lưới tấm pin tự động từ lớp đường chuẩn đang chọn trong QGIS."""
    layer = iface.activeLayer()
    if not layer or layer.geometryType() != QgsWkbTypes.LineGeometry:
        print("LỖI: Vui lòng click chọn lớp 'Duong_Chuan' ở bảng Các Lớp trước khi chạy!")
        return

    crs = layer.crs().authid()
    poly_layer = QgsVectorLayer(f"Polygon?crs={crs}", "Luoi_TuDong", "memory")
    pr = poly_layer.dataProvider()
    pr.addAttributes(
        [
            QgsField("ID_Pin", QVariant.Int),
            QgsField("Row_ID", QVariant.Int),
            QgsField("Tam_X", QVariant.Double),
            QgsField("Tam_Y", QVariant.Double),
        ]
    )
    poly_layer.updateFields()

    features_to_add = []
    panel_id = 1
    for feat in layer.getFeatures():
        line = feat.geometry().asPolyline()
        if len(line) < 2:
            continue
        p1, p2 = line[0], line[-1]
        dx, dy = p2.x() - p1.x(), p2.y() - p1.y()
        angle = math.atan2(dy, dx)
        total_length = math.hypot(dx, dy)
        num_cols = max(1, round(total_length / panel_width))

        cos_a = math.cos(angle)
        sin_a = math.sin(angle)
        for row in range(num_rows):
            for col in range(num_cols):
                x_base = p1.x() + col * panel_width * cos_a - row * panel_height * sin_a
                y_base = p1.y() + col * panel_width * sin_a + row * panel_height * cos_a

                pt1 = QgsPointXY(x_base, y_base)
                pt2 = QgsPointXY(x_base + panel_width * cos_a, y_base + panel_width * sin_a)
                pt3 = QgsPointXY(pt2.x() - panel_height * sin_a, pt2.y() + panel_height * cos_a)
                pt4 = QgsPointXY(pt1.x() - panel_height * sin_a, pt1.y() + panel_height * cos_a)

                poly = QgsGeometry.fromPolygonXY([[pt1, pt2, pt3, pt4, pt1]])
                centroid = poly.centroid().asPoint()
                f = QgsFeature()
                f.setGeometry(poly)
                f.setAttributes([panel_id, row + 1, centroid.x(), centroid.y()])
                features_to_add.append(f)
                panel_id += 1

    pr.addFeatures(features_to_add)
    symbol = QgsFillSymbol.createSimple(
        {
            "style": "no",
            "outline_color": "red",
            "outline_width": "0.26",
        }
    )
    poly_layer.setRenderer(QgsSingleSymbolRenderer(symbol))
    QgsProject.instance().addMapLayer(poly_layer)
    print(f"THÀNH CÔNG! Đã tạo tự động tổng cộng {panel_id - 1} ô lưới cho {num_rows} hàng.")
