@echo off
rem 启动 Basalt 控制台（只监听本机 127.0.0.1）
cd /d "%~dp0"
python console.py --port 8787 %*
echo.
echo 控制台已退出。按任意键关闭窗口。
pause >nul
