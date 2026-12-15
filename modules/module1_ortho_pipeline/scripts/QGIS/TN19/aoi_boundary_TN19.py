from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer


def create_padded_aoi():
    """Tạo lớp vùng bao AOI (đóng hình thái học +20m / -19m giữ padding +1m) cho nhà máy Thuận Nam 19 (TN19)."""
    project = QgsProject.instance()
    layers = project.mapLayersByName("modules")

    if not layers:
        print("❌ Lỗi: Không tìm thấy lớp 'modules'!")
        return

    modules_layer = layers[0]

    geoms = [f.geometry() for f in modules_layer.getFeatures() if f.geometry() and not f.geometry().isEmpty()]
    union_geom = QgsGeometry.unaryUnion(geoms)

    # 1. Nở to 20m để nối kín các đường nội bộ trong khu vực Thuận Nam 19
    dilated = union_geom.buffer(20.0, 8)

    # 2. Thu lại 19m để giữ lại đúng Padding 1m quanh giàn pin
    closed = dilated.buffer(-19.0, 8)

    # 3. Giữ lại đường bao ngoài của toàn bộ các khối pin
    if closed.isMultipart():
        solid_parts = []
        for poly in closed.asMultiPolygon():
            exterior_ring = [poly[0]]
            solid_parts.append(QgsGeometry.fromPolygonXY(exterior_ring))
        solid_geom = QgsGeometry.collectGeometry(solid_parts)
    else:
        poly = closed.asPolygon()
        exterior_ring = [poly[0]]
        solid_geom = QgsGeometry.fromPolygonXY(exterior_ring)

    aoi_layer = QgsVectorLayer(f"Polygon?crs={modules_layer.crs().authid()}", "aoi_boundary", "memory")
    aoi_prov = aoi_layer.dataProvider()

    aoi_feat = QgsFeature()
    aoi_feat.setGeometry(solid_geom)
    aoi_prov.addFeatures([aoi_feat])
    aoi_layer.updateExtents()

    QgsProject.instance().addMapLayer(aoi_layer)
    print("✅ Đã tạo lớp AOI cho Thuận Nam 19 (TN19) và hiển thị thành công lên bản đồ!")


if __name__ == "__main__":
    create_padded_aoi()
