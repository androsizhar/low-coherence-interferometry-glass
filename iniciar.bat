@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  py -3.12 -m venv .venv || py -3.13 -m venv .venv || py -3.11 -m venv .venv
  if errorlevel 1 goto error
)
.venv\Scripts\python.exe -c "import PySide6, pyvista, scipy, matplotlib, reportlab, gmsh" >nul 2>&1
if errorlevel 1 (
  .venv\Scripts\python.exe -m pip install -r requirements.txt
  if errorlevel 1 goto error
)
.venv\Scripts\python.exe main.py
if errorlevel 1 goto error
exit /b
:error
pause
