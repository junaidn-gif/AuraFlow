# AuraFlow 2.7.1 verification — October 6, 2026

98 automated tests passed. Six new regression tests cover curled-finger changes
after open-palm verification, brightness/volume and two-hand zoom through the gate,
blocking closed-pose initial verification, invalid or changed palms, and tracking
gaps/position jumps. This fixes full-finger profile checks blocking non-palm poses.
Existing profiles remain compatible. Live webcam testing is still required.

Hand-filter tests cover normalized 3D geometry,
enrollment persistence/cancel/interruption, invalid profiles, consecutive matching,
tracking gaps, rejection of an unmatched second hand, two enrolled hands and forgetting.
Qt tests verify enrollment button wiring, cancel behavior, and blocked Alt+F4 dispatch
with pending-command invalidation. Synthetic comparisons test logic, not biometric
accuracy. Real-person false-accept and false-reject rates have not been measured.

Existing close-app tests cover exclusive middle-finger
geometry, 1.2-second confirmation, single triggering, either hand, paused/two-hand
suppression, movement/pose/tracking interruption, in-view reset, and mocked Alt+F4.
A Qt integration test confirms demo closing only displays an acknowledgement.
Five mini-camera tests cover hiding the dashboard,
always-on-top behavior, immediate preview/landmark/status synchronization,
dashboard restoration, mini-window close and full-app close. Existing gesture,
repeat-reset, system-shortcut and audio tests continue to pass.

Python compilation and Qt offscreen tests passed. Live Windows Alt+F4 behavior,
webcam recognition, and always-on-top behavior remain unverified on the laptop.

## 2.9.3 physical validation checklist (not yet performed)
Use Windows x64 computers in at least three hardware classes (older office laptop, mainstream laptop, higher-end desktop). Record CPU/RAM, camera model, lighting and display scaling manually. On each system use Auto, Balanced, and Full HD if supported. First enroll both hands or document the explicit verification setting. Test 30 seconds of steady pointing, 30 seconds of horizontal/vertical/diagonal movements, 20 clicks on targets of known size, 10 slider drags, hand switches, temporary occlusion and pause/resume. Save a Performance report after each run. Measure click hit rate as successful clicks/attempts, drag completion rate, and note visible freezes. For absolute jitter/latency use a screen recording or external high-speed video; report actual measured values, not the diagnostic timing proxy. Suggested starting acceptance goals (not achieved measurements): >=24 processed FPS where the camera supports it, p95 frame gap <80 ms, >=19/20 target clicks and >=9/10 drags. Test the portable folder on a clean Windows machine with no Python and without internet; verify camera, pointer, audio/brightness where supported, and safe exit. No actual hardware results are claimed here.
