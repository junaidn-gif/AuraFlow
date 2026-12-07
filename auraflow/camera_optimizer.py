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



def exposure_quality(frame):
    import numpy as np
    small=frame[::8,::8].astype(np.float32)
    gray=small.mean(axis=2) if small.ndim==3 else small
    return float(gray.mean()),float(np.percentile(gray,90)-np.percentile(gray,10))


def acceptable_exposure(candidate, baseline):
    return (candidate['fps']>=baseline['fps']*1.12 and
            candidate['brightness']>=max(40,baseline['brightness']*.65) and
            candidate['contrast']>=max(18,baseline['contrast']*.55) and
            candidate['gap_p95_ms']<=baseline['gap_p95_ms']*1.10)


def probe_exposure(cv2,cap,cancelled,clock):
    stamps=[]; brightness=[]; contrast=[]
    start=clock(); warmup=5
    while not cancelled() and clock()-start<2.5 and len(stamps)<30:
        ok,frame=cap.read(); stamp=clock()
        if not ok or frame is None: break
        if warmup: warmup-=1; continue
        b,c=exposure_quality(frame)
        brightness.append(b); contrast.append(c); stamps.append(stamp)
    metrics=measure(stamps)
    if metrics is not None:
        metrics.update(brightness=round(median(brightness),2),contrast=round(median(contrast),2))
    return metrics


def optimize_exposure(cv2,cap,cancelled,clock):
    # Probe only when explicitly enabled. Driver controls are best-effort.
    audit={'selected':None,'trials':[]}
    original_auto=cap.get(cv2.CAP_PROP_AUTO_EXPOSURE)
    original_value=cap.get(cv2.CAP_PROP_EXPOSURE)
    audit['original_auto']=original_auto if math.isfinite(original_auto) else None
    audit['original_value']=original_value if math.isfinite(original_value) else None
    baseline=probe_exposure(cv2,cap,cancelled,clock)
    audit['baseline']=baseline
    if not baseline or cancelled(): return audit
    best=None
    try:
        for value in (-5,-6,-7):
            if cancelled(): break
            if not cap.set(cv2.CAP_PROP_AUTO_EXPOSURE,.25): break
            if not cap.set(cv2.CAP_PROP_EXPOSURE,value): continue
            actual=cap.get(cv2.CAP_PROP_EXPOSURE)
            if not math.isfinite(actual) or abs(actual-value)>.6: continue
            measured=probe_exposure(cv2,cap,cancelled,clock)
            if measured:
                measured['value']=value; audit['trials'].append(measured)
                if acceptable_exposure(measured,baseline) and (best is None or measured['fps']>best['fps']): best=measured
        if best is not None and not cancelled() and cap.set(cv2.CAP_PROP_EXPOSURE,best['value']):
            actual=cap.get(cv2.CAP_PROP_EXPOSURE)
            if math.isfinite(actual) and abs(actual-best['value'])<=.6: audit['selected']=best['value']
    finally:
        if audit['selected'] is None:
            if math.isfinite(original_value): cap.set(cv2.CAP_PROP_EXPOSURE,original_value)
            if math.isfinite(original_auto): audit['restored_auto']=bool(cap.set(cv2.CAP_PROP_AUTO_EXPOSURE,original_auto))
    return audit

def optimize(cv2,index,windows=True,backend='Auto',compression='Auto',
             exposure=None,auto_exposure=False,cancelled=lambda:False,progress=lambda text:None,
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
            exposure_audit=None
            if auto_exposure and exposure is None:
                progress('Checking exposure · keep lighting steady')
                exposure_audit=optimize_exposure(cv2,cap,cancelled,clock)
            for _ in range(5):
                if cancelled(): break
                ok,frame=cap.read()
                if ok and frame is not None:
                    keep=True
                    return cap,frame,clock(),{'selected':record,'trials':records,'manual_exposure':exposure,'exposure_optimization':exposure_audit}
        except Exception:
            continue
        finally:
            if cap is not None and not keep: cap.release()
    return None,None,None,{'selected':None,'trials':records,'manual_exposure':exposure}
