@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=C:\Users\86185\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" set "PY=python"
set "PYTHONUTF8=1"
echo 正在启动 sopgen 网页版...
"%PY%" -m sopgen web --port 8787 --open
if errorlevel 1 pause
