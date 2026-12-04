@echo off
chcp 65001 >nul
rem Provkör Underhåll på Windows. Kräver Python 3.11 eller senare (python.org).
cd /d "%~dp0"
set PY=python
where python >nul 2>nul || set PY=py -3
%PY% --version >nul 2>nul
if errorlevel 1 (
  echo Python hittades inte. Installera det från https://www.python.org/downloads/
  echo och kryssa i "Add python.exe to PATH" i installationen.
  pause
  exit /b 1
)
if not exist venv\Scripts\uvicorn.exe (
  echo Skapar virtuell miljö och installerar paket, det tar en minut...
  %PY% -m venv venv
  venv\Scripts\python -m pip install --upgrade pip >nul
  venv\Scripts\pip install -r requirements.txt
  if errorlevel 1 ( pause & exit /b 1 )
)
set DATA_DIR=%~dp0data
echo.
echo Underhåll startar på http://localhost:8090  (stäng fönstret för att avsluta)
start "" http://localhost:8090
venv\Scripts\uvicorn app.main:app --host 127.0.0.1 --port 8090
pause
