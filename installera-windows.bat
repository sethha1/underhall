@echo off
chcp 65001 >nul
rem Installerar Underhåll som app på Windows: Python-miljö, genvägar på skrivbordet och i Startmenyn.
cd /d "%~dp0"
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

set PY=python
where python >nul 2>nul || set PY=py -3
%PY% --version >nul 2>nul
if errorlevel 1 (
  echo Python hittades inte. Installera Python 3.11 eller senare och kör filen igen.
  pause
  exit /b 1
)

if not exist venv\Scripts\pythonw.exe (
  echo Skapar Python-miljö...
  %PY% -m venv venv
)
echo Installerar/uppdaterar paket...
venv\Scripts\python -m pip install --upgrade pip --quiet
venv\Scripts\pip install -r requirements.txt --quiet
if errorlevel 1 ( echo Paketinstallationen misslyckades. & pause & exit /b 1 )

echo Skapar genvägar...
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\windows\skapa-genvagar.ps1" -Root "%ROOT%"

echo.
echo Klart! Underhåll startar nu. Nästa gång startar du det från Startmenyn eller skrivbordet.
start "" "%ROOT%\venv\Scripts\pythonw.exe" "%ROOT%\Underhall.pyw"
timeout /t 4 >nul
