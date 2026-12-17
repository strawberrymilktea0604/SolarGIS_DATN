//! API Client HTTP (gloo-net) giao tiếp trực tiếp với Rust Axum Backend

use gloo_net::http::{Request, RequestBuilder};
use serde::Deserialize;
use solar_shared::{CampaignFaultStatesResponse, QcReviewRequest};
use uuid::Uuid;

const API_KEY_STORAGE_KEY: &str = "solargis_api_key";

pub fn get_stored_api_key() -> Option<String> {
    let storage = web_sys::window()?.session_storage().ok()??;
    let val = storage.get_item(API_KEY_STORAGE_KEY).ok()??;
    let trimmed = val.trim().to_string();
    if trimmed.is_empty() {
        None
    } else {
        Some(trimmed)
    }
}

pub fn set_stored_api_key(key: &str) {
    if let Some(Ok(Some(storage))) = web_sys::window().map(|w| w.session_storage()) {
        let trimmed = key.trim();
        if trimmed.is_empty() {
            let _ = storage.remove_item(API_KEY_STORAGE_KEY);
        } else {
            let _ = storage.set_item(API_KEY_STORAGE_KEY, trimmed);
        }
    }
}

fn with_api_key(req: RequestBuilder) -> RequestBuilder {
    if let Some(key) = get_stored_api_key() {
        req.header("X-API-Key", &key)
    } else {
        req
    }
}

fn format_mutating_http_error(action: &str, status: u16) -> String {
    if status == 401 {
        format!(
            "{} bị từ chối (HTTP 401): Chế độ Demo Read-Only — vui lòng bấm nút 'API Key' trên thanh trên cùng để mở khóa quyền ghi.",
            action
        )
    } else {
        format!("{} thất bại (HTTP {})", action, status)
    }
}

use crate::state::{
    BinaryExportResult, BlockSummary, CampaignSummary, CreateCampaignPayload,
    CreateCampaignResponse, HealthResponse, MockRunResponse, ModuleDetailResponse,
    ModuleSearchItem, PlantApiItem, QcPatchResponse, QcQueueResponse, UploadCampaignResponse,
};

#[derive(Deserialize)]
struct PlantsListWrap {
    plants: Vec<PlantApiItem>,
}

#[derive(Deserialize)]
struct CampaignsListWrap {
    campaigns: Vec<CampaignSummary>,
}

#[derive(Deserialize)]
struct BlocksListWrap {
    blocks: Vec<BlockSummary>,
}

#[derive(Deserialize)]
struct ModuleSearchWrap {
    items: Vec<ModuleSearchItem>,
}

#[derive(Deserialize)]
pub struct SampleFaultsWrap {
    pub faults: Vec<serde_json::Value>,
}

pub async fn fetch_health() -> Result<HealthResponse, String> {
    let resp = Request::get("/api/health")
        .send()
        .await
        .map_err(|e| format!("Không thể kết nối Backend: {}", e))?;
    if !resp.ok() {
        return Err(format!("HTTP {}", resp.status()));
    }
    resp.json::<HealthResponse>()
        .await
        .map_err(|e| format!("Lỗi giải mã JSON health: {}", e))
}

pub async fn fetch_plants() -> Result<Vec<PlantApiItem>, String> {
    let resp = Request::get("/api/plants")
        .send()
        .await
        .map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("HTTP {}", resp.status()));
    }
    let parsed = resp
        .json::<PlantsListWrap>()
        .await
        .map_err(|e| e.to_string())?;
    Ok(parsed.plants)
}

pub async fn fetch_campaigns(plant_code: &str) -> Result<Vec<CampaignSummary>, String> {
    let url = format!("/api/plants/{}/campaigns", plant_code);
    let resp = Request::get(&url).send().await.map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("HTTP {}", resp.status()));
    }
    let parsed = resp
        .json::<CampaignsListWrap>()
        .await
        .map_err(|e| e.to_string())?;
    Ok(parsed.campaigns)
}

pub async fn create_campaign(payload: &CreateCampaignPayload) -> Result<CreateCampaignResponse, String> {
    let resp = with_api_key(Request::post("/api/campaigns"))
        .json(payload)
        .map_err(|e| e.to_string())?
        .send()
        .await
        .map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format_mutating_http_error("Tạo đợt bay", resp.status()));
    }
    resp.json::<CreateCampaignResponse>()
        .await
        .map_err(|e| e.to_string())
}

pub async fn fetch_campaign_fault_states(
    campaign_id: Uuid,
) -> Result<CampaignFaultStatesResponse, String> {
    let url = format!("/api/campaigns/{}/fault_states", campaign_id);
    let resp = Request::get(&url).send().await.map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("HTTP {}", resp.status()));
    }
    resp.json::<CampaignFaultStatesResponse>()
        .await
        .map_err(|e| e.to_string())
}

pub async fn fetch_sample_faults(plant_code: &str) -> Result<Vec<serde_json::Value>, String> {
    let url = format!("/api/plants/{}/sample_fault_mvt_ids", plant_code);
    let resp = Request::get(&url).send().await.map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("HTTP {}", resp.status()));
    }
    let parsed = resp
        .json::<SampleFaultsWrap>()
        .await
        .map_err(|e| e.to_string())?;
    Ok(parsed.faults)
}

pub async fn fetch_blocks_summary(plant_code: &str) -> Result<Vec<BlockSummary>, String> {
    let url = format!("/api/plants/{}/blocks_summary", plant_code);
    let resp = Request::get(&url).send().await.map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("HTTP {}", resp.status()));
    }
    let parsed = resp
        .json::<BlocksListWrap>()
        .await
        .map_err(|e| e.to_string())?;
    Ok(parsed.blocks)
}

pub async fn search_modules(plant_code: &str, query: &str) -> Result<Vec<ModuleSearchItem>, String> {
    let url = format!(
        "/api/modules/search?plant_key={}&q={}",
        js_sys::encode_uri_component(plant_code),
        js_sys::encode_uri_component(query)
    );
    let resp = Request::get(&url).send().await.map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("HTTP {}", resp.status()));
    }
    let parsed = resp
        .json::<ModuleSearchWrap>()
        .await
        .map_err(|e| e.to_string())?;
    Ok(parsed.items)
}

pub async fn fetch_module_detail(
    module_id: &str,
    campaign_id: Option<Uuid>,
) -> Result<ModuleDetailResponse, String> {
    let url = match campaign_id {
        Some(cid) => format!("/api/modules/{}/detail?campaign_id={}", module_id, cid),
        None => format!("/api/modules/{}/detail", module_id),
    };
    let resp = Request::get(&url).send().await.map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("Không tìm thấy hồ sơ module (HTTP {})", resp.status()));
    }
    resp.json::<ModuleDetailResponse>()
        .await
        .map_err(|e| e.to_string())
}

pub async fn patch_qc_review(
    log_id: Uuid,
    payload: &QcReviewRequest,
) -> Result<QcPatchResponse, String> {
    let url = format!("/api/inspections/{}/qc", log_id);
    let resp = with_api_key(Request::patch(&url))
        .json(payload)
        .map_err(|e| e.to_string())?
        .send()
        .await
        .map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format_mutating_http_error("Cập nhật QC", resp.status()));
    }
    resp.json::<QcPatchResponse>()
        .await
        .map_err(|e| e.to_string())
}

pub async fn trigger_mock_run(
    plant_code: &str,
    campaign_name: &str,
    irradiance_wm2: f64,
    pair_count: usize,
) -> Result<MockRunResponse, String> {
    let body = serde_json::json!({
        "plant_code": plant_code,
        "campaign_name": campaign_name,
        "irradiance_wm2": irradiance_wm2,
        "pair_count": pair_count,
    });
    let resp = with_api_key(Request::post("/api/campaigns/mock_run_10pairs"))
        .json(&body)
        .map_err(|e| e.to_string())?
        .send()
        .await
        .map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format_mutating_http_error("Đẩy Job Redis", resp.status()));
    }
    resp.json::<MockRunResponse>()
        .await
        .map_err(|e| e.to_string())
}

fn extract_filename_from_disposition(header_val: Option<String>, fallback: &str) -> String {
    if let Some(raw) = header_val {
        if let Some(idx) = raw.find("filename=") {
            let trimmed = raw[idx + 9..]
                .trim()
                .trim_matches('"')
                .trim_matches('\'');
            if !trimmed.is_empty() {
                return trimmed.to_string();
            }
        }
    }
    fallback.to_string()
}

async fn send_binary_export_request(
    req: gloo_net::http::Request,
    fallback_filename: &str,
    label: &str,
) -> Result<BinaryExportResult, String> {
    let resp = req.send().await.map_err(|e| e.to_string())?;
    if !resp.ok() {
        let status = resp.status();
        let detail = resp
            .json::<serde_json::Value>()
            .await
            .ok()
            .and_then(|v| v.get("error").and_then(|e| e.as_str()).map(str::to_string))
            .unwrap_or_else(|| format!("HTTP {}", status));
        return Err(format!("Xuất {} thất bại: {}", label, detail));
    }

    let filename = extract_filename_from_disposition(
        resp.headers().get("content-disposition"),
        fallback_filename,
    );
    let compile_ms = resp
        .headers()
        .get("x-report-compile-ms")
        .and_then(|v| v.parse::<f64>().ok());
    let bytes = resp.binary().await.map_err(|e| e.to_string())?;
    Ok(BinaryExportResult {
        bytes,
        filename,
        compile_ms,
    })
}

pub async fn export_campaign_report_pdf(campaign_id: Uuid) -> Result<BinaryExportResult, String> {
    let url = format!("/api/campaigns/{}/report.pdf", campaign_id);
    let req = Request::post(&url).build().map_err(|e| e.to_string())?;
    let fallback = format!("IEC_62446_3_{}.pdf", &campaign_id.to_string()[..8]);
    send_binary_export_request(req, &fallback, "PDF IEC").await
}

pub async fn export_campaign_report_csv(campaign_id: Uuid) -> Result<BinaryExportResult, String> {
    let url = format!("/api/campaigns/{}/report.csv", campaign_id);
    let req = Request::get(&url).build().map_err(|e| e.to_string())?;
    let fallback = format!("IEC_62446_3_{}.csv", &campaign_id.to_string()[..8]);
    send_binary_export_request(req, &fallback, "CSV O&M").await
}

pub async fn fetch_qc_queue(campaign_id: Uuid) -> Result<QcQueueResponse, String> {
    let url = format!("/api/campaigns/{}/qc_queue", campaign_id);
    let resp = Request::get(&url).send().await.map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("Không nạp được hàng đợi QC (HTTP {})", resp.status()));
    }
    resp.json::<QcQueueResponse>()
        .await
        .map_err(|e| e.to_string())
}

#[derive(Deserialize)]
struct DeleteEmptyWrap {
    deleted_count: u64,
}

pub async fn delete_empty_campaigns(plant_code: &str) -> Result<u64, String> {
    let url = format!("/api/plants/{}/campaigns/empty", plant_code);
    let resp = with_api_key(Request::delete(&url))
        .send()
        .await
        .map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format_mutating_http_error("Dọn đợt bay trống", resp.status()));
    }
    let parsed = resp
        .json::<DeleteEmptyWrap>()
        .await
        .map_err(|e| e.to_string())?;
    Ok(parsed.deleted_count)
}

pub async fn upload_campaign_images_batch(
    campaign_id: Uuid,
    strip_id: &str,
    dispatch_redis: bool,
    is_final_strip: bool,
    files: &[web_sys::File],
) -> Result<UploadCampaignResponse, String> {
    let form = web_sys::FormData::new().map_err(|e| format!("FormData error: {:?}", e))?;
    if !strip_id.trim().is_empty() {
        let _ = form.append_with_str("strip_id", strip_id.trim());
    }
    let _ = form.append_with_str(
        "dispatch_redis",
        if dispatch_redis { "true" } else { "false" },
    );
    let _ = form.append_with_str(
        "is_final_strip",
        if is_final_strip { "true" } else { "false" },
    );

    for file in files {
        let _ = form.append_with_blob_and_filename("files", file, &file.name());
    }

    let url = format!("/api/campaigns/{}/upload", campaign_id);
    let resp = with_api_key(Request::post(&url))
        .body(form)
        .map_err(|e| e.to_string())?
        .send()
        .await
        .map_err(|e| format!("Upload lỗi: {}", e))?;
    if !resp.ok() {
        let status = resp.status();
        if status == 401 {
            return Err(format_mutating_http_error("Upload ảnh", status));
        }
        let detail = resp
            .json::<serde_json::Value>()
            .await
            .ok()
            .and_then(|v| v.get("error").and_then(|e| e.as_str()).map(str::to_string))
            .unwrap_or_else(|| format!("HTTP {}", status));
        return Err(format!("Upload ảnh thất bại: {}", detail));
    }
    resp.json::<UploadCampaignResponse>()
        .await
        .map_err(|e| e.to_string())
}
