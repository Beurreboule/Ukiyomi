@echo off
rem Starts Ukiyomi from this folder's source code, to try a change without building the installer.
rem Quit the installed Ukiyomi first (right-click its lantern > Quit): only one copy can run at a time.
rem The installed Ukiyomi keeps its "start with Windows" entry and its Start menu shortcut.
rem Needs the .venv described in CONTRIBUTING.md.
cd /d "%~dp0.."
if not exist ".venv\Scripts\pythonw.exe" (
    echo No .venv in this folder: see CONTRIBUTING.md, "Running from source".
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m ukiyomi run --dev
