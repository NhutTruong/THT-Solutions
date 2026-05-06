@echo off
chcp 65001 >nul
cd /d "%~dp0"
title REPUTA — Dang mo Backend + Frontend
echo.
echo  [1/2] Dang mo Backend API  : http://127.0.0.1:8001
start "" /D "%CD%" cmd /k "call start-backend.bat"
timeout /t 5 /nobreak >nul
echo  [2/2] Dang mo Frontend      : http://localhost:3000
start "" /D "%CD%" cmd /k "call start-frontend.bat"
timeout /t 8 /nobreak >nul
start "" "http://localhost:3000"
echo.
echo  Da mo trinh duyet. Vao menu "Phan tich URL" — dan link — bam phan tich.
echo  (Neu trang chua len: doi vai giay roi F5)
echo.
pause
