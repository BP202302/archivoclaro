@echo off
cd /d "%~dp0"
where py >nul 2>&1
if %errorlevel% equ 0 (
    py -3 app.py --demo
) else (
    python app.py --demo
)
pause
