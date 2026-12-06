@echo off
chcp 65001 >nul
title MyWhoosh 加速客户端

set "PY=%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"
if not exist "%PY%" set "PY=%LOCALAPPDATA%\Programs\Python\Python311\pythonw.exe"
if not exist "%PY%" set "PY=%LOCALAPPDATA%\Programs\Python\Python313\pythonw.exe"
if not exist "%PY%" (
    for /f "delims=" %%i in ('where pythonw 2^>nul') do set "PY=%%i"
)

if not exist "%PY%" (
    echo.
    echo   未找到 Python，请先安装 Python 3.10 及以上版本
    echo   下载：https://www.python.org/downloads/
    echo.
    pause
    exit /b 1
)

start "" "%PY%" "%~dp0MyWhooshClient.py"
exit /b 0