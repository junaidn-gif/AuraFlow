<div align="center">

# AuraFlow
### Hands-free Windows control powered by computer vision

**Version 2.9.5** · Python · OpenCV · MediaPipe · Qt

Control your desktop with hand gestures—no mouse or keyboard required for supported actions.

</div>

![AuraFlow dashboard preview](preview.png)

> **Status:** Prototype. Automated gesture, Qt lifecycle, and rendered-UI checks were performed on Linux; live Windows camera tracking and hardware effects still need testing on the target laptop.

## Overview

AuraFlow is a Windows desktop application that interprets webcam hand landmarks as commands for everyday computer interaction. Move the pointer, click, adjust volume or brightness, control media, switch browser tabs and desktop applications, zoom, capture screenshots, and pause controls—all from a single dashboard without choosing modes.

The camera opens automatically. Controls become available after camera settling and hand verification. Camera video stays on your computer. AuraFlow does **not** show an in-app camera consent dialog; Windows camera privacy settings may still block access.

## Features

- **Desktop interaction:** Cursor movement, clicking, scrolling, app switching, browser-tab navigation, and closing the focused window.
- **System and media controls:** Volume, brightness, mute, media playback, and track navigation.
- **Two-hand shortcuts:** Zoom, reset zoom, screenshots, and show/hide desktop.
- **Hand enrollment:** Local experimental hand-geometry verification with separate left/right profiles.
- **Continuous use:** Reset completed gestures with a brief fist without taking your hands out of view.
- **Mini camera:** Resizable always-on-top live preview while controls remain active.
- **Safety controls:** Pause/resume gesture, keyboard pause shortcut, and mouse-corner pause.
- **Demo mode:** Try a simulation without a webcam or system actions.

## Getting started

### Requirements

- Windows desktop or laptop with a webcam.
- **64-bit Python 3.12** recommended. The pinned MediaPipe dependency supports Python 3.11/3.12 in this project; if you already use Python 3.13, install Python 3.12 alongside it.
- The complete project folder, including its scripts, `requirements.txt`, and model assets.

### Installation

1. Download the project ZIP (or clone the repository) and extract it into a **new folder**. Keep its contents together.
2. Install 64-bit Python 3.12 if needed.
3. Double-click **`Start_AuraFlow.bat`**. On first launch, the script installs dependencies.
4. Confirm the application title says **AuraFlow 2.9.5**.
5. Allow desktop camera access in Windows privacy settings if the webcam is blocked.
6. Enroll your hands using the instructions below before attempting gesture controls.

**Optional:** `Try_Demo.bat` launches a simulation with no webcam or system commands. `Build_EXE.bat` can build a Windows executable locally.

## Application preview

The dashboard shows the live camera, current action, volume/brightness indicators, and a browser-tab hint. Select **View all gestures** for the in-app guide; controls pause while the guide is open and return to their previous pause state when it closes.

The **Mini camera** button switches to a small always-on-top window showing a clean camera feed, detected hand, current action, and live/paused state. Move or resize it as needed; its size and position are remembered. **Dashboard** or closing the mini window returns to the full interface. Closing the main dashboard exits AuraFlow. Both views share the same camera connection.

## Gesture reference

Keep your palm facing the camera and your entire hand visible. **Right** and **left** refer to anatomical hands (check the live label; see Settings below).

| Gesture | Result |
|---|---|
| Either index finger only; move one hand | Move cursor by index fingertip displacement |
| Either thumb/index pinch after opening | Left click; cursor freezes during pinch |
| Right thumb/index pinch, pinky extended, middle/ring folded | Adjust volume |
| Left thumb/index pinch, pinky extended, middle/ring folded | Adjust brightness |
| Fold pinky | Stop adjusting volume/brightness |
| Hold right fist | Mute/unmute |
| Hold left fist | Play/pause media |
| One open five-finger palm; horizontal swipe | Previous/next media track |
| One V sign; vertical movement | Scroll |
| Four fingers extended, thumb tucked; horizontal swipe | Switch desktop apps (Alt+Tab / Alt+Shift+Tab) |
| Index + middle + ring extended; horizontal swipe | Switch tabs in focused app (Ctrl+Tab / Ctrl+Shift+Tab) |
| Pinch with both hands, then spread / bring together | Zoom in / out |
| Both fists held 0.9 seconds | Reset zoom |
| Two V signs held 1.2 seconds | Windows screenshot shortcut |
| Two open palms held 1.2 seconds | Show/hide desktop |
| **Left thumbs-up alone** held 0.9 seconds | Pause/resume all actions |
| **Middle finger only**, thumb and other fingers tucked; one steady hand held 1.2 seconds | Close focused window (Alt+F4) |

### Swipes, shortcuts, and repeat actions

- **Tabs:** Focus the browser or another app supporting tab shortcuts, hold index + middle + ring, and swipe horizontally in the direction shown by the preview. Right goes to the next tab; left goes to the previous. You may hold the pose before swiping—there is no initial 0.8-second deadline. This switches **tabs**, not separate application windows. A shortcut-sent message confirms the shortcut was issued, not that every application responded.
- **Apps:** Extend four fingers with thumb tucked and swipe right for Alt+Tab or left for Alt+Shift+Tab. Each gesture sends/releases one shortcut; Windows determines recent-app order. A partly folded thumb is neutral. Two four-finger hands do not activate Show Desktop.
- **Repeat without leaving frame:** After a swipe or confirmed hold action, make a loose fist for about **0.25 seconds**, wait for **Ready**, then open steadily for about **0.15 seconds** before the next action. The reset fist is consumed, so it will not accidentally mute, play/pause, or reset zoom. To mute deliberately afterward, open your hand and form a fresh fist. Continuous pointer movement, level adjustment, zoom, and scrolling do not require this reset. Clicking still uses opening and reclosing the pinch.
- **Two-hand gestures** suppress single-hand commands. Keep your other hand out of view for single-hand actions. The left thumbs-up alone controls pause/resume; misclassification is still possible, so watch feedback.
- **Shortcut support:** Zoom uses Ctrl+plus/minus and Ctrl+0; support depends on the focused application. Screenshots use Win+PrintScreen (normally saved under Pictures/Screenshots). Show desktop uses Win+D. AuraFlow does not delete files or send messages.

### Close-window gesture: use with care

Show only the middle finger on **one hand**, tuck the others and thumb, and hold steady for **1.2 seconds**. The preview displays progress. Moving or changing pose cancels the countdown. AuraFlow sends **Alt+F4 once** to the focused window: it does not force-quit or dismiss unsaved-work prompts. If the desktop is focused, Windows may show its shutdown dialog. Practice using the **Close app demo** first. Briefly make a fist and reopen to reset.

## Enroll and verify your hands

AuraFlow's local hand-geometry filter starts **enabled**.

1. Open **My hands → Enroll / replace right hand**.
2. Show **only your right hand**, palm facing the camera, all fingers spread. Hold still for roughly **four seconds (60 accepted frames)**.
3. Repeat for the **left hand** to use brightness, pause/resume, and two-hand gestures.
4. If the labels are swapped, correct them in **Settings** before enrolling.
5. Show each enrolled open palm for at least **0.6 seconds** to unlock gestures.

Enrollment pauses controls while the camera preview remains live. Canceling keeps existing profiles. You can replace either profile or forget both from **My hands**. Profiles persist between launches in `hand_profile.json` in AuraFlow's local Qt application-data folder; they contain **normalized 3D joint-length ratios**, not photos or video. Existing 2.7 profiles remain compatible.

Once verified, palm geometry and position continuity maintain tracking through pinches, fists, and other poses; curled fingers are not compared against the open-palm finger profile. **All visible hands must be verified**: unmatched, ambiguous, or missing data blocks the entire frame and clears pending controls. Tracking gaps, position jumps, or incompatible palms require fresh open-palm verification. This also applies to pause/resume and Alt+F4; mouse Settings remain available.

### Important verification limitations

This is an **experimental geometry filter, not secure biometric authentication**. Similar hand proportions or a closely substituted hand may pass, and occlusion can interrupt tracking. No measured biometric accuracy or guarantee of owner-only operation is claimed. Settings offers **Strict**, **Balanced**, and **Tolerant** matching, plus an explicit filter-disable switch. Start with **Balanced**; re-enroll in good lighting if rejected. Tolerant matching increases the chance of accepting another person's hand. Demo mode bypasses verification, saves no profiles, and sends no system commands.

## Settings, pause, and recovery

- **Hand labels:** Inference uses the original camera frame; preview mirroring is separate. Raise your actual right hand and check its label. If your camera driver mirrors the image, use **Settings → Swap anatomical left/right labels**.
- **Other settings:** Camera index, display index, pinch range, and smoothing. Controls pause while Settings is open; saving reconnects the camera automatically.
- **Pause/resume:** Hold the **left thumbs-up alone**; `Ctrl+Alt+P` pauses globally. `Esc` pauses while AuraFlow has focus. Moving the physical mouse to the **top-left corner** also pauses controls; move it away before resuming.
- **Tracking interruptions:** A tracking stall pauses controls. When tracking returns, use the left thumbs-up alone to resume. **Reconnect camera** is available after another app or an unplug event interrupts access.
- **Click priority:** A closed thumb/index pinch takes priority over fist or thumbs-up recognition. A curled index during pinch should not turn a click into pause. Thumbs-up requires the thumb clearly separated from the index and pointed upward; right-hand or unlabelled thumbs-up does not pause/resume.

## How it works

```text
Webcam frame
    ↓
Hand landmarks and anatomical hand labels
    ↓
Optional local hand-geometry verification
    ↓
Gesture and motion interpretation
    ↓
Safety gates, hold timers, and reset logic
    ↓
Windows keyboard, mouse, media, and display commands
```

**Main project components** (based on the repository file names):

| Path | Role |
|---|---|
| `main.py` / `bootstrap.py` | Application entry/startup files |
| `auraflow/gestures.py` | Gesture-related logic |
| `auraflow/handsfree.py` | Hands-free interaction logic |
| `auraflow/identity.py` | Hand identity/geometry logic |
| `auraflow/system.py` | System interaction logic |
| `auraflow/widgets.py` | UI widgets |
| `auraflow/workers.py` | Background worker logic |
| `models/hand_landmarker.task` | Hand landmark model asset |
| `requirements.txt` | Python dependencies |
| `tests/` | Automated test files |

## Testing and current limitations

Automated gesture checks, Qt startup/lifecycle checks, and rendered UI checks were performed on **Linux**. The following still need live verification on the target **Windows laptop**: camera hand labels, real-time gesture reliability, and actual hardware/system effects. The hand-geometry filter is experimental and should not be used as a security boundary. Some keyboard shortcuts work only in applications that support them.

## Roadmap

Potential future improvements (not claims about existing functionality):

- Run and document repeatable real-world Windows gesture tests.
- Measure false positives and hand-verification reliability across users and lighting conditions.
- Add a visual setup/troubleshooting guide and demonstration video.
- Improve onboarding and calibration based on testing feedback.

## Version notes

- **2.7.1:** Latest documented release; hand verification continues through curled-finger gestures after open-palm verification.
- **2.5:** Mini camera window with live landmarks and status.
- **2.4:** Gesture reset without removing hands from view.
- **2.3:** Pinch-click priority and stricter thumbs-up recognition.

---

**AuraFlow 2.9.5** · Built for hands-free desktop interaction. Feedback and contributions are welcome once the repository is published.


### Cursor settings (2.8.8)

Open **Cursor settings** in the dashboard sidebar. Either hand can control the cursor, one at a time. On the first confirmed pointing activation after starting AuraFlow with a visible camera preview on the primary screen, the Windows cursor starts directly over the displayed index fingertip at zero offsets, regardless of gain (except for a small screen-edge safety margin). The mapping uses the actual image rectangle, including letterboxing, window position and display scaling. Higher gain amplifies subsequent movement from that initial preview location; 1× tracks preview movement, with smoothing. The mini camera is supported. If the preview is hidden or outside the primary screen, camera-to-primary-screen mapping is used as a fallback. Lower your finger and point again to continue moving from the current desktop cursor position, without returning to the displayed fingertip. Switching hands, losing tracking, or pausing also preserves the current desktop cursor. The index fingertip controls relative movement. A physical mouse movement while gestures are inactive is respected on resumption when the cursor is on the primary display. The normal webcam maps camera coordinates to the primary display, not the physical intersection of a finger-pointing ray with the monitor. Horizontal and vertical gains multiply the overall gain; offsets are percentages of screen width or height. Low gains may limit reachable screen edges. Smoothing is a separate time constant; 0 ms disables it. Changes apply immediately and are saved locally. Reset restores 1× gain, zero offsets and 100 ms smoothing. Pinching freezes the cursor at the last commanded position, clicks there, and resumes movement from that position after reopening the pinch without snapping back to the fingertip; two-hand controls retain priority; zoom and other gesture references are unchanged. Use Ctrl+Alt+P to pause if needed while adjusting with a physical mouse. No ZED camera support is introduced in this update.

Pinch stabilization (2.8.5): a strong closing trend or corroborating index curl locks motion early; minor fluctuations do not. Confirmed clicks preserve the frozen position and release without snapping back. Cursor smoothing adapts to movement size before gain; zero smoothing remains exact. Coordinate-space changes preserve the current pointer. Webcam accuracy requires live validation.

### Pinch and drag (2.8.6)
Point at a slider thumb, pinch until the hold is confirmed (~180 ms), keep the pinch closed and move the whole hand. Open the pinch to release. A stationary pinch acts as a normal click on release. Palm displacement drives dragging to avoid fingertip deformation; sensitivity and smoothing are held constant for each drag. Pause, lost tracking, switching hands, two-hand gestures and shutdown release the held mouse button. Windows system-wide drag support is enabled in the dashboard; the camera-independent router defaults to legacy click behavior unless drag_enabled=True is supplied. Physical webcam and real Windows slider interactions require live verification.

### Continuous cursor motion (2.8.7)
Early pinch evidence now records the aim position without freezing ordinary open-hand movement. Motion locks only near contact and confirmed clicks use the recorded target. Removed the filter deadband and screen-edge overshoot; pointer and keyboard actions use a separate worker from potentially slow audio/brightness calls. Existing drag and sensitivity settings remain supported. Physical webcam and Windows pointer behavior still require live validation.

### Clean live preview (2.8.9)
Live dashboard and mini camera feeds no longer draw hand skeleton lines, landmark dots, or the dashed pinch guide. Detection, hand verification, cursor movement, and all gestures remain unchanged. Synthetic demo illustrations are retained for practice.

### Pointer continuity (2.9.0)
The active pointing session accepts borderline but geometrically plausible pointing poses, preventing a single uncertain finger classification from interrupting motion. Brief missed observations hold the cursor and resume on a nearby same-hand open point; missing data cannot confirm a click. A precise 16 ms GUI poll consumes fresh camera samples without reprocessing them; the filter uses camera sample timestamps. This does not increase the webcam's actual frame rate. Hand verification remains fail-closed, as before. Live accuracy depends on camera quality and lighting.

### Precision camera engine (2.9.1)
Camera performance modes: Auto (720p/60 requested, measured adaptive inference size), Low (480-pixel inference long edge), Balanced (640), High (native up to 1280). Low/Balanced request 640×480 at 30 FPS. Camera drivers may negotiate different resolutions/rates; the dashboard reports actual capture dimensions and processed FPS. A stateful One Euro-style filter uses a smoothed velocity estimate with bounded lag compensation that cannot overshoot the current measured target. Zero smoothing remains exact; resets and pinches clear momentum. All movement retains fractional precision until OS pixel conversion. No synthetic extrapolation between missing observations is used, and no ZED SDK dependency is introduced. Real camera throughput, accuracy and deployment hardware still require benchmarking.

Camera initialization probes the requested profile, then falls back to 640×480/30 FPS and finally driver defaults if needed. Unsupported camera modes do not by themselves prevent starting AuraFlow; a successful live frame is required. Windows camera backends are tried independently.

### Full HD camera mode (2.9.2)
Settings → Camera performance → Full HD (1080p) requests 1920×1080 at 60 FPS. If the camera cannot deliver a readable frame, the capture probe tries 1080p/30, 720p/60, 480p/30, then driver defaults. The preview uses the actual captured video; the inference long edge adapts between 480 and 1920 pixels based on measured cost, independently of the capture resolution. The driver may silently negotiate different settings; the dashboard shows actual capture dimensions and processed FPS. Auto remains the portable default. Actual 1080p/60 performance requires a capable camera, driver, connection and host.

### Deployment readiness (2.9.3)
The dashboard's Performance report exports a bounded recent live-session JSON snapshot: actual processed FPS, frame gaps, capture-read-to-GUI timing, negotiated resolutions, tracking/verification interruptions and command counts. No video, landmarks, cursor coordinates or enrollment profiles are exported. Metrics exclude camera exposure, driver buffering and actual OS/display latency. Use VERIFICATION.md to record real click/drag accuracy and compare systems. The Windows x64 portable workflow builds an onedir executable, runs offline model/Qt/adapter startup checks, and uploads the folder only if smoke testing succeeds. Extract the entire folder; no separately installed Python is required by design. This is not a universal OS/CPU build, a signed installer, or proof of live camera compatibility.

### Parallel camera pipeline (2.9.4)
A dedicated capture thread owns the camera and publishes only its newest frame. Inference consumes that frame without waiting for the next read after every inference. Old frames are intentionally overwritten, never queued for gesture execution. The dashboard shows camera-read FPS separately from processed tracking FPS. Performance reports include capture FPS, overwritten frames, inference and total processing duration, and frame age before inference. Camera reconnect resets the diagnostic window. Duplicate color conversion is avoided when capture and inference resolution match. A stalled camera driver can still delay shutdown; no unsupported camera FPS is guaranteed.

### Optional GPU inference (2.9.5, experimental)
On Windows x64, close AuraFlow and run Enable_GPU.bat once from the source project. It installs optional ONNX Runtime DirectML and downloads two SHA-256 verified ONNX models. CPU operation remains the default fallback and requires no GPU setup. Settings → Processing device lists DXGI adapters by name/index, including integrated and dedicated GPUs. Explicit GPU selection runs the palm and landmark models using DirectML (some unsupported operators may run on CPU). Auto tests available adapters on a startup hand frame, selects a GPU only if landmark/label agreement and measured speed pass a conservative check; show a hand when connecting the camera. If no hand is observed in the startup window or the optional backend is unavailable, Auto retains CPU. Runtime failures fall back to MediaPipe and reset pending gestures. Hover the FPS display to see active backend/fallback reason, or export a performance report. This alternative model pipeline detects palms every frame and is not identical to MediaPipe video tracking; accuracy, handedness, enrollment compatibility and speed must be checked on physical hardware. The ordinary CI portable build remains CPU-only; GPU installation is currently for the source launcher. No simultaneous multi-GPU operation.

### Camera optimizer and hand-label alignment (2.9.6)
Select Settings → Camera performance → Optimize (FPS) to measure real camera throughput across 480p/720p, 30/60 FPS requests, MJPG/YUY2, and DirectShow/Media Foundation. The optimizer releases each probe before reopening the best measured configuration; ordinary modes remain unchanged. Backend/format overrides and optional manual exposure apply only to Optimize mode. Exposure is left untouched by default because Windows drivers vary; test in good light and restore automatic camera exposure in the camera driver utility if needed. The report includes the measured candidate results. Startup may take longer, and a driver can block a read. No FPS is guaranteed. GPU startup now matches landmark geometry and confident labels against CPU before enabling gestures; uncertain alignment falls back to CPU. Show one hand during startup. The camera-wide Swap anatomical labels setting remains available to correct a mirrored input; this alignment does not independently establish anatomical truth. Existing hand profiles are unchanged.

### Calibration and additional optimization (2.9.7)
Cursor settings → Calibrate cursor collects 3 seconds of steady pointing and 6 seconds of comfortable movement, with desktop actions paused. Review/apply recommended sensitivity, axis gains and smoothing; coordinates are discarded after calibration. Optimize (FPS) can optionally benchmark shorter exposure values (-5,-6,-7) after selecting the camera mode; only choose a measured speed improvement with brightness/contrast safeguards. Driver controls vary and restoration is best effort; use good lighting, keep this optional, restore auto exposure in camera controls if needed. GPU ROI acceleration is opt-in: for continuous open-point movement, at most one frame reuses a fresh landmark-derived crop; uncertainty or another gesture triggers full detection. Full-frame refresh remains frequent; a newly entering second hand can be missed on the single ROI frame. No hardware speedup or gesture accuracy is guaranteed. Reports count ROI frames. The standard portable build stays CPU-compatible.

Optional GPU portable build: run Build_GPU_EXE.bat on a Windows development PC. It installs the optional provider and verified models, bundles them into dist-gpu/AuraFlow, and generates gpu-smoke.json with per-adapter initialization results. A successful CPU-compatible startup does not guarantee a GPU passed; check gpu_hardware_tested. The normal Build_EXE.bat excludes the optional GPU dependency and weights. Automatic exposure trials attempt to restore original driver values on normal camera close; restoration is driver-dependent.

### Background pointer continuity (2.9.8)
Minimize using the dashboard's Minimize button or the Windows title bar. Tracking does not intentionally pause when the window is minimized. Window-state changes release pending synthetic mouse presses and rebase the next open pointing gesture at the current desktop position. A pointer-worker watchdog releases an expired drag after 0.4 s without fresh valid tracking even if the Qt GUI loop stalls. Open the pointing hand after a window transition or watchdog release. Hidden dashboard repaint is skipped. Reports include background frames, watchdog releases and maximum GUI tick gap. The watchdog addresses a possible native mouse-capture stall; physical Windows testing is still required. Emergency pause and hand verification remain intact.

### Fingertip reset (2.9.9)
Cursor settings now include Reset pointer to fingertip on each new point, enabled by default. Each newly confirmed pointing session begins at the visible index fingertip (subject to existing offset/bounds), including after lowering the hand or switching hands. Continuous movement uses the existing gains and smoothing. Pinch release, drag release and short tolerated tracking flicker preserve cursor continuity. When the preview is unavailable or minimized, the existing desktop-relative mode resumes from the current desktop cursor. Disable the checkbox to restore the previous behavior. This change does not alter camera optimization or GPU settings.

### Fast startup (2.10.0)
Optimize (FPS) saves the selected profile and numeric benchmark locally in QSettings, keyed by camera index, backend/format preferences and exposure settings. The next launch opens just the saved profile and performs a short live check of resolution and measured delivery rate; if it fails or falls below 80% of the saved benchmark, normal optimization runs again. No video or hand data is cached. The first launch after upgrading still needs a benchmark. Settings → Re-optimize camera on Save clears the relevant cached profile. Automatic exposure selections are rechecked for image quality and restored on close as before. Camera reopening may overlap model initialization. GPU calibration and selection remain unchanged. Performance reports include startup_source, cache_validation and camera_worker_startup_ms (worker initialization to first usable tracking, not entire app launch). A replacement camera at the same index may pass the short check; re-optimize manually if desired.

### External webcams (2.11.0)
Settings lists camera names using cv2-enumerate-cameras, including each backend's index. Auto prefers one uniquely detected Logitech device, otherwise a single detected camera. If several devices are ambiguous, choose a named camera (manual indices are a fallback). Device paths are hashed locally to associate the same camera across APIs and separate saved profiles; raw paths are not exported. A missing named camera does not silently open the laptop camera. Optimize now includes 1080p/30 and 1080p/60 candidates, longer warm-up, measured delivery and reopened-stream validation, with capture backend and driver-reported FPS/FourCC in reports. Driver properties may be inaccurate; no 60 FPS guarantee. Existing caches are invalidated once. Normal camera modes also honor backend, format and exposure selections. Leave exposure controls off initially. New dependency installs automatically through Start_AuraFlow.bat.

### Motion clarity (2.11.1)
In Optimize mode enable Reduce motion blur to test shorter manual exposure requests (-6, -7, -8), even if FPS is unchanged. Manual exposure overrides this option. Brightness, contrast and delivery checks reject unsuitable trials; actual shutter control depends on the driver and these scene-level checks do not certify hand sharpness. Use bright diffuse light and disable webcam background/low-light effects if needed. Recover pointer after brief tracking loss is enabled by default; it holds an established open pointer for up to 200 ms, resumes on a nearby confirmed same-hand point without jumping, and never extends a held drag or invents clicks during missing observations. Reports include driver exposure/focus readbacks (may be unsupported) and pointer recovery counts.

### Quick camera optimization (2.11.2)
Optimize (FPS) defaults to a shorter search: start with 720p60 requests, compare the available backends/formats for that mode, and stop exploring new modes when at least one measured HD stream reaches 28 FPS with p95 frame gap <=55 ms. Otherwise continue through the remaining candidates. Reopen and validate the selected stream; if all early candidates fail reopening, try the full search. Enable Full camera search on Save for an exhaustive one-shot benchmark. Existing caches remain compatible and are reused; full/quick selection does not create a separate cache key. Exposure checks remain available. Shorter searches can miss a faster or higher-resolution mode; drivers can still block on open/read. Reports record search_mode and attempted/available profile counts.

### Smart precision (2.12.0)
Default smart mode automatically chooses measured stable HD capture, tries MJPG and 720p30 first, requests motion-friendly exposure with existing quality guards, uses CPU MediaPipe and adaptive inference resolution, enables brief pointer recovery, and adapts smoothing to small alternating open-finger movement. Sensitivity and explicit cursor calibration remain user-controlled; fine-tuning and manual camera controls are collapsed. Disable Smart precision to use previous manual settings. Smart profiles have a separate cache and require one initial benchmark; quick search may miss a better configuration. The noise estimate is a bounded heuristic, not a measurement of absolute pointer accuracy. No gesture command is added or removed.

### Native driver stream (2.13.0)
The desktop application no longer runs camera optimization or uses saved optimizer profiles. The camera opens in its driver-selected default mode, with no writes to capture resolution, FPS, compression, exposure, focus, or buffering properties. The display uses the original decoded camera frame (optional mirror retained); inference resizing and pointer smoothing remain independent. Named-camera selection and actual FPS diagnostics are retained. Driver defaults do not guarantee Full HD, a particular frame rate, or motion clarity. Legacy optimizer modules remain for regression tests but are not called by the desktop application.

### Optional driver brightness and exposure (2.13.1)
Settings has two opt-in camera controls, stored separately per detected camera (manual indices are a fallback). Brightness uses the driver's own units; the current readback is shown when available. Exposure requests -3 through -10 are driver dependent. Save restarts the capture and applies only selected overrides; no benchmark, compression, resolution or FPS adjustment is added. The driver state before the session is restored on release where supported. Reset brightness / exposure disables overrides on Save; this is not a guaranteed hardware factory reset, particularly if the driver does not expose auto exposure. Reports include requested values and driver acceptance/readbacks. The app never darkens the video digitally.
