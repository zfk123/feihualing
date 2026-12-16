@echo off
chcp 65001 >nul
title Feihualing Local Test
cd /d "%~dp0"

set "VENV_PY=%~dp0backend\.venv\Scripts\python.exe"
if exist "%VENV_PY%" (
  "%VENV_PY%" "%~dp0tools\run_local.py"
) else (
  python "%~dp0tools\run_local.py"
)

if errorlevel 1 pause
