@echo off
chcp 65001 >nul
title REPUTA — Cài đặt Dependencies

echo.
echo  ╔══════════════════════════════════════════════════════╗
echo  ║       REPUTA — Cài đặt toàn bộ Dependencies         ║
echo  ╚══════════════════════════════════════════════════════╝
echo.

:: ── Kiểm tra Python ──
where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Không tìm thấy Python. Cài đặt Python 3.10+ từ https://python.org
    pause
    exit /b 1
)
for /f "tokens=2" %%i in ('python --version 2^>^&1') do echo  Python version: %%i

:: ── Kiểm tra Node.js ──
where node >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Không tìm thấy Node.js. Cài đặt Node.js 18+ từ https://nodejs.org
    pause
    exit /b 1
)
for /f "tokens=1" %%i in ('node --version 2^>^&1') do echo  Node.js version: %%i
echo.

:: ── 1. Python venv ──
echo [1/4] Tạo Python virtual environment...
if not exist "venv" (
    python -m venv venv
    echo       Đã tạo thư mục venv.
) else (
    echo       venv đã tồn tại, bỏ qua.
)

:: ── 2. Activate + install pip ──
call venv\Scripts\activate.bat
echo [2/4] Cài đặt Python dependencies (có thể mất vài phút)...
pip install --upgrade pip --quiet 2>nul
pip install -r requirements.txt
echo       Python dependencies: DONE.
echo.

:: ── 3. Frontend npm ──
echo [3/4] Cài đặt Frontend dependencies (npm install)...
cd frontend
call npm install
cd ..
echo       Frontend dependencies: DONE.
echo.

:: ── 4. Kiểm tra ──
echo [4/4] Kiểm tra nhanh...
python -c "import fastapi; print(f'  FastAPI {fastapi.__version__}')"
python -c "import sqlalchemy; print(f'  SQLAlchemy {sqlalchemy.__version__}')"
python -c "import transformers; print(f'  Transformers {transformers.__version__}')" 2>nul
echo.

echo  ╔══════════════════════════════════════════════════════╗
echo  ║  CÀI ĐẶT HOÀN TẤT!                                 ║
echo  ║                                                      ║
echo  ║  Chạy lệnh sau để khởi động:                         ║
echo  ║    start.bat          (cả Backend + Frontend)        ║
echo  ║    start-backend.bat  (chỉ Backend API)              ║
echo  ║    start-frontend.bat (chỉ Frontend)                 ║
echo  ╚══════════════════════════════════════════════════════╝
echo.
pause
