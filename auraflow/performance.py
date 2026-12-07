"""Camera negotiation and measured, conservative processing adaptation."""
import math


CAMERA_PROFILES = {
    'Auto': (1280,720,60),
    'Low': (640,480,30),
    'Balanced': (640,480,30),
    'High': (1280,720,60),
}


def profile(name):
    return CAMERA_PROFILES.get(name, CAMERA_PROFILES['Auto'])


def inference_size(width,height,long_edge):
    scale=min(1.0,long_edge/max(width,height))
    return max(1,round(width*scale)),max(1,round(height*scale))


class PerformancePolicy:
    """Measure inference cost, not advertised CPU/RAM or camera FPS.

    Auto lowers inference resolution during sustained overload and restores
    detail conservatively. Manual modes retain their chosen resolution cap.
    """
    def __init__(self, mode='Auto'):
        self.mode=mode if mode in CAMERA_PROFILES else 'Auto'
        self.levels=(480,640,960,1280)
        self.index={'Low':0,'Balanced':1,'High':3,'Auto':2}[self.mode]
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
        if self.mode!='Auto' or self.count<20:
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
