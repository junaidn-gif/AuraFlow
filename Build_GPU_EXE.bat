@echo off
setlocal
cd /d "%~dp0"
call Start_AuraFlow.bat --install-only
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m pip install pyinstaller==6.13.0 onnxruntime-directml==1.22.0
if errorlevel 1 goto failed
.venv\Scripts\python.exe install_gpu.py
if errorlevel 1 goto failed
.venv\Scripts\python.exe build_portable.py --gpu
if errorlevel 1 goto failed
start "" /wait "dist-gpu\AuraFlow\AuraFlow.exe" --self-test-report "%CD%\gpu-smoke.json"
if errorlevel 1 goto failed
type gpu-smoke.json
echo.
echo GPU portable folder: dist-gpu\AuraFlow
echo Check gpu-smoke.json for actual adapter test results. Keep the entire folder.
pause
exit /b 0
:failed
echo GPU build or startup test failed. Use the standard CPU build instead.
pause
exit /b 1
