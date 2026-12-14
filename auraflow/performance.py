"""Camera negotiation and measured, conservative processing adaptation."""
import math


CAMERA_PROFILES = {
    'Camera default': None,
    'Auto': (1280,720,60),
    'Optimize (FPS)': (640,480,30),
    'Low': (640,480,30),
    'Balanced': (640,480,30),
    'High': (1280,720,60),
    'Full HD (1080p)': (1920,1080,60),
}


def profile(name):
    return CAMERA_PROFILES.get(name, CAMERA_PROFILES['Auto'])


def inference_size(width,height,long_edge):
    scale=min(1.0,long_edge/max(width,height))
    return max(1,round(width*scale)),max(1,round(height*scale))


class PerformancePolicy:
    """Measure inference cost, not advertised CPU/RAM or camera FPS.

    Auto and Full HD lower inference resolution during sustained overload
    and restore detail conservatively. Other modes retain their chosen cap.
    """
    def __init__(self, mode='Auto'):
        self.mode=mode if mode in CAMERA_PROFILES else 'Auto'
        self.levels=(480,640,960,1280,1920) if self.mode=='Full HD (1080p)' else (480,640,960,1280)
        self.index={'Low':0,'Balanced':1,'High':3,'Auto':2,'Optimize (FPS)':1,'Full HD (1080p)':3,'Camera default':1}[self.mode]
        self.cost=None
        self.count=0
        self.slow=0
        self.fast=0

    @property
    def long_edge(self):
        return self.levels[self.index]

    def observe(self, seconds, source_fps=30):
        if not math.isfinite(seconds) or seconds<=0:
            return
        self.cost=seconds if self.cost is None else .90*self.cost+.10*seconds
        self.count+=1
        if self.mode not in ('Auto','Optimize (FPS)','Full HD (1080p)','Camera default') or self.count<20:
            return
        # If the driver reports 60 FPS but inference cannot keep up, avoid
        # queuing frames. Slow webcams can use their extra time for detail.
        fps=source_fps if math.isfinite(source_fps) and 10<=source_fps<=120 else 30
        budget=1/min(fps,60)
        self.slow=self.slow+1 if self.cost>budget*.90 else 0
        self.fast=self.fast+1 if self.cost<budget*.42 else 0
        if self.slow>=15 and self.index>0:
            self.index-=1
            self.slow=self.fast=0
            self.count=0
        elif self.fast>=180 and self.index<len(self.levels)-1:
            self.index+=1
            self.slow=self.fast=0
            self.count=0


def camera_attempts(mode):
    """Try the requested profile, then a widely supported mode, then defaults.

    Each attempt must open a fresh camera handle, because changing a failed
    FOURCC/FPS setting in-place is unreliable on some webcam drivers.
    """
    preferred=profile(mode)
    if mode=='Camera default': return (None,)
    if mode=='Full HD (1080p)':
        return (preferred,(1920,1080,30),(1280,720,60),(640,480,30),None)
    return tuple(dict.fromkeys((preferred,(640,480,30),None)))


def open_camera(cv2, index, mode, windows=False, cancelled=lambda:False, device_indices=None, preferred_backend='Auto', compression='Auto', exposure=None, prefer_hd=False):
    """Return a working capture plus its first frame and acquisition timestamp.

    Driver properties are only requests; a successful read is the criterion.
    Never retain an unsuccessful camera handle.
    """
    import time
    if mode=='Camera default':
        # Prefer the Windows default API for a manual index. Named devices
        # must use their own enumerated backend index, never a guessed one.
        backends=[('Default',cv2.CAP_ANY)] if device_indices is None else [('Media Foundation',cv2.CAP_MSMF),('DirectShow',cv2.CAP_DSHOW)]
        if device_indices is not None: backends=[(name,api) for name,api in backends if name in device_indices]
    elif device_indices is None and preferred_backend=='Auto':
        backends=[('DirectShow',cv2.CAP_DSHOW),('Default',cv2.CAP_ANY)] if windows else [('Default',cv2.CAP_ANY)]
    else:
        backends=[('DirectShow',cv2.CAP_DSHOW),('Media Foundation',cv2.CAP_MSMF)] if windows else [('Default',cv2.CAP_ANY)]
        backends=[(name,api) for name,api in backends if (device_indices is None or name in device_indices) and (preferred_backend=='Auto' or name==preferred_backend)]
    hd=prefer_hd and mode=='Camera default'
    if hd and device_indices is not None:
        backends.sort(key=lambda pair: pair[0]!='DirectShow')
    attempts=camera_attempts(mode)
    if hd:
        attempts=((1920,1080,30),(1280,720,30),None)
    for requested in attempts:
        for name,backend in backends:
            if cancelled():
                return None,None,None
            cap=cv2.VideoCapture(index if device_indices is None else device_indices[name],backend)
            keep=False
            try:
                if not cap.isOpened():
                    continue
                if requested is not None:
                    width,height,fps=requested
                    if hd or compression in ('MJPG','YUY2') or fps>30 or width>=1920:
                        cap.set(cv2.CAP_PROP_FOURCC,cv2.VideoWriter_fourcc(*(compression if compression in ('MJPG','YUY2') else 'MJPG')))
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH,width)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT,height)
                    cap.set(cv2.CAP_PROP_FPS,fps)
                    # DirectShow can reopen the stream when FPS changes.
                    # Reassert compression after the final format change.
                    if hd and compression!='YUY2' and (name=='DirectShow' or name=='Default'):
                        cap.set(cv2.CAP_PROP_FOURCC,cv2.VideoWriter_fourcc(*'MJPG'))
                if mode!='Camera default':
                    if exposure is not None:
                        cap.set(cv2.CAP_PROP_AUTO_EXPOSURE,0)
                        cap.set(cv2.CAP_PROP_EXPOSURE,exposure)
                    cap.set(cv2.CAP_PROP_BUFFERSIZE,1)
                for _ in range(3):
                    if cancelled():
                        return None,None,None
                    ok,frame=cap.read()
                    if ok and frame is not None:
                        # A driver can accept set() but still return VGA.
                        if hd and requested and frame.shape[:2]!=(height,width):
                            continue
                        keep=True
                        return cap,frame,time.monotonic()
            except getattr(cv2,'error',RuntimeError):
                if not hd or requested is None:
                    raise
            finally:
                if not keep:
                    cap.release()
    return None,None,None


def native_input(frame):
    """Keep all camera pixels and report dimensions in width, height order."""
    height, width = frame.shape[:2]
    return frame, (width, height)
