@echo off
chcp 65001 >nul
cd /d "%~dp0"

where docker >nul 2>nul
if errorlevel 1 (
  echo 未检测到 Docker Desktop。
  pause
  exit /b 1
)

docker compose down
if errorlevel 1 (
  echo 停止失败，请检查 Docker Desktop 是否正常运行。
  pause
  exit /b 1
)

echo Personal Archive MVP 已停止。
pause
