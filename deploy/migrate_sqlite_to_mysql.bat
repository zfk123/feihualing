@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
set "SCRIPT_DIR=%~dp0"
set "PYTHON=%SCRIPT_DIR%..\backend\.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"
"%PYTHON%" "%SCRIPT_DIR%migrate_sqlite_to_mysql.py" %*
exit /b %ERRORLEVEL%
