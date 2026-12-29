@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Run INSTALL_REQUIREMENTS.bat first.&pause&exit /b 1)
if not exist .env copy .env.example .env
echo Configure MYSQL_PASSWORD and MYSQL_USER in .env before launch.
echo Open http://localhost:5000 in Chrome or Edge.
echo Initial default admin: admin / Admin@12345!
echo Stop with Ctrl+C.
.venv\Scripts\python.exe app.py
pause
