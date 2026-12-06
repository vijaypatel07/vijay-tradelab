@echo off
setlocal
echo ============================================================================
echo   Vijay TradeLab - Starting FastAPI Quant Engine (:8000) and Web UI (:3000)
echo ============================================================================
powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0launch_quantlab.ps1"
if errorlevel 1 (
    echo.
    echo [ERROR] Launch encountered an issue. Review the message above before closing.
    pause
    exit /b 1
)
echo.
echo Both services started. Keep the two server windows open while using Vijay TradeLab.
pause
