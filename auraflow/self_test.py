"""Offline smoke test for the packaged executable; never sends input."""
import hashlib
import json
import os
from pathlib import Path
import traceback


def run(report):
    result={'ok':False,'checks':[]}
    try:
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        import cv2
        import numpy as np
        import mediapipe as mp
        from mediapipe.tasks import python
        from mediapipe.tasks.python import vision
        from PySide6.QtWidgets import QApplication
        from auraflow.workers import model_path, MODEL_SHA256
        from auraflow.app import MainWindow
        path=model_path()
        if hashlib.sha256(path.read_bytes()).hexdigest()!=MODEL_SHA256:
            raise RuntimeError('Bundled model hash mismatch')
        result['checks'].append('model hash')
        options=vision.HandLandmarkerOptions(base_options=python.BaseOptions(model_asset_path=str(path)),
            running_mode=vision.RunningMode.VIDEO,num_hands=2)
        with vision.HandLandmarker.create_from_options(options) as detector:
            rgb=cv2.cvtColor(np.zeros((480,640,3),dtype=np.uint8),cv2.COLOR_BGR2RGB)
            detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB,data=rgb),0)
        result['checks'].append('MediaPipe inference on synthetic frame')
        from auraflow.gpu import MODEL_ROOT, model_files, adapters, DirectMLDetector
        if MODEL_ROOT.is_dir():
            model_files()
            import onnxruntime as ort
            if 'DmlExecutionProvider' not in ort.get_available_providers():
                raise RuntimeError('Bundled DirectML provider unavailable')
            result['checks'].append('GPU model hashes and DirectML provider import')
            result['gpu_adapters']=[]
            for device in adapters():
                try:
                    gpu=DirectMLDetector(device)
                    gpu.detect(np.zeros((480,640,3),dtype=np.uint8))
                    result['gpu_adapters'].append({'name':device.name,'ok':True})
                except Exception as exc:
                    result['gpu_adapters'].append({'name':device.name,'ok':False,'error':str(exc)})
            result['gpu_hardware_tested']=any(a['ok'] for a in result['gpu_adapters'])
        import sys
        if sys.platform=='win32':
            import pycaw.pycaw
            import comtypes
            import screen_brightness_control
            from auraflow.system import WindowsInput
            WindowsInput()  # construct only; no key/mouse action
            result['checks'].append('Windows adapter imports')
        app=QApplication.instance() or QApplication([])
        window=MainWindow(demo=True)
        window.timer.stop(); window.poll.stop()
        window.show(); app.processEvents()
        window.demo_choice.setCurrentText('Pointer')
        window.tick()
        window.open_mini(); app.processEvents()
        if not window.mini.isVisible():
            raise RuntimeError('Mini preview failed to open')
        window.restore_dashboard()
        window.close(); app.processEvents()
        result['checks'].append('Qt dashboard and mini-camera demo')
        result['ok']=True
    except Exception:
        result['error']=traceback.format_exc()
    Path(report).write_text(json.dumps(result,indent=2),encoding='utf-8')
    return 0 if result['ok'] else 1
