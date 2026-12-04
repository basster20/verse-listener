@echo off
rem Launch the VSL native prototype (PySide6 + Qt Quick) in its own window.
rem Usage: run.bat [--no-outputs] [--software] [--screens] ...
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" (
  start "VSL" ".venv\Scripts\pythonw.exe" -m vsl %*
  goto :eof
)

if exist ".venv\Scripts\python.exe" (
  start "VSL" ".venv\Scripts\python.exe" -m vsl %*
  goto :eof
)

set "PY="
where py >nul 2>nul && set "PY=py"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto :nopython

%PY% -c "import PySide6" >nul 2>nul
if errorlevel 1 (
  echo Installing VSL's components once...
  %PY% -m pip install --quiet -e ".[dev]"
)

start "VSL" %PY% -m vsl %*
goto :eof

:nopython
echo Python 3 was not found. Install it from https://python.org and run this again.
pause