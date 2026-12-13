"""Shared QGIS Sweep-line module ID assignment logic for all 4 solar plants."""

import re
import time

from qgis.core import QgsField, QgsProject
from qgis.PyQt.QtCore import QCoreApplication, QVariant


def _get_block_number(b_name):
    nums = re.findall(r"\d+", b_name)
    return int(nums[0]) if nums else 0


def _group_features_by_block(v_layer, features, idx_layer):
    blocks = {}
    for feat in features:
        b_name = str(feat["layer"]).strip()
        lower_name = b_name.lower()
        if not b_name or lower_name == "null" or "duong" in lower_name or "block" not in lower_name:
            b_name = "Block1"
            v_layer.changeAttributeValue(feat.id(), idx_layer, b_name)
        blocks.setdefault(b_name.lower(), []).append(feat)
    return blocks


def _find_best_row(rows, feat_y, row_threshold):
    best_row = None
    min_y_diff = float("inf")
    for row in rows:
        last_feat_y = row[-1].geometry().centroid().asPoint().y()
        y_diff = abs(feat_y - last_feat_y)
        if y_diff < row_threshold and y_diff < min_y_diff:
            best_row = row
            min_y_diff = y_diff
    return best_row


def _build_sweep_line_rows(feats):
    sample_bbox = feats[0].geometry().boundingBox()
    row_threshold = sample_bbox.height() * 0.8  # Dung sai bám sát hàng ngang chống dốc

    # 1. Sắp xếp toàn bộ từ Tây sang Đông (X tăng dần)
    feats.sort(key=lambda f: f.geometry().centroid().asPoint().x())

    # 2. Sweep-line: Quét và nối các tấm pin thành từng hàng vật lý
    rows = []
    for feat in feats:
        feat_y = feat.geometry().centroid().asPoint().y()
        best_row = _find_best_row(rows, feat_y, row_threshold)
        if best_row is not None:
            best_row.append(feat)
        else:
            rows.append([feat])

    # 3. Sắp xếp các hàng từ Bắc xuống Nam (Y trung bình giảm dần)
    rows.sort(
        key=lambda row: sum(f.geometry().centroid().asPoint().y() for f in row) / len(row),
        reverse=True,
    )
    return rows


def _assign_block_ids(
    rows,
    b_prefix,
    idx_str,
    idx_mod,
    global_pv_counter,
    attribute_changes,
    rows_per_string=4,
):
    # 4. Gán ID theo quy tắc `rows_per_string` hàng = 1 String
    for i, row in enumerate(rows):
        string_num = (i // rows_per_string) + 1
        string_val = f"string{string_num}"
        for feat in row:
            mod_id = f"{b_prefix}_{string_val}_{global_pv_counter:05d}"
            attribute_changes[feat.id()] = {
                idx_str: string_val,
                idx_mod: mod_id,
            }
            global_pv_counter += 1
    return global_pv_counter


def assign_module_id_sweep_line(vector_layer_name="modules", rows_per_string=4):
    project = QgsProject.instance()
    v_layer = project.mapLayersByName(vector_layer_name)

    if not v_layer:
        print(f"Lỗi: Không tìm thấy lớp {vector_layer_name}")
        return

    v_layer = v_layer[0]

    v_layer.startEditing()
    fields = v_layer.fields()
    if fields.indexOf("String_ID") == -1:
        v_layer.addAttribute(QgsField("String_ID", QVariant.String, len=15))
    if fields.indexOf("module_id") == -1:
        v_layer.addAttribute(QgsField("module_id", QVariant.String, len=30))
    v_layer.updateFields()

    idx_layer = v_layer.fields().indexOf("layer")
    idx_str = v_layer.fields().indexOf("String_ID")
    idx_mod = v_layer.fields().indexOf("module_id")

    features = list(v_layer.getFeatures())

    print("Đang dọn dẹp dữ liệu và xử lý Block...")
    blocks = _group_features_by_block(v_layer, features, idx_layer)
    sorted_block_names = sorted(blocks.keys(), key=_get_block_number)

    print("Đang áp dụng thuật toán 'Sweep-line' chống nghiêng bản đồ...")

    global_pv_counter = 1
    attribute_changes = {}
    start_time = time.time()

    for block_name in sorted_block_names:
        block_num = _get_block_number(block_name) or 1
        b_prefix = f"block{block_num}"
        rows = _build_sweep_line_rows(blocks[block_name])
        global_pv_counter = _assign_block_ids(
            rows,
            b_prefix,
            idx_str,
            idx_mod,
            global_pv_counter,
            attribute_changes,
            rows_per_string=rows_per_string,
        )
        QCoreApplication.processEvents()

    print("Đang lưu ID...")
    for fid, attrs in attribute_changes.items():
        v_layer.changeAttributeValues(fid, attrs)

    v_layer.commitChanges()
    end_time = time.time()

    total_panels = global_pv_counter - 1
    print(f"\n✅ HOÀN THÀNH TRONG {round(end_time - start_time, 2)} GIÂY!")
    print(f"✅ Đã định danh chính xác {total_panels} tấm pin, khắc phục triệt để lỗi nghiêng.")
