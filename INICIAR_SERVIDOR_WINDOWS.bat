@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel% equ 0 (
  py -3 servidor_compartido.py %*
) else (
  python servidor_compartido.py %*
)
if errorlevel 1 pause
