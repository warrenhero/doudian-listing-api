@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
python -c "import sys; sys.exit(0 if sys.version_info[0]==3 else 1)" >nul 2>nul
if not errorlevel 1 goto usepython
py -3 -c "import sys; sys.exit(0 if sys.version_info[0]==3 else 1)" >nul 2>nul
if not errorlevel 1 goto usepy
echo 未找到可用的 Python 3，请先安装 Python 3。
goto end
:usepython
python "scripts\draft\setup_credentials.py"
goto end
:usepy
py -3 "scripts\draft\setup_credentials.py"
:end
echo.
pause
