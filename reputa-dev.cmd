@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo  Mo Backend (8001) va Frontend — hai cua so.
echo.
start "REPUTA Backend" /D "%CD%" cmd /k call start-backend.bat
timeout /t 3 /nobreak >nul
start "REPUTA Frontend" /D "%CD%" cmd /k call start-frontend.bat
echo.
echo  Frontend: http://localhost:3000
echo  API docs:  http://127.0.0.1:8001/docs
echo.
pause
