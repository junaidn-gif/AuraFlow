"""Local, explicit cursor calibration; no coordinates persisted."""
import math
from statistics import median

def quantile(values,q):
    a=sorted(values)
    return a[round((len(a)-1)*q)]

def clamp(x,lo,hi):
    return max(lo,min(hi,x))

def recommend(steady,sweep):
    if len(steady)<12 or len(sweep)<20:
        raise ValueError('Not enough valid pointing samples. Keep one hand visible and retry.')
    dx=quantile([p[0] for p in sweep],.95)-quantile([p[0] for p in sweep],.05)
    dy=quantile([p[1] for p in sweep],.95)-quantile([p[1] for p in sweep],.05)
    if min(dx,dy)<.035:
        raise ValueError('Move through a wider comfortable range horizontally and vertically.')
    cx=median(p[0] for p in steady); cy=median(p[1] for p in steady)
    jitter=median(math.hypot(p[0]-cx,p[1]-cy) for p in steady)
    gx=clamp(.75/dx,.5,10); gy=clamp(.75/dy,.5,10)
    gain=clamp(math.sqrt(gx*gy),.5,5)
    return {'cursor_gain':gain,'cursor_gain_x':clamp(gx/gain,.5,2),
            'cursor_gain_y':clamp(gy/gain,.5,2),
            'cursor_smooth':clamp(.045+jitter*12,.045,.16)}

class Calibration:
    def __init__(self):
        self.phase='idle'
        self.hand=None
        self.source=None
        self.steady=[]
        self.sweep=[]

    def observe(self,pose):
        if self.phase not in ('steady','sweep') or pose.kind!='point' or pose.ratio<=.55: return
        source=pose.screen_fingertip is not None
        xy=pose.screen_fingertip if source else pose.fingertip
        if xy is None or not all(math.isfinite(v) and 0<=v<=1 for v in xy): return
        if self.hand is None: self.hand=pose.hand; self.source=source
        if pose.hand!=self.hand or source!=self.source: return
        samples=getattr(self,self.phase)
        if len(samples)<600: samples.append(tuple(xy))
