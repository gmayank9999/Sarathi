@echo off
echo.
echo  ============================================
echo   Sarathi — Browser Skills Agent
echo   Starting all services...
echo  ============================================
echo.

REM Kill anything on our ports first
for /f "tokens=5" %%a in ('netstat -aon ^| find ":8080" ^| find "LISTENING"') do taskkill /F /PID %%a 2>nul
for /f "tokens=5" %%a in ('netstat -aon ^| find ":8000" ^| find "LISTENING"') do taskkill /F /PID %%a 2>nul
taskkill /F /IM uvicorn.exe /T 2>nul

echo [1/3] Starting sandbox site (EduPortal) on http://localhost:8080 ...
start "Sarathi Sandbox" cmd /k "python sandbox_site\server.py"
timeout /t 2 /nobreak >nul

echo [2/3] Starting Sarathi backend on http://localhost:8000 ...
start "Sarathi Backend" cmd /k "call venv\Scripts\activate && uvicorn app.main:app --port 8000 --host 0.0.0.0"
timeout /t 3 /nobreak >nul

echo [3/3] Opening frontend in browser...
timeout /t 2 /nobreak >nul
start http://localhost:8000

echo.
echo  ============================================
echo   All services running!
echo   Frontend:  http://localhost:8000
echo   Backend:   http://localhost:8000/docs
echo   Sandbox:   http://localhost:8080
echo  ============================================
echo.
pause
