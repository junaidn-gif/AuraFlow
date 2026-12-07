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
from .performance import PerformancePolicy, inference_size
from .capture import CaptureThread

MODEL_SHA256 = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"


def model_path():
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return root / "models" / "hand_landmarker.task"


class CameraWorker(QThread):
    ready = Signal()
    error = Signal(str)

    def __init__(self, camera=0, mirror=True, swap=False, performance='Auto'):
        super().__init__()
        self.camera, self.mirror, self.swap = camera, mirror, swap
        self.policy = PerformancePolicy(performance)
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
            capture=CaptureThread(cv2,self.camera,self.policy.mode,sys.platform=="win32")
            capture.start()
            last_stamp, previous, fps = 0, None, 0.0
            ready=False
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
                    self.ready.emit()
                    ready=True
                work_started=time.monotonic()
                height,width=frame.shape[:2]
                self.capture_size=(width,height)
                iw,ih=inference_size(width,height,self.policy.long_edge)
                self.processing_size=(iw,ih)
                work=frame if (iw,ih)==(width,height) else cv2.resize(frame,(iw,ih),interpolation=cv2.INTER_AREA)
                inference_rgb=cv2.cvtColor(work,cv2.COLOR_BGR2RGB)
                stamp=max(last_stamp+1,int(captured_at*1000))
                last_stamp=stamp
                inference_started=time.monotonic()
                result=detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB,data=inference_rgb),stamp)
                inference_ms=(time.monotonic()-inference_started)*1000
                # Normalize geometry using original dimensions, not rounded
                # inference sizes. Display the native camera frame.
                rgb=inference_rgb if work is frame else cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
                hands, poses = [], []
                for landmarks, categories, world in zip(result.hand_landmarks, result.handedness, result.hand_world_landmarks):
                    # Inference always uses the original camera image. Mirroring is
                    # only a display transform and never changes anatomical labels.
                    hand = hand_label(categories[0].category_name, self.swap)
                    points = [(1-lm.x if self.mirror else lm.x, lm.y) for lm in landmarks]
                    hands.append(points)
                    pose = analyze(points, width, height, hand)
                    geometry = features([(p.x,p.y,p.z) for p in world]) if categories[0].score >= .85 else ()
                    poses.append(replace(pose, geometry=geometry) if pose else None)
                if self.mirror:
                    rgb = cv2.flip(rgb, 1)
                image = QImage(rgb.data, width, height, rgb.strides[0], QImage.Format.Format_RGB888).copy()
                now = time.monotonic()
                if previous is not None:
                    instantaneous=1/max(.001,now-previous)
                    fps=instantaneous if fps==0 else .85*fps+.15*instantaneous
                previous=now
                processing_ms=(now-work_started)*1000
                self.policy.observe(processing_ms/1000,capture_fps if sequence>=15 else self.source_fps)
                meta=dict(capture_fps=capture_fps,capture_sequence=sequence,
                          capture_overwritten=overwritten,inference_ms=inference_ms,
                          processing_ms=processing_ms,queue_ms=max(0,(work_started-captured_at)*1000),
                          capture_size=(width,height),processing_size=(iw,ih))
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


class ControlWorker(QThread):
    result = Signal(str, object, int)
    error = Signal(str, str, int)

    def __init__(self):
        super().__init__()
        self.condition = threading.Condition()
        self.queue = deque()
        self.stopping = False
        self.epoch = 0

    def invalidate(self):
        with self.condition:
            self.epoch += 1
            self.queue.clear()
            self.queue.append((Action('drag_up'), 0, self.epoch))
            self.condition.notify()
        return self.epoch

    def submit(self, action, display=0):
        with self.condition:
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
                with self.condition:
                    self.condition.wait_for(lambda: self.stopping or bool(self.queue))
                    if self.stopping:
                        return
                    action, display, epoch = self.queue.popleft()
                if epoch != self.epoch:
                    continue
                try:
                    data = controller.perform(action, display)
                    self.result.emit(action.name, data, epoch)
                except Exception as exc:
                    try:
                        controller.release_drag()
                    except Exception:
                        pass
                    self.error.emit(action.name, str(exc), epoch)
        except Exception as exc:
            self.error.emit("startup", str(exc), self.epoch)
        finally:
            if controller is not None:
                try:
                    controller.release_drag()
                except Exception as exc:
                    self.error.emit('drag_up', str(exc), self.epoch)
            if com is not None:
                com.CoUninitialize()
