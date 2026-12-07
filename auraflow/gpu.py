"""Optional DirectML hand inference. No mandatory GPU dependency."""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import sys
import time
import statistics

MODELS = {
    'palm_detection_full_Nx3x192x192.onnx':'42cbac27cd02625c823a3cefe833f60f945f89163ec2bf681f598c6ea26ffe41',
    'hand_landmark_full_Nx3x224x224.onnx':'0965b9c5babdddd961d406aa7af4868321e9ea0e1c30f1832d5f3be21f79023c',
}
BASE_URL='https://github.com/yakhyo/mediapipe-hand-landmark-onnx/releases/download/weights/'
MODEL_ROOT=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent.parent))/'models'/'gpu'


@dataclass(frozen=True)
class Adapter:
    index:int
    name:str
    dedicated_bytes:int


def adapters():
    """DXGI adapter indices match the DirectML provider's device_id."""
    if sys.platform!='win32':
        return []
    import ctypes as c
    from ctypes import wintypes as wt
    import uuid
    class Desc(c.Structure):
        _fields_=[('Description',c.c_wchar*128),('VendorId',wt.UINT),
            ('DeviceId',wt.UINT),('SubSysId',wt.UINT),('Revision',wt.UINT),
            ('DedicatedVideoMemory',c.c_size_t),('DedicatedSystemMemory',c.c_size_t),
            ('SharedSystemMemory',c.c_size_t),('AdapterLuidLow',wt.DWORD),
            ('AdapterLuidHigh',wt.LONG),('Flags',wt.UINT)]
    def method(obj,index,restype,*args):
        vtable=c.cast(obj,c.POINTER(c.POINTER(c.c_void_p))).contents
        return c.WINFUNCTYPE(restype,c.c_void_p,*args)(vtable[index])
    def release(obj):
        method(obj,2,wt.ULONG)(obj)
    factory=c.c_void_p()
    iid=(c.c_ubyte*16).from_buffer_copy(uuid.UUID('770aae78-f26f-4dba-a829-253c83d1b387').bytes_le)
    try:
        create=c.WinDLL('dxgi').CreateDXGIFactory1
        create.argtypes=[c.c_void_p,c.POINTER(c.c_void_p)]
        create.restype=c.c_long
        if create(c.byref(iid),c.byref(factory))<0:
            return []
        result=[]
        for index in range(16):
            ptr=c.c_void_p()
            if method(factory,12,c.c_long,wt.UINT,c.POINTER(c.c_void_p))(factory,index,c.byref(ptr))<0:
                break
            try:
                desc=Desc()
                if method(ptr,10,c.c_long,c.POINTER(Desc))(ptr,c.byref(desc))>=0 and not (desc.Flags&2):
                    result.append(Adapter(index,desc.Description,int(desc.DedicatedVideoMemory)))
            finally:
                release(ptr)
        return result
    except (OSError,AttributeError):
        return []
    finally:
        if factory.value:
            release(factory)


def choices(devices):
    return [('Auto (CPU unless faster GPU verified)','auto'),('CPU (MediaPipe)','cpu')]+[
        (f'GPU {a.index}: {a.name} (experimental)',f'gpu:{a.index}') for a in devices]


def model_files(root=MODEL_ROOT):
    paths=[]
    for name,digest in MODELS.items():
        p=root/name
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=digest:
            raise RuntimeError('Optional GPU models missing or invalid; run Enable_GPU.bat.')
        paths.append(p)
    return paths


@dataclass
class Point:
    x:float
    y:float
    z:float


@dataclass
class Category:
    category_name:str
    score:float


@dataclass
class Result:
    hand_landmarks:list
    handedness:list
    hand_world_landmarks:list



def landmark_roi(points):
    """Conservative rotated crop covering previous full-hand landmarks."""
    import numpy as np
    pts=np.asarray(points,dtype=float)[:,:2]
    if pts.shape!=(21,2) or not np.isfinite(pts).all(): return None
    axis=pts[9]-pts[0]
    if np.linalg.norm(axis)<8: return None
    angle=float(np.degrees(np.arctan2(axis[1],axis[0])))+90
    center=(pts.min(axis=0)+pts.max(axis=0))/2
    side=float(np.max(np.linalg.norm(pts-center,axis=1))*3.2)
    if side<30: return None
    return (float(center[0]),float(center[1]),side,angle)


def roi_matches(previous, current, old_label, new_label, confidence, side):
    import numpy as np
    if old_label!=new_label or confidence<.8: return False
    a=np.asarray(previous); b=np.asarray(current)
    if a.shape!=(21,3) or b.shape!=(21,3) or not np.isfinite(b).all(): return False
    return float(np.median(np.linalg.norm(a[:,:2]-b[:,:2],axis=1)))<side*.18

class DirectMLDetector:
    def __init__(self, device):
        import onnxruntime as ort
        if 'DmlExecutionProvider' not in ort.get_available_providers():
            raise RuntimeError('DirectML unavailable; run Enable_GPU.bat and check GPU drivers.')
        palm,hand=model_files()
        from .onnx_hands import PalmDetection, HandLandmark
        providers=[('DmlExecutionProvider',{'device_id':str(device.index)}),'CPUExecutionProvider']
        self.palm=PalmDetection(str(palm),providers)
        self.hand=HandLandmark(str(hand),providers)
        self.label=f'DirectML GPU {device.index}: {device.name}'
        self.roi_state=None; self.last_roi=False
        # Warm up both graphs, including the landmark graph when no hand is visible.
        import numpy as np
        dummy=np.zeros((224,224,3),dtype=np.uint8)
        self.palm.detect(dummy,.65)
        self.hand.predict(dummy,np.array([[1,112,112,80,112,150,112,90]],dtype=np.float32))

    def detect(self,bgr,allow_roi=False):
        import numpy as np
        h,w=bgr.shape[:2]
        self.last_roi=False
        old=self.roi_state
        self.roi_state=None
        if allow_roi and old is not None:
            previous,label,shape,stamp=old
            crop=landmark_roi(previous)
            if shape==(h,w) and time.monotonic()-stamp<.08 and crop is not None:
                predicted=self.hand.predict(bgr,np.zeros((1,8),dtype=np.float32),rois=[crop])
                pts,world,presence,labels=predicted
                if len(pts)==1 and presence[0]>=.8 and roi_matches(previous,pts[0],label,labels[0]>=.5,max(labels[0],1-labels[0]),crop[2]):
                    self.last_roi=True
                    return self.make_result(predicted,w,h)
        palms=self.palm.detect(bgr,.65)
        # Preserve ambiguous extra hands as observations so the router cannot
        # silently treat a crowded scene as a single hand.
        if len(palms)>2:
            return Result([],[],[])
        predicted=self.hand.predict(bgr,palms)
        landmarks,world,scores,handedness=predicted
        if len(palms)==1 and len(landmarks)==1 and scores[0]>=.8 and max(handedness[0],1-handedness[0])>=.8:
            self.roi_state=(landmarks[0].copy(),handedness[0]>=.5,(h,w),time.monotonic())
        return self.make_result(predicted,w,h)

    @staticmethod
    def make_result(predicted,w,h):
        landmarks,world,scores,handedness=predicted
        result=Result([],[],[])
        for pts,xyz,presence,left in zip(landmarks,world,scores,handedness):
            if presence<.65:
                continue
            result.hand_landmarks.append([Point(float(x)/w,float(y)/h,float(z)/w) for x,y,z in pts])
            result.hand_world_landmarks.append([Point(float(x),float(y),float(z)) for x,y,z in xyz])
            result.handedness.append([Category('Left' if left>=.5 else 'Right',float(max(left,1-left)))])
        return result


def comparable(cpu,gpu):
    """A narrow startup sanity check, not an accuracy certification."""
    import math
    a,b=cpu.hand_landmarks,gpu.hand_landmarks
    if not a or len(a)!=len(b):
        return False
    for i,points in enumerate(a):
        label=cpu.handedness[i][0].category_name
        matches=[j for j,category in enumerate(gpu.handedness) if category[0].category_name==label]
        if len(matches)!=1:
            return False
        other=b[matches[0]]
        if len(points)!=21 or len(other)!=21:
            return False
        errors=[math.hypot(p.x-q.x,p.y-q.y) for p,q in zip(points,other)]
        if not all(math.isfinite(x) for x in errors) or statistics.median(errors)>.025 or max(errors)>.08:
            return False
    return True


def faster(cpu_ms,gpu_ms):
    return bool(cpu_ms and gpu_ms and statistics.median(gpu_ms)<statistics.median(cpu_ms)*.85)


def select_devices(mode, devices):
    if mode=='cpu':
        return []
    if mode=='auto':
        return sorted(devices,key=lambda a:a.dedicated_bytes,reverse=True)
    if mode.startswith('gpu:'):
        return [a for a in devices if str(a.index)==mode[4:]]
    return []


def label_alignment(cpu,gpu):
    """Return whether GPU labels need swapping to match CPU, or None if uncertain.

    Geometry is compared in original image coordinates; preview mirror and
    the user's camera-specific swap are applied later, once, to either backend.
    """
    from itertools import permutations
    import math
    n=len(cpu.hand_landmarks)
    if n not in (1,2) or n!=len(gpu.hand_landmarks):
        return None
    matches=[]
    for order in permutations(range(n)):
        flips=[]
        for i,j in enumerate(order):
            a,b=cpu.hand_landmarks[i],gpu.hand_landmarks[j]
            ca,cb=cpu.handedness[i][0],gpu.handedness[j][0]
            if len(a)!=21 or len(b)!=21 or min(ca.score,cb.score)<.8:
                break
            errors=[math.hypot(p.x-q.x,p.y-q.y) for p,q in zip(a,b)]
            if not all(math.isfinite(e) for e in errors) or statistics.median(errors)>.025 or max(errors)>.08:
                break
            if ca.category_name not in ('Left','Right') or cb.category_name not in ('Left','Right'):
                break
            flips.append(ca.category_name!=cb.category_name)
        if len(flips)==n and len(set(flips))==1:
            matches.append(flips[0])
    return matches[0] if len(matches)==1 else None
