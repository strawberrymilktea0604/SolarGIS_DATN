//! Hằng số cấu hình runtime, nạp `.env` và giải quyết đường dẫn dữ liệu.

/// Bộ đệm Vector Tiles trong RAM (giới hạn 2.048 tiles ~ 35 MB RAM) giúp chịu tải > 500 req/s với độ trễ < 2 ms
pub(crate) const MAX_TILE_CACHE_ENTRIES: usize = 2048;
/// Chỉ giữ tối đa 256 KB đầu mỗi ảnh trong RAM để bóc tách DJI XMP & JPEG SOF marker (tránh OOM khi upload batch lớn)
pub(crate) const MAX_XMP_HEAD_BYTES: usize = 262_144;
/// Giới hạn kích thước mỗi tệp ảnh tải lên (64 MB)
pub(crate) const MAX_UPLOAD_FILE_BYTES: usize = 64 * 1024 * 1024;

/// Tên kênh Redis cố định theo DATA_CONTRACT.md (Mục 4.1)
pub(crate) const QUEUE_STRIP_JOBS: &str = "queue:solargis:strip_inspection_jobs";
pub(crate) const PUBSUB_CAMPAIGN_EVENTS: &str = "pubsub:solargis:campaign_events";
pub(crate) const PUBSUB_ORTHO_EVENTS: &str = "pubsub:solargis:ortho_events";
pub(crate) const REDIS_QC_DIAG_KEY_PREFIX: &str = "solargis:qc_diag:";
pub(crate) const REDIS_QC_DIAG_TTL_SECS: u64 = 30 * 24 * 3600;

/// Tự động nạp các biến môi trường từ file `.env` (ở thư mục hiện tại hoặc thư mục gốc repo)
pub(crate) fn load_dotenv_file() {
    for candidate in &[".env", "../../.env", "../../../.env"] {
        if let Ok(content) = std::fs::read_to_string(candidate) {
            for line in content.lines() {
                let trimmed = line.trim();
                if trimmed.is_empty() || trimmed.starts_with('#') {
                    continue;
                }
                if let Some((k, v)) = trimmed.split_once('=') {
                    let key = k.trim();
                    let val = v.trim().trim_matches('"').trim_matches('\'');
                    if std::env::var_os(key).is_none() {
                        std::env::set_var(key, val);
                    }
                }
            }
            break;
        }
    }
}


pub(crate) fn resolve_crops_dir() -> std::path::PathBuf {
    let raw = std::env::var("SOLARGIS_CROPS_DIR").unwrap_or_else(|_| {
        for candidate in &["../../data/crops", "/app/data/crops", "data/crops"] {
            if std::path::Path::new(candidate).exists() {
                return (*candidate).to_string();
            }
        }
        "../../data/crops".to_string()
    });
    std::path::PathBuf::from(raw)
}

pub(crate) fn resolve_templates_dir() -> std::path::PathBuf {
    let raw = std::env::var("TEMPLATES_DIR").unwrap_or_else(|_| {
        for candidate in &[
            "templates",
            "/app/templates",
            "modules/module3_digital_twin_app/templates",
        ] {
            if std::path::Path::new(candidate).exists() {
                return (*candidate).to_string();
            }
        }
        "templates".to_string()
    });
    std::path::PathBuf::from(raw)
}
