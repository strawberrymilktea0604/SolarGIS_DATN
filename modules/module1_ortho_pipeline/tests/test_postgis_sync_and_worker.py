from pathlib import Path
import struct
import sys

_REPO_ROOT = Path(__file__).resolve().parents[3]
for _p in (str(_REPO_ROOT), str(_REPO_ROOT / "packages" / "spatial_grid_index")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest

from modules.module1_ortho_pipeline.inference.ortho_gpkg_pipeline import AutoCompleteStats
from modules.module1_ortho_pipeline.inference.postgis_sync import (
    PostgisSyncStats,
    compute_locked_pca_axis,
    gpkg_blob_to_wkb_hex,
    resolve_database_url,
    sync_gpkg_to_postgis,
)
from modules.module1_ortho_pipeline.worker import ortho_redis_worker


def test_resolve_database_url_reads_dotenv(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("POSTGRES_USER", raising=False)
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    monkeypatch.delenv("POSTGRES_HOST", raising=False)
    monkeypatch.delenv("POSTGRES_PORT", raising=False)
    monkeypatch.delenv("POSTGRES_DB", raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "POSTGRES_USER=solargis\nPOSTGRES_PASSWORD=p@ss#1\nPOSTGRES_HOST=127.0.0.1\nPOSTGRES_PORT=5433\nPOSTGRES_DB=solargis_db\n",
        encoding="utf-8",
    )
    url = resolve_database_url(dsn=None, env_file=env_file)
    assert url == "postgresql://solargis:p%40ss%231@127.0.0.1:5433/solargis_db"


def test_gpkg_blob_to_wkb_hex_strips_gp_header():
    fake_wkb = b"\x01\x03\x00\x00\x00"
    # Header GP (2B) + version (1B) + flags=0 (no envelope, 1B) + srs_id=32649 (4B)
    gp_header = b"GP\x00\x00" + struct.pack("<I", 32649)
    assert gpkg_blob_to_wkb_hex(gp_header + fake_wkb) == fake_wkb.hex()


def test_compute_locked_pca_axis_keeps_increasing_pin_direction():
    # Dãy chạy ngược trục X (X giảm khi ID_Pin tăng) -> vector u phải hướng về (-1, 0)
    pts = [(100.0 - i * 1.13, 200.0, 1, i + 1) for i in range(10)]
    ux, uy = compute_locked_pca_axis(pts)
    assert ux < -0.99
    assert abs(uy) < 0.05


def test_process_ortho_job_returns_expected_event(monkeypatch):
    class _DummyPipeline:
        def run(self, **kwargs) -> AutoCompleteStats:
            return AutoCompleteStats(
                plant_code=kwargs["plant_code"],
                onnx_weights="dummy.onnx",
                device="cpu",
                providers=["CPUExecutionProvider"],
                valid_tiles=10,
                raw_detections=120,
                after_nms_total=100,
                inside_aoi=98,
                outside_aoi=2,
                input_modules=95,
                matched_known_modules=95,
                recovered_new_modules=3,
                rejected_candidates=0,
                output_total_modules=98,
                raw_collinearity_rms_cm=2.5,
                ms_collinearity_rms_cm=2.0,
                snapped_collinearity_rms_cm=0.0,
                raw_pitch_u_std_cm=1.5,
                snapped_pitch_u_std_cm=0.1,
                infer_sec=1.2,
                nms_sec=0.1,
                snap_sec=0.2,
                total_sec=1.5,
                output_gpkg=str(kwargs["output_gpkg"]),
            )

    def _fake_sync(**kwargs) -> PostgisSyncStats:
        return PostgisSyncStats(
            plant_code=kwargs["plant_code"],
            gpkg_path=str(kwargs["gpkg_path"]),
            replace_existing=kwargs["replace_existing"],
            dry_run=kwargs["dry_run"],
            gpkg_rows=98,
            recovered_in_gpkg=3,
            updated_existing=95,
            inserted_new=3,
            db_total_after=98,
            db_recovered_after=3,
            elapsed_ms=120.5,
        )

    monkeypatch.setattr(ortho_redis_worker, "sync_gpkg_to_postgis", _fake_sync)
    event = ortho_redis_worker.process_ortho_job(
        _DummyPipeline(),
        {
            "job_id": "job-unit-01",
            "plant_code": "tn19",
            "ortho_tif_path": "data/raw/a.tif",
            "input_gpkg_path": "data/gpkg/b.gpkg",
            "dry_run": True,
        },
    )
    assert event["event_type"] == "ORTHO_GPKG_COMPLETED"
    assert event["plant_code"] == "TN19"
    assert event["recovered_new_modules"] == 3
    assert event["postgis"]["inserted_new"] == 3


@pytest.mark.skipif(
    not Path("data/artifacts/ai1_onnx_completed/tn19_onnx_completed.gpkg").exists(),
    reason="Chưa có tệp tn19_onnx_completed.gpkg",
)
def test_sync_gpkg_to_postgis_dry_run_live():
    try:
        stats = sync_gpkg_to_postgis(
            "data/artifacts/ai1_onnx_completed/tn19_onnx_completed.gpkg",
            "TN19",
            dry_run=True,
        )
    except Exception as exc:
        pytest.skip(f"PostGIS không sẵn sàng: {exc}")
    assert stats.dry_run is True
    assert stats.gpkg_rows > 36544
    assert stats.recovered_in_gpkg > 0