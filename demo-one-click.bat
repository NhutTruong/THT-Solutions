@echo off
chcp 65001 >nul
title REPUTA — Demo One Click

echo.
echo  ==========================================================
echo   REPUTA DEMO - ONE CLICK
echo  ==========================================================
echo.

where python >nul 2>&1
if %errorlevel% neq 0 (
  echo [ERROR] Khong tim thay Python.
  pause
  exit /b 1
)
where node >nul 2>&1
if %errorlevel% neq 0 (
  echo [ERROR] Khong tim thay Node.js.
  pause
  exit /b 1
)

echo [Setup] Cai dependencies...
if exist "venv310\Scripts\activate.bat" (
  call venv310\Scripts\activate.bat
) else (
  if not exist "venv" python -m venv venv
  call venv\Scripts\activate.bat
)
pip install -r requirements.txt
if %errorlevel% neq 0 (
  echo [WARN] Co loi khi cai backend dependencies.
)
cd frontend
call npm install
cd ..

echo.
echo [Seed] Tao du lieu demo...
if exist "venv310\Scripts\activate.bat" (
  call venv310\Scripts\activate.bat
) else (
  call venv\Scripts\activate.bat
)
python scripts\seed_demo.py
if %errorlevel% neq 0 (
  echo [WARN] Seed demo gap loi, tiep tuc khoi dong he thong.
)

echo.
echo [Run] Khoi dong backend + frontend...
call start.bat
