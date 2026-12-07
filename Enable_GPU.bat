@echo off
setlocal
cd /d "%~dp0"
call Start_AuraFlow.bat --install-only
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m pip install onnxruntime-directml==1.22.0
if errorlevel 1 goto failed
.venv\Scripts\python.exe install_gpu.py
if errorlevel 1 goto failed
echo GPU setup complete. Restart AuraFlow.
pause
exit /b 0
:failed
echo GPU setup failed. AuraFlow CPU mode remains available.
pause
exit /b 1
