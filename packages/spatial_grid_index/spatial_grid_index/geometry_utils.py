"""Shared geometry, ONNX OBB, Rotational NMS, and HTTP helper utilities for SolarGIS."""

from __future__ import annotations

import http.client
import json
import math
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from shapely.geometry import Polygon
from shapely.strtree import STRtree


def poly_to_aabb(poly: np.ndarray) -> Tuple[float, float, float, float]:
    xs, ys = poly[:, 0], poly[:, 1]
    return float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())


def polygon_skew_iou(poly1: np.ndarray, poly2: np.ndarray) -> float:
    p1 = cv2.convexHull(poly1.astype(np.float32))
    p2 = cv2.convexHull(poly2.astype(np.float32))
    a1 = float(cv2.contourArea(p1))
    a2 = float(cv2.contourArea(p2))
    if a1 <= 1e-6 or a2 <= 1e-6:
        return 0.0
    inter, _ = cv2.intersectConvexConvex(p1, p2)
    union = a1 + a2 - float(inter)
    return float(inter) / union if union > 1e-6 else 0.0


def letterbox_bgr(
    img_bgr: np.ndarray,
    new_shape: int = 1024,
    color: Tuple[int, int, int] = (114, 114, 114),
) -> Tuple[np.ndarray, float, Tuple[float, float]]:
    """Resize giữ tỷ lệ và pad về kích thước vuông (new_shape, new_shape) giống Ultralytics."""
    h, w = img_bgr.shape[:2]
    if h == new_shape and w == new_shape:
        return img_bgr, 1.0, (0.0, 0.0)

    r = min(new_shape / h, new_shape / w)
    new_unpad = (int(round(w * r)), int(round(h * r)))
    dw = (new_shape - new_unpad[0]) / 2.0
    dh = (new_shape - new_unpad[1]) / 2.0

    if (w, h) != new_unpad:
        img_bgr = cv2.resize(img_bgr, new_unpad, interpolation=cv2.INTER_LINEAR)

    top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
    left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
    padded = cv2.copyMakeBorder(img_bgr, top, bottom, left, right, cv2.BORDER_CONSTANT, value=color)
    return padded, r, (dw, dh)


def xywhr_to_xyxyxyxy(xywhr: np.ndarray, dtype: Any = np.float32) -> np.ndarray:
    """Chuyển (N, 5) [cx, cy, w, h, angle_rad] -> (N, 4, 2) tọa độ 4 đỉnh theo công thức quay Ultralytics."""
    if len(xywhr) == 0:
        return np.zeros((0, 4, 2), dtype=dtype)

    cx = xywhr[:, 0:1]
    cy = xywhr[:, 1:2]
    w = xywhr[:, 2:3] * 0.5
    h = xywhr[:, 3:4] * 0.5
    angle = xywhr[:, 4:5]

    cos_a = np.cos(angle)
    sin_a = np.sin(angle)

    vec1_x = w * cos_a
    vec1_y = w * sin_a
    vec2_x = -h * sin_a
    vec2_y = h * cos_a

    p1 = np.concatenate([cx + vec1_x + vec2_x, cy + vec1_y + vec2_y], axis=1)
    p2 = np.concatenate([cx + vec1_x - vec2_x, cy + vec1_y - vec2_y], axis=1)
    p3 = np.concatenate([cx - vec1_x - vec2_x, cy - vec1_y - vec2_y], axis=1)
    p4 = np.concatenate([cx - vec1_x + vec2_x, cy - vec1_y + vec2_y], axis=1)
    return np.stack([p1, p2, p3, p4], axis=1).astype(dtype)


def _suppress_intersecting_neighbors(
    idx: int,
    p_i: Polygon,
    a_i: float,
    polys: List[Polygon],
    areas: np.ndarray,
    tree: STRtree,
    suppressed: np.ndarray,
    iou_thres: float,
    ios_thres: float,
) -> None:
    for nbr in tree.query(p_i, predicate="intersects"):
        nbr = int(nbr)
        if suppressed[nbr] or nbr == idx:
            continue
        inter = p_i.intersection(polys[nbr]).area
        if inter <= 0.0:
            continue
        union = a_i + areas[nbr] - inter
        iou = inter / max(union, 1e-9)
        ios = inter / max(min(a_i, areas[nbr]), 1e-9)
        if iou >= iou_thres or ios >= ios_thres:
            suppressed[nbr] = True


def rotational_nms_polygons(
    polys: List[Polygon],
    scores: List[float],
    iou_thres: float = 0.45,
    ios_thres: float = 0.50,
    area_weight: bool = True,
) -> List[int]:
    """Global Rotational NMS dùng STRtree (O(M log M)) kết hợp IoU và IoS khử mảnh cắt mép."""
    if not polys:
        return []

    areas = np.array([p.area for p in polys], dtype=np.float64)
    if area_weight:
        median_area = float(np.median(areas))
        rank_scores = np.array(scores, dtype=np.float64) * np.minimum(1.0, areas / max(median_area, 1e-6))
    else:
        rank_scores = np.array(scores, dtype=np.float64)

    order = np.argsort(rank_scores)[::-1]
    tree = STRtree(polys)
    suppressed = np.zeros(len(polys), dtype=bool)
    keep: List[int] = []

    for idx in order:
        if suppressed[idx]:
            continue
        keep.append(int(idx))
        _suppress_intersecting_neighbors(
            idx=int(idx),
            p_i=polys[idx],
            a_i=float(areas[idx]),
            polys=polys,
            areas=areas,
            tree=tree,
            suppressed=suppressed,
            iou_thres=iou_thres,
            ios_thres=ios_thres,
        )
    return keep


def http_json_request(
    base_url: str,
    method: str,
    path: str,
    body: Optional[Dict[str, Any]] = None,
    timeout: int = 60,
) -> Tuple[int, Dict[str, Any]]:
    parsed = urllib.parse.urlparse(base_url)
    conn = http.client.HTTPConnection(parsed.hostname, parsed.port or 80, timeout=timeout)
    headers: Dict[str, str] = {}
    payload = None
    if body is not None:
        payload = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    conn.request(method, path, body=payload, headers=headers)
    resp = conn.getresponse()
    raw = resp.read().decode("utf-8", errors="replace")
    conn.close()
    try:
        return resp.status, json.loads(raw)
    except json.JSONDecodeError:
        return resp.status, {"raw": raw}


def is_box_on_valid_pixels(rgb: np.ndarray, pts_px: np.ndarray) -> bool:
    """Đảm bảo hộp GT không nằm trên vùng đen NoData (kiểm tra cả tâm hộp lẫn phần diện tích bên trong)."""
    h, w = rgb.shape[:2]
    xs = np.clip(pts_px[:, 0], 0.0, float(w - 1))
    ys = np.clip(pts_px[:, 1], 0.0, float(h - 1))

    cx = int(round(float(xs.mean())))
    cy = int(round(float(ys.mean())))
    c_patch = rgb[max(0, cy - 1) : min(h, cy + 2), max(0, cx - 1) : min(w, cx + 2)]
    if c_patch.size == 0 or float(c_patch.astype(np.int32).sum(axis=2).max()) <= 30.0:
        return False

    x0 = max(0, int(np.floor(xs.min())))
    x1 = min(w, int(np.ceil(xs.max())) + 1)
    y0 = max(0, int(np.floor(ys.min())))
    y1 = min(h, int(np.ceil(ys.max())) + 1)
    if (x1 - x0) < 6 or (y1 - y0) < 6:
        return False

    sub_mask = np.zeros((y1 - y0, x1 - x0), dtype=np.uint8)
    local_pts = np.column_stack([xs - x0, ys - y0]).round().astype(np.int32)
    cv2.fillPoly(sub_mask, [local_pts], 1)
    pix = rgb[y0:y1, x0:x1][sub_mask == 1]
    if len(pix) < 16:
        return False

    black_ratio = float((pix.astype(np.int32).sum(axis=1) <= 25).mean())
    if black_ratio > 0.20 or float(pix.mean()) < 15.0:
        return False
    return True


def compute_utm_footprint_corners(
    x_utm: float,
    y_utm: float,
    agl_m: float,
    yaw_deg: float,
    sensor_w_mm: float,
    sensor_h_mm: float,
    focal_mm: float,
) -> Tuple[np.ndarray, float, float]:
    """Tính 4 đỉnh vùng phủ mặt đất UTM (EPSG:32649) theo độ cao AGL, góc GimbalYawDegree và thông số cảm biến."""
    ground_w_m = agl_m * (sensor_w_mm / focal_mm)
    ground_h_m = agl_m * (sensor_h_mm / focal_mm)
    hw, hh = ground_w_m / 2.0, ground_h_m / 2.0
    local_corners = np.array(
        [[-hw, hh], [hw, hh], [hw, -hh], [-hw, -hh]], dtype=np.float64
    )
    theta_rad = math.radians(-yaw_deg)
    cos_t, sin_t = math.cos(theta_rad), math.sin(theta_rad)
    rot_mat = np.array([[cos_t, -sin_t], [sin_t, cos_t]], dtype=np.float64)
    utm_corners = (local_corners @ rot_mat.T) + np.array([x_utm, y_utm], dtype=np.float64)
    return utm_corners, ground_w_m, ground_h_m
