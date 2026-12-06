@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  set "PYTHON_EXE=.venv\Scripts\python.exe"
) else (
  set "PYTHON_EXE=python"
)
if "%~1"=="" (
  "%PYTHON_EXE%" analyze_video.py --pick --open
) else (
  "%PYTHON_EXE%" analyze_video.py --video "%~1" --open
)
if errorlevel 1 pause
