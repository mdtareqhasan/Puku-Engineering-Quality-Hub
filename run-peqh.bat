@echo off
title PEQH - backend (WSL) - close this window to stop
cd /d "%~dp0"
echo Starting PEQH backend in WSL (UI + API on http://localhost:8000)...
start "" /min cmd /c "timeout /t 7 >nul & start http://localhost:8000/"
wsl.exe --cd "%CD%" -e bash -lc "export PATH=$HOME/.local/bin:$PATH; export UV_PROJECT_ENVIRONMENT=$HOME/peqh-venv; export PYTHONPATH=backend; uv run python -m peqh.main"
echo.
echo PEQH backend stopped. Press any key to close.
pause >nul
