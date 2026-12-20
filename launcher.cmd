@echo off
setlocal
cd /d "%~dp0"
where pythonw >nul 2>nul
if %errorlevel%==0 (
  start "" pythonw launcher.py %*
) else (
  python launcher.py %*
  if errorlevel 1 pause
)
