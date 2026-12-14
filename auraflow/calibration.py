"""Local, explicit cursor calibration; no coordinates persisted."""
import math
from statistics import median

def quantile(values,q):
    a=sorted(values)
    return a[round((len(a)-1)*q)]

def clamp(x,lo,hi):
    return max(lo,min(hi,x))

def adaptive_smoothing(base, live):
    """Keep the slider as baseline. Live estimates are centered at 75 ms."""
    return clamp(base + clamp(live-.075,-.02,.035),0,.30) if base else 0


def recommend(steady,sweep,vertical=None):
    if vertical is None:
        vertical=sweep
    if len(vertical)<20:
        raise ValueError('Too few vertical samples. Keep pointing with the same hand and retry.')
    if len(steady)<12 or len(sweep)<20:
        raise ValueError('Not enough valid pointing samples. Keep one hand visible and retry.')
    dx=quantile([p[0] for p in sweep],.95)-quantile([p[0] for p in sweep],.05)
    dy=quantile([p[1] for p in vertical],.95)-quantile([p[1] for p in vertical],.05)
    if min(dx,dy)<.035:
        raise ValueError('Move through a wider comfortable range horizontally and vertically.')
    cx=median(p[0] for p in steady); cy=median(p[1] for p in steady)
    jitter=median(math.hypot(p[0]-cx,p[1]-cy) for p in steady)
    if jitter>.018 or jitter>.12*min(dx,dy):
        raise ValueError('Too much movement during the steady step. Rest your elbow and retry.')
    # Leave a small margin for reaching the screen edges.
    gx=clamp(.95/dx,.5,10); gy=clamp(.95/dy,.5,10)
    # Estimate how much stationary movement is amplified on screen.
    noise=median(math.hypot((x-cx)*gx,(y-cy)*gy) for x,y in steady)
    gain=clamp(math.sqrt(gx*gy),.5,5)
    return {'cursor_gain':gain,'cursor_gain_x':clamp(gx/gain,.5,2),
            'cursor_gain_y':clamp(gy/gain,.5,2),
            'cursor_smooth':clamp(.045+noise*6,.045,.16)}

class Calibration:
    def __init__(self):
        self.phase='idle'
        self.hand=None
        self.source=None
        self.steady=[]
        self.sweep=[]
        self.vertical=[]
        self.palms=[]

    def reference(self):
        return median(self.palms) if len(self.palms)>=12 else 0.

    def observe(self,pose):
        if self.phase not in ('steady','sweep','vertical') or pose.kind!='point' or pose.ratio<=.55: return
        source=pose.screen_fingertip is not None
        xy=pose.motion_tip or (pose.screen_fingertip if source else pose.fingertip)
        if xy is None or not all(math.isfinite(v) and 0<=v<=1 for v in xy): return
        if self.hand is None: self.hand=pose.hand; self.source=source
        if pose.hand!=self.hand or source!=self.source: return
        samples=getattr(self,self.phase)
        if len(samples)<600:
            samples.append(tuple(xy))
            if self.phase=='steady' and pose.palm_size and math.isfinite(pose.palm_size):
                self.palms.append(pose.palm_size)
