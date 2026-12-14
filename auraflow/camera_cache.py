"""Cache only the camera configuration and benchmark numbers, not frames."""
import hashlib
import json
import math
import time
from .camera_optimizer import CameraTrial, trials, configure, measure, exposure_quality
from .camera_devices import backend_index


def cache_key(index,options,identity=None):
    # Change schema version when capture negotiation changes incompatibly.
    relevant={k:options.get(k) for k in ('backend','compression','exposure','auto_exposure','motion_exposure','precision')}
    payload=json.dumps([2,index if identity is None else identity,relevant],sort_keys=True,separators=(',',':'))
    return 'camera_profiles/v2/'+hashlib.sha256(payload.encode()).hexdigest()[:24]


def cache_record(audit):
    if not isinstance(audit,dict) or not isinstance(audit.get('selected'),dict):
        return None
    selected=audit['selected']
    exposure=audit.get('exposure_optimization') or {}
    return {'selected':selected,'auto_value':exposure.get('selected'),
            'exposure_trials':exposure.get('trials',[]),'trials':audit.get('trials',[]),
            'search_mode':audit.get('search_mode'),'attempted_profiles':audit.get('attempted_profiles'),
            'available_profiles':audit.get('available_profiles')}


def valid_record(record, options, windows):
    try:
        selected=record['selected']
        trial=CameraTrial(**selected['request'])
        if trial not in trials(options.get('backend','Auto'),options.get('compression','Auto'),windows,options.get('device_indices')):
            return False
        width,height,fps=selected['width'],selected['height'],selected['fps']
        if not (320<=width<=1920 and 240<=height<=1080 and math.isfinite(fps) and 5<=fps<=120):
            return False
        value=record.get('auto_value')
        if value is not None and (value not in (-5,-6,-7,-8) or not (options.get('auto_exposure') or options.get('motion_exposure')) or options.get('exposure') is not None):
            return False
        return True
    except (TypeError,ValueError,KeyError,AttributeError):
        return False


def open_cached(cv2,index,record,options,windows,cancelled=lambda:False,clock=time.perf_counter):
    """One short live check; if it fails, caller performs normal optimization."""
    if cancelled() or not valid_record(record,options,windows):
        return None,None,None,None
    selected=record['selected']; trial=CameraTrial(**selected['request'])
    names={'Default':cv2.CAP_ANY}
    if windows: names.update({'DirectShow':cv2.CAP_DSHOW,'Media Foundation':cv2.CAP_MSMF})
    cap=None; keep=False; exposure_audit=None
    try:
        cap=cv2.VideoCapture(backend_index(index,trial.backend,options.get('device_indices')),names[trial.backend])
        if not cap.isOpened(): return None,None,None,None
        configure(cv2,cap,trial,options.get('exposure'))
        value=record.get('auto_value')
        if value is not None:
            old_auto=cap.get(cv2.CAP_PROP_AUTO_EXPOSURE)
            old_value=cap.get(cv2.CAP_PROP_EXPOSURE)
            exposure_audit={'selected':value,'original_auto':old_auto if math.isfinite(old_auto) else None,
                            'original_value':old_value if math.isfinite(old_value) else None,
                            'trials':record.get('exposure_trials',[]),'cached':True}
            cap.set(cv2.CAP_PROP_AUTO_EXPOSURE,0)
            if not cap.set(cv2.CAP_PROP_EXPOSURE,value):
                return None,None,None,None
            actual=cap.get(cv2.CAP_PROP_EXPOSURE)
            if not math.isfinite(actual) or abs(actual-value)>.6: return None,None,None,None
        stamps=[]; start=clock(); warmup=3; frame=None
        while not cancelled() and clock()-start<1.8 and len(stamps)<9:
            ok,frame=cap.read(); stamp=clock()
            if not ok or frame is None: return None,None,None,None
            if frame.shape[:2]!=(selected['height'],selected['width']): return None,None,None,None
            if warmup: warmup-=1; continue
            stamps.append(stamp)
        metrics=measure(stamps)
        if cancelled() or not metrics or metrics['fps']<selected['fps']*.80:
            return None,None,None,None
        if exposure_audit is not None:
            brightness,contrast=exposure_quality(frame)
            if not (40<=brightness<=210 and contrast>=18): return None,None,None,None
        audit={'selected':selected,'trials':record.get('trials',[]),'manual_exposure':options.get('exposure'),
               'exposure_optimization':exposure_audit,'startup_source':'cached','cache_validation':metrics,
               'search_mode':record.get('search_mode'),'attempted_profiles':record.get('attempted_profiles'),
               'available_profiles':record.get('available_profiles')}
        keep=True
        return cap,frame,time.monotonic(),audit
    except Exception:
        return None,None,None,None
    finally:
        if cap is not None and not keep:
            try:
                if exposure_audit is not None:
                    if exposure_audit['original_value'] is not None: cap.set(cv2.CAP_PROP_EXPOSURE,exposure_audit['original_value'])
                    if exposure_audit['original_auto'] is not None: cap.set(cv2.CAP_PROP_AUTO_EXPOSURE,exposure_audit['original_auto'])
            finally:
                cap.release()
