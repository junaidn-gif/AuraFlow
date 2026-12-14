"""Bounded local diagnostics. No camera frames, coordinates, or hand profiles are retained."""
from collections import deque
import math
import platform
import os
import statistics


def percentile(values, q):
    if not values:
        return None
    ordered=sorted(values)
    return round(ordered[max(0,math.ceil(len(ordered)*q)-1)],2)


class LiveDiagnostics:
    def __init__(self, capacity=1800):
        self.samples=deque(maxlen=capacity)
        self.last=None
        self.background_frames=0
        self.pointer_recoveries=0
        self.drag_watchdog_releases=0
        self.max_tick_gap_ms=0.0

    def tick_gap(self,seconds):
        if math.isfinite(seconds): self.max_tick_gap_ms=max(self.max_tick_gap_ms,seconds*1000)

    def frame(self, stamp, received, fps, capture, inference, hands, timing=None):
        if not math.isfinite(stamp) or not math.isfinite(received):
            return
        gap=None if self.last is None else max(0,(stamp-self.last)*1000)
        self.last=stamp
        timing=timing or {}
        safe_timing={k:v for k,v in timing.items() if k in ('capture_fps','capture_sequence','capture_overwritten','inference_ms','processing_ms','queue_ms','gpu_roi_frame') and isinstance(v,(int,float)) and math.isfinite(v)}
        self.samples.append(dict(stamp=stamp, age=max(0,(received-stamp)*1000), timing=safe_timing,
            gap=gap, fps=fps, capture=tuple(capture), inference=tuple(inference),
            hands=hands, moves=0, drag_moves=0, clicks=0, blocked=False, paused=False))

    def actions(self, actions):
        if not self.samples:
            return
        row=self.samples[-1]
        row['moves']+=sum(a.name=='move' for a in actions)
        row['drag_moves']+=sum(a.name=='drag_move' for a in actions)
        row['clicks']+=sum(a.name in ('click','drag_down') for a in actions)

    def block(self, paused=False):
        if self.samples:
            self.samples[-1]['paused' if paused else 'blocked']=True

    def summary(self):
        rows=list(self.samples)
        if not rows:
            return {'frames':0, 'note':'No live camera samples recorded.'}
        gaps=[r['gap'] for r in rows[1:] if r['gap'] is not None]
        ages=[r['age'] for r in rows]
        duration=max(0,rows[-1]['stamp']-rows[0]['stamp'])
        timings=[r['timing'] for r in rows]
        values=lambda key:[r[key] for r in timings if key in r]
        captured=values('capture_sequence'); overwritten=values('capture_overwritten')
        return {'frames':len(rows),'sample_seconds':round(duration,2),
            'camera_capture_fps':round((captured[-1]-captured[0])/duration,2) if len(captured)>1 and duration else None,
            'capture_frames_overwritten':overwritten[-1]-overwritten[0] if len(overwritten)>1 else None,
            'inference_p50_ms':percentile(values('inference_ms'),.5),
            'inference_p95_ms':percentile(values('inference_ms'),.95),
            'processing_p50_ms':percentile(values('processing_ms'),.5),
            'processing_p95_ms':percentile(values('processing_ms'),.95),
            'capture_queue_p95_ms':percentile(values('queue_ms'),.95),
            'gpu_roi_frames':sum(values('gpu_roi_frame')),
            'background_frames':self.background_frames,
            'pointer_recoveries':self.pointer_recoveries,
            'drag_watchdog_releases':self.drag_watchdog_releases,
            'max_ui_tick_gap_ms':round(self.max_tick_gap_ms,2),
            'processed_fps':round((len(rows)-1)/duration,2) if duration else None,
            'frame_gap_p50_ms':percentile(gaps,.5),'frame_gap_p95_ms':percentile(gaps,.95),
            'frame_gaps_over_100ms':sum(g>100 for g in gaps),
            'capture_read_to_gui_p50_ms':percentile(ages,.5),
            'capture_read_to_gui_p95_ms':percentile(ages,.95),
            'last_capture_resolution':list(rows[-1]['capture']),
            'last_tracking_resolution':list(rows[-1]['inference']),
            'frames_with_detected_hand':sum(r['hands']>0 for r in rows),
            'verification_blocked_frames':sum(r['blocked'] for r in rows),
            'paused_frames':sum(r['paused'] for r in rows),
            'pointer_move_commands':sum(r['moves'] for r in rows),
            'drag_move_commands':sum(r['drag_moves'] for r in rows),
            'click_or_press_commands':sum(r['clicks'] for r in rows),
            'note':'Timing starts after camera read; excludes sensor exposure, driver buffering and OS display latency. Commands are not proof of physical click accuracy.'}

def system_summary():
    return {'os':platform.system(),'os_release':platform.release(),
            'architecture':platform.machine(),'logical_cpu_count':os.cpu_count()}
