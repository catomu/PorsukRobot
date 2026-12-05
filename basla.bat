@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [HATA] .venv bulunamadi! Once Python sanal ortami kurulmalidir.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -m server.run

echo.
echo Sunucu durduruldu.
pause
