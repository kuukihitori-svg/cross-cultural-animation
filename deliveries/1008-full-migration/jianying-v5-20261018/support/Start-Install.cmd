@echo off
setlocal
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-Jianying-Draft.ps1"
set "JY_INSTALL_EXIT=%ERRORLEVEL%"
echo.
echo Installer exit code: %JY_INSTALL_EXIT%
echo No editor was started automatically.
pause
exit /b %JY_INSTALL_EXIT%

