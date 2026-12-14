"""Camera inference and slow device operations stay outside the UI thread."""
from pathlib import Path
from dataclasses import replace
from collections import deque
import hashlib
import sys
import threading
import time

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage
from .gestures import analyze, Action
from .handsfree import hand_label
from .identity import features
from .performance import PerformancePolicy, native_input
from .capture import CaptureThread
from .gpu import adapters, select_devices, DirectMLDetector, label_alignment, faster, model_files

MODEL_SHA256 = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"


def model_path():
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return root / "models" / "hand_landmarker.task"


class CameraWorker(QThread):
    ready = Signal()
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, camera=0, mirror=True, swap=False, performance='Auto', accelerator='auto', camera_options=None, gpu_roi=False, cached_camera=None):
        super().__init__()
        self.camera, self.mirror, self.swap = camera, mirror, swap
        self.policy = PerformancePolicy(performance)
        self.accelerator=accelerator
        self.camera_options=camera_options or {}
        self.gpu_roi=gpu_roi
        self.cached_camera=cached_camera
        self.startup_started=time.monotonic()
        self.startup_ms=None
        self.capture_properties={}
        self.optimization=None
        self.backend='CPU (MediaPipe)'
        self.backend_note=''
        self.capture_size = (0,0)
        self.processing_size = (0,0)
        self.source_fps = 0.0
        self.lock = threading.Lock()
        self.latest = None

    def take_frame(self):
        # A single-slot mailbox prevents stale frames piling up in Qt's event queue.
        with self.lock:
            frame, self.latest = self.latest, None
        return frame

    def run(self):
        capture, detector = None, None
        try:
            import cv2
            # Open the untouched camera stream in parallel with model initialization.
            if (self.policy.mode=='Camera default' or (self.policy.mode=='Optimize (FPS)' and self.cached_camera is not None)) and not self.isInterruptionRequested():
                capture=CaptureThread(cv2,self.camera,self.policy.mode,sys.platform=='win32',self.camera_options,self.progress.emit,self.cached_camera)
                capture.start()
            import mediapipe as mp
            from mediapipe.tasks import python
            from mediapipe.tasks.python import vision
            path = model_path()
            if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != MODEL_SHA256:
                raise RuntimeError("The hand model is missing or damaged. Extract the complete app ZIP again.")
            if self.isInterruptionRequested():
                return
            options = vision.HandLandmarkerOptions(
                base_options=python.BaseOptions(model_asset_path=str(path)),
                running_mode=vision.RunningMode.VIDEO, num_hands=2,
                min_hand_detection_confidence=.65, min_hand_presence_confidence=.65,
                min_tracking_confidence=.65)
            detector = vision.HandLandmarker.create_from_options(options)
            gpu=None
            gpu_flip=False
            manual_pending=False
            candidates=select_devices(self.accelerator,adapters())
            if self.accelerator!='cpu':
                try: model_files()
                except (OSError,RuntimeError) as exc:
                    candidates=[]; self.backend_note=str(exc)
            if self.accelerator.startswith('gpu:') and not candidates and not self.backend_note:
                self.backend_note='Requested GPU unavailable; using CPU.'
            if self.accelerator.startswith('gpu:') and candidates:
                try:
                    gpu=DirectMLDetector(candidates[0]); manual_pending=True
                except Exception as exc:
                    self.backend_note='GPU initialization failed; CPU fallback: '+str(exc)
            auto_pending=self.accelerator=='auto' and bool(candidates)
            auto_deadline=None
            if capture is None:
                capture=CaptureThread(cv2,self.camera,self.policy.mode,sys.platform=="win32",self.camera_options,self.progress.emit,self.cached_camera)
                capture.start()
            last_stamp, previous, fps = 0, None, 0.0
            ready=False
            roi_allowed=False
            while not self.isInterruptionRequested():
                sample=capture.mailbox.take(.1)
                if sample is None:
                    if capture.mailbox.finished:
                        if capture.mailbox.error and not self.isInterruptionRequested():
                            raise RuntimeError(capture.mailbox.error)
                        break
                    continue
                frame,captured_at,sequence,capture_fps,overwritten=sample
                if time.monotonic()-captured_at>.25:
                    continue
                if not ready:
                    self.source_fps=capture.reported_fps
                    self.optimization=capture.optimization
                    self.capture_properties=capture.capture_properties
                    if auto_deadline is None:
                        auto_deadline=time.monotonic()+5.0
                        if auto_pending or manual_pending: self.progress.emit('Show one hand · checking CPU/GPU hand labels')
                work_started=time.monotonic()
                work,(width,height)=native_input(frame)
                self.capture_size=self.processing_size=(width,height)
                inference_rgb=cv2.cvtColor(work,cv2.COLOR_BGR2RGB)
                stamp=max(last_stamp+1,int(captured_at*1000))
                last_stamp=stamp
                inference_started=time.monotonic()
                cpu_image=mp.Image(image_format=mp.ImageFormat.SRGB,data=inference_rgb)
                if gpu is not None and not manual_pending:
                    try:
                        result=gpu.detect(work,allow_roi=self.gpu_roi and roi_allowed)
                        if gpu.last_roi:
                            # Only open pointing samples can skip full palm detection.
                            # All possible clicks, other gestures and ambiguous poses
                            # require a fresh full-frame result.
                            pts=[(lm.x,lm.y) for lm in result.hand_landmarks[0]] if len(result.hand_landmarks)==1 else []
                            hint=analyze(pts,width,height) if len(pts)==21 else None
                            if hint is None or hint.kind!='point' or hint.ratio<=.55:
                                result=gpu.detect(work)
                    except Exception as exc:
                        gpu=None; self.backend='CPU (MediaPipe)'
                        self.backend_note='GPU runtime failure; CPU fallback: '+str(exc)
                        result=detector.detect_for_video(cpu_image,stamp)
                else:
                    result=detector.detect_for_video(cpu_image,stamp)
                inference_ms=(time.monotonic()-inference_started)*1000
                if not ready and manual_pending:
                    if result.hand_landmarks:
                        try:
                            aligned=label_alignment(result,gpu.detect(work))
                            if aligned is not None:
                                gpu_flip=aligned; manual_pending=False; self.backend=gpu.label
                                self.backend_note='GPU labels aligned to CPU on matching hand geometry.'
                                continue
                        except Exception as exc:
                            self.backend_note='GPU label calibration failed: '+str(exc)
                            auto_deadline=0
                    if time.monotonic()<auto_deadline: continue
                    gpu=None; manual_pending=False
                    self.backend_note='GPU label agreement unavailable; CPU fallback. Show a hand during startup.'
                    continue
                if not ready and auto_pending:
                    if not result.hand_landmarks and time.monotonic()<auto_deadline:
                        continue
                    auto_pending=False
                    if result.hand_landmarks:
                        # Compare warmed CPU and GPU on the same real hand frame
                        # before any OS actions can be emitted. Keep CPU if uncertain.
                        cpu_times=[]
                        for _ in range(3):
                            last_stamp+=1
                            started=time.monotonic()
                            cpu_result=detector.detect_for_video(cpu_image,last_stamp)
                            cpu_times.append((time.monotonic()-started)*1000)
                        best=min(cpu_times) # only for the initial display note
                        for device in candidates:
                            if self.isInterruptionRequested(): break
                            try:
                                candidate=DirectMLDetector(device)
                                gpu_times=[]
                                for _ in range(3):
                                    started=time.monotonic()
                                    gpu_result=candidate.detect(work)
                                    gpu_times.append((time.monotonic()-started)*1000)
                                alignment=label_alignment(cpu_result,gpu_result)
                                if alignment is not None and faster(cpu_times,gpu_times):
                                    if gpu is None or faster(best_gpu_times,gpu_times):
                                        gpu=candidate; best_gpu_times=gpu_times; gpu_flip=alignment
                            except Exception as exc:
                                self.backend_note='Auto GPU probe failed: '+str(exc)
                        if gpu is not None:
                            self.backend=gpu.label
                            self.backend_note='Auto selected GPU after startup hand-frame comparison.'
                        else:
                            self.backend_note='Auto retained CPU: no faster matching GPU result.'
                    else:
                        self.backend_note='Auto retained CPU: no hand during startup benchmark.'
                    # Never emit commands from the old benchmark frame.
                    continue
                if not ready:
                    self.startup_ms=round((time.monotonic()-self.startup_started)*1000,1)
                    self.ready.emit()
                    ready=True
                rgb=inference_rgb
                hands, poses = [], []
                for landmarks, categories, world in zip(result.hand_landmarks, result.handedness, result.hand_world_landmarks):
                    # Inference always uses the original camera image. Mirroring is
                    # only a display transform and never changes anatomical labels.
                    hand = hand_label(categories[0].category_name, self.swap ^ (gpu_flip if gpu is not None else False))
                    points = [(1-lm.x if self.mirror else lm.x, lm.y) for lm in landmarks]
                    hands.append(points)
                    pose = analyze(points, width, height, hand)
                    geometry = features([(p.x,p.y,p.z) for p in world]) if categories[0].score >= .85 else ()
                    poses.append(replace(pose, geometry=geometry) if pose else None)
                roi_allowed=(len(poses)==1 and poses[0] is not None and poses[0].kind=='point' and poses[0].ratio>.55)
                if self.mirror:
                    rgb = cv2.flip(rgb, 1)
                image = QImage(rgb.data, width, height, rgb.strides[0], QImage.Format.Format_RGB888).copy()
                now = time.monotonic()
                if previous is not None:
                    instantaneous=1/max(.001,now-previous)
                    fps=instantaneous if fps==0 else .85*fps+.15*instantaneous
                previous=now
                processing_ms=(now-work_started)*1000
                meta=dict(capture_fps=capture_fps,capture_sequence=sequence,
                          capture_overwritten=overwritten,inference_ms=inference_ms,
                          processing_ms=processing_ms,queue_ms=max(0,(work_started-captured_at)*1000),
                          capture_size=(width,height),processing_size=(width,height),
                          backend=self.backend,backend_note=self.backend_note,
                          gpu_roi_frame=int(gpu is not None and gpu.last_roi))
                packet = (image, hands, poses, fps, captured_at, meta)
                with self.lock:
                    self.latest = packet
        except Exception as exc:
            self.error.emit(str(exc))
        finally:
            if capture is not None:
                capture.stop()
                # Do not open a second handle while a driver read is in flight.
                capture.join()
            if detector is not None:
                detector.close()


DRAG_LEASE_SECONDS = .40


def drag_lease_expired(last, now):
    return last is None or now-last > DRAG_LEASE_SECONDS


class ControlWorker(QThread):
    result = Signal(str, object, int)
    error = Signal(str, str, int)
    drag_expired = Signal(int)

    def __init__(self):
        super().__init__()
        self.condition = threading.Condition()
        self.queue = deque()
        self.stopping = False
        self.epoch = 0
        self.drag_heartbeat_at = None
        self.awaiting_reset=False

    def renew_drag(self):
        # Only called for a fresh, valid camera observation of a held drag.
        with self.condition:
            self.drag_heartbeat_at = time.monotonic()

    def invalidate(self):
        with self.condition:
            self.epoch += 1
            self.awaiting_reset=False
            self.drag_heartbeat_at = None
            self.queue.clear()
            self.queue.append((Action('drag_up'), 0, self.epoch))
            self.condition.notify()
        return self.epoch

    def submit(self, action, display=0):
        with self.condition:
            if self.awaiting_reset: return
            if action.name == 'drag_down':
                self.drag_heartbeat_at = time.monotonic()
            if action.name in ("volume", "brightness", "read_audio", "read_display"):
                self.queue = deque(item for item in self.queue if item[0].name != action.name)
            elif action.name in ("move", "drag_move"):
                # Only coalesce within the current mouse-event sequence.
                # Never move a queued drag across its down/up boundary.
                if self.queue and self.queue[-1][0].name == action.name:
                    self.queue.pop()
            if len(self.queue) < 12 or action.name in ("drag_down", "drag_up"):
                self.queue.append((action, display, self.epoch))
            self.condition.notify()

    def stop(self):
        with self.condition:
            self.stopping = True
            self.queue.clear()
            self.condition.notify()

    def run(self):
        com = None
        controller = None
        try:
            import comtypes
            com = comtypes
            com.CoInitialize()
            from .system import SystemController
            controller = SystemController()
            while True:
                expired = False
                with self.condition:
                    # Native Windows title-bar/modal loops can suspend Qt's
                    # frame delivery. Never depend on the GUI to release a
                    # synthetic mouse press in that situation.
                    self.condition.wait_for(lambda: self.stopping or bool(self.queue),
                                            timeout=.05 if controller.drag_held else None)
                    if self.stopping:
                        return
                    # An intentional window-transition release is already
                    # queued. Do not turn it into a second watchdog reset
                    # that discards fresh pointer input from the new epoch.
                    releasing=bool(self.queue and self.queue[0][0].name=='drag_up'
                                   and self.queue[0][0].value is None)
                    if controller.drag_held and not releasing and drag_lease_expired(self.drag_heartbeat_at,time.monotonic()):
                        expired = True
                    elif self.queue:
                        action, display, epoch = self.queue.popleft()
                        expired = action.name=='drag_down' and drag_lease_expired(self.drag_heartbeat_at,time.monotonic())
                    else:
                        continue
                    if expired:
                        self.epoch += 1
                        epoch=self.epoch
                        self.queue.clear()
                        self.drag_heartbeat_at=None
                if epoch != self.epoch:
                    continue
                try:
                    if expired:
                        controller.release_drag()
                        self.drag_expired.emit(epoch)
                        continue
                    data = controller.perform(action, display)
                    self.result.emit(action.name, data, epoch)
                except Exception as exc:
                    failed='drag_up' if expired else action.name
                    if failed in ('move','click','drag_down','drag_move','drag_up'):
                        # No queued press may follow a failed move while the GUI
                        # is waiting for this error signal.
                        with self.condition:
                            if epoch==self.epoch:
                                self.queue.clear()
                                self.awaiting_reset=True
                                self.drag_heartbeat_at=None
                    # Retry release only. Never repeat a press or stale move.
                    for delay in (0,.025,.075,.15):
                        if delay: time.sleep(delay)
                        try:
                            controller.release_drag()
                        except Exception as release_error:
                            last_error=str(release_error)
                        else:
                            self.error.emit(failed, str(exc), epoch)
                            break
                    else:
                        self.error.emit('release_failed',last_error,epoch)
        except Exception as exc:
            self.error.emit("startup", str(exc), self.epoch)
        finally:
            if controller is not None:
                try:
                    controller.release_drag()
                except Exception as exc:
                    self.error.emit('release_failed', str(exc), self.epoch)
            if com is not None:
                com.CoUninitialize()
