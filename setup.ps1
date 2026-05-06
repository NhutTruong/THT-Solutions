# Setup script for Reputa Demo (Windows PowerShell)

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  REPUTA DEMO - SETUP" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# Check Python
Write-Host "[1/6] Checking Python..." -ForegroundColor Yellow
try {
    $pythonVersion = python --version 2>&1
    Write-Host "✓ Python found: $pythonVersion" -ForegroundColor Green
} catch {
    Write-Host "✗ Python not found!" -ForegroundColor Red
    Write-Host "  Please install Python 3.9+ from: https://www.python.org/downloads/" -ForegroundColor Red
    exit 1
}

# Check Node.js
Write-Host "[2/6] Checking Node.js..." -ForegroundColor Yellow
try {
    $nodeVersion = node --version 2>&1
    Write-Host "✓ Node.js found: $nodeVersion" -ForegroundColor Green
} catch {
    Write-Host "✗ Node.js not found!" -ForegroundColor Red
    Write-Host "  Please install Node.js 18+ from: https://nodejs.org/" -ForegroundColor Red
    exit 1
}

# Create virtual environment
Write-Host "[3/6] Creating virtual environment..." -ForegroundColor Yellow
if (Test-Path "venv") {
    Write-Host "✓ Virtual environment already exists" -ForegroundColor Green
} else {
    python -m venv venv
    Write-Host "✓ Virtual environment created" -ForegroundColor Green
}

# Install Python packages
Write-Host "[4/6] Installing Python packages..." -ForegroundColor Yellow
& .\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Write-Host "✓ Python packages installed" -ForegroundColor Green

# Run migration
Write-Host "[5/6] Running database migration..." -ForegroundColor Yellow
if ($env:DATABASE_URL) {
    Write-Host "Using DATABASE_URL: $env:DATABASE_URL" -ForegroundColor Cyan
} else {
    Write-Host "DATABASE_URL not set, using default SQLite." -ForegroundColor DarkYellow
}
alembic upgrade head
Write-Host "✓ Database migration completed" -ForegroundColor Green

# Install frontend packages
Write-Host "[6/6] Installing frontend packages..." -ForegroundColor Yellow
Set-Location frontend
if (Test-Path "node_modules") {
    Write-Host "✓ node_modules exists, updating..." -ForegroundColor Green
} else {
    Write-Host "  Installing npm packages (this may take a few minutes)..." -ForegroundColor Yellow
}
npm install
Set-Location ..
Write-Host "✓ Frontend packages installed" -ForegroundColor Green

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  SETUP COMPLETE!" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "To run the application:" -ForegroundColor Yellow
Write-Host ""
Write-Host "1. Backend (Terminal 1):" -ForegroundColor White
Write-Host "   .\venv\Scripts\Activate.ps1" -ForegroundColor Cyan
Write-Host "   cd backend" -ForegroundColor Cyan
Write-Host "   python app.py" -ForegroundColor Cyan
Write-Host ""
Write-Host "2. Frontend (Terminal 2):" -ForegroundColor White
Write-Host "   cd frontend" -ForegroundColor Cyan
Write-Host "   npm run dev" -ForegroundColor Cyan
Write-Host ""
Write-Host "3. Access:" -ForegroundColor White
Write-Host "   Frontend: http://localhost:3000" -ForegroundColor Green
Write-Host "   Backend API: http://localhost:8000/docs" -ForegroundColor Green
Write-Host ""
