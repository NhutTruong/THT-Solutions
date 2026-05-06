param(
    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot ".."))
)

Set-Location (Join-Path $RepoRoot "frontend")

if (!(Test-Path "node_modules")) {
    npm install
}

npm run dev
