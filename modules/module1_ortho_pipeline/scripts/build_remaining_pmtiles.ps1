$ErrorActionPreference = "Stop"

$GDAL_CACHE_MB = 2048
$PROCESSES = 8

$PLANTS = @(
    @{ Code = "tndl"; Tif = "TNDL_SonarPanelOrthoGeoTIFF.tif" },
    @{ Code = "tt12"; Tif = "TT12_SonarPanelOrthoGeoTIFF.tif" },
    @{ Code = "bim2"; Tif = "BIM2_SonarPanelOrthoGeoTIFF.tif" }
)

foreach ($p in $PLANTS) {
    $code = $p.Code
    $tif = $p.Tif
    $outPmtiles = "data\artifacts\${code}_ortho.pmtiles"
    $outMbtiles = "data\artifacts\${code}_ortho.mbtiles"
    $tilesDir   = "data\artifacts\tiles_${code}"

    if (Test-Path $outPmtiles) {
        Write-Host "`n[SKIP] Đã có sẵn $outPmtiles" -ForegroundColor Yellow
        continue
    }

    Write-Host "`n====================================================" -ForegroundColor Cyan
    Write-Host "[1/3] Đang cắt XYZ WebP cho $code từ $tif ..." -ForegroundColor Cyan
    if (Test-Path $tilesDir) { Remove-Item -Recurse -Force $tilesDir }

    docker run --rm -e "GDAL_CACHEMAX=$GDAL_CACHE_MB" `
        -v "${PWD}/data:/work" `
        ghcr.io/osgeo/gdal:ubuntu-full-3.8.4 `
        gdal2tiles.py --xyz --exclude "--processes=$PROCESSES" -z 15-21 `
        --tiledriver=WEBP --webp-quality=85 `
        "/work/raw/$tif" "/work/artifacts/tiles_${code}/"

    Write-Host "[2/3] Đóng gói tiles_${code} -> ${code}_ortho.mbtiles ..." -ForegroundColor Cyan
    python -c "
import sqlite3
from pathlib import Path
tiles_dir = Path('data/artifacts/tiles_${code}')
mbtiles = Path('data/artifacts/${code}_ortho.mbtiles')
if mbtiles.exists(): mbtiles.unlink()
con = sqlite3.connect(mbtiles)
cur = con.cursor()
cur.execute('CREATE TABLE metadata (name TEXT, value TEXT)')
cur.execute('CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB)')
cur.execute('CREATE UNIQUE INDEX tile_index ON tiles (zoom_level, tile_column, tile_row)')
cur.executemany('INSERT INTO metadata VALUES (?, ?)', [
    ('name', '${code}_ortho'), ('format', 'webp'), ('type', 'overlay'),
    ('minzoom', '15'), ('maxzoom', '21')
])
count = 0
for f in tiles_dir.rglob('*.webp'):
    z, x, y_xyz = int(f.parts[-3]), int(f.parts[-2]), int(f.stem)
    y_tms = (1 << z) - 1 - y_xyz
    cur.execute('INSERT INTO tiles VALUES (?, ?, ?, ?)', (z, x, y_tms, f.read_bytes()))
    count += 1
con.commit(); con.close()
print(f'  -> Đã gói {count} tiles ({mbtiles.stat().st_size/1e6:.2f} MB)')
"

    Write-Host "[3/3] Chuyển ${code}_ortho.mbtiles -> ${code}_ortho.pmtiles ..." -ForegroundColor Cyan
    docker run --rm -v "${PWD}/data/artifacts:/work" `
        ghcr.io/protomaps/go-pmtiles:latest `
        convert "/work/${code}_ortho.mbtiles" "/work/${code}_ortho.pmtiles"

    # Xóa file .mbtiles trung gian cho gọn ổ đĩa
    if (Test-Path $outMbtiles) { Remove-Item -Force $outMbtiles }
    $sizeMB = (Get-Item $outPmtiles).Length / 1MB
    Write-Host "[DONE] Hoàn tất $outPmtiles ($([math]::Round($sizeMB, 2)) MB)" -ForegroundColor Green
}

Write-Host "`n=== HOÀN TẤT XUẤT PMTILES CẢ 3 NHÀ MÁY CÒN LẠI ===" -ForegroundColor Green