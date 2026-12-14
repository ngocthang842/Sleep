@echo off
cd /d "%~dp0"
echo Dang khoi dong Sleep Monitor Server...
echo Truy cap giao dien tai: http://127.0.0.1:8000
echo (Nhan Ctrl+C de dung server)
echo.
start "" cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:8000"
if exist "venv310\Scripts\python.exe" (
  "venv310\Scripts\python.exe" main.py
) else (
  python main.py
)
pause
