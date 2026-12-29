@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Run INSTALL_REQUIREMENTS.bat first.&pause&exit /b 1)
echo Local standalone sample only: http://localhost:8000
.venv\Scripts\python.exe -m sample_app.app
pause
