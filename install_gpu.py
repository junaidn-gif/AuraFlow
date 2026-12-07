"""Explicit optional download with release-asset SHA-256 verification."""
import sys
import hashlib
import urllib.request
from auraflow.gpu import MODELS, MODEL_ROOT, BASE_URL

def main():
    if sys.platform!='win32':
        raise SystemExit('DirectML setup is Windows-only.')
    MODEL_ROOT.mkdir(parents=True,exist_ok=True)
    for name,digest in MODELS.items():
        dest=MODEL_ROOT/name
        if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest()==digest:
            continue
        temp=dest.with_suffix('.part')
        try:
            print('Downloading verified model:',name,flush=True)
            with urllib.request.urlopen(BASE_URL+name,timeout=60) as response:
                data=response.read(20*1024*1024+1)
            if len(data)>20*1024*1024 or hashlib.sha256(data).hexdigest()!=digest:
                raise RuntimeError('Model hash mismatch: '+name)
            temp.write_bytes(data)
            temp.replace(dest)
        finally:
            temp.unlink(missing_ok=True)
    import onnxruntime as ort
    if 'DmlExecutionProvider' not in ort.get_available_providers():
        raise RuntimeError('DirectML execution provider unavailable.')
    print('GPU support installed. Select an adapter in AuraFlow Settings.')

if __name__=='__main__':
    main()
