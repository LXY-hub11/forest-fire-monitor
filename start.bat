@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

:menu
cls
echo ============================================
echo   Forest Fire Monitor System v1.0
echo ============================================
echo.
echo   [1] Run Monitor
echo   [2] Web Dashboard
echo   [3] Quick Test
echo   [4] Reports
echo   [5] Unit Tests
echo   [6] Setup
echo   [0] Quit
echo.
set "opt="
set /p "opt=Choose: "
if "!opt!"=="1" call :run
if "!opt!"=="2" call :api
if "!opt!"=="3" call :collect
if "!opt!"=="4" call :report
if "!opt!"=="5" call :test
if "!opt!"=="6" call :setup
if "!opt!"=="0" exit /b
goto menu

:run
python main.py run 5
pause
exit /b

:api
start http://localhost:5000
python main.py api
pause
exit /b

:collect
python main.py collect
pause
exit /b

:report
python main.py report
pause
exit /b

:test
python -m pytest tests/ -v
pause
exit /b

:setup
pip install flask pyyaml apscheduler requests pytest
pause
exit /b
