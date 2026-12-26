@echo off
cd /d "%~dp0"
where uv.exe >nul 2>&1
if errorlevel 1 goto legacy
uv run --locked python app.py
goto done
:legacy
where py.exe >nul 2>&1
if errorlevel 1 (python app.py) else (py -3 app.py)
:done
if errorlevel 1 pause
