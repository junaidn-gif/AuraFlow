"""AuraFlow 2: one hands-free workspace, automatic camera lifecycle."""
import sys
import json
import time
import math
from dataclasses import replace
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QSettings, QStandardPaths, QPointF, QEvent
from PySide6.QtGui import QFont, QShortcut, QKeySequence
from PySide6.QtWidgets import (QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,
    QDialog,QFormLayout,QSpinBox,QDoubleSpinBox,QCheckBox,QDialogButtonBox,QScrollArea,QComboBox,QSlider,QApplication,QFileDialog,QMessageBox)
from .widgets import Card, VisionView, LevelMeter, label, button
from .workers import CameraWorker, ControlWorker
from .camera_devices import discover, resolve
from .camera_controls import valid_controls
from .smart_precision import NoiseAdaptive
from .display_size import primary_size, sensitivity_scale
from .gpu import adapters, choices
from .calibration import Calibration, recommend, adaptive_smoothing
from .diagnostics import LiveDiagnostics, system_summary
from . import __version__
from .handsfree import HandsFree
from .gestures import Action, analyze, preview_motion, pointer_contact, ThumbTuck
from .demo import landmarks
from .identity import HandIdentity

CURSOR_CONTROLS = (
    # key, label, slider minimum, maximum, scale, default
    ('cursor_gain', 'Sensitivity multiplier', 50, 500, 100, 1.0),
    ('cursor_gain_x', 'Horizontal gain', 50, 200, 100, 1.0),
    ('cursor_gain_y', 'Vertical gain', 50, 200, 100, 1.0),
    ('cursor_offset_x', 'Horizontal offset', -50, 50, 100, 0.0),
    ('cursor_offset_y', 'Vertical offset', -50, 50, 100, 0.0),
    ('cursor_smooth', 'Cursor smoothing', 0, 300, 1000, .10),
)

STYLE='''
QWidget { background:#0a1018; color:#e0eaf2; font-family:'Segoe UI'; font-size:13px; }
QLabel { background:transparent; }
QLabel[role="brand"] { font-size:22px; font-weight:600; letter-spacing:1px; }
QLabel[role="heading"] { font-size:20px; font-weight:600; }
QLabel[role="muted"] { color:#899dae; }
QLabel[role="eyebrow"] { color:#7993a8; font-size:11px; letter-spacing:1px; }
QLabel[role="status"] { color:#7ddde9; font-size:14px; }
QLabel[role="chip"] { color:#7ddde9; background:#122c36; border-radius:10px; padding:7px 12px; font-size:11px; }
QLabel[role="direction"] { color:#dbe8f2; font-size:16px; padding:9px 0; }
QFrame#card { background:#101c28; border:1px solid #20303e; border-radius:14px; }
QPushButton { background:#122130; border:1px solid #293c4e; padding:9px 13px; border-radius:8px; }
QPushButton:hover { background:#1a3243; border-color:#68bfce; }
QPushButton[role="subtle"] { background:transparent; border:0; color:#9bb2c3; padding:6px; }
QSpinBox,QDoubleSpinBox,QComboBox { background:#142333; border:1px solid #293c4e; padding:6px; }
QProgressBar { background:#223444; border:0; border-radius:3px; max-height:5px; min-height:5px; }
QProgressBar::chunk { background:#73cedd; border-radius:3px; }
QScrollArea { border:0; }
QCheckBox { spacing:10px; padding:6px; }
QSlider::groove:horizontal { background:#223444; height:5px; border-radius:2px; }
QSlider::handle:horizontal { background:#73cedd; width:15px; margin:-5px 0; border-radius:7px; }
'''

GUIDE=[('01 / PRECISION','Point → move · opposite fist → click / drag','Use either index fingertip, one hand at a time. Reset starts at the fingertip or at screen centre with physical mapping. Disable reset to resume from the current cursor. Show your other hand open, then close it into a fist to press. Move the pointing finger to drag. Open the fist to release. One-hand options are in Cursor settings.'),
       ('02 / LEVELS','Right pinch → volume','Left pinch → brightness. Extend pinky to adjust; fold to lock.'),
       ('03 / PLAYBACK','Left fist (0.8 s) → play / pause','Right fist (0.7 s) → mute / unmute. Use one hand only. Five-finger open-palm swipe → previous / next track.'),
       ('04 / NAVIGATION','V sign → vertical scroll','Three-finger horizontal swipe → previous / next browser tab.'),
       ('05 / SPATIAL ZOOM','Pinch with both hands','Spread apart to zoom in; bring together to zoom out. Hold two fists for 0.9 s to reset.'),
       ('06 / QUICK ACTIONS','Two V signs → screenshot','Two open palms → show desktop. In fist-click mode, a left thumbs-up for 0.9 s resumes. Use Pause or Ctrl+Alt+P to pause. Gesture pausing is optional in Cursor settings.'),
       ('07 / APPS','Four fingers → desktop apps','Keep all four fingers up and tuck your thumb across your palm. Swipe right for Alt+Tab or left for Alt+Shift+Tab. Briefly close your hand to repeat.'),
       ('08 / CLOSE','Middle finger only → close app','Tuck thumb and other fingers. Hold one hand steady for 1.2 seconds to send Alt+F4 to the focused window. Save prompts are not dismissed.'),
       ('09 / WINDOW','Move AuraFlow or Mini Camera','Point at the title bar or the AuraFlow or Mini Camera label. Hold the opposite fist, move your pointing finger, then reopen the fist.'),
       ('10 / OPTIONAL CLICKS','Choose one in Cursor settings','Thumb tuck: point with your thumb out, fold it across the palm, then extend it. Pinch: touch thumb to index, or lift the middle fingertip away from the palm and touch it to the thumb. Hold and move to drag, separate to release.')]


def caption_at(window,pos):
    """Use physical screen pixels for Win32 hit testing on the primary display."""
    import ctypes
    from ctypes import wintypes
    api=ctypes.WinDLL('user32')
    api.WindowFromPoint.argtypes=[wintypes.POINT]
    api.WindowFromPoint.restype=wintypes.HWND
    api.SendMessageW.argtypes=[wintypes.HWND,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM]
    api.SendMessageW.restype=ctypes.c_ssize_t
    scale=QApplication.primaryScreen().devicePixelRatio()
    x,y=round(pos.x()*scale),round(pos.y()*scale)
    hwnd=int(window.winId())
    if api.WindowFromPoint(wintypes.POINT(x,y))!=hwnd:
        return False
    return api.SendMessageW(hwnd,0x0084,0,(x & 0xffff)|((y & 0xffff)<<16))==2  # WM_NCHITTEST, HTCAPTION


class MiniCamera(QWidget):
    """Small always-on-top companion; the main window keeps camera ownership."""
    def __init__(self, owner):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.owner = owner
        self.setWindowTitle('AuraFlow · Mini camera')
        self.resize(420, 350); self.setMinimumSize(300, 245)
        self.setStyleSheet(STYLE)
        box=QVBoxLayout(self); box.setContentsMargins(10,10,10,10); box.setSpacing(8)
        self.move_handle=label('MINI CAMERA','eyebrow')
        self.move_handle.setToolTip('Point here and close the other hand to move this window')
        head=QHBoxLayout(); head.addWidget(self.move_handle); head.addStretch()
        self.live=label('CONNECTING','chip'); head.addWidget(self.live)
        restore=button('Dashboard'); restore.clicked.connect(owner.restore_dashboard); head.addWidget(restore)
        box.addLayout(head)
        self.vision=VisionView(); self.vision.show_status=False; self.vision.setMinimumSize(280,180)
        box.addWidget(self.vision,1)
        self.hands=label('No hands in view','muted'); box.addWidget(self.hands)
        self.feedback=label('Opening camera…','status',True); self.feedback.setMinimumHeight(28); box.addWidget(self.feedback)

    def closeEvent(self,event):
        event.accept()
        if not self.owner.closing:
            self.owner.restore_dashboard()


class MainWindow(QMainWindow):
    def __init__(self,demo=False):
        super().__init__()
        self.setWindowTitle('AuraFlow 2.16.1 · Hands-free')
        self.resize(1160,740); self.setMinimumSize(900,680); self.setStyleSheet(STYLE)
        self.settings=QSettings('AuraFlow','HandControl')
        self.thumb_tuck=ThumbTuck()
        self.click_mode=self.settings.value('pointer_click_mode_v2','fist',str)
        if self.click_mode not in ('fist','tuck','middle','index'): self.click_mode='fist'
        self.identity=HandIdentity(Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))/'AuraFlow'/'hand_profile.json')
        self.verification_enabled=self.settings.value('verify_hands',True,bool)
        threshold=self.settings.value('hand_threshold',.10,float)
        self.identity.threshold=threshold if threshold in (.07,.10,.14) else .10
        self.enrollment_label=None
        self.router=HandsFree(drag_enabled=True)
        self.router.fist_thumb_pause=self.settings.value('fist_thumb_pause',False,bool)
        self.noise_adaptive=NoiseAdaptive()
        self.palm_key=None
        self.palm_reference=0.
        self.calibration=None
        self.window_release_guard=False
        self.tracking_gap=False
        self.last_pointer_error=None
        self.last_pause_event=None
        self.pause_reason=''
        self.last_tick_at=None
        self.diagnostics=LiveDiagnostics()
        self.load_tuning()
        self.camera=None; self.worker=None; self.pointer_worker=None; self.monitor=None
        self.demo=demo; self.closing=False; self.camera_live=False
        self.ready_at=None; self.last_frame=0; self.demo_start=time.monotonic()
        self.last_error=''; self.current_epoch=0
        self.error_until=0; self.error_message=''
        self.action_until=0; self.action_message=''
        self.mini=None
        self.window_drag=None
        self._build()
        if sys.platform=='win32' and not demo:
            from .system import WindowsInput
            self.monitor=WindowsInput(); self.worker=ControlWorker()
            self.router.single.read_cursor_position=self.monitor.cursor_position
            self.worker.result.connect(self.result); self.worker.error.connect(self.error)
            # Brightness/audio drivers can block for hundreds of milliseconds.
            # Keep mouse and keyboard input on an independent worker.
            self.pointer_worker=ControlWorker()
            self.pointer_worker.error.connect(self.pointer_error)
            self.pointer_worker.drag_expired.connect(self.drag_watchdog_released)
            self.worker.start(); self.pointer_worker.start()
        # Poll the latest camera frame at ~60 Hz instead of competing with
        # the webcam's ~30 Hz cadence. Process each actual sample only once.
        self.timer=QTimer(self); self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick); self.timer.start(16)
        self.poll=QTimer(self); self.poll.timeout.connect(self.refresh); self.poll.start(4000)
        self.escape=QShortcut(QKeySequence('Escape'),self); self.escape.activated.connect(self.pause)
        if demo:
            self.vision.demo=True; self.state.setText('DEMO')
        else: QTimer.singleShot(150,self.start_camera)

    def _build(self):
        self.scroll=QScrollArea(); self.scroll.setWidgetResizable(True); self.setCentralWidget(self.scroll)
        root=QWidget(); self.scroll.setWidget(root); outer=QVBoxLayout(root)
        outer.setContentsMargins(24,22,24,18); outer.setSpacing(18)
        top=QHBoxLayout(); top.setSpacing(14)
        self.move_handle=label('AuraFlow','brand')
        self.move_handle.setToolTip('Point here and close the other hand to move this window')
        top.addWidget(self.move_handle); top.addWidget(label('2.15.0  /  Hands-free','muted'))
        my_hands=button('My hands'); my_hands.clicked.connect(self.open_hands); top.addWidget(my_hands)
        top.addStretch()
        mini=button('Mini camera','camera'); mini.clicked.connect(self.open_mini); top.addWidget(mini)
        minimize=button('Minimize'); minimize.clicked.connect(self.minimize_dashboard); top.addWidget(minimize)
        self.state=label('CONNECTING','chip'); top.addWidget(self.state)
        self.pause_btn=button('Pause','pause'); self.pause_btn.clicked.connect(self.toggle_pause); top.addWidget(self.pause_btn)
        settings=button('Settings','Settings'); settings.clicked.connect(self.open_settings); top.addWidget(settings)
        outer.addLayout(top)
        main=QHBoxLayout(); main.setSpacing(16)
        feed=Card(); feed.box.setContentsMargins(16,16,16,16); feed.box.setSpacing(8)
        feedhead=QHBoxLayout(); feedhead.addWidget(label('Live view'))
        feedhead.addStretch(); self.telemetry=label('Connecting…','muted'); feedhead.addWidget(self.telemetry)
        feed.box.addLayout(feedhead)
        self.vision=VisionView(); self.vision.show_status=False
        feed.box.addWidget(self.vision,1)
        self.hands=label('No hands in view','muted'); self.hands.setWordWrap(True); feed.box.addWidget(self.hands)
        feed.box.addWidget(label('CURRENT ACTION','eyebrow'))
        self.feedback=label('Opening your camera…','status',True); self.feedback.setMinimumHeight(32); feed.box.addWidget(self.feedback)
        main.addWidget(feed,1)
        side=QWidget(); side.setFixedWidth(290); sidebar=QVBoxLayout(side)
        sidebar.setContentsMargins(0,0,0,0); sidebar.setSpacing(14)
        tabs=Card(); tabs.box.setContentsMargins(18,18,18,18); tabs.box.setSpacing(9)
        tabs.box.addWidget(label('TABS & DESKTOP APPS','eyebrow'))
        tabs.box.addWidget(label('Swipe to switch','heading',True))
        tabs.box.addWidget(label('Three fingers → browser tabs','status',True))
        tabs.box.addWidget(label('Four fingers → desktop apps','status',True))
        arrows=QHBoxLayout(); arrows.addWidget(label('← Previous','direction')); arrows.addStretch(); arrows.addWidget(label('Next →','direction')); tabs.box.addLayout(arrows)
        self.tab_status=label('Swipe → loose fist → swipe again. Keep your hand in view.','muted',True); tabs.box.addWidget(self.tab_status)
        tabs.box.addWidget(label('For apps: tuck your thumb across your palm. For music: open all five fingers.','muted',True))
        sidebar.addWidget(tabs)
        levels=Card(); levels.box.setContentsMargins(18,16,18,16); levels.box.setSpacing(16)
        levels.box.addWidget(label('DEVICE LEVELS','eyebrow'))
        self.volume=LevelMeter('Volume'); self.brightness_meter=LevelMeter('Brightness')
        levels.box.addWidget(self.volume); levels.box.addWidget(self.brightness_meter); sidebar.addWidget(levels)
        guide=button('View all gestures  ↗',role='subtle'); guide.clicked.connect(self.open_guide)
        sidebar.addWidget(guide)
        diagnostics=button('Performance report','info'); diagnostics.clicked.connect(self.export_diagnostics)
        sidebar.addWidget(diagnostics)
        cursor_btn=button('Cursor settings','Pointer'); sidebar.addWidget(cursor_btn)
        self.cursor_panel=self.build_cursor_panel(); sidebar.addWidget(self.cursor_panel)
        self.cursor_panel.hide()
        cursor_btn.clicked.connect(lambda: self.cursor_panel.setVisible(self.cursor_panel.isHidden()))
        sidebar.addStretch()
        main.addWidget(side); outer.addLayout(main,1)
        foot=QHBoxLayout()
        foot.addWidget(label('Demo · no system actions' if self.demo else 'On-device processing  ·  Ctrl + Alt + P to pause','muted'))
        foot.addStretch()
        self.reconnect=button('Reconnect camera',role='subtle'); self.reconnect.clicked.connect(self.restart_camera)
        foot.addWidget(self.reconnect); self.reconnect.setVisible(not self.demo)
        if self.demo:
            self.demo_choice=QComboBox()
            self.demo_choice.addItems(['Switch apps','Switch tabs','Close app','Two-hand zoom','Volume','Brightness','Pointer','Scroll'])
            self.demo_choice.currentTextChanged.connect(self.reset_demo)
            foot.addWidget(self.demo_choice)
        outer.addLayout(foot)

    def export_diagnostics(self):
        report={'version':__version__,'system':system_summary(),
                'camera_mode':self.settings.value('performance','Auto',str),
                'requested_accelerator':self.settings.value('accelerator','auto',str),
                'active_backend':getattr(self,'active_backend',None),
                'backend_note':getattr(self.camera,'backend_note','') if self.camera else '',
                'camera_optimization':getattr(self.camera,'optimization',None) if self.camera else None,
                'smart_precision':self.smart_precision,
                'distance_compensation':bool(self.router.single.palm_reference),
                'distance_gain':self.router.single.distance.gain,
                'primary_display_mm':self.display_mm,
                'physical_display_scale':self.router.single.display_scale,
                'camera_worker_startup_ms':getattr(self.camera,'startup_ms',None) if self.camera else None,
                'camera_device_name':getattr(self,'camera_name',None),
                'camera_backend_indices':getattr(self,'camera_indices',None),
                'capture_properties':getattr(self.camera,'capture_properties',{}) if self.camera else {},
                'demo':self.demo,'hand_verification_enabled':self.verification_enabled,
                'last_pause_event':self.last_pause_event,
                'last_pointer_error':self.last_pointer_error,
                'metrics':self.diagnostics.summary()}
        self.release_for_window_transition()
        try:
            path,_=QFileDialog.getSaveFileName(self,'Save local performance report',
                        'AuraFlow-performance.json','JSON (*.json)',options=QFileDialog.Option.DontUseNativeDialog)
            if path:
                try:
                    Path(path).write_text(json.dumps(report,indent=2),encoding='utf-8')
                    QMessageBox.information(self,'Performance report','Saved local report. No video or hand coordinates included.')
                except OSError as exc:
                    QMessageBox.warning(self,'Performance report',str(exc))
        finally:
            self.release_for_window_transition()

    def build_cursor_panel(self):
        card=Card(); card.box.setContentsMargins(14,14,14,14); card.box.setSpacing(8)
        card.box.addWidget(label('INDEX FINGERTIP CONTROL','eyebrow'))
        card.box.addWidget(label('Reset starts at the fingertip, or at screen centre with physical mapping. Automatic sensitivity uses a fixed physical screen reference; adjust the multiplier to taste. Point with either index finger. Show the other hand open, close it to press and open it to release. Keep pointing to drag.','muted',True))
        self.cursor_reanchor_box=QCheckBox('Reset pointer to fingertip on each new point')
        self.cursor_reanchor_box.setChecked(self.router.single.cursor_reanchor)
        self.cursor_reanchor_box.toggled.connect(self.set_cursor_reanchor)
        card.box.addWidget(self.cursor_reanchor_box)
        self.physical_box=QCheckBox('Automatic screen-size sensitivity')
        self.physical_box.setChecked(self.settings.value('physical_display',True,bool))
        self.physical_box.toggled.connect(self.set_physical_display)
        card.box.addWidget(self.physical_box)
        detect=button('Detect primary display')
        detect.clicked.connect(self.detect_display)
        card.box.addWidget(detect)
        self.display_info=label('Detect the screen to see its width and height.','muted',True)
        card.box.addWidget(self.display_info)
        self.display_mm=None
        self.detect_display()
        click_box=QComboBox()
        for title,mode in [('Click: Other hand fist','fist'),('Click: Thumb tuck','tuck'),('Click: Thumb + middle','middle'),('Click: Thumb + index','index')]:
            click_box.addItem(title,mode)
        click_box.setCurrentIndex(click_box.findData(self.click_mode))
        click_box.currentIndexChanged.connect(lambda _: self.set_click_mode(click_box.currentData()))
        card.box.addWidget(click_box)
        thumb_pause=QCheckBox('Allow left thumbs-up to pause in fist-click mode')
        thumb_pause.setChecked(self.router.fist_thumb_pause)
        thumb_pause.toggled.connect(self.set_fist_thumb_pause)
        card.box.addWidget(thumb_pause)
        self.cursor_sliders={}; self.cursor_readouts={}
        self.cursor_advanced=QWidget(); advanced_box=QVBoxLayout(self.cursor_advanced); advanced_box.setContentsMargins(0,0,0,0)
        advanced_toggle=button('Fine-tune cursor (advanced)'); advanced_toggle.clicked.connect(lambda: self.cursor_advanced.setVisible(not self.cursor_advanced.isVisible())); card.box.addWidget(advanced_toggle)
        self.cursor_advanced.hide()
        for key,title,minimum,maximum,scale,default in CURSOR_CONTROLS:
            row=QHBoxLayout(); row.addWidget(label(title)); row.addStretch()
            readout=label('','status'); row.addWidget(readout); target=card.box if key=='cursor_gain' else advanced_box; target.addLayout(row)
            slider=QSlider(Qt.Orientation.Horizontal); slider.setRange(minimum,maximum)
            slider.setSingleStep(5 if key=='cursor_smooth' else 1)
            slider.setValue(round(getattr(self.router.single,key)*scale))
            self.cursor_sliders[key]=slider; self.cursor_readouts[key]=readout
            slider.valueChanged.connect(self.apply_cursor_settings)
            target.addWidget(slider)
        card.box.addWidget(self.cursor_advanced)
        calibrate=button('Calibrate cursor'); calibrate.clicked.connect(self.open_calibration); card.box.addWidget(calibrate)
        reset=button('Reset cursor defaults'); reset.clicked.connect(self.reset_cursor_settings); advanced_box.addWidget(reset)
        self.update_cursor_readouts()
        return card

    def open_calibration(self):
        if self.demo or not self.camera_live:
            QMessageBox.information(self,'Cursor calibration','A live camera is required.')
            return
        self.calibration=Calibration()
        dialog=QDialog(self); dialog.setWindowTitle('Cursor calibration'); dialog.resize(440,220)
        box=QVBoxLayout(dialog)
        text=label('Point at your usual distance. Smart Precision uses your palm size to adjust sensitivity as you move closer or farther. Use your normal seated position and comfortable reach. Keep pointing while measuring. Your other hand can stay open. Close it to click.','status',True)
        box.addWidget(text)
        start=button('Start calibration'); box.addWidget(start)
        apply=button('Apply recommended settings'); apply.setEnabled(False); box.addWidget(apply)
        cancel=QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel); cancel.rejected.connect(dialog.reject); box.addWidget(cancel)
        timer=QTimer(dialog); timer.setInterval(100)
        steps=[('steady','Hold still at your usual distance, palm facing the camera',3),
               ('sweep','Move left and right across your comfortable reach',4),
               ('vertical','Move up and down across your comfortable reach',4)]
        recommendation={}
        stage=0
        remaining=0
        previous=0
        def next_step():
            nonlocal remaining,previous
            phase,prompt,remaining=steps[stage]
            self.calibration.phase=phase
            previous=time.monotonic()
            text.setText(prompt)
        def begin():
            nonlocal stage
            recommendation.clear()
            self.calibration=Calibration()
            stage=0
            next_step()
            start.setEnabled(False); apply.setEnabled(False); timer.start()
        def tick():
            nonlocal stage,previous,remaining
            c=self.calibration
            phase,prompt,_=steps[stage]
            now=time.monotonic()
            dt=min(.2,now-previous); previous=now
            samples=getattr(c,phase)
            if len(samples)==getattr(c,'checked_count',0):
                text.setText(f'{stage+1}/3 · {prompt}. Point with the same hand and keep the other hand open or out of view.')
                return
            c.checked_count=len(samples)
            remaining-=dt
            text.setText(f'{stage+1}/3 · {prompt} · {math.ceil(max(0,remaining))} s · {len(samples)} samples')
            if remaining>0: return
            stage+=1
            c.checked_count=0
            if stage<len(steps):
                next_step()
                return
            timer.stop(); c.phase='done'; start.setEnabled(True)
            start.setText('Try again')
            try:
                recommendation.update(recommend(c.steady,c.sweep,c.vertical))
                r=recommendation
                text.setText(f"Sensitivity {r['cursor_gain']:.2f}× · Horizontal {r['cursor_gain_x']:.2f}× · Vertical {r['cursor_gain_y']:.2f}× · Smoothing {r['cursor_smooth']*1000:.0f} ms")
                if self.smart_precision:
                    note='Distance adjustment ready' if c.reference() else 'No palm reference · retry facing the camera for distance adjustment'
                    text.setText(text.text()+' · '+note)
                apply.setEnabled(True)
            except ValueError as exc: text.setText(str(exc))
        start.clicked.connect(begin); timer.timeout.connect(tick); apply.clicked.connect(dialog.accept)
        try:
            if self.run_gesture_dialog(dialog)==QDialog.DialogCode.Accepted and recommendation:
                for key,_,minimum,maximum,scale,default in CURSOR_CONTROLS:
                    if key in recommendation:
                        slider=self.cursor_sliders[key]; slider.blockSignals(True)
                        slider.setValue(round(recommendation[key]*scale)); slider.blockSignals(False)
                if self.physical_box.isChecked() and self.display_mm:
                    # Calibration measures effective gain on this display; convert to manual multipliers.
                    sx,sy=self.router.single.display_scale or (1.,1.)
                    for key,factor in [('cursor_gain_x',sx),('cursor_gain_y',sy)]:
                        slider=self.cursor_sliders[key]; slider.blockSignals(True)
                        slider.setValue(round(slider.value()/factor)); slider.blockSignals(False)
                self.palm_reference=self.calibration.reference()
                if self.palm_key:
                    self.settings.setValue(self.palm_key,self.palm_reference)
                self.router.single.palm_reference=self.palm_reference if self.smart_precision else 0.
                self.noise_adaptive.reset()
                self.apply_cursor_settings()
        finally:
            timer.stop(); self.calibration=None

    def set_fist_thumb_pause(self,enabled):
        self.router.fist_thumb_pause=bool(enabled)
        self.settings.setValue('fist_thumb_pause',bool(enabled))

    def set_click_mode(self,mode):
        self.click_mode=mode
        self.thumb_tuck.reset()
        self.settings.setValue('pointer_click_mode_v2',mode)
        self.router.reset()
        self.invalidate_controls()

    def set_physical_display(self,enabled):
        self.settings.setValue('physical_display',bool(enabled))
        self.detect_display()

    def detect_display(self):
        size=primary_size()
        self.display_mm=size
        engine=self.router.single
        old=engine.display_scale
        enabled=self.physical_box.isChecked() and size is not None
        engine.display_scale=None
        if size:
            w,h=size
            message=f'{w/10:g} × {h/10:g} cm · Centre ({w/20:g}, {h/20:g}) cm'
            if enabled:
                engine.display_scale=sensitivity_scale(size)
                if engine.display_scale:
                    sx,sy=engine.display_scale
                    message+=f' · Auto gain {sx:.2f}× / {sy:.2f}× · 1.00× manual = baseline'
        else:
            message='Physical dimensions unavailable. Using standard cursor mapping.'
        self.cursor_reanchor_box.setText('Start each new point at screen centre' if enabled else
                                         'Reset pointer to fingertip on each new point')
        self.display_info.setText(message)
        if old!=engine.display_scale:
            engine.freeze_cursor()

    def set_cursor_reanchor(self,enabled):
        self.router.single.cursor_reanchor=bool(enabled)
        self.settings.setValue('cursor_reanchor',bool(enabled))
        # Preserve the current pinch/drag; the setting takes effect only
        # when a genuinely new pointing session starts.

    def update_cursor_readouts(self):
        for key,_,minimum,maximum,scale,default in CURSOR_CONTROLS:
            value=self.cursor_sliders[key].value()/scale
            if key.startswith('cursor_gain'): text=f'{value:.2f}×'
            elif key.startswith('cursor_offset'): text=f'{value:+.0%}'
            else: text=f'{round(value*1000)} ms'
            self.cursor_readouts[key].setText(text)

    def apply_cursor_settings(self, _value=None):
        for key,_,minimum,maximum,scale,default in CURSOR_CONTROLS:
            value=self.cursor_sliders[key].value()/scale
            setattr(self.router.single,key,value)
            self.settings.setValue(key,value)
        self.update_cursor_readouts()
        # A click on a slider can change settings during the pinch itself.
        # Preserve the cursor session; rebase movement without snapping back.
        self.router.single.freeze_cursor()
        # Invalidate would cancel an in-progress drag on this very slider.
        if self.worker and not self.router.holding_button: self.invalidate_controls()
        # QSettings persists changes automatically; avoid blocking the GUI
        # on disk writes for each individual slider movement.

    def reset_cursor_settings(self):
        self.physical_box.setChecked(True)
        self.settings.remove('physical_reference_mm')
        self.detect_display()
        self.palm_reference=self.router.single.palm_reference=0.
        if self.palm_key: self.settings.remove(self.palm_key)
        self.cursor_reanchor_box.setChecked(True)
        for key,_,minimum,maximum,scale,default in CURSOR_CONTROLS:
            slider=self.cursor_sliders[key]; slider.blockSignals(True)
            slider.setValue(round(default*scale)); slider.blockSignals(False)
        self.apply_cursor_settings()

    def open_mini(self):
        if self.mini is None:
            self.mini=MiniCamera(self)
            size=self.settings.value('mini_size')
            position=self.settings.value('mini_position')
            if size: self.mini.resize(size)
            if position: self.mini.move(position)
        self.mini.show(); self.sync_mini(); self.mini.raise_(); self.mini.activateWindow()
        self.hide()

    def restore_dashboard(self):
        if self.mini is not None:
            self.settings.setValue('mini_size',self.mini.size())
            self.settings.setValue('mini_position',self.mini.pos())
            self.mini.hide()
        if not self.closing:
            self.showNormal(); self.raise_(); self.activateWindow()

    def sync_mini(self):
        if self.mini is None or not self.mini.isVisible(): return
        self.mini.vision.image=self.vision.image
        self.mini.vision.hands=self.vision.hands
        self.mini.vision.demo=self.vision.demo
        self.mini.vision.status=self.vision.status
        self.mini.vision.progress=self.vision.progress
        self.mini.hands.setText(self.hands.text())
        self.mini.feedback.setText(self.feedback.text())
        self.mini.live.setText(self.state.text())
        self.mini.vision.update()

    def open_guide(self):
        dialog=QDialog(self); dialog.setWindowTitle('Gesture guide'); dialog.resize(640,570)
        box=QVBoxLayout(dialog); box.setContentsMargins(22,22,22,22)
        box.addWidget(label('All gestures','heading'))
        box.addWidget(label('One workspace. Keep your palm facing the camera.','muted'))
        scroll=QScrollArea(); scroll.setWidgetResizable(True); content=QWidget(); grid=QGridLayout(content)
        for i,(_,title,detail) in enumerate(GUIDE):
            card=Card(); card.box.setContentsMargins(14,12,14,12)
            card.box.addWidget(label(title,'status',True)); card.box.addWidget(label(detail,'muted',True))
            grid.addWidget(card,i//2,i%2)
        scroll.setWidget(content); box.addWidget(scroll)
        box.addWidget(label('Hold two-hand quick actions for 1.2 seconds, then briefly close your hands.','muted',True))
        close=QDialogButtonBox(QDialogButtonBox.StandardButton.Close); close.rejected.connect(dialog.reject); box.addWidget(close)
        self.run_gesture_dialog(dialog)

    def open_hands(self):
        dialog=QDialog(self); dialog.setWindowTitle('My hands · local geometry filter'); dialog.resize(500,360)
        box=QVBoxLayout(dialog)
        box.addWidget(label('Enroll your hands','heading'))
        box.addWidget(label('Enroll each hand separately: face your open palm toward the camera, spread all fingers, and hold steady for about 4 seconds. Keep the other hand out of view.','muted',True))
        box.addWidget(label('After enrollment, show an open palm briefly to verify, then change freely between gestures. If tracking is lost, show your open palm again.','muted',True))
        box.addWidget(label('Approximate geometry matching. Similar hands may pass; this does not prove identity. Only joint proportions are stored locally.','muted',True))
        self.enrollment_label=label('Saved: '+(', '.join(self.identity.profiles) or 'none'),'status',True)
        box.addWidget(self.enrollment_label)
        for hand in ('Left','Right'):
            btn=button('Enroll / replace '+hand.lower()+' hand')
            btn.clicked.connect(lambda checked=False,h=hand:self.begin_enrollment(h))
            btn.setEnabled(self.camera_live and not self.demo)
            box.addWidget(btn)
        if self.demo or not self.camera_live:
            box.addWidget(label('Enrollment requires a live camera. Demo never saves hand profiles.','muted',True))
        forget=button('Forget saved hands'); forget.clicked.connect(self.forget_hands); box.addWidget(forget)
        close=QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(dialog.reject); box.addWidget(close)
        self.run_gesture_dialog(dialog)
        self.identity.cancel(); self.enrollment_label=None

    def begin_enrollment(self,hand):
        self.identity.begin(hand)
        self.enrollment_label.setText('Show only your '+hand.lower()+' open palm')

    def forget_hands(self):
        self.identity.cancel()
        try:
            self.identity.save({})
            self.enrollment_label.setText('Profiles removed. Enroll again before using the filter.')
        except OSError:
            self.enrollment_label.setText('Could not remove profiles. Check folder permissions.')

    def reset_demo(self):
        self.demo_start=time.monotonic(); self.router.reset()
        self.action_until=0

    def start_camera(self):
        if self.closing or self.camera is not None or self.demo: return
        self.last_error=''; self.state.setText('CONNECTING'); self.feedback.setText('Opening camera…')
        self.diagnostics=LiveDiagnostics()
        self.noise_adaptive.reset()
        self.active_backend=None
        options={'prefer_hd':True}
        smart=self.settings.value('smart_precision',True,bool)
        camera_index=self.settings.value('camera',0,int)
        selection=self.settings.value('camera_device','auto' if camera_index==0 else f'index:{camera_index}',str)
        devices=discover()
        device=resolve(devices,selection)
        if selection.startswith('device:') and device is None:
            self.camera_error('Selected camera not found. Reconnect it or choose another in Settings.')
            return
        if selection=='auto' and len(devices)>1 and device is None:
            self.camera_error('Multiple cameras detected. Choose your webcam by name in Settings.')
            return
        if selection.startswith('index:'):
            camera_index=int(selection.split(':')[1])
        self.camera_name=device.name if device else f'Camera index {camera_index} (unverified)'
        self.camera_indices=device.indices if device else None
        if device: options['device_indices']=device.indices
        self.camera_control_key='camera_controls/'+('device_'+device.key if device else f'index_{camera_index}')
        self.palm_key='palm_reference/'+self.camera_control_key.split('/')[-1]
        self.palm_reference=self.settings.value(self.palm_key,0.,float)
        self.router.single.palm_reference=self.palm_reference if smart else 0.
        options['manual_controls']=self.read_camera_controls(self.camera_control_key)
        self.camera=CameraWorker(camera_index,self.settings.value('mirror',True,bool),self.settings.value('swap_hands',False,bool),'Camera default','cpu' if smart else self.settings.value('accelerator','cpu',str),options,False if smart else self.settings.value('gpu_roi',False,bool))
        self.camera.progress.connect(self.feedback.setText)
        self.camera.ready.connect(self.camera_ready); self.camera.error.connect(self.camera_error)
        self.camera.finished.connect(self.camera_finished); self.camera.start()

    def camera_ready(self):
        if self.closing: return
        self.tracking_gap=False
        self.camera_live=True; self.last_frame=time.monotonic(); self.ready_at=self.last_frame+2
        self.identity.tracks.clear()
        self.router.reset(); self.router.paused=False; self.refresh()

    def camera_error(self,message):
        self.last_error=message; self.feedback.setText(message); self.state.setText('CAMERA UNAVAILABLE')
        self.pause('Camera unavailable')

    def camera_finished(self):
        self.camera=None; self.camera_live=False; self.ready_at=None
        if self.closing: self.close()
        elif getattr(self,'restart_pending',False):
            self.restart_pending=False; self.start_camera()

    def restart_camera(self):
        if self.demo: return
        self.pause('Camera restart'); self.restart_pending=True
        if self.camera: self.camera.requestInterruption()
        else: self.restart_pending=False; self.start_camera()

    def release_for_window_transition(self):
        # Do not pause tracking or require focus to return. End any old
        # pointer session and discard queued presses, keeping the last
        # desktop cursor and all user settings.
        self.router.reset()
        self.invalidate_controls()
        self.window_release_guard=True

    def minimize_dashboard(self):
        # changeEvent handles both the title bar and the dashboard button.
        self.showMinimized()

    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type()==QEvent.Type.WindowStateChange and hasattr(self,'router'):
            was_minimized=bool(event.oldState() & Qt.WindowState.WindowMinimized)
            if was_minimized!=self.isMinimized() and not self.closing:
                self.release_for_window_transition()

    def drag_watchdog_released(self,epoch):
        if self.pointer_worker and epoch==self.pointer_worker.epoch:
            self.release_for_window_transition()
            self.diagnostics.drag_watchdog_releases+=1
            self.feedback.setText('Mouse released after an input interruption · open your hand')

    def invalidate_controls(self):
        self.window_drag=None
        self.thumb_tuck.reset()
        if self.worker: self.current_epoch=self.worker.invalidate()
        if self.pointer_worker: self.pointer_worker.invalidate()

    def pause(self,reason='Manual pause'):
        if reason!='Dialog':
            self.last_pause_event={'reason':reason,'time':time.strftime('%Y-%m-%d %H:%M:%S')}
        self.pause_reason=reason
        self.router.paused=True; self.router.reset(); self.ready_at=None
        self.invalidate_controls()
        self.state.setText('PAUSED'); self.pause_btn.setText('Resume')

    def toggle_pause(self):
        if self.router.paused:
            self.router.paused=False; self.router.reset()
        else: self.pause()

    def tick(self):
        if self.closing: return
        now=time.monotonic()
        if self.last_tick_at is not None:
            self.diagnostics.tick_gap(now-self.last_tick_at)
        self.last_tick_at=now
        repaint = self.demo
        if self.monitor and not self.router.paused:
            if self.monitor.pause_pressed(): self.pause('Ctrl+Alt+P')
            elif self.monitor.corner_stop(): self.pause('Top-left corner stop')
        if self.demo:
            choice=self.demo_choice.currentText(); t=now-self.demo_start
            if choice in ('Switch tabs','Switch apps'):
                phase=t%4.4
                if phase<.8 or phase>2.8:
                    groups=[landmarks('neutral' if phase<.8 else 'fist')]
                    poses=[analyze(groups[0],hand='Right')]
                else:
                    direction=1 if int(t/4.4)%2==0 else -1
                    offset=direction*min(.36,max(0,phase-1.0)*.55)-direction*.18
                    groups=[landmarks('four' if choice=='Switch apps' else 'three',dx=offset)]
                    poses=[analyze(groups[0],hand='Right')]
            elif choice=='Close app':
                groups=[landmarks('middle_only' if .6 < t%4.4 < 3.2 else 'neutral')]
                poses=[analyze(groups[0],hand='Right')]
            elif choice=='Two-hand zoom':
                d=.14+.06*math.sin(t)
                groups=[landmarks('point',.15,dx=-d),landmarks('point',.15,dx=d)]
                poses=[analyze(groups[0],hand='Left'),analyze(groups[1],hand='Right')]
            else:
                kind={'Volume':'adjust','Brightness':'adjust','Pointer':'point','Scroll':'peace'}[choice]
                groups=[landmarks(kind,.7,dy=.08*math.sin(t))]
                poses=[analyze(groups[0],hand='Left' if choice=='Brightness' else 'Right')]
            self.vision.hands=groups; self.process(poses,now)
            self.telemetry.setText('Simulated input')
        elif self.camera_live and self.camera:
            # Check the old timestamp before accepting a fresh packet. A
            # Windows modal loop may have stalled the GUI during a press.
            limit=.35 if self.router.holding_button else 1.5
            if not self.router.paused and not self.tracking_gap and now-self.last_frame>limit:
                self.tracking_gap=True
                self.release_for_window_transition()
                self.feedback.setText('Waiting for fresh camera frames')
            packet=self.camera.take_frame()
            if packet:
                image,groups,poses,fps,stamp=packet[:5]
                meta=packet[5] if len(packet)>5 else {}
                if now-stamp<.3:
                    self.tracking_gap=False
                    self.last_frame=stamp; self.vision.image=image; self.vision.hands=groups
                    repaint = True
                    cw,ch=meta.get('capture_size',self.camera.capture_size)
                    iw,ih=meta.get('processing_size',self.camera.processing_size)
                    self.diagnostics.frame(stamp,now,fps,(cw,ch),(iw,ih),sum(p is not None for p in poses),meta)
                    if self.isMinimized() or not self.isVisible(): self.diagnostics.background_frames+=1
                    capture_fps=meta.get('capture_fps',0)
                    backend=meta.get('backend','CPU (MediaPipe)')
                    if self.active_backend is not None and backend!=self.active_backend:
                        self.router.reset(); self.identity.tracks.clear(); self.invalidate_controls()
                        self.ready_at=now+.5
                    self.active_backend=backend
                    codec=getattr(self.camera,'capture_properties',{}).get('driver_fourcc') or '?'
                    self.telemetry.setText(f'Cam {capture_fps:.0f} · Track {fps:.0f} FPS · {codec} · {cw}×{ch} · {iw}×{ih}' + (' · Fallback' if cw<1920 or ch<1080 else ''))
                    self.telemetry.setToolTip(getattr(self,'camera_name','Camera')+'\n'+backend+'\n'+meta.get('backend_note',''))
                    if self.ready_at and now<self.ready_at:
                        self.feedback.setText('Ready in '+str(math.ceil(self.ready_at-now))+'…')
                    else:
                        # Use camera sample timestamps, not GUI scheduling jitter.
                        self.ready_at=None; self.process(poses,stamp)
        if repaint:
            if self.isVisible() and not self.isMinimized(): self.vision.update()
            self.sync_mini()

    def preview_pose(self, pose):
        """Translate the drawn fingertip to actual desktop coordinates."""
        if (pose.kind != 'point' and not pose.point_hint) or pose.fingertip is None:
            return pose
        view = self.mini.vision if self.mini is not None and self.mini.isVisible() else self.vision
        if not view.isVisible() or view.window().isMinimized():
            return pose
        screen = QApplication.primaryScreen()
        if screen is None:
            return pose
        rect = view.image_rect(self.vision.image)
        origin = view.mapToGlobal(QPointF(rect.x(), rect.y()))
        geo = screen.geometry()
        return preview_motion(pose,
                              (origin.x(), origin.y(), rect.width(), rect.height()),
                              (geo.x(), geo.y(), geo.width(), geo.height()))

    def process(self,poses,now):
        if not self.demo:
            if self.click_mode in ('middle','index'):
                poses=pointer_contact(poses,self.click_mode=='middle')
        if self.identity.pending and not self.demo:
            completed=self.identity.enroll(poses,now)
            if completed:
                self.verification_enabled=True; self.settings.setValue('verify_hands',True)
            if self.enrollment_label: self.enrollment_label.setText(self.identity.status)
            self.vision.status=self.identity.status
            self.vision.progress=len(self.identity.samples)/60
            if not any(p and p.kind=='point' for p in poses): return
        if not self.demo and self.verification_enabled and not self.identity.verify(poses,now):
            self.diagnostics.block()
            self.router.reset()
            self.invalidate_controls()
            self.action_until=0
            self.feedback.setText(self.identity.status); self.vision.status=self.identity.status
            self.vision.progress=0
            self.hands.setText('Hand verification required')
            self.state.setText('LOCKED'); self.sync_mini()
            return
        poses=[p for p in poses if p]
        if self.window_release_guard and not self.router.paused:
            # The router was reset at the window boundary. It requires a
            # fresh open hand before a press, so movement can resume now.
            # Keep a lone leftover fist from becoming mute/play-pause.
            closed=[p for p in poses if p.kind=='fist' or p.folded]
            if len(poses)==1 and closed:
                self.feedback.setText('Open the click hand to click again')
                return
            if self.click_mode=='fist':
                self.window_release_guard=bool(closed or (
                    len(poses)==1 and poses[0].kind=='point' and poses[0].ratio<=.55))
            else:
                self.window_release_guard=False
        self.hands.setText('   ·   '.join(p.hand+' hand' for p in poses) or 'No hands in view')
        self.router.single.tuck_mode=not self.demo and self.click_mode=='tuck'
        if self.router.single.tuck_mode:
            if self.router.paused: self.thumb_tuck.reset()
            poses=self.thumb_tuck.update(poses,now)
        mapped=[self.preview_pose(p) for p in poses]
        dialog=QApplication.activeModalWidget()
        if dialog is not None and not self.router.paused:
            if self.calibration is not None:
                samples=mapped
                if self.click_mode=='fist' and len(mapped)==2 and mapped[0].hand!=mapped[1].hand:
                    samples=[p for p in mapped if p.kind not in ('palm','four')]
                if len(samples)==1: self.calibration.observe(samples[0])
            # Avoid latching desktop gestures during dialog navigation.
            if not any(p.kind=='point' or p.point_hint for p in mapped) and not (
                    len(mapped)==1 and mapped[0].kind=='peace'):
                mapped=[]
        if self.smart_precision and not self.router.paused and not self.router.holding_button and len(mapped)==1:
            point=mapped[0]
            if point.kind=='point' and point.ratio>.65 and point.fingertip is not None:
                xy=point.motion_tip or point.screen_fingertip or point.fingertip
                live=self.noise_adaptive.observe(xy,point.hand,point.screen_fingertip is not None,now)
                self.router.single.cursor_smooth=adaptive_smoothing(self.cursor_sliders['cursor_smooth'].value()/1000,live)
        recovered_before=self.router.recovered_points
        if not self.demo and self.click_mode=='fist':
            actions=self.router.update_fist(mapped,now)
        else:
            actions=self.router.update(mapped,now)
        if dialog is not None:
            actions=self.dialog_actions(dialog,actions)
        if not self.demo and dialog is None and not self.router.paused:
            actions=self.route_window_drag(actions)
        if self.router.recovered_points>recovered_before: self.diagnostics.pointer_recoveries+=1
        if not self.demo and self.pointer_worker and self.router.holding_button:
            self.pointer_worker.renew_drag()
        if not self.demo:
            if self.router.paused: self.diagnostics.block(paused=True)
            self.diagnostics.actions(actions)
        for action in actions:
            if action.name=='toggle_pause':
                self.pause_reason='Left thumbs-up' if self.router.paused else ''
                if self.router.paused:
                    self.last_pause_event={'reason':self.pause_reason,'time':time.strftime('%Y-%m-%d %H:%M:%S')}
                self.invalidate_controls()
            elif self.demo:
                if action.name=='volume': self.volume.set_level(action.value)
                elif action.name=='brightness': self.brightness_meter.set_level(action.value)
                if action.name in ('tab_next','tab_previous','app_next','app_previous','close_app'):
                    self.acknowledge_tab(action.name, demo=True)
            elif self.worker and not self.router.paused:
                target = self.worker if action.name in ('volume','brightness','mute','read_audio','read_display') else (self.pointer_worker or self.worker)
                target.submit(action,self.settings.value('display',0,int))
        status=self.error_message if now<self.error_until else self.action_message if now<self.action_until else self.router.status
        if self.router.paused and self.pause_reason and now>=self.error_until:
            status=f'Paused · {self.pause_reason} · Left thumbs-up to resume'
        self.feedback.setText(status); self.vision.status=status
        self.tab_status.setText('Ready · open your hand for the next gesture.' if self.router.reset_fist_held else 'Close your hand for a moment, then swipe again.' if self.router.tab_blocked or self.router.app_blocked else 'Swipe → loose fist → swipe again. Keep your hand in view.')
        self.vision.progress=self.router.progress
        self.state.setText('DEMO' if self.demo else 'PAUSED' if self.router.paused else 'LIVE')
        self.pause_btn.setText('Resume' if self.router.paused else 'Pause')
        self.sync_mini()

    def window_at_handle(self,pos):
        if QApplication.activePopupWidget() or QApplication.activeModalWidget():
            return None
        for window in (self.mini,self):
            if window is None or not window.isVisible() or window.isMinimized():
                continue
            if not window.frameGeometry().contains(pos): continue
            handle=window.move_handle
            if QApplication.widgetAt(pos) is handle:
                return window
            # Only intercept the actual caption, never system buttons,
            # resize borders, or another application's overlapping window.
            if sys.platform=='win32' and pos.y()<window.mapToGlobal(QPointF(0,0)).y():
                if caption_at(window,pos):
                    return window
        return None

    def route_window_drag(self,actions):
        """Move our own windows without entering the Windows modal move loop."""
        result=[]
        for action in actions:
            if action.name not in ('drag_down','drag_move','drag_up'):
                result.append(action)
                continue
            if action.name=='drag_up' or action.value is None:
                if self.window_drag is None: result.append(action)
                self.window_drag=None
                continue
            geo=QApplication.primaryScreen().geometry()
            x,y=action.value
            pos=QPointF(geo.x()+x*(geo.width()-1),geo.y()+y*(geo.height()-1)).toPoint()
            if action.name=='drag_down':
                window=self.window_at_handle(pos)
                if window is not None:
                    self.window_drag=(window,pos,window.frameGeometry().topLeft())
                    window.raise_()
            if self.window_drag is None:
                result.append(action)
                continue
            window,start,origin=self.window_drag
            if action.name=='drag_move' and window.isVisible() and not window.isMinimized():
                if window.isMaximized():
                    fraction=(start.x()-origin.x())/max(1,window.width())
                    offset=start.y()-origin.y()
                    window.showNormal()
                    origin=QPointF(start.x()-fraction*window.width(),start.y()-offset).toPoint()
                    self.window_drag=(window,start,origin)
                dest=origin+(pos-start)
                area=QApplication.primaryScreen().availableGeometry()
                dest.setY(max(area.top(),min(dest.y(),area.bottom()-32)))
                dest.setX(max(area.left()-window.width()+96,min(dest.x(),area.right()-96)))
                window.move(dest)
            result.append(Action('move',action.value))
        if not self.router.holding_button:
            self.window_drag=None
        return result

    def run_gesture_dialog(self,dialog):
        # Qt's nested event loop keeps the frame timer running. A press
        # must never carry over from the parent into a new dialog or back.
        self.release_for_window_transition()
        try:
            return dialog.exec()
        finally:
            self.release_for_window_transition()

    def dialog_actions(self,dialog,actions):
        allowed=[]
        popup=QApplication.activePopupWidget()
        for action in actions:
            if action.name in ('move','drag_move','drag_up','toggle_pause'):
                allowed.append(action)
            elif action.name in ('click','drag_down','scroll'):
                if action.name=='scroll':
                    from PySide6.QtGui import QCursor
                    pos=QCursor.pos()
                else:
                    if action.value is None: continue
                    geo=QApplication.primaryScreen().geometry()
                    x,y=action.value
                    pos=QPointF(geo.x()+x*(geo.width()-1),geo.y()+y*(geo.height()-1)).toPoint()
                if dialog.frameGeometry().contains(pos) or (popup and popup.frameGeometry().contains(pos)):
                    allowed.append(action)
        return allowed

    def refresh(self):
        if self.physical_box.isChecked() and not self.router.holding_button:
            self.detect_display()
        if self.worker:
            self.worker.submit(Action('read_audio')); self.worker.submit(Action('read_display'),self.settings.value('display',0,int))

    def acknowledge_tab(self,name,demo=False):
        direction={'tab_next':'Next tab →','tab_previous':'← Previous tab',
                   'app_next':'Alt + Tab →','app_previous':'← Alt + Shift + Tab',
                   'close_app':'Close request (Alt + F4)'}[name]
        self.action_message=('Demo · ' if demo else 'Shortcut sent · ')+direction
        self.action_until=time.monotonic()+1.1

    def result(self,name,data,epoch):
        if self.worker and epoch != self.worker.epoch: return
        if 'volume' in data: self.volume.set_level(data['volume'])
        if 'muted' in data: self.volume.set_muted(data['muted'])
        if 'brightness' in data: self.brightness_meter.set_level(data['brightness'])
        if name in ('tab_next','tab_previous','app_next','app_previous','close_app'): self.acknowledge_tab(name)

    def pointer_error(self,name,message,epoch):
        if self.pointer_worker and epoch != self.pointer_worker.epoch: return
        self.last_pointer_error={'action':name,'message':message,'time':time.strftime('%Y-%m-%d %H:%M:%S')}
        self.show_control_error(name,message)

    def error(self,name,message,epoch):
        if self.worker and epoch != self.worker.epoch: return
        self.show_control_error(name,message)

    def show_control_error(self,name,message):
        self.error_message=message; self.error_until=time.monotonic()+4
        self.feedback.setText(message)
        if name in ('startup','release_failed'):
            if not self.router.paused: self.pause('Mouse release failed' if name=='release_failed' else 'Input startup failed')
        elif name in ('move','click','drag_down','drag_move','drag_up') and not self.router.paused:
            # The worker confirmed button release. Drop stale input and
            # briefly back off rather than retrying the failed click.
            self.release_for_window_transition()
            self.ready_at=time.monotonic()+.12
            self.error_until=self.ready_at
            self.error_message='Pointer interrupted · waiting for new movement'
            self.feedback.setText(self.error_message)

    def load_tuning(self):
        self.router.single.cursor_reanchor=self.settings.value('cursor_reanchor',True,bool)
        self.smart_precision=self.settings.value('smart_precision',True,bool)
        self.router.motion_recovery=self.smart_precision or self.settings.value('motion_recovery',True,bool)
        self.router.single.low=max(0,self.settings.value('low',.18,float))
        self.router.single.high=max(self.router.single.low+.25,self.settings.value('high',1.15,float))
        self.router.single.smooth=max(.03,min(.3,self.settings.value('smooth',.10,float)))
        for key,_,minimum,maximum,scale,default in CURSOR_CONTROLS:
            value=self.settings.value(key,default,float)
            if not math.isfinite(value): value=default
            setattr(self.router.single,key,max(minimum/scale,min(maximum/scale,value)))

    def read_camera_controls(self,key):
        try: return valid_controls(json.loads(self.settings.value(key,'{}',str)))
        except (ValueError,TypeError): return {}

    def open_settings(self):
        dialog=QDialog(self); dialog.setWindowTitle('AuraFlow settings'); outer=QVBoxLayout(dialog)
        form=QFormLayout(); outer.addLayout(form)
        smart_box=QCheckBox('Smart precision (includes calibrated distance adjustment)'); smart_box.setChecked(self.settings.value('smart_precision',True,bool)); form.addRow(smart_box)
        form.addRow(label('Camera requests 1080p at 30 FPS, then 720p or driver default if unavailable. Smart precision adjusts pointer tracking only.','muted',True))
        advanced=QWidget(); details=QFormLayout(advanced)
        advanced_button=button('Advanced settings'); outer.addWidget(advanced_button); outer.addWidget(advanced); advanced.hide()
        advanced_button.clicked.connect(lambda: advanced.setVisible(not advanced.isVisible()))
        camera=QComboBox(); camera.addItem('Auto (prefer one detected Logitech camera)','auto')
        devices=discover()
        for device in devices:
            suffix=', '.join(f'{name} #{index}' for name,index in device.indices.items())
            camera.addItem(f'{device.name} ({suffix})','device:'+device.key)
        for n in range(10): camera.addItem(f'Manual camera index {n}',f'index:{n}')
        old_index=self.settings.value('camera',0,int)
        selection=self.settings.value('camera_device','auto' if old_index==0 else f'index:{old_index}',str)
        if camera.findData(selection)<0: camera.addItem('Disconnected selected camera',selection)
        camera.setCurrentIndex(max(0,camera.findData(selection)))
        display=QSpinBox(); display.setRange(0,9); display.setValue(self.settings.value('display',0,int))
        motion_recovery=QCheckBox('Recover pointer after brief tracking loss'); motion_recovery.setChecked(self.settings.value('motion_recovery',True,bool))
        gpu_roi=QCheckBox('GPU ROI acceleration (experimental)'); gpu_roi.setChecked(self.settings.value('gpu_roi',False,bool))
        accelerator=QComboBox()
        for name,key in choices(adapters()): accelerator.addItem(name,key)
        selected_gpu=self.settings.value('accelerator','auto',str)
        index=accelerator.findData(selected_gpu)
        accelerator.setCurrentIndex(max(0,index))
        mirror=QCheckBox('Mirror preview'); mirror.setChecked(self.settings.value('mirror',True,bool))
        swap=QCheckBox('Swap anatomical left / right labels'); swap.setChecked(self.settings.value('swap_hands',False,bool))
        verify=QCheckBox('Use enrolled-hand geometry filter'); verify.setChecked(self.verification_enabled)
        sensitivity=QComboBox(); sensitivity.addItems(['Strict','Balanced','Tolerant'])
        sensitivity.setCurrentIndex(min(range(3),key=lambda i:abs((.07,.10,.14)[i]-self.identity.threshold)))
        low=QDoubleSpinBox(); low.setRange(0,.7); low.setSingleStep(.02); low.setValue(self.router.single.low)
        high=QDoubleSpinBox(); high.setRange(.4,2); high.setSingleStep(.05); high.setValue(self.router.single.high)
        smooth=QDoubleSpinBox(); smooth.setRange(.03,.3); smooth.setSingleStep(.01); smooth.setValue(self.router.single.smooth)
        details.addRow('Closed pinch ratio',low); details.addRow('Open pinch ratio',high); details.addRow('Level smoothing',smooth)
        form.addRow('Camera',camera)
        # Keep the common camera controls visible without bringing back the optimizer.
        brightness_enable=QCheckBox('Adjust brightness')
        brightness=QDoubleSpinBox(); brightness.setRange(-10000,10000); brightness.setDecimals(1); brightness.setSingleStep(5)
        brightness_row=QHBoxLayout(); brightness_row.addWidget(brightness_enable); brightness_row.addWidget(brightness)
        form.addRow('Brightness',brightness_row)
        exposure=QComboBox(); exposure.addItem('Camera default',None)
        for n in range(-3,-11,-1): exposure.addItem(str(n),n)
        form.addRow('Exposure',exposure)
        camera_status=label('','muted',True); form.addRow(camera_status)
        reset_camera=button('Reset brightness / exposure'); form.addRow(reset_camera)
        brightness_enable.toggled.connect(brightness.setEnabled)
        def control_key():
            selection=camera.currentData()
            device=resolve(devices,selection)
            index=int(selection.split(':')[1]) if selection.startswith('index:') else 0
            return 'camera_controls/'+('device_'+device.key if device else f'index_{index}')
        def load_camera_controls():
            key=control_key()
            values=self.read_camera_controls(key)
            props=getattr(self.camera,'capture_properties',{}) if self.camera and key==getattr(self,'camera_control_key',None) else {}
            baseline=props.get('original_controls',{}).get('brightness',props.get('brightness'))
            brightness.setValue(values.get('brightness',baseline if isinstance(baseline,(int,float)) and math.isfinite(baseline) else 0))
            brightness_enable.setChecked('brightness' in values)
            brightness.setEnabled(brightness_enable.isChecked())
            exposure.setCurrentIndex(max(0,exposure.findData(values.get('exposure'))))
            message='Driver units vary by camera. Lower brightness or choose a more negative exposure for less blur; add light if too dark.'
            if props:
                message=f"Driver reports brightness {props.get('brightness','?')} · exposure {props.get('exposure','?')}. "+message
                rejected=[k for k,v in props.get('manual_controls',{}).items() if not v.get('matched')]
                if rejected: message+=' Driver did not confirm: '+', '.join(rejected)+'.'
            camera_status.setText(message)
        def reset_camera_controls():
            brightness_enable.setChecked(False)
            exposure.setCurrentIndex(0)
            camera_status.setText('Camera overrides disabled on Save. The previous driver state is restored when supported; this is not a factory reset.')
        camera.currentIndexChanged.connect(lambda _:load_camera_controls())
        reset_camera.clicked.connect(reset_camera_controls)
        load_camera_controls()
        details.addRow(motion_recovery); details.addRow(gpu_roi)
        details.addRow('Processing device',accelerator)
        details.addRow(label('GPU is experimental. Run Enable_GPU.bat first. Show one hand during GPU startup to align labels. Hover over FPS for the active backend.','muted',True))
        form.addRow('Display',display); details.addRow(mirror); details.addRow(swap)
        form.addRow(verify); details.addRow('Hand matching',sensitivity)
        details.addRow(label('Enroll both hands using My hands. Stricter matching may reject your own gestures. Tolerant matching may accept more other hands.','muted',True))
        details.addRow(label('If your camera already mirrors its image, use Swap labels.\nCamera opens automatically; there is no app permission prompt.','muted',True))
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); outer.addWidget(buttons)
        accepted=self.run_gesture_dialog(dialog)==QDialog.DialogCode.Accepted
        if accepted:
            self.settings.setValue('smart_precision',smart_box.isChecked())
            self.verification_enabled=verify.isChecked()
            self.identity.threshold=(.07,.10,.14)[sensitivity.currentIndex()]
            self.settings.setValue('verify_hands',self.verification_enabled)
            self.settings.setValue('accelerator',accelerator.currentData())
            self.settings.setValue('motion_recovery',motion_recovery.isChecked())
            self.settings.setValue('gpu_roi',gpu_roi.isChecked())
            self.settings.setValue('hand_threshold',self.identity.threshold)
            self.identity.tracks.clear()
            selection=camera.currentData()
            self.settings.setValue('camera_device',selection)
            values={}
            if brightness_enable.isChecked(): values['brightness']=brightness.value()
            if exposure.currentData() is not None: values['exposure']=exposure.currentData()
            if values: self.settings.setValue(control_key(),json.dumps(valid_controls(values)))
            else: self.settings.remove(control_key())
            manual_index=int(selection.split(':')[1]) if selection.startswith('index:') else 0
            for key,value in [('camera',manual_index),('display',display.value()),('mirror',mirror.isChecked()),('swap_hands',swap.isChecked()),('low',low.value()),('high',max(low.value()+.25,high.value())),('smooth',smooth.value())]: self.settings.setValue(key,value)
        self.load_tuning()
        if accepted: self.restart_camera()

    def closeEvent(self,event):
        self.closing=True; self.timer.stop(); self.poll.stop()
        if self.mini is not None:
            self.settings.setValue('mini_size',self.mini.size())
            self.settings.setValue('mini_position',self.mini.pos())
            self.mini.hide()
        if self.camera: self.camera.requestInterruption()
        if self.worker: self.worker.stop()
        if self.pointer_worker: self.pointer_worker.stop()
        self.settings.sync()
        # Keep Qt and workers alive until their blocking operations finish.
        active=any(w is not None and w.isRunning() for w in (self.camera,self.worker,self.pointer_worker))
        if active:
            event.ignore(); QTimer.singleShot(100,self.close)
        else: event.accept()
