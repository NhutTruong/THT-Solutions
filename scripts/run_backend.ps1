param(
    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot ".."))
)

$localPho = ".\models\phoBERT"
$localXlmr = ".\models\XLM-R"

# Use local models if available; otherwise fall back to public HF models
if (Test-Path $localPho) {
    $env:SENTIMENT_MODEL = $localPho
    $env:PHOBERT_MODEL = $localPho
} else {
    # Use a sentiment-tuned Vietnamese model by default (not base PhoBERT)
    $env:SENTIMENT_MODEL = "NlpHUST/bert-base-vietnamese-sentiment"
    $env:PHOBERT_MODEL = "NlpHUST/bert-base-vietnamese-sentiment"
}

if (Test-Path $localXlmr) {
    $env:XLMR_MODEL = $localXlmr
} else {
    $env:XLMR_MODEL = "xlm-roberta-base"
}
$env:SENTIMENT_MODEL_DEFAULT = "phobert"
$env:SENTIMENT_MAX_LENGTH = "256"
$env:SENTIMENT_FALLBACK = "error"
$env:DEVICE = "cpu"

Set-Location $RepoRoot

if (Test-Path ".\\venv310\\Scripts\\Activate.ps1") {
    . .\\venv310\\Scripts\\Activate.ps1
} else {
    Write-Host "venv310 not found. Please create/activate a venv first." -ForegroundColor Red
    exit 1
}

python -m pip install --upgrade pip | Out-Null

# Ensure deps are installed
$deps = @("torch", "transformers", "sentencepiece", "accelerate", "openpyxl", "feedparser", "reportlab")
$missing = @()
foreach ($dep in $deps) {
    $ok = python -c "import importlib,sys; sys.exit(0) if importlib.util.find_spec('$dep') else sys.exit(1)" 2>$null
    if ($LASTEXITCODE -ne 0) { $missing += $dep }
}
if ($missing.Count -gt 0) {
    Write-Host "Installing missing ML deps: $($missing -join ', ')" -ForegroundColor Yellow
    pip install $missing
}

python -m backend.app
