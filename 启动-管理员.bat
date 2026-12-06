@echo off
chcp 65001 >nul
title MyWhoosh 加速客户端（管理员 / TUN 模式）

set "PY=%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"
if not exist "%PY%" set "PY=%LOCALAPPDATA%\Programs\Python\Python311\pythonw.exe"
if not exist "%PY%" set "PY=%LOCALAPPDATA%\Programs\Python\Python313\pythonw.exe"
if not exist "%PY%" (
    for /f "delims=" %%i in ('where pythonw 2^>nul') do set "PY=%%i"
)

if not exist "%PY%" (
    echo.
    echo   未找到 Python，请先安装 Python 3.10 及以上版本
    echo.
    pause
    exit /b 1
)

echo 正在请求管理员权限，用于开启 TUN 全局模式（可接管 UDP）...
powershell -NoProfile -Command "Start-Process -FilePath '%PY%' -ArgumentList '\"%~dp0MyWhooshClient.py\"' -Verb RunAs"
exit /b 0