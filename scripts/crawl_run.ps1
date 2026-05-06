param(
  [Parameter(Mandatory = $true)]
  [string]$Token,
  [string]$PayloadPath = ".\payload.json",
  [string]$OutputPath = ".\crawl_result.json"
)

if (-not (Test-Path $PayloadPath)) {
  Write-Error "Khong tim thay file payload: $PayloadPath"
  exit 1
}

curl.exe -s `
  -H "Authorization: Bearer $Token" `
  -H "Content-Type: application/json" `
  -X POST "http://127.0.0.1:8000/api/v1/crawl/run" `
  --data-binary "@$PayloadPath" |
  Out-File -Encoding utf8 $OutputPath

Write-Host "Da ghi ket qua vao: $OutputPath"
