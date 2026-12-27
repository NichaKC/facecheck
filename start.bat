@echo off
cd /d "%~dp0"
set "V=%USERPROFILE%\.facecheck-venv"
if not exist "%V%\Scripts\python.exe" py -3 -m venv "%V%"
"%V%\Scripts\python.exe" -c "import cv2,fastapi,uvicorn,multipart,cryptography" 2>nul || "%V%\Scripts\python.exe" -m pip install -r requirements.txt
"%V%\Scripts\python.exe" serve.py %*
pause
