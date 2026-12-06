@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" matchvision_control.py
) else (
  python matchvision_control.py
)
if errorlevel 1 pause
