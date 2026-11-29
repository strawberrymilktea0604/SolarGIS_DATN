"""
Module 2 - Preprocessing (Đầu việc 1.4):
Khử méo ống kính (Lens Undistortion) chuẩn theo DATA_CONTRACT.md (V6.1) & Đầu việc 1.4:
- Kiểm tra cờ XMP `drone-dji:DewarpFlag`: nếu == 1 -> dewarp_applied_in_camera=True (giữ nguyên).
- Nếu == 0: đọc `drone-dji:DewarpData` (hoặc nguồn dự phòng từ file hiệu chuẩn `SonarPanel.xml`).
- Quy đổi gốc tâm quang học từ tâm cảm biến DJI (W/2, H/2) sang góc trên trái OpenCV:
    cx_opencv = (W / 2.0) + cx_dewarp
    cy_opencv = (H / 2.0) + cy_dewarp
- Hỗ trợ co tỉ lệ ma trận nội tại K cho ảnh đã resize (1024x768 / 1024x767).
- Bắt buộc truyền `P=K` vào `cv2.undistortPoints(pts_px, K, distCoeffs, R=None, P=K)`
  để giữ tọa độ ở miền pixel trước khi chuẩn hóa về [0, 1].
"""

from typing import Dict, Optional, Tuple
import xml.etree.ElementTree as ET
import cv2
import numpy as np


def parse_dewarp_data(
    dewarp_str: str,
    orig_w: int,
    orig_h: int,
) -> Dict[str, float]:
    """
    Phân tích chuỗi XMP `drone-dji:DewarpData` sang dictionary chuẩn DATA_CONTRACT.md:
      {fx, fy, cx_opencv, cy_opencv, k1, k2, p1, p2, k3}
    Chuỗi mẫu: "2020-03-13;2965.4,2965.4,-12.3,8.5,-0.0123,0.0045,0.0001,-0.0002,0.0"
    """
    params_part = dewarp_str.split(";")[1] if ";" in dewarp_str else dewarp_str
    vals = [float(x) for x in params_part.strip().split(",")[:9]]
    if len(vals) < 9:
        raise ValueError(f"Chuỗi DewarpData không đủ 9 tham số: {dewarp_str}")

    fx, fy, cx_dji, cy_dji, k1, k2, p1, p2, k3 = vals
    return {
        "fx": fx,
        "fy": fy,
        "cx_opencv": (orig_w / 2.0) + cx_dji,
        "cy_opencv": (orig_h / 2.0) + cy_dji,
        "k1": k1,
        "k2": k2,
        "p1": p1,
        "p2": p2,
        "k3": k3,
    }


def parse_calibration_xml(
    xml_path: str,
    orig_w: Optional[int] = None,
    orig_h: Optional[int] = None,
) -> Dict[str, float]:
    """
    Nguồn dự phòng: Đọc thông số hiệu chuẩn ống kính từ file XML (ví dụ SonarPanel.xml
    xuất từ Agisoft Metashape / DJI Terra) khi ảnh gốc không có chuỗi DewarpData trong XMP.
    """
    tree = ET.parse(xml_path)
    root = tree.getroot()

    # Tìm thẻ <calibration> (hỗ trợ cả file XML có root <calibration> hoặc lồng trong <sensor>)
    calib = root if root.tag.lower().endswith("calibration") else root.find(".//calibration")
    if calib is None:
        calib = root

    def _get_float(tag_names, default=0.0) -> float:
        for name in tag_names:
            el = calib.find(name)
            if el is not None and el.text is not None:
                return float(el.text.strip())
        return float(default)

    w = orig_w if orig_w is not None else int(_get_float(["width", "ImageWidth"], 4056))
    h = orig_h if orig_h is not None else int(_get_float(["height", "ImageHeight"], 3040))

    f = _get_float(["f", "fx"], 2912.0)
    fx = _get_float(["fx"], f)
    fy = _get_float(["fy"], f)
    cx_dji = _get_float(["cx"], 0.0)
    cy_dji = _get_float(["cy"], 0.0)
    k1 = _get_float(["k1"], 0.0)
    k2 = _get_float(["k2"], 0.0)
    p1 = _get_float(["p1"], 0.0)
    p2 = _get_float(["p2"], 0.0)
    k3 = _get_float(["k3"], 0.0)

    return {
        "fx": fx,
        "fy": fy,
        "cx_opencv": (w / 2.0) + cx_dji,
        "cy_opencv": (h / 2.0) + cy_dji,
        "k1": k1,
        "k2": k2,
        "p1": p1,
        "p2": p2,
        "k3": k3,
    }


def build_camera_matrices_from_params(
    dewarp_params: Dict[str, float],
    orig_w: int,
    orig_h: int,
    curr_w: Optional[int] = None,
    curr_h: Optional[int] = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Tạo ma trận nội tại K (3x3) và vector hệ số méo distCoeffs (5,) từ `dewarp_params`
    chuẩn DATA_CONTRACT.md, tự động co tỉ lệ nếu ảnh đã resize về (curr_w, curr_h).
    """
    cw = curr_w if curr_w is not None else orig_w
    ch = curr_h if curr_h is not None else orig_h
    sx = cw / float(orig_w)
    sy = ch / float(orig_h)

    K_scaled = np.array(
        [
            [dewarp_params["fx"] * sx, 0.0, dewarp_params["cx_opencv"] * sx],
            [0.0, dewarp_params["fy"] * sy, dewarp_params["cy_opencv"] * sy],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    # Các hệ số méo k1, k2, p1, p2, k3 không có đơn vị nên bất biến theo độ phân giải
    dist_coeffs = np.array(
        [
            dewarp_params["k1"],
            dewarp_params["k2"],
            dewarp_params["p1"],
            dewarp_params["p2"],
            dewarp_params["k3"],
        ],
        dtype=np.float64,
    )
    return K_scaled, dist_coeffs


def scale_dewarp_matrix_to_resized_image(
    dewarp_str: str,
    orig_w: int,
    orig_h: int,
    curr_w: int,
    curr_h: int,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Quy đổi tham số DewarpData từ kích thước ảnh gốc (4056x3040 hoặc 8000x6000)
    sang kích thước ảnh đã thu nhỏ trong Datasethaslabel (1024x768 hoặc 1024x767)
    mà KHÔNG làm sai lệch tâm quang học hay hệ số méo.
    """
    params = parse_dewarp_data(dewarp_str, orig_w, orig_h)
    return build_camera_matrices_from_params(params, orig_w, orig_h, curr_w, curr_h)


def undistort_obb_normalized_points(
    pts_norm: np.ndarray,
    curr_w: int,
    curr_h: int,
    K_scaled: np.ndarray,
    dist_coeffs: np.ndarray,
) -> np.ndarray:
    """
    Khử méo tọa độ các đỉnh nhãn YOLO-OBB đang ở miền chuẩn hóa [0, 1].
    Bắt buộc truyền P=K_scaled vào cv2.undistortPoints để giữ miền tọa độ pixel
    trước khi chuẩn hóa lại về [0, 1].

    Args:
        pts_norm: Mảng shape (N, 2) hoặc (N, 4, 2) chứa tọa độ (x_norm, y_norm) trong [0, 1].
        curr_w, curr_h: Kích thước ảnh hiện tại (ví dụ 1024, 767).
        K_scaled: Ma trận nội tại 3x3 đã co tỉ lệ về (curr_w, curr_h).
        dist_coeffs: Vector 5 hệ số méo [k1, k2, p1, p2, k3].

    Returns:
        Mảng cùng shape với pts_norm chứa tọa độ chuẩn hóa [0, 1] sau khử méo.
    """
    orig_shape = pts_norm.shape
    pts_flat = pts_norm.reshape(-1, 2).astype(np.float64)
    scale_wh = np.array([float(curr_w), float(curr_h)], dtype=np.float64)

    pts_px = pts_flat * scale_wh
    pts_undist_px = cv2.undistortPoints(
        pts_px.reshape(-1, 1, 2),
        cameraMatrix=K_scaled,
        distCoeffs=dist_coeffs,
        R=None,
        P=K_scaled,
    ).reshape(-1, 2)

    pts_undist_norm = np.clip(pts_undist_px / scale_wh, 0.0, 1.0)
    return pts_undist_norm.reshape(orig_shape)


def undistort_image_if_needed(
    img: np.ndarray,
    dewarp_flag: int,
    dewarp_str: Optional[str],
    orig_w: int,
    orig_h: int,
    fallback_xml_path: Optional[str] = None,
) -> Tuple[np.ndarray, bool, Optional[np.ndarray], Optional[np.ndarray]]:
    """
    Kiểm tra cờ DewarpFlag:
    - Nếu dewarp_flag == 1: trả về (img, dewarp_applied_in_camera=True, None, None).
    - Nếu dewarp_flag == 0: dùng DewarpData (hoặc fallback_xml_path) để chạy cv2.undistort
      với K_scaled và trả về (img_undist, False, K_scaled, dist_coeffs).
    """
    if dewarp_flag == 1:
        return img, True, None, None

    curr_h, curr_w = img.shape[:2]
    if dewarp_str:
        K_scaled, dist_coeffs = scale_dewarp_matrix_to_resized_image(
            dewarp_str, orig_w, orig_h, curr_w, curr_h
        )
    elif fallback_xml_path:
        params = parse_calibration_xml(fallback_xml_path, orig_w=orig_w, orig_h=orig_h)
        K_scaled, dist_coeffs = build_camera_matrices_from_params(
            params, orig_w, orig_h, curr_w, curr_h
        )
    else:
        return img, True, None, None

    img_undist = cv2.undistort(img, K_scaled, dist_coeffs, None, K_scaled)
    return img_undist, False, K_scaled, dist_coeffs
