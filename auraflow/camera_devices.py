"""Enumerate Windows camera names and keep backend-specific indices distinct."""
from dataclasses import dataclass
import hashlib
import sys

@dataclass(frozen=True)
class CameraDevice:
    key: str
    name: str
    indices: dict
    logitech: bool

def device_path(path):
    # DirectShow monikers may prepend @device:pnp:; both APIs usually
    # expose the same USB interface instance with a category GUID suffix.
    path=str(path or '').strip().lower()
    if path.startswith('@device:pnp:'): path=path[len('@device:pnp:'):]
    if path.startswith('\\\\?\\') and '#{' in path:
        path=path.split('#{',1)[0]
    return path

def group_devices(rows):
    groups={}
    for backend,index,name,path,vid in rows:
        identity=device_path(path)
        # Never merge devices solely because they share a friendly name.
        if not identity: identity=f'{backend}:{index}:{name}'
        key=hashlib.sha256(identity.encode()).hexdigest()[:24]
        group=groups.setdefault(key,{'name':name,'indices':{},'logitech':False})
        if backend in group['indices'] and group['indices'][backend]!=index:
            # Multiple streams with the same identity: keep separate.
            key=hashlib.sha256(f'{identity}:{backend}:{index}'.encode()).hexdigest()[:24]
            group=groups.setdefault(key,{'name':name,'indices':{},'logitech':False})
        group['indices'][backend]=index
        group['logitech']|=vid==0x046d or 'logitech' in name.lower() or 'logi ' in name.lower()
        if 'logitech' in name.lower(): group['name']=name
    return [CameraDevice(key,**value) for key,value in groups.items()]

def discover():
    if sys.platform!='win32': return []
    try:
        import cv2
        from cv2_enumerate_cameras import enumerate_cameras
    except (ImportError,OSError): return []
    rows=[]
    for name,api in [('DirectShow',cv2.CAP_DSHOW),('Media Foundation',cv2.CAP_MSMF)]:
        try:
            for item in enumerate_cameras(api):
                rows.append((name,int(item.index),str(item.name),item.path,item.vid))
        except Exception:
            continue
    return group_devices(rows)

def resolve(devices,selection):
    if selection=='auto':
        preferred=[d for d in devices if d.logitech]
        if len(preferred)==1: return preferred[0]
        if len(devices)==1: return devices[0]
        return None
    if selection.startswith('device:'):
        return next((d for d in devices if d.key==selection[7:]),None)
    return None

def backend_index(index,backend,device_indices=None):
    return index if device_indices is None else device_indices.get(backend)

def topology_key(devices):
    # Manual-index cache is invalidated when device identities/order change.
    return sorted((d.key,sorted(d.indices.items())) for d in devices)
