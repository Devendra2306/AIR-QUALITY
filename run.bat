@echo off
setlocal
cd /d "%~dp0"

set "PYTHON=python"
if exist "venv\Scripts\python.exe" set "PYTHON=venv\Scripts\python.exe"

echo Air Quality Analytics
echo.
echo [1] Launch dashboard
echo [2] Open the project notebook
echo [3] Verify the sample dataset
echo [4] Exit
echo.

choice /C 1234 /N /T 20 /D 1 /M "Choose an option [1]: "
if errorlevel 4 exit /b
if errorlevel 3 goto dataset
if errorlevel 2 goto notebook

echo Open http://localhost:8050 in your browser.
"%PYTHON%" wsgi.py
exit /b %errorlevel%

:notebook
"%PYTHON%" -m jupyter notebook notebooks\Air_Quality_Mini_Project.ipynb
exit /b %errorlevel%

:dataset
"%PYTHON%" scripts\generate_sample_dataset.py
exit /b %errorlevel%
