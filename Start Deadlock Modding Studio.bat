@echo off
title Deadlock Modding Studio
cd /d "%~dp0"
set "PY="
rem A Python that has everything already comes first, so nothing is installed twice
for %%P in ("python" "py -3" "py -3.12" "py -3.13") do if not defined PY (
    %%~P -c "import sys, PySide6, OpenGL, numpy, PIL; sys.exit(sys.version_info < (3, 12))" >nul 2>nul && set "PY=%%~P"
)
if defined PY goto start
for %%P in ("python" "py -3" "py -3.12" "py -3.13") do if not defined PY (
    %%~P -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>nul && set "PY=%%~P"
)
if not defined PY goto nopython
echo.
echo   The first start: getting what the studio needs. This takes a few minutes.
echo.
%PY% -m pip install -r requirements.txt
if errorlevel 1 goto failed

:start
%PY% -c "import os, subprocess, sys; subprocess.Popen([os.path.join(os.path.dirname(sys.executable), 'pythonw.exe'), 'DeadlockTauntStudio.pyw'])"
if errorlevel 1 goto failed
exit /b 0

:nopython
echo.
echo   The studio needs Python 3.12 or newer. It is free.
echo.
echo   1. Press a key. The download page opens.
echo   2. Install it, and tick "Add python.exe to PATH" at the start.
echo   3. Double-click this file again.
echo.
pause
start "" "https://www.python.org/downloads/"
exit /b 1

:failed
echo.
echo   That did not work. Are you online? The lines above say what went wrong.
echo.
pause
exit /b 1
