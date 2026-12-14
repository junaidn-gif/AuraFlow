"""Build a Windows x64 portable folder from the active Python environment."""
from pathlib import Path
import importlib.metadata as metadata
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parent

def main():
    if sys.platform!='win32':
        raise SystemExit('Build the Windows portable version on Windows.')
    gpu='--gpu' in sys.argv
    dist='dist-gpu' if gpu else 'dist'
    args=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir',
        '--windowed','--name','AuraFlow','--distpath',dist,'--collect-all','mediapipe',
        '--collect-all','pycaw','--collect-all','screen_brightness_control',
        '--hidden-import','comtypes.stream','--collect-all','cv2_enumerate_cameras']
    for name in ('hand_landmarker.task','Apache-2.0.txt','gpu-backend-LICENSE.txt'):
        args+=['--add-data',f'models/{name};models']
    if gpu:
        from auraflow.gpu import model_files
        import onnxruntime as ort
        if 'DmlExecutionProvider' not in ort.get_available_providers():
            raise RuntimeError('Install ONNX Runtime DirectML before building the GPU version.')
        for path in model_files():
            args+=['--add-data',f'{path};models/gpu']
        args+=['--collect-all','onnxruntime']
    else:
        args+=['--exclude-module','onnxruntime']
    subprocess.run(args+['main.py'],cwd=ROOT,check=True)
    out=ROOT/dist/'AuraFlow'
    for name in ('START_HERE.txt','README.md','THIRD_PARTY.md','VERIFICATION.md'):
        shutil.copy2(ROOT/name,out/name)
    # Preserve upstream notices supplied by installed distributions.
    notices=out/'licenses'
    for dist in metadata.distributions():
        name=dist.metadata.get('Name','unknown')
        safe=''.join(c for c in name if c.isalnum() or c in '-_.')
        if not safe or safe in ('.','..'): continue
        for item in dist.files or []:
            if not any(part.lower().startswith(('license','licence','copying','notice')) for part in item.parts):
                continue
            src=Path(dist.locate_file(item))
            if src.is_file():
                target=notices/safe/Path(*[p for p in item.parts if p not in ('..','.')])
                target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(src,target)
    print('Portable folder:',out)

if __name__=='__main__':
    main()
