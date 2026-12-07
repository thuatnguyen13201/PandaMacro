@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ========================================
echo   DONG GOI PANDA MACRO (Windows 64-bit)
echo ========================================

python --version >nul 2>&1
if errorlevel 1 (
    echo [LOI] Khong tim thay Python trong PATH.
    exit /b 1
)

echo [1/3] Tao icon Panda Macro...
python -X utf8 resources\make_icon.py
if errorlevel 1 exit /b 1

echo [2/3] Kiem tra PyInstaller...
python -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo Dang cai dat thu vien tu requirements.txt...
    pip install -r requirements.txt
    if errorlevel 1 exit /b 1
)

echo [3/3] Dang dong goi toi uu dung luong dist\PandaMacro.exe ...
python -m PyInstaller --noconfirm --clean PandaMacro.spec
if errorlevel 1 (
    echo [LOI] Dong goi that bai.
    exit /b 1
)

echo.
echo Hoan tat! File EXE tai: %~dp0dist\PandaMacro.exe
endlocal
