# Kiểm tra nhanh API Page Monitor (cần JWT — không hardcode secret trong repo).
# Cách dùng:
#   $env:E2E_PAGE_MONITOR_TOKEN = "<token từ localStorage>"
#   .\scripts\e2e_page_monitor_check.ps1

param(
    [string]$BaseUrl = "http://127.0.0.1:8001/api/v1"
)

$tok = $env:E2E_PAGE_MONITOR_TOKEN
if (-not $tok) {
    Write-Host "Thiếu bien moi truong E2E_PAGE_MONITOR_TOKEN (JWT)." -ForegroundColor Yellow
    exit 1
}

$h = @{ Authorization = "Bearer $tok"; "Content-Type" = "application/json" }
try {
    $pages = Invoke-RestMethod -Uri "$BaseUrl/monitor/pages" -Headers $h -Method Get
    $pages | ConvertTo-Json -Depth 8
    Write-Host "`nOK: $($pages.Count) nguon." -ForegroundColor Green
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
