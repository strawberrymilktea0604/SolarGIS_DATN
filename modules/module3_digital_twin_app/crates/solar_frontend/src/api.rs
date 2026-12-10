//! API Client HTTP (gloo-net) giao tiếp trực tiếp với Rust Axum Backend

use gloo_net::http::Request;
use serde::Deserialize;
use solar_shared::{CampaignFaultStatesResponse, QcReviewRequest};
use uuid::Uuid;

use crate::state::{
    BlockSummary, CampaignSummary, CreateCampaignPayload, CreateCampaignResponse, HealthResponse,
    MockRunResponse, ModuleDetailResponse, ModuleSearchItem, PlantApiItem, QcPatchResponse,
    UploadCampaignResponse,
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
    let resp = Request::post("/api/campaigns")
        .json(payload)
        .map_err(|e| e.to_string())?
        .send()
        .await
        .map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("Tạo đợt bay thất bại (HTTP {})", resp.status()));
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
    let resp = Request::patch(&url)
        .json(payload)
        .map_err(|e| e.to_string())?
        .send()
        .await
        .map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("Cập nhật QC thất bại (HTTP {})", resp.status()));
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
    let resp = Request::post("/api/campaigns/mock_run_10pairs")
        .json(&body)
        .map_err(|e| e.to_string())?
        .send()
        .await
        .map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("Không thể đẩy Job Redis (HTTP {})", resp.status()));
    }
    resp.json::<MockRunResponse>()
        .await
        .map_err(|e| e.to_string())
}

pub async fn export_campaign_report_pdf(campaign_id: Uuid) -> Result<usize, String> {
    let url = format!("/api/campaigns/{}/report.pdf", campaign_id);
    let resp = Request::post(&url).send().await.map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("Xuất PDF thất bại (HTTP {})", resp.status()));
    }
    let bytes = resp.binary().await.map_err(|e| e.to_string())?;
    Ok(bytes.len())
}

#[derive(Deserialize)]
struct DeleteEmptyWrap {
    deleted_count: u64,
}

pub async fn delete_empty_campaigns(plant_code: &str) -> Result<u64, String> {
    let url = format!("/api/plants/{}/campaigns/empty", plant_code);
    let resp = Request::delete(&url).send().await.map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("Không thể dọn đợt bay trống (HTTP {})", resp.status()));
    }
    let parsed = resp
        .json::<DeleteEmptyWrap>()
        .await
        .map_err(|e| e.to_string())?;
    Ok(parsed.deleted_count)
}

pub async fn upload_campaign_images(
    campaign_id: Uuid,
    strip_id: &str,
    dispatch_redis: bool,
    is_final_strip: bool,
    files: web_sys::FileList,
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

    for i in 0..files.length() {
        if let Some(file) = files.get(i) {
            let _ = form.append_with_blob_and_filename("files", &file, &file.name());
        }
    }

    let url = format!("/api/campaigns/{}/upload", campaign_id);
    let resp = Request::post(&url)
        .body(form)
        .map_err(|e| e.to_string())?
        .send()
        .await
        .map_err(|e| format!("Upload lỗi: {}", e))?;
    if !resp.ok() {
        return Err(format!("Upload ảnh thất bại (HTTP {})", resp.status()));
    }
    resp.json::<UploadCampaignResponse>()
        .await
        .map_err(|e| e.to_string())
}
