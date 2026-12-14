"""Optional driver controls, never an image filter or camera benchmark."""
import math

def read_property(cv2,cap,name):
    try:
        value=float(cap.get(getattr(cv2,name)))
        return value if math.isfinite(value) else None
    except Exception:
        return None

def write_property(cv2,cap,name,value):
    try:
        return bool(cap.set(getattr(cv2,name),float(value)))
    except Exception:
        return False

def valid_controls(values):
    result={}
    if not isinstance(values,dict): return result
    for key,lo,hi in [('brightness',-10000,10000),('exposure',-10,-3)]:
        value=values.get(key)
        if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and lo<=value<=hi:
            result[key]=float(value)
    return result

def apply_controls(cv2,cap,values):
    """Return original values and readbacks. Only explicit overrides write."""
    values=valid_controls(values)
    original={}; results={}
    if 'brightness' in values:
        original['brightness']=read_property(cv2,cap,'CAP_PROP_BRIGHTNESS')
        accepted=write_property(cv2,cap,'CAP_PROP_BRIGHTNESS',values['brightness'])
        actual=read_property(cv2,cap,'CAP_PROP_BRIGHTNESS')
        results['brightness']=dict(requested=values['brightness'],actual=actual,accepted=accepted,
                                  matched=accepted and actual is not None and abs(actual-values['brightness'])<=.5)
    if 'exposure' in values:
        original['exposure']=read_property(cv2,cap,'CAP_PROP_EXPOSURE')
        original['auto_exposure']=read_property(cv2,cap,'CAP_PROP_AUTO_EXPOSURE')
        auto_accepted=write_property(cv2,cap,'CAP_PROP_AUTO_EXPOSURE',0)
        accepted=write_property(cv2,cap,'CAP_PROP_EXPOSURE',values['exposure'])
        actual=read_property(cv2,cap,'CAP_PROP_EXPOSURE')
        results['exposure']=dict(requested=values['exposure'],actual=actual,accepted=accepted,
                               matched=accepted and actual is not None and abs(actual-values['exposure'])<=.5,
                               manual_mode_accepted=auto_accepted)
    return original,results

def restore_controls(cv2,cap,original):
    """Best effort: restore the state before this capture session, not a factory reset."""
    for key,name in [('brightness','CAP_PROP_BRIGHTNESS'),('exposure','CAP_PROP_EXPOSURE'),('auto_exposure','CAP_PROP_AUTO_EXPOSURE')]:
        value=original.get(key)
        # A negative auto flag often means the backend does not expose it.
        if value is not None and not (key=='auto_exposure' and value<0):
            write_property(cv2,cap,name,value)
