"""Opt-in camera throughput benchmark. No gestures or images are stored."""
from dataclasses import dataclass, asdict
import math
import time
from statistics import median
from .camera_devices import backend_index
from .smart_precision import precision_rank


@dataclass(frozen=True)
class CameraTrial:
    backend: str
    width: int
    height: int
    fps: int
    fourcc: str


def trials(backend='Auto', compression='Auto', windows=True, device_indices=None):
    backends=['DirectShow','Media Foundation'] if windows else ['Default']
    if backend in backends:
        backends=[backend]
    formats=['MJPG','YUY2'] if compression=='Auto' else [compression]
    if device_indices is not None:
        backends=[b for b in backends if b in device_indices]
    # Include native Full HD and high-FPS HD for USB webcams.
    profiles=[(1280,720,60),(1280,720,30),(1920,1080,30),(1920,1080,60),(640,480,30),(640,480,60)]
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


def quick_enough(record):
    """A usable HD stream at approximately 30 FPS or better.

    This is a stopping threshold, not proof of the globally fastest mode.
    """
    return (record['width']>=1280 and record['height']>=720 and
            record['fps']>=28 and record['gap_p95_ms']<=55)


def profile_group(trial):
    return trial.width,trial.height,trial.fps


def negotiated_properties(cv2,cap):
    try:
        code=int(cap.get(cv2.CAP_PROP_FOURCC))
        fourcc=''.join(chr((code>>(8*i))&255) for i in range(4))
        if not all(32<=ord(c)<=126 for c in fourcc): fourcc=None
    except (TypeError,ValueError,OverflowError): fourcc=None
    try:
        fps=float(cap.get(cv2.CAP_PROP_FPS))
        if not math.isfinite(fps) or fps<=0: fps=None
    except (TypeError,ValueError): fps=None
    result={'driver_fourcc':fourcc,'driver_fps':fps}
    for key,name in [('brightness','CAP_PROP_BRIGHTNESS'),('exposure','CAP_PROP_EXPOSURE'),('auto_exposure','CAP_PROP_AUTO_EXPOSURE'),('focus','CAP_PROP_FOCUS'),('autofocus','CAP_PROP_AUTOFOCUS')]:
        try:
            value=float(cap.get(getattr(cv2,name)))
            result[key]=value if math.isfinite(value) else None
        except (AttributeError,TypeError,ValueError): result[key]=None
    return result


def configure(cv2,cap,trial,exposure=None):
    cap.set(cv2.CAP_PROP_FOURCC,cv2.VideoWriter_fourcc(*trial.fourcc))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH,trial.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT,trial.height)
    cap.set(cv2.CAP_PROP_FPS,trial.fps)
    cap.set(cv2.CAP_PROP_BUFFERSIZE,1)
    # Optional, driver-dependent Windows exposure control. Leave untouched by default.
    if exposure is not None:
        cap.set(cv2.CAP_PROP_AUTO_EXPOSURE,0)
        cap.set(cv2.CAP_PROP_EXPOSURE,exposure)



def exposure_quality(frame):
    import numpy as np
    small=frame[::8,::8].astype(np.float32)
    gray=small.mean(axis=2) if small.ndim==3 else small
    return float(gray.mean()),float(np.percentile(gray,90)-np.percentile(gray,10))


def acceptable_exposure(candidate, baseline):
    return (candidate['fps']>=baseline['fps']*1.12 and
            40<=candidate['brightness']<=210 and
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


def motion_exposure_ok(candidate,baseline):
    # Prefer a shorter verified shutter even if FPS was already adequate.
    # Scene brightness/contrast are safeguards, not proof of hand sharpness.
    return (candidate['fps']>=max(10,baseline['fps']*.90) and
            max(40,baseline['brightness']*.60)<=candidate['brightness']<=210 and
            candidate['contrast']>=max(18,baseline['contrast']*.50) and
            candidate['gap_p95_ms']<=baseline['gap_p95_ms']*1.25)


def optimize_exposure(cv2,cap,cancelled,clock,motion=False):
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
        for value in ((-6,-7,-8) if motion else (-5,-6,-7)):
            if cancelled(): break
            # Windows drivers may reject the generic auto-exposure control but
            # still accept an explicit manual exposure via CAP_PROP_EXPOSURE.
            cap.set(cv2.CAP_PROP_AUTO_EXPOSURE,0)
            if not cap.set(cv2.CAP_PROP_EXPOSURE,value): continue
            actual=cap.get(cv2.CAP_PROP_EXPOSURE)
            if not math.isfinite(actual) or abs(actual-value)>.6: continue
            measured=probe_exposure(cv2,cap,cancelled,clock)
            if measured:
                measured['value']=value; audit['trials'].append(measured)
                if motion:
                    if motion_exposure_ok(measured,baseline) and (best is None or value<best['value']): best=measured
                elif acceptable_exposure(measured,baseline) and (best is None or measured['fps']>best['fps']): best=measured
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
             clock=time.perf_counter,device_indices=None,motion_exposure=False,thorough=False,precision=False):
    """Measure real read cadence; release each probe before opening the next.

    Return a freshly opened winning handle, first frame, timestamp and audit.
    Driver reads may block longer than the nominal trial duration.
    """
    names={'Default':cv2.CAP_ANY}
    if windows:
        names.update({'DirectShow':cv2.CAP_DSHOW,'Media Foundation':cv2.CAP_MSMF})
    options=trials(backend,compression,windows,device_indices)
    if precision:
        # Try the common USB webcam's compressed 720p30 first; avoid
        # wasting time requesting 60 FPS or uncompressed Full HD initially.
        priority={(1280,720,30):0,(1280,720,60):1,(1920,1080,30):2,(640,480,30):3,(640,480,60):4,(1920,1080,60):5}
        options.sort(key=lambda t:(priority[profile_group(t)],t.fourcc!='MJPG',t.backend!='Media Foundation'))
    records=[]
    winners=[]
    attempted=0
    for i,trial in enumerate(options):
        if cancelled(): break
        if not thorough and winners:
            # Compare both available Windows backends for the same requested
            # mode before stopping at a good result. 720p60 is tried first.
            if i and profile_group(trial)!=profile_group(options[i-1]) and any(quick_enough(r) for r,_ in winners):
                break
        attempted+=1
        progress(f'{"Full" if thorough else "Quick"} camera search {i+1}/{len(options)} · {trial.backend} · {trial.fourcc} · {trial.width}×{trial.height}/{trial.fps}')
        cap=None
        try:
            cap=cv2.VideoCapture(backend_index(index,trial.backend,device_indices),names[trial.backend])
            if not cap.isOpened(): continue
            configure(cv2,cap,trial,exposure)
            stamps=[]
            start=clock()
            width=height=0
            warmup=8 if thorough else 5
            failures=0
            while not cancelled() and clock()-start<(3.5 if thorough else 2.5) and len(stamps)<(45 if thorough else 20):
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
            record.update(negotiated_properties(cv2,cap))
            # Tiny streams cannot reliably support hand detection.
            if width>=320 and height>=240:
                records.append(record)
                winners.append((record,trial))
        except Exception:
            continue
        finally:
            if cap is not None: cap.release()
    for record,trial in sorted(winners,key=lambda item:(precision_rank if precision else rank)(item[0]),reverse=True):
        if cancelled(): break
        cap=None
        keep=False
        exposure_audit=None
        try:
            cap=cv2.VideoCapture(backend_index(index,trial.backend,device_indices),names[trial.backend])
            if not cap.isOpened(): continue
            configure(cv2,cap,trial,exposure)
            exposure_audit=None
            if (auto_exposure or motion_exposure) and exposure is None:
                progress('Checking exposure · keep lighting steady')
                exposure_audit=optimize_exposure(cv2,cap,cancelled,clock,motion=motion_exposure)
            # Validate the reopened stream; one successful read is not proof
            # that the negotiated mode or speed matches the benchmark.
            stamps=[]; start=clock(); warmup=5; frame=None
            while not cancelled() and clock()-start<2.2 and len(stamps)<12:
                ok,frame=cap.read()
                if not ok or frame is None: break
                if frame.shape[:2]!=(record['height'],record['width']): break
                if warmup: warmup-=1; continue
                stamps.append(clock())
            actual=measure(stamps)
            if not cancelled() and frame is not None and actual and actual['fps']>=record['fps']*.80 and frame.shape[:2]==(record['height'],record['width']):
                keep=True
                return cap,frame,time.monotonic(),{'selected':record,'trials':records,'manual_exposure':exposure,'exposure_optimization':exposure_audit,'reopen_validation':actual,
                    'search_mode':'full' if thorough else 'quick','attempted_profiles':attempted,'available_profiles':len(options)}
        except Exception:
            continue
        finally:
            if cap is not None and not keep:
                try:
                    audit=locals().get('exposure_audit') or {}
                    if audit.get('selected') is not None:
                        if audit.get('original_value') is not None: cap.set(cv2.CAP_PROP_EXPOSURE,audit['original_value'])
                        if audit.get('original_auto') is not None: cap.set(cv2.CAP_PROP_AUTO_EXPOSURE,audit['original_auto'])
                finally: cap.release()
    if not thorough and attempted<len(options) and not cancelled():
        progress('Quick profile could not reopen · trying full search')
        return optimize(cv2,index,windows,backend,compression,exposure,auto_exposure,cancelled,progress,clock,device_indices,motion_exposure,thorough=True,precision=precision)
    return None,None,None,{'selected':None,'trials':records,'manual_exposure':exposure,
        'search_mode':'full' if thorough else 'quick','attempted_profiles':attempted,'available_profiles':len(options)}
