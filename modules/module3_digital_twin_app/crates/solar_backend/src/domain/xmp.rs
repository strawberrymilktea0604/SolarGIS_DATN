//! Bóc tách siêu dữ liệu DJI XMP, kích thước JPEG SOF marker và chuẩn hóa tên cặp ảnh UAV.

use serde_json::json;

#[derive(Debug, Clone)]
pub(crate) struct DjiXmpMeta {
    pub(crate) recorded_agl_m: f64,
    pub(crate) lrf_target_distance_m: Option<f64>,
    pub(crate) gimbal_yaw: f64,
    pub(crate) gimbal_pitch: f64,
    pub(crate) rtk_fix_flag: i16,
    pub(crate) dewarp_applied_in_camera: bool,
    pub(crate) dewarp_params: Option<serde_json::Value>,
    pub(crate) gps_lon: Option<f64>,
    pub(crate) gps_lat: Option<f64>,
}

pub(crate) fn extract_xmp_value(xml: &str, key: &str) -> Option<String> {
    let attr_pat = format!("drone-dji:{}=\"", key);
    if let Some(idx) = xml.find(&attr_pat) {
        let rest = &xml[idx + attr_pat.len()..];
        if let Some(end) = rest.find('"') {
            return Some(rest[..end].trim().to_string());
        }
    }
    let tag_open = format!("<drone-dji:{}>", key);
    let tag_close = format!("</drone-dji:{}>", key);
    if let Some(start) = xml.find(&tag_open) {
        let rest = &xml[start + tag_open.len()..];
        if let Some(end) = rest.find(&tag_close) {
            return Some(rest[..end].trim().to_string());
        }
    }
    None
}

/// Đọc kích thước (width, height) trực tiếp từ JPEG SOF marker để quy đổi chuẩn
/// `cx_opencv = W/2 + cx_dewarp`, `cy_opencv = H/2 + cy_dewarp` theo DATA_CONTRACT.md §2.2
pub(crate) fn extract_jpeg_dimensions(bytes: &[u8]) -> Option<(f64, f64)> {
    if bytes.len() < 4 || bytes[0] != 0xFF || bytes[1] != 0xD8 {
        return None;
    }
    let mut i = 2usize;
    while i + 3 < bytes.len() {
        if bytes[i] != 0xFF {
            i += 1;
            continue;
        }
        while i < bytes.len() && bytes[i] == 0xFF {
            i += 1;
        }
        if i >= bytes.len() {
            break;
        }
        let marker = bytes[i];
        i += 1;
        if marker == 0xD9 || marker == 0xDA {
            break;
        }
        if (0xD0..=0xD7).contains(&marker) || marker == 0x01 {
            continue;
        }
        if i + 1 >= bytes.len() {
            break;
        }
        let seg_len = u16::from_be_bytes([bytes[i], bytes[i + 1]]) as usize;
        if seg_len < 2 || i + seg_len > bytes.len() {
            break;
        }
        // SOF0..SOF3, SOF5..SOF7, SOF9..SOF11, SOF13..SOF15
        let is_sof = matches!(
            marker,
            0xC0..=0xC3 | 0xC5..=0xC7 | 0xC9..=0xCB | 0xCD..=0xCF
        );
        if is_sof && seg_len >= 7 {
            let h = u16::from_be_bytes([bytes[i + 3], bytes[i + 4]]) as f64;
            let w = u16::from_be_bytes([bytes[i + 5], bytes[i + 6]]) as f64;
            if w > 0.0 && h > 0.0 {
                return Some((w, h));
            }
        }
        i += seg_len;
    }
    None
}

pub(crate) fn default_rgb_dimensions_for_camera(camera_model: &str, is_thermal: bool) -> (f64, f64) {
    if is_thermal {
        return (640.0, 512.0);
    }
    match camera_model {
        "DJI_M2EA" => (8000.0, 6000.0),
        "DJI_P1" => (8192.0, 5460.0),
        _ => (4056.0, 3040.0),
    }
}

pub(crate) fn parse_dji_xmp_metadata(
    bytes: &[u8],
    default_agl: f64,
    camera_model: &str,
    is_thermal: bool,
) -> DjiXmpMeta {
    let head = &bytes[..bytes.len().min(262_144)];
    let xml_slice = if let Some(start) = head.windows(10).position(|w| w == b"<x:xmpmeta") {
        let tail = &head[start..];
        let end = tail
            .windows(12)
            .position(|w| w == b"</x:xmpmeta>")
            .map(|p| p + 12)
            .unwrap_or(tail.len());
        String::from_utf8_lossy(&tail[..end]).into_owned()
    } else if head.windows(10).any(|w| w == b"drone-dji:") {
        String::from_utf8_lossy(head).into_owned()
    } else {
        String::new()
    };

    let recorded_agl_m = extract_xmp_value(&xml_slice, "RelativeAltitude")
        .and_then(|v| v.trim_start_matches('+').parse::<f64>().ok())
        .unwrap_or(default_agl);
    let lrf_target_distance_m = extract_xmp_value(&xml_slice, "LRFTargetDistance")
        .and_then(|v| v.parse::<f64>().ok());
    let gimbal_yaw = extract_xmp_value(&xml_slice, "GimbalYawDegree")
        .and_then(|v| v.trim_start_matches('+').parse::<f64>().ok())
        .unwrap_or(-90.0);
    let gimbal_pitch = extract_xmp_value(&xml_slice, "GimbalPitchDegree")
        .and_then(|v| v.trim_start_matches('+').parse::<f64>().ok())
        .unwrap_or(-90.0);
    let rtk_fix_flag = extract_xmp_value(&xml_slice, "RtkFlag")
        .and_then(|v| v.parse::<i16>().ok())
        .unwrap_or(50);

    let dewarp_applied_in_camera = extract_xmp_value(&xml_slice, "DewarpFlag")
        .map(|v| v != "0" && !v.eq_ignore_ascii_case("false"))
        .unwrap_or(true);

    let (img_w, img_h) = extract_jpeg_dimensions(bytes)
        .unwrap_or_else(|| default_rgb_dimensions_for_camera(camera_model, is_thermal));

    let dewarp_params = extract_xmp_value(&xml_slice, "DewarpData").and_then(|raw| {
        let nums_part = raw.split(';').next_back().unwrap_or(&raw);
        let vals: Vec<f64> = nums_part
            .split(',')
            .filter_map(|s| s.trim().parse::<f64>().ok())
            .collect();
        if vals.len() >= 9 {
            // Quy đổi tâm quang học từ gốc tâm cảm biến DJI sang góc trên-trái OpenCV (DATA_CONTRACT.md §2.2)
            let cx_dewarp = vals[2];
            let cy_dewarp = vals[3];
            let cx_opencv = (img_w / 2.0) + cx_dewarp;
            let cy_opencv = (img_h / 2.0) + cy_dewarp;
            Some(json!({
                "fx": vals[0],
                "fy": vals[1],
                "cx_dewarp": cx_dewarp,
                "cy_dewarp": cy_dewarp,
                "cx_opencv": cx_opencv,
                "cy_opencv": cy_opencv,
                "image_width": img_w,
                "image_height": img_h,
                "k1": vals[4],
                "k2": vals[5],
                "p1": vals[6],
                "p2": vals[7],
                "k3": vals[8]
            }))
        } else {
            None
        }
    });

    let gps_lat = extract_xmp_value(&xml_slice, "GpsLatitude")
        .and_then(|v| v.trim_start_matches('+').parse::<f64>().ok());
    let gps_lon = extract_xmp_value(&xml_slice, "GpsLongitude")
        .and_then(|v| v.trim_start_matches('+').parse::<f64>().ok());

    DjiXmpMeta {
        recorded_agl_m,
        lrf_target_distance_m,
        gimbal_yaw,
        gimbal_pitch,
        rtk_fix_flag,
        dewarp_applied_in_camera,
        dewarp_params,
        gps_lon,
        gps_lat,
    }
}

#[derive(Debug)]
pub(crate) struct ProcessedUploadFile {
    pub(crate) stem: String,
    pub(crate) is_thermal: bool,
    pub(crate) saved_path: String,
    pub(crate) meta: DjiXmpMeta,
}

pub(crate) fn normalize_dji_pair_key(prefix: &str) -> String {
    // Ảnh DJI M30T/H20T thường lệch 1 giây giữa cảm biến Nhiệt & RGB:
    // VD: DJI_20260411093548_0689_T.JPG và DJI_20260411093549_0689_W.JPG.
    // Ghép theo ngày (YYYYMMDD) + số thứ tự chụp (0689) để không bị tách thành 2 cặp đơn lẻ.
    let parts: Vec<&str> = prefix.split('_').collect();
    if parts.len() == 3
        && parts[0] == "DJI"
        && parts[1].len() == 14
        && parts[1].bytes().all(|b| b.is_ascii_digit())
        && !parts[2].is_empty()
        && parts[2].bytes().all(|b| b.is_ascii_digit())
    {
        return format!("DJI_{}_{}", &parts[1][..8], parts[2]);
    }
    prefix.to_string()
}

pub(crate) fn classify_uav_filename(filename: &str) -> (String, bool) {
    let base = std::path::Path::new(filename)
        .file_name()
        .and_then(std::ffi::OsStr::to_str)
        .unwrap_or(filename);
    let stem = std::path::Path::new(base)
        .file_stem()
        .and_then(std::ffi::OsStr::to_str)
        .unwrap_or(base);
    let upper = stem.to_uppercase();
    if let Some(prefix) = upper.strip_suffix("_T").or_else(|| upper.strip_suffix("_IR")) {
        (normalize_dji_pair_key(prefix), true)
    } else if let Some(prefix) = upper.strip_suffix("_W").or_else(|| upper.strip_suffix("_V")) {
        (normalize_dji_pair_key(prefix), false)
    } else {
        (upper, false)
    }
}


pub(crate) fn sanitize_upload_filename(raw_fname: &str) -> String {
    std::path::Path::new(raw_fname)
        .file_name()
        .and_then(std::ffi::OsStr::to_str)
        .unwrap_or("frame.jpg")
        .chars()
        .map(|c| {
            if c.is_ascii_alphanumeric() || matches!(c, '.' | '_' | '-') {
                c
            } else {
                '_'
            }
        })
        .collect()
}

pub(crate) fn parse_bool_flag(text: &str) -> bool {
    let t = text.trim();
    !(t.eq_ignore_ascii_case("false") || t == "0")
}

pub(crate) fn is_valid_jpeg_magic(head: &[u8]) -> bool {
    head.len() >= 3 && head[0] == 0xFF && head[1] == 0xD8 && head[2] == 0xFF
}
