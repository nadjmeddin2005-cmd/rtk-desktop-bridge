@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install.ps1" %*
if errorlevel 1 (
  echo.
  echo RTK Desktop Bridge installation failed. Read the error above.
) else (
  echo.
  echo RTK Desktop Bridge installation completed.
)
echo.
pause
endlocal
