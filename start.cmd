@echo off
setlocal
cd /d "%~dp0"
set "LH_PYTHON=%~dp0.venv\Scripts\python.exe"
if exist local.cmd call local.cmd
if not exist "%LH_PYTHON%" (
 echo Run setup.ps1 or configure local.cmd first.
 pause
 exit /b 1
)
"%LH_PYTHON%" -X utf8 studio.py
if errorlevel 1 pause
