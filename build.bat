@echo off
REM Builds "dist\MSFS Addon Manager.exe" on your own PC (needs Python 3.12 from python.org).
REM You normally don't need this: GitHub builds the app automatically on every change
REM (see the Releases page). The settings below match .github/workflows/build.yml.
cd /d "%~dp0"

echo Installing / updating build tools...
python -m pip install --upgrade -r requirements.txt || goto :error

echo Building...
python -m PyInstaller --noconfirm --clean --onefile --windowed --noupx ^
  --name "MSFS Addon Manager" ^
  --icon icon.ico ^
  --version-file version_info.txt ^
  --add-data "icon.ico;." --add-data "fonts;fonts" ^
  --collect-all tkinterdnd2 ^
  app.py || goto :error

echo.
echo Done! Your app is in: %~dp0dist\MSFS Addon Manager.exe
pause
exit /b 0

:error
echo.
echo Build failed - see the messages above.
pause
exit /b 1
