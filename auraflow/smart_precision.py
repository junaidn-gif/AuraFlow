"""Conservative automatic precision policy; manual preferences stay intact."""
import math

def camera_options():
    return dict(backend='Auto',compression='Auto',exposure=None,
                auto_exposure=False,motion_exposure=True,precision=True)

def precision_rank(record):
    fps=record['fps']; gap=record['gap_p95_ms']
    # Stable delivery beats extra pixels. Once 28 FPS is reached, prefer
    # more detail up to HD, and compressed formats if otherwise equivalent.
    stable=fps>=28 and gap<=55
    pixels=min(record['width']*record['height'],1280*720)
    return (stable,round(fps/3),-round(gap/8),pixels,
            record.get('driver_fourcc')=='MJPG',fps)

class DistanceGain:
    """Filter apparent palm size. Apply the multiplier only to future motion."""
    def __init__(self):
        from collections import deque
        self.samples=deque(maxlen=5)
        self.gain=1.

    def observe(self,reference,size,dt):
        from statistics import median
        if not reference or not math.isfinite(reference) or reference<=0:
            self.gain=1.
            self.samples.clear()
        elif size and math.isfinite(size) and size>0:
            self.samples.append(size)
            if len(self.samples)>=3:
                target=max(.5,min(2.,reference/median(self.samples)))
                if abs(target-self.gain)>.015*self.gain:
                    self.gain+=(target-self.gain)*(1-math.exp(-dt/.18))
        return self.gain


class NoiseAdaptive:
    """Estimate small alternating fingertip motion, never learn from pinches."""
    def __init__(self):
        self.reset()
    def reset(self):
        self.last=None
        self.delta=None
        self.noise=.0015
    def observe(self,xy,hand,source,now):
        if self.last is not None:
            old,old_hand,old_source,stamp=self.last
            dt=now-stamp
            if hand==old_hand and source==old_source and 0<dt<=.12:
                delta=(xy[0]-old[0],xy[1]-old[1])
                size=math.hypot(*delta)
                if self.delta is not None and size<.006 and math.hypot(*self.delta)<.006:
                    if sum(x*y for x,y in zip(delta,self.delta))<0:
                        self.noise=.97*self.noise+.03*size
                self.delta=delta
            else:
                self.delta=None
        self.last=(xy,hand,source,now)
        return max(.055,min(.14,.045+20*self.noise))
