@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run uv sync --locked from this folder to install Python dependencies.
    pause
    exit /b 1
)
if not exist "web\dist\index.html" (
    echo Build the web client first. See README.md for installation commands.
    pause
    exit /b 1
)
set "APP_ORIGIN=http://localhost:3000"
set "MCP_BASE_URL=http://127.0.0.1:3000/mcp"
if not defined GENIE_MODEL set "GENIE_MODEL=local"
echo Twiggy Genie - http://localhost:3000
echo Leave this window open. Use Ctrl+C to stop.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 3000 --no-access-log
if errorlevel 1 pause
