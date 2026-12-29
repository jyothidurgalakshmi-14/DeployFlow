@echo off
setlocal
cd /d "%~dp0"
where docker >nul 2>&1
if errorlevel 1 (echo Install and start Docker Desktop first.&pause&exit /b 1)
echo WARNING: Jenkins gets root-equivalent control of the local Docker host.
echo Use this optional stack only on your own local demo machine with trusted source.
choice /M "Start the local Jenkins stack"
if errorlevel 2 exit /b 0
docker compose up --build -d
if errorlevel 1 (pause&exit /b 1)
echo Open http://localhost:8080 and unlock Jenkins.
echo To read initial admin password:
echo docker exec deployflow-jenkins cat /var/jenkins_home/secrets/initialAdminPassword
pause
