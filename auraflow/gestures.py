"""Camera-independent hand geometry and gesture state machine.

The palm-normalized pinch and pinky lock come from the supplied controller.
Only this module decides when a gesture becomes a command. It has no OS effects.
"""
from dataclasses import dataclass
from collections import deque
import math
from .pinch_guard import PinchGuard
from .smart_precision import DistanceGain
from .cursor_filter import PrecisionFilter

CONNECTIONS = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6),
               (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12),
               (9, 13), (13, 14), (14, 15), (15, 16), (13, 17),
               (17, 18), (18, 19), (19, 20), (0, 17)]
MODES = ("Auto", "Audio", "Display", "Media", "Slides", "Pointer")


def clamp(value, lower=0.0, upper=1.0):
    return max(lower, min(upper, value))


def preview_to_screen(point, rect, screen):
    """Project a normalized camera point into the displayed image rectangle.

    Rectangles are (global x, global y, width, height) in the same logical
    coordinate system. Normalizing removes Windows display scaling.
    Return None outside the primary display; the caller can use camera mapping.
    """
    x, y, width, height = rect
    sx, sy, sw, sh = screen
    if width <= 0 or height <= 0 or sw <= 1 or sh <= 1:
        return None
    px, py = x + point[0] * width, y + point[1] * height
    if not (sx <= px <= sx + sw - 1 and sy <= py <= sy + sh - 1):
        return None
    return ((px - sx) / (sw - 1), (py - sy) / (sh - 1))


@dataclass(frozen=True)
class Pose:
    kind: str
    ratio: float = 0.0
    pointer: tuple = (0.5, 0.5)
    palm: tuple = (0.5, 0.5)
    hand: str = ""
    geometry: tuple = ()
    fingertip: tuple | None = None
    screen_fingertip: tuple | None = None  # Actual preview position, normalized to primary display.
    index_extension: float | None = None
    screen_palm: tuple | None = None
    point_hint: bool = False  # Borderline geometry, usable only in an established pointing session.
    motion_tip: tuple | None = None
    middle_ratio: float | None = None
    index_open: bool = False
    middle_presented: bool = False
    thumb_across: float | None = None
    folded: bool = False
    palm_size: float | None = None


def preview_motion(pose, rect, screen):
    """Only the initial cursor anchor follows the preview's position and size."""
    from dataclasses import replace
    anchor=preview_to_screen(pose.fingertip,rect,screen)
    if anchor is None:
        return pose
    return replace(pose,screen_fingertip=anchor,motion_tip=pose.fingertip,
                   screen_palm=pose.palm)


def map_motion(pose, anchor, sx, sy):
    from dataclasses import replace
    if anchor is None or sx<=0 or sy<=0:
        return pose
    def project(p):
        return (.5+(p[0]-.5)*sx, .5+(p[1]-.5)*sy)
    return replace(pose, screen_fingertip=anchor, motion_tip=project(pose.fingertip),
                   screen_palm=project(pose.palm))


@dataclass(frozen=True)
class Action:
    name: str
    value: object = None


def analyze(points, width=640, height=480, hand=""):
    """Accept 21 normalized (x,y) coordinates; correct for frame aspect ratio."""
    if len(points) != 21 or any(not math.isfinite(v) for p in points for v in p[:2]):
        return None
    pts = [(p[0] * width, p[1] * height) for p in points]
    distance = lambda a, b: math.dist(pts[a], pts[b])
    palm_len = distance(0, 9)
    if palm_len < 25:
        return None

    def state(mcp):
        pip, tip = mcp + 1, mcp + 3
        if (distance(tip, 0) > distance(pip, 0) * 1.12 and
                distance(tip, mcp) > distance(pip, mcp) * 1.15):
            return "out"
        if (distance(tip, 0) < distance(pip, 0) * 1.05 or
                distance(tip, mcp) < distance(pip, mcp) * .95):
            return "in"
        return "unknown"

    index, middle, ring, pinky = [state(m) for m in (5, 9, 13, 17)]
    ratio = distance(4, 8) / palm_len
    thumb_distance = distance(4, 9) / palm_len
    thumb_tucked = thumb_distance < .55
    # A closed pointer pinch remains a pointer even if the index curls. Give
    # it priority over fist/ thumbs-up so clicking cannot become a hold action.
    if middle == ring == pinky == "in" and ratio < .38:
        kind = "point"
    elif (all(s == "in" for s in (index, middle, ring, pinky))
          and not thumb_tucked and ratio > .65
          and pts[4][1] < pts[3][1] < pts[2][1]
          and pts[2][1] - pts[4][1] > palm_len * .30):
        kind = "thumb_up"
    elif all(s == "in" for s in (index, middle, ring, pinky)) and thumb_tucked:
        kind = "fist"
    elif all(s == "out" for s in (index, middle, ring, pinky)):
        # Explicitly separate desktop-app swipes from open-palm media swipes.
        # A partly folded thumb is neutral instead of guessing either action.
        kind = "four" if thumb_tucked else "palm" if thumb_distance > .80 else "neutral"
    elif index == middle == ring == "out" and pinky == "in":
        kind = "three"
    elif index == middle == "out" and ring == pinky == "in":
        kind = "peace"
    elif middle == "out" and index == ring == pinky == "in" and thumb_tucked:
        kind = "middle_only"
    elif middle == ring == "in" and pinky == "out":
        kind = "adjust"
    elif middle == ring == pinky == "in" and (index == "out" or ratio < .4):
        kind = "point"
    else:
        kind = "neutral"
    # An extended index and folded other fingers may sit exactly on a
    # classification boundary while the wrist rotates. This is not a new
    # gesture; expose a conservative hint for the active pointer router.
    others = (middle, ring, pinky)
    index_straight = (index == "out" or
                      (index == "unknown" and distance(8, 0) >= distance(6, 0)
                       and distance(8, 5) >= distance(6, 5)))
    point_hint = (index_straight and "out" not in others and
                  others.count("in") >= 2)
    palm = tuple(sum(points[i][axis] for i in (0, 5, 9, 13, 17)) / 5 for axis in (0, 1))
    # Measure lift along the hand, not the camera's vertical axis. A thumb
    # resting on the folded fingers can have zero tip distance for seconds.
    lift = sum((pts[12][i]-pts[9][i])*(pts[9][i]-pts[0][i])
               for i in (0,1)) / (palm_len*palm_len)
    presented = (lift > .08 and distance(12,9) > .22*palm_len
                 and distance(12,16) > .30*palm_len)
    # Project onto the index-to-pinky knuckle axis so either hand works.
    span=distance(5,17)
    across=None
    if span>.42*palm_len:
        across=sum((pts[4][i]-pts[5][i])*(pts[17][i]-pts[5][i])
                   for i in (0,1))/(span*span)
    # Keep the knuckle reference for non-cursor gestures (zoom and scroll).
    return Pose(kind, ratio, tuple(points[5][:2]), palm, hand,
                fingertip=tuple(points[8][:2]), index_extension=distance(5, 8) / palm_len,
                point_hint=point_hint, middle_ratio=distance(4,12)/palm_len,
                index_open=index_straight, middle_presented=presented, thumb_across=across,
                # Pixel distances preserve aspect ratio. Ignore edge-on palms.
                palm_size=math.hypot(palm_len,span)/width if .42*palm_len<span<1.65*palm_len else None,
                folded=index == middle == ring == pinky == "in" and kind!="thumb_up")


def pointer_contact(poses, middle):
    """Change only the one-hand pointer signal, preserving zoom and levels."""
    from dataclasses import replace
    if not middle or len(poses)!=1 or poses[0] is None:
        return poses
    p=poses[0]
    if p.kind!='point' and not (p.kind=='neutral' and p.point_hint):
        return poses
    if p.middle_ratio is None:
        # Legacy samples can show an open hand, but cannot initiate a press.
        return poses if p.ratio>.55 else [replace(p,kind='neutral',point_hint=False)]
    if not p.index_open or p.ratio<.38:
        return [replace(p,kind='neutral',point_hint=False)]
    if not p.middle_presented:
        # Resting contact means free movement, including release after a drag.
        return [replace(p,ratio=1.0)]
    return [replace(p,ratio=p.middle_ratio)]


class ThumbTuck:
    """Require a deliberate outward start before each one-hand tuck."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.hand=self.last=self.out_since=None
        self.armed=self.held=False

    def update(self, poses, now):
        from dataclasses import replace
        p=poses[0] if len(poses)==1 else None
        if p is None or p.kind!='point':
            self.reset()
            if p is not None and p.kind=='neutral' and p.point_hint:
                return [replace(p,ratio=1.0)]
            return poses
        if self.hand!=p.hand or self.last is None or not 0<=now-self.last<=.16:
            self.reset()
        self.hand,self.last=p.hand,now
        x=p.thumb_across
        ratio=1.0
        if x is None or not p.index_open or p.ratio<.38:
            self.reset()
            if p.ratio<.38:
                return [replace(p,kind='neutral',point_hint=False)]
        elif self.held and x>.06:
            ratio=.10
        elif x<-.15:
            if self.held:
                self.reset()
                self.hand,self.last=p.hand,now
            if self.out_since is None:
                self.out_since=now
            if now-self.out_since>=.12:
                self.armed=True
        elif self.held:
            self.reset()
        else:
            self.out_since=None
            if self.armed and x>=.32:
                self.held=True
                ratio=.10
            elif self.armed and x>.06:
                ratio=.35
        return [replace(p,ratio=ratio)]


class GestureEngine:
    def __init__(self, mode="Audio", low=.18, high=1.15, smooth=.10, hold=.70):
        self.mode, self.low, self.high = mode, low, high
        self.smooth, self.hold = smooth, hold
        self.fist_mute = True
        self.display_scale = None
        self.cursor_gain = 1.0
        self.palm_reference = 0.
        self.cursor_gain_x = 1.0
        self.cursor_gain_y = 1.0
        self.cursor_offset_x = 0.0
        self.cursor_offset_y = 0.0
        self.cursor_smooth = None
        self.cursor_reanchor = False  # UI enables fingertip restart; legacy engine users retain continuity.
        self.value = 50.0
        self.auto_values = {"Audio": 50.0, "Display": 60.0}
        self.pinch_guard = PinchGuard()
        self.precision_filter = PrecisionFilter()
        # Lifetime state: gesture resets must never forget the last pointer.
        self.last_cursor = None
        self.read_cursor_position = None
        self.reset()

    def reset(self):
        self.distance=DistanceGain()
        self.precision_filter.reset()
        self.pinch_guard.reset()
        self.kind = None
        self.since = None
        self.last_time = None
        self.last_emit = -math.inf
        self.latched = False
        self.release_since = None
        self.history = deque()
        self.cursor = None
        self.cursor_origin = None
        self.cursor_uses_preview = None
        self.cursor_base = None
        self.cursor_clutched = False
        self.pinch_candidate_cursor = None
        self.scroll_y = None
        self.click_down = False
        self.click_since = None
        self.click_ready = False
        self.progress = 0.0
        self.status = "Waiting for your hand"

    @staticmethod
    def cursor_point(pose):
        if pose.motion_tip is not None:
            return pose.motion_tip
        if pose.screen_fingertip is not None:
            return pose.screen_fingertip
        return pose.fingertip if pose.fingertip is not None else pose.pointer

    def movement_gain(self):
        sx,sy=self.display_scale or (1.,1.)
        base=self.distance.gain*self.cursor_gain
        return base*self.cursor_gain_x*sx, base*self.cursor_gain_y*sy

    def cursor_raw_target(self, pose):
        x, y = self.cursor_point(pose)
        ox, oy = self.cursor_origin if self.cursor_origin is not None else (x, y)
        bx, by = self.cursor_base if self.cursor_base is not None else (ox, oy)
        gx,gy=self.movement_gain()
        return (bx + (x - ox) * gx + self.cursor_offset_x,
                by + (y - oy) * gy + self.cursor_offset_y)

    def cursor_target(self, pose):
        """Amplify displacement about the initial on-screen fingertip."""
        return tuple(clamp(v, .005, .995) for v in self.cursor_raw_target(pose))

    def remember_cursor(self, xy):
        self.cursor = xy
        if xy is not None:
            self.last_cursor = xy

    def resume_position(self):
        """Prefer the actual desktop cursor after the first activation."""
        if self.last_cursor is None:
            return None
        if self.read_cursor_position is not None:
            try:
                xy = self.read_cursor_position()
                if xy is not None and len(xy) == 2 and all(
                        math.isfinite(v) and 0 <= v <= 1 for v in xy):
                    return tuple(xy)
            except (OSError, RuntimeError, TypeError, ValueError):
                pass
        return self.last_cursor

    def freeze_cursor(self):
        """Keep the last commanded position while the pointing hand pinches."""
        if self.cursor is not None:
            self.cursor_clutched = True
            self.precision_filter.reset()

    def set_mode(self, mode):
        if mode not in MODES:
            raise ValueError("Unknown control mode")
        self.mode = mode
        self.reset()

    def _once(self, name, now, duration):
        self.progress = clamp((now - self.since) / duration)
        if self.progress >= 1 and not self.latched:
            self.latched = True
            return [Action(name)]
        return []

    def update(self, pose, now):
        # A tracking gap interrupts confirmation; stale frames cannot finish a hold.
        if self.last_time is not None and now - self.last_time > .35:
            self.reset()
        dt = .033 if self.last_time is None else clamp(now - self.last_time, .001, .1)
        self.last_time = now
        kind = pose.kind if pose else "missing"
        if kind != self.kind:
            self.precision_filter.reset()
            self.pinch_guard.reset()
            self.distance=DistanceGain()
            self.kind, self.since = kind, now
            self.history.clear()
            self.scroll_y = None
            self.cursor = None
            self.cursor_origin = None
            self.cursor_uses_preview = None
            self.cursor_base = None
            self.cursor_clutched = False
            self.pinch_candidate_cursor = None
            self.click_since = None
            self.click_ready = False
        self.progress = 0.0
        self.status = {"missing": "Waiting for your hand", "neutral": "Ready · relaxed hand",
                       "thumb_up": "Thumb up · hold to pause", "four": "Four fingers · thumb tucked", "palm": "Open palm", "fist": "Hold your fist", "peace": "Hold the V sign",
                       "three": "Three fingers · presentation", "middle_only": "Middle finger only",
                       "point": "Pinky folded · level locked", "adjust": "Pinky out · adjusting"}[kind]
        # Every discrete action needs a deliberate neutral release before it can repeat.
        if kind in ("missing", "neutral", "point", "adjust"):
            if self.release_since is None:
                self.release_since = now
            if now - self.release_since >= .25:
                self.latched = False
        else:
            self.release_since = None
        if pose is None:
            return []

        if self.mode == "Auto":
            # The hand selects continuous controls; pose selects discrete tools.
            if kind == "adjust":
                selected = "Display" if pose.hand.lower().startswith("left") else "Audio"
                self.status = ("Left hand · brightness" if selected == "Display" else
                               "Right hand · volume")
                self.progress = clamp((now - self.since) / .18)
                if self.progress < 1:
                    return []
                fraction = clamp((pose.ratio - self.low) / max(.25, self.high - self.low))
                target = (10 + fraction * 90) if selected == "Display" else fraction * 100
                alpha = 1 - math.exp(-dt / max(.03, self.smooth))
                current = self.auto_values[selected]
                current += (target - current) * alpha
                if abs(target - current) < 1:
                    current = target
                self.auto_values[selected] = current
                period = .18 if selected == "Display" else .055
                if now - self.last_emit >= period:
                    self.last_emit = now
                    return [Action("brightness" if selected == "Display" else "volume", round(current))]
                return []
            if kind == "fist" and self.fist_mute:
                self.status = "Fist · hold to mute"
                return self._once("mute", now, self.hold)
            if kind in ("palm", "three"):
                self.status = ("Open palm · swipe for tracks" if kind == "palm" else
                               "Three fingers · swipe for slides")
                self.history.append((now, *pose.palm))
                while self.history and now - self.history[0][0] > .60:
                    self.history.popleft()
                if len(self.history) > 2 and not self.latched:
                    t0, x0, y0 = self.history[0]
                    dx, dy = pose.palm[0] - x0, pose.palm[1] - y0
                    if .12 <= now - t0 <= .60 and abs(dx) > .22 and abs(dy) < .14:
                        self.latched = True
                        if kind == "palm":
                            return [Action("next_track" if dx > 0 else "previous_track")]
                        return [Action("next_slide" if dx > 0 else "previous_slide")]
                if kind == "three":
                    self.status = "Three fingers · swipe for slides or hold to blank"
                    return self._once("blank", now, self.hold + .2)
                return []
            if kind == "peace":
                self.status = "V sign · hold for playback or move vertically to scroll"
                self.history.append((now, *pose.palm))
                while self.history and now - self.history[0][0] > .60:
                    self.history.popleft()
                if len(self.history) > 2:
                    _, x0, y0 = self.history[0]
                    dx, dy = pose.palm[0] - x0, pose.palm[1] - y0
                    if abs(dy) > .10 and abs(dx) < .14 and now - self.last_emit > .15:
                        self.history.clear()
                        self.history.append((now, *pose.palm))
                        self.last_emit = now
                        self.since = now
                        return [Action("scroll", -1 if dy > 0 else 1)]
                return self._once("play_pause", now, self.hold)
            # Pointing routes directly into the existing pointer behavior below.

        if self.mode in ("Audio", "Display"):
            if kind == "adjust":
                self.progress = clamp((now - self.since) / .18)
                if self.progress < 1:
                    self.status = "Hold to unlock"
                    return []
                fraction = clamp((pose.ratio - self.low) / max(.25, self.high - self.low))
                target = fraction * 100 if self.mode == "Audio" else 10 + fraction * 90
                alpha = 1 - math.exp(-dt / max(.03, self.smooth))
                self.value += (target - self.value) * alpha
                # Endpoints settle exactly at 0/100 without an endless filter tail.
                if abs(target - self.value) < 1:
                    self.value = target
                period = .055 if self.mode == "Audio" else .18
                if now - self.last_emit >= period:
                    self.last_emit = now
                    return [Action("volume" if self.mode == "Audio" else "brightness", round(self.value))]
            elif kind == "fist" and self.mode == "Audio" and self.fist_mute:
                return self._once("mute", now, self.hold)
            return []

        if self.mode in ("Media", "Slides"):
            if kind == "peace" and self.mode == "Media":
                return self._once("play_pause", now, self.hold)
            if kind == "fist" and self.mode == "Slides":
                return self._once("blank", now, self.hold)
            if kind == "palm":
                self.status = "Swipe across · release between swipes"
                self.history.append((now, *pose.palm))
                while self.history and now - self.history[0][0] > .60:
                    self.history.popleft()
                if len(self.history) > 2 and not self.latched:
                    t0, x0, y0 = self.history[0]
                    dx, dy = pose.palm[0] - x0, pose.palm[1] - y0
                    if .12 <= now - t0 <= .60 and abs(dx) > .22 and abs(dy) < .14:
                        self.latched = True
                        return [Action(("next_track" if dx > 0 else "previous_track")
                                       if self.mode == "Media" else
                                       ("next_slide" if dx > 0 else "previous_slide"))]
            return []

        if self.mode in ("Pointer", "Auto"):
            if kind == "point":
                # Open pinch must be observed before a click: entering with closed
                # fingers, or losing the hand mid-click, cannot create a click.
                arm_threshold = max(.38, self.low + .20)
                click_threshold = min(.32, max(.24, self.low + .10))
                previous_candidate = self.pinch_guard.candidate
                guard_active = self.pinch_guard.update(pose.ratio, now, arm_threshold, pose.index_extension)
                if self.pinch_guard.candidate is None:
                    self.pinch_candidate_cursor = None
                elif previous_candidate != self.pinch_guard.candidate:
                    # Remember aim before deformation, but do not stop the
                    # cursor unless the fingers actually approach contact.
                    self.pinch_candidate_cursor = self.cursor
                if guard_active:
                    self.freeze_cursor()
                    if pose.ratio > arm_threshold:
                        # The index moves before the fingers touch. Suppress
                        # those early frames and the whole reopening motion.
                        self.status = "Pointer locked"
                        self.click_since = None
                        return []
                if pose.ratio > arm_threshold:
                    self.click_ready, self.click_down = True, False
                    self.click_since = None
                elif pose.ratio < click_threshold:
                    self.freeze_cursor()
                    self.status = "Press held · click"
                    if not self.click_ready or self.click_down:
                        return []
                    if self.click_since is None:
                        self.click_since = now
                    self.progress = clamp((now - self.click_since) / .18)
                    if self.progress >= 1:
                        self.click_down = True
                        if self.pinch_candidate_cursor is not None:
                            self.remember_cursor(self.pinch_candidate_cursor)
                        return [Action("click", self.cursor)]
                    return []
                else:
                    # Freeze through the approach zone. Closing the thumb can
                    # slightly pull the index finger and should not drag the cursor.
                    self.freeze_cursor()
                    self.status = "Pointer frozen"
                    self.click_since = None
                    return []
                self.click_since = None
                self.status = "Point to move · tuck thumb to click" if pose.thumb_across is not None and getattr(self,"tuck_mode",False) else "Point to move · pinch to click"
                self.distance.observe(self.palm_reference,pose.palm_size,dt)
                # First activation starts at the fingertip. Later activations
                # use the current desktop position and only track tip displacement.
                if now - self.since < .18:
                    return []
                using_preview = pose.screen_fingertip is not None
                if self.cursor is not None and (self.cursor_clutched or using_preview != self.cursor_uses_preview):
                    # Opening a pinch is NOT a new pointing gesture. Rebase the
                    # input at the reopened fingertip, but keep the output at
                    # the exact pre-pinch cursor position, even at high gain.
                    self.cursor_origin = self.cursor_point(pose)
                    self.cursor_base = (self.cursor[0] - self.cursor_offset_x,
                                        self.cursor[1] - self.cursor_offset_y)
                    self.cursor_uses_preview = using_preview
                    self.cursor_clutched = False
                    self.remember_cursor(self.cursor)
                    return [Action("move", self.cursor)]
                if self.cursor_origin is None or using_preview != self.cursor_uses_preview:
                    self.cursor_origin = self.cursor_point(pose)
                    self.cursor_uses_preview = using_preview
                    self.cursor_base = None
                    self.cursor = None
                    # A new open pointing session can begin at the current
                    # fingertip rather than the previously commanded cursor.
                    # Hidden previews retain desktop-relative continuity.
                    reanchor = self.cursor_reanchor and (using_preview or self.display_scale is not None)
                    resume = None if reanchor else self.resume_position()
                    if self.display_scale is not None and resume is None:
                        self.cursor_base=(.5,.5)
                    elif pose.motion_tip is not None and resume is None:
                        self.cursor_base = pose.screen_fingertip
                    if resume is not None:
                        self.cursor_base = (resume[0] - self.cursor_offset_x,
                                            resume[1] - self.cursor_offset_y)
                        self.cursor_clutched = False
                        self.remember_cursor(resume)
                        return [Action("move", resume)]
                self.cursor_clutched = False
                raw = self.cursor_raw_target(pose)
                target = tuple(clamp(v, .005, .995) for v in raw)
                # Discard overshoot at screen edges, so reversing direction
                # immediately moves inward even at high gain.
                if self.palm_reference:
                    # Integrate the latest delta at the current gain, without
                    # rescaling previous travel or feeding filter lag back in.
                    self.cursor_origin=self.cursor_point(pose)
                    self.cursor_base=(target[0]-self.cursor_offset_x,target[1]-self.cursor_offset_y)
                elif raw != target:
                    base = self.cursor_base if self.cursor_base is not None else self.cursor_origin
                    self.cursor_base = tuple(b + t - r for b,t,r in zip(base,target,raw))
                if self.cursor is None:
                    self.cursor = target
                else:
                    tau = self.smooth if self.cursor_smooth is None else self.cursor_smooth
                    self.cursor = self.precision_filter.update(self.cursor, target,
                                                *self.movement_gain(), dt, tau)
                self.remember_cursor(self.cursor)
                return [Action("move", self.cursor)]
            elif kind == "peace":
                self.status = "Two fingers · move up or down to scroll"
                y = pose.pointer[1]
                if self.scroll_y is None:
                    self.scroll_y = y
                delta = self.scroll_y - y
                if abs(delta) > .055 and now - self.last_emit > .15:
                    self.scroll_y, self.last_emit = y, now
                    return [Action("scroll", 1 if delta > 0 else -1)]
            return []
        return []
