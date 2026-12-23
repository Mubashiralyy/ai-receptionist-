@echo off
setlocal
cd /d "%~dp0"
set "CLINIC_TEST="
echo MediCare Multispecialty Clinic
echo First administrator setup. Choose your own username and a unique password.
echo The password stays hidden as you type. Use at least 12 characters.
echo.
".venv\Scripts\python.exe" -m backend.scripts.admin
echo.
pause
endlocal
