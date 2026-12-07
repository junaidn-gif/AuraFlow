"""Opt-in camera throughput benchmark. No gestures or images are stored."""
from dataclasses import dataclass, asdict
import math
import time
from statistics import median


@dataclass(frozen=True)
class CameraTrial:
    backend: str
    width: int
    height: int
    fps: int
    fourcc: str


def trials(backend='Auto', compression='Auto', windows=True):
    backends=['DirectShow','Media Foundation'] if windows else ['Default']
    if backend in backends:
        backends=[backend]
    formats=['MJPG','YUY2'] if compression=='Auto' else [compression]
    # Favor common modes, then test higher throughput / detail. No 4K.
    profiles=[(640,480,30),(640,480,60),(1280,720,30),(1280,720,60)]
    return [CameraTrial(b,w,h,f,fmt) for w,h,f in profiles for b in backends
            for fmt in formats if fmt!='YUY2' or f==30]


def measure(stamps):
    if len(stamps)<5 or stamps[-1]<=stamps[0]:
        return None
    gaps=sorted((b-a)*1000 for a,b in zip(stamps,stamps[1:]))
    return {'fps':round((len(stamps)-1)/(stamps[-1]-stamps[0]),2),
            'gap_p95_ms':round(gaps[math.ceil(.95*len(gaps))-1],2)}


def rank(record):
    # Near-identical rates: prefer stable delivery, then higher native detail.
    # The primary goal is genuinely delivered frames, not driver advertised FPS.
    return (round(record['fps']/2),-round(record['gap_p95_ms']/5),
            record['width']*record['height'],record['fps'])


def configure(cv2,cap,trial,exposure=None):
    cap.set(cv2.CAP_PROP_FOURCC,cv2.VideoWriter_fourcc(*trial.fourcc))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH,trial.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT,trial.height)
    cap.set(cv2.CAP_PROP_FPS,trial.fps)
    cap.set(cv2.CAP_PROP_BUFFERSIZE,1)
    # Optional, driver-dependent Windows exposure control. Leave untouched by default.
    if exposure is not None:
        cap.set(cv2.CAP_PROP_AUTO_EXPOSURE,.25)
        cap.set(cv2.CAP_PROP_EXPOSURE,exposure)


def optimize(cv2,index,windows=True,backend='Auto',compression='Auto',
             exposure=None,cancelled=lambda:False,progress=lambda text:None,
             clock=time.monotonic):
    """Measure real read cadence; release each probe before opening the next.

    Return a freshly opened winning handle, first frame, timestamp and audit.
    Driver reads may block longer than the nominal trial duration.
    """
    names={'Default':cv2.CAP_ANY}
    if windows:
        names.update({'DirectShow':cv2.CAP_DSHOW,'Media Foundation':cv2.CAP_MSMF})
    options=trials(backend,compression,windows)
    records=[]
    winners=[]
    for i,trial in enumerate(options):
        if cancelled(): break
        progress(f'Optimizing camera {i+1}/{len(options)} · {trial.backend} · {trial.fourcc} · {trial.width}×{trial.height}/{trial.fps}')
        cap=None
        try:
            cap=cv2.VideoCapture(index,names[trial.backend])
            if not cap.isOpened(): continue
            configure(cv2,cap,trial,exposure)
            stamps=[]
            start=clock()
            width=height=0
            warmup=4
            failures=0
            while not cancelled() and clock()-start<2.5 and len(stamps)<32:
                ok,frame=cap.read()
                stamp=clock()
                if not ok or frame is None:
                    failures+=1
                    if failures>=3: break
                    continue
                if warmup:
                    warmup-=1
                    continue
                height,width=frame.shape[:2]
                stamps.append(stamp)
            metrics=measure(stamps)
            if metrics is None: continue
            record=dict(request=asdict(trial),width=width,height=height,**metrics)
            # Tiny streams cannot reliably support hand detection.
            if width>=320 and height>=240:
                records.append(record)
                winners.append((record,trial))
        except Exception:
            continue
        finally:
            if cap is not None: cap.release()
    for record,trial in sorted(winners,key=lambda item:rank(item[0]),reverse=True):
        if cancelled(): break
        cap=None
        keep=False
        try:
            cap=cv2.VideoCapture(index,names[trial.backend])
            if not cap.isOpened(): continue
            configure(cv2,cap,trial,exposure)
            for _ in range(5):
                if cancelled(): break
                ok,frame=cap.read()
                if ok and frame is not None:
                    keep=True
                    return cap,frame,clock(),{'selected':record,'trials':records,'manual_exposure':exposure}
        except Exception:
            continue
        finally:
            if cap is not None and not keep: cap.release()
    return None,None,None,{'selected':None,'trials':records,'manual_exposure':exposure}
