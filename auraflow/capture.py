"""Capture and inference run independently; only the newest frame survives."""
from collections import deque
import threading
import time
from .performance import open_camera
from .camera_optimizer import optimize, negotiated_properties
from .camera_cache import open_cached
from .camera_controls import apply_controls, restore_controls, valid_controls


class LatestFrame:
    def __init__(self):
        self.condition=threading.Condition()
        self.packet=None
        self.finished=False
        self.error=None
        self.sequence=0
        self.overwritten=0
        self.times=deque(maxlen=90)

    def put(self, frame, stamp):
        with self.condition:
            if self.finished:
                return
            self.sequence+=1
            if self.packet is not None:
                self.overwritten+=1
            self.times.append(stamp)
            elapsed=self.times[-1]-self.times[0]
            fps=(len(self.times)-1)/elapsed if elapsed>0 else 0.0
            self.packet=(frame,stamp,self.sequence,fps,self.overwritten)
            self.condition.notify()

    def take(self, timeout=.1):
        with self.condition:
            self.condition.wait_for(lambda:self.packet is not None or self.finished,timeout)
            if self.finished:
                return None
            packet,self.packet=self.packet,None
            return packet

    def finish(self,error=None):
        with self.condition:
            self.finished=True
            self.error=error
            self.packet=None
            self.condition.notify_all()


class CaptureThread(threading.Thread):
    """Own the camera handle from open through release on one thread."""
    def __init__(self,cv2,index,mode,windows=False,options=None,progress=lambda text:None,cached=None):
        super().__init__(name='AuraFlow capture',daemon=True)
        self.cv2,self.index,self.mode,self.windows=cv2,index,mode,windows
        self.mailbox=LatestFrame()
        self.stop_event=threading.Event()
        self.reported_fps=0.0
        self.options=options or {}
        self.progress=progress
        self.optimization=None
        self.cached=cached
        self.capture_properties={}

    def stop(self):
        self.stop_event.set()
        self.mailbox.finish()

    def run(self):
        cap=None
        original_controls={}
        error=None
        try:
            if self.mode=='Optimize (FPS)':
                if self.cached is not None:
                    self.progress('Opening saved camera profile…')
                    cap,frame,stamp,self.optimization=open_cached(self.cv2,self.index,self.cached,self.options,
                        self.windows,cancelled=self.stop_event.is_set)
                if cap is None and not self.stop_event.is_set():
                    cap,frame,stamp,self.optimization=optimize(self.cv2,self.index,self.windows,
                        cancelled=self.stop_event.is_set,progress=self.progress,**self.options)
                    if self.optimization is not None:
                        self.optimization['startup_source']='benchmark'
            if cap is None and not self.stop_event.is_set():
                cap,frame,stamp=open_camera(self.cv2,self.index,self.mode,self.windows,self.stop_event.is_set,
                    prefer_hd=self.options.get('prefer_hd',False),device_indices=self.options.get('device_indices'),preferred_backend=self.options.get('backend','Auto'),
                    compression=self.options.get('compression','Auto'),exposure=self.options.get('exposure'))
            if cap is None:
                if not self.stop_event.is_set():
                    error='Cannot read the camera. Check camera permissions, connection and camera index.'
                return
            requested=valid_controls(self.options.get('manual_controls')) if self.mode=='Camera default' else {}
            control_results={}
            if requested and not self.stop_event.is_set():
                original_controls,control_results=apply_controls(self.cv2,cap,requested)
                # Discard the pre-adjustment frame; do not benchmark or change stream format.
                ok,new_frame=cap.read()
                if ok and new_frame is not None: frame,stamp=new_frame,time.monotonic()
            self.reported_fps=float(cap.get(self.cv2.CAP_PROP_FPS) or 0)
            self.capture_properties=negotiated_properties(self.cv2,cap)
            self.capture_properties['manual_controls']=control_results
            self.capture_properties['original_controls']=original_controls
            try: self.capture_properties['backend']=cap.getBackendName()
            except Exception: pass
            self.mailbox.put(frame,stamp)
            failures=0
            while not self.stop_event.is_set():
                ok,frame=cap.read()
                stamp=time.monotonic()
                if not ok or frame is None:
                    failures+=1
                    if failures>=5:
                        error='Camera disconnected. Reconnect the camera.'
                        break
                    self.stop_event.wait(.04)
                    continue
                failures=0
                self.mailbox.put(frame,stamp)
        except Exception as exc:
            error=str(exc)
        finally:
            try:
                if cap is not None:
                    audit=(self.optimization or {}).get('exposure_optimization') or {}
                    try:
                        if audit.get('selected') is not None:
                            if audit.get('original_value') is not None: cap.set(self.cv2.CAP_PROP_EXPOSURE,audit['original_value'])
                            if audit.get('original_auto') is not None: cap.set(self.cv2.CAP_PROP_AUTO_EXPOSURE,audit['original_auto'])
                    finally:
                        try: restore_controls(self.cv2,cap,original_controls)
                        finally: cap.release()
            finally:
                self.mailbox.finish(error)
