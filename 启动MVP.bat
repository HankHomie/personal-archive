@echo off
chcp 65001 >nul
cd /d "%~dp0"

where docker >nul 2>nul
if errorlevel 1 (
  echo.
  echo 未检测到 Docker Desktop。
  echo 请先安装并启动 Docker Desktop，然后重新双击本文件。
  echo.
  pause
  exit /b 1
)

if not exist ".env" (
  copy /y ".env.example" ".env" >nul
)

echo 正在构建并启动 Personal Archive MVP...
docker compose up --build -d
if errorlevel 1 (
  echo.
  echo 启动失败，请确认 Docker Desktop 已经启动。
  echo.
  pause
  exit /b 1
)

echo 正在等待服务准备完成...
for /l %%i in (1,1,30) do (
  powershell.exe -NoProfile -Command "try { $r=Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8000/api/v1/health/ready' -TimeoutSec 2; if($r.StatusCode -eq 200){exit 0}else{exit 1} } catch { exit 1 }"
  if not errorlevel 1 goto ready
  timeout /t 2 /nobreak >nul
)

echo.
echo 服务尚未准备好，请运行 docker compose logs 查看原因。
pause
exit /b 1

:ready
echo 启动成功，正在打开浏览器...
start "" "http://127.0.0.1:3000"
echo.
echo 关闭本窗口不会停止软件。
echo 需要停止时，请双击“停止MVP.bat”。
pause
