"""Single hands-free router. Two-hand actions always suppress single-hand actions."""
import math
from dataclasses import replace
from collections import deque
from .gestures import GestureEngine, Action, clamp
from .cursor_filter import PrecisionFilter


def hand_label(raw, swap=False):
    return ({'Left': 'Right', 'Right': 'Left'}.get(raw, raw) if swap else raw)


class HandsFree:
    def __init__(self, drag_enabled=False):
        self.drag_enabled = drag_enabled
        self.fist_thumb_pause = False
        self.single = GestureEngine('Auto')
        self.paused = False
        self.motion_recovery = False
        self.recovered_points = 0
        self.reset()

    def reset(self):
        self.single.reset()
        self.drag = None
        self.fist_down=False
        self.fist_origin=None
        self.fist_pair=None
        self.fist_armed=False
        self.fist_since=None
        self.consumed_fist=None
        self.signature = None
        self.point_flicker_since = None
        self.last_point_pose = None
        self.last_point_time = None
        self.point_dropout = False
        self.since = 0
        self.last = None
        self.latched = False
        self.anchor = None
        self.last_emit = -10
        self.release = False
        self.in_view_reset_since = None
        self.reset_fist_held = False
        self.reset_open_since = None
        self.tab_history = deque()
        self.app_history = deque()
        self.app_blocked = False
        self.tab_blocked = False
        self.tab_release_since = None
        self.status = 'Show your hand to begin'
        self.progress = 0

    @property
    def holding_button(self):
        return self.fist_down or self.drag is not None

    def update_fist(self, poses, now):
        """Route only the pointing hand to movement. The other owns button state."""
        poses=[p for p in poses if p is not None]
        def closed(p):
            return p.kind=='fist' or p.folded
        # The legacy pinch classifier also labels a curled index touching
        # the thumb as 'point'. Exclude it before BOTH routing paths,
        # including point-hint recovery in update(). Preserve folded for
        # the opposite click hand and leave actual fist shortcuts intact.
        poses=[replace(p,kind='neutral',point_hint=False)
               if (p.kind=='point' or (p.kind=='neutral' and p.point_hint))
               and (p.folded or (p.index_extension is not None and not p.index_open))
               else p for p in poses]
        def pointing(p):
            return p.kind=='point' and not p.folded and p.fingertip is not None
        if self.consumed_fist and any(p.hand==self.consumed_fist and closed(p) for p in poses):
            if len(poses)==1:
                self.status='Open the click hand to continue'
                return []
        else:
            self.consumed_fist=None
        candidates=[p for p in poses if pointing(p)]
        if len(candidates)>1 and self.last_point_pose:
            candidates=[p for p in candidates if p.hand==self.last_point_pose.hand]
        zoom=len(poses)==2 and all(p.kind in ('point','adjust') and p.ratio<.32 and not p.folded for p in poses)
        point=candidates[0] if len(candidates)==1 and not zoom else None
        other=next((p for p in poses if p is not point),None)
        pair=None
        if (not self.paused and point and other and len(poses)==2
                and {point.hand,other.hand}=={'Left','Right'}):
            pair=(point.hand,other.hand)
        interrupted=self.last is not None and not 0<=now-self.last<=.20
        if pair is None or pair!=self.fist_pair or interrupted:
            held=self.fist_down
            previous=self.fist_pair
            self.fist_down=self.fist_armed=False
            self.fist_since=None
            self.fist_pair=pair
            if held:
                self.consumed_fist=previous[1]
                self.single.freeze_cursor()
                self.status='Released · hand tracking changed'
                return [Action('drag_up')]
        # After a click the pointer may leave the frame while the other
        # hand still looks like a thumb-up. Do not start the pause timer.
        if (not self.paused and not self.fist_thumb_pause and len(poses)==1
                and poses[0].kind=='thumb_up'):
            self.update([],now)
            self.status='Point to move · Ctrl+Alt+P to pause'
            return []
        if not point or self.paused or (len(poses)>1 and not pair):
            # Preserve zoom and other two-hand commands. A single pinch
            # must never fall back to the legacy click engine in this mode.
            return self.update([replace(p,ratio=1.) if len(poses)==1 and
                                (p.kind=='point' or p.point_hint) else p for p in poses],now)
        actions=self.update([replace(point,ratio=1.,index_extension=None)],now)
        moves=[a for a in actions if a.name=='move']
        if not pair:
            if moves: self.status='Point to move · open the other hand to enable clicks'
            return actions
        if self.fist_down:
            if not closed(other):
                self.fist_down=False
                self.fist_since=None
                self.fist_armed=other.kind in ('palm','four','three','peace')
                self.status='Released'
                if self.fist_origin is not None:
                    self.single.remember_cursor(self.fist_origin)
                    self.single.freeze_cursor()
                return [Action('drag_up',self.single.cursor)]
            if self.fist_origin is not None:
                if not moves or math.dist(moves[-1].value,self.fist_origin)<.004:
                    self.status='Button held · open the fist to release'
                    return []
                self.fist_origin=None
            self.status='Button held · move your pointing finger to drag'
            return [Action('drag_move',a.value) for a in moves]
        if other.kind in ('palm','four','three','peace'):
            self.fist_armed=True
        if not closed(other) or not self.fist_armed or not moves:
            self.fist_since=None
            self.status='Close the other hand to click' if self.fist_armed else 'Open the other hand first'
            return actions
        if self.fist_since is None:
            self.fist_since=now
        if now-self.fist_since<.045:
            return actions
        self.fist_origin=self.single.cursor
        self.fist_down=True
        self.fist_armed=False
        self.status='Button held · open the fist to release'
        return [Action('drag_down',self.single.cursor)]

    def update(self, poses, now):
        poses = [p for p in poses if p is not None]
        if self.drag is not None:
            d = self.drag
            valid = (not self.paused and self.last is not None and
                     0 <= now-self.last <= .35 and len(poses) == 1 and
                     poses[0].hand == d['hand'] and poses[0].kind == 'point')
            if not valid:
                # Loss, hand switch, other gesture or pause cancels the hold.
                # Suppress other commands until the next frame.
                self.reset()
                return [Action('drag_up')]
            p = poses[0]
            dt = clamp(now-self.last, .001, .1)
            self.last = self.single.last_time = now
            release_at = max(.38, min(.32, max(.24, self.single.low+.10))+.07)
            if p.ratio >= release_at:
                self.drag = None
                self.single.freeze_cursor()
                self.status = 'Released · point to move'
                self.progress = 0
                return [Action('drag_up', self.single.cursor)]
            # Use the palm, not the curling fingertips. Snapshot gain for this
            # hold so dragging AuraFlow's own sensitivity slider is stable.
            use_preview = p.screen_palm is not None
            xy = p.screen_palm if use_preview else p.palm
            if use_preview != d['preview']:
                d.update(origin=xy, base=self.single.cursor, preview=use_preview)
                d['filter'].reset()
                return []
            dx, dy = xy[0]-d['origin'][0], xy[1]-d['origin'][1]
            # Small palm tremor must not turn an ordinary click into a drag.
            if not d['moving']:
                if math.hypot(dx,dy) < .004:
                    self.status = 'Button held · move hand to drag'
                    return []
                d['moving'] = True
            gx, gy = d['gain']
            raw = (d['base'][0]+dx*gx,d['base'][1]+dy*gy)
            target = tuple(clamp(v,.005,.995) for v in raw)
            if raw != target:
                d['base'] = tuple(b+t-r for b,t,r in zip(d['base'],target,raw))
            self.single.remember_cursor(d['filter'].update(self.single.cursor,target,gx,gy,dt,d['smooth']))
            self.status = 'Dragging · open thumb to release'
            self.progress = 1
            return [Action('drag_move', self.single.cursor)]

        # Retain an established pointer through uncertain *geometry*, but
        # never manufacture a new gesture from a neutral hand. A clear
        # alternate gesture, different hand, or two hands still takes priority.
        active = (not self.paused and self.signature is not None and
                  len(self.signature) == 1 and self.signature[0][1] == 'point' and
                  self.single.cursor is not None and self.last_point_pose is not None and
                  self.last_point_time is not None and 0 <= now-self.last_point_time <= (.20 if self.motion_recovery else .12))
        if active and not poses and (self.last_point_pose.point_hint or
                (self.motion_recovery and self.last_point_pose.ratio>.55)):
            # Missing observations cannot complete a click. Hold position
            # briefly; resume only on a new, nearby, same-hand open sample.
            self.point_dropout = True
            self.single.click_since = None
            self.single.click_ready = False
            self.single.pinch_candidate_cursor = None
            self.single.pinch_guard.reset()
            self.status = 'Tracking briefly interrupted'
            self.progress = 0
            return []
        if active and len(poses) == 1:
            p, old = poses[0], self.last_point_pose
            recovering=self.motion_recovery and self.point_dropout
            nearby = (p.hand == old.hand and math.dist(p.palm, old.palm) < (.15 if recovering else .075) and
                      p.fingertip is not None and old.fingertip is not None and
                      math.dist(p.fingertip, old.fingertip) < (.20 if recovering else .10))
            open_point = p.ratio > max(.50, self.single.low + .20)
            if self.point_dropout and not (nearby and open_point and
                                           (p.kind == 'point' or (p.kind == 'neutral' and p.point_hint))):
                self.reset()
            elif recovering and nearby and open_point and p.kind=='point':
                # Fresh same-hand point: preserve cursor at the last verified
                # position; rebase movement rather than jumping to blurred tip.
                self.single.freeze_cursor()
                self.recovered_points+=1
            elif nearby and open_point and p.kind == 'neutral' and p.point_hint:
                poses = [replace(p, kind='point')]
        elif self.point_dropout:
            self.reset()
        self.point_dropout = False

        actions = self._update(poses, now)
        if (len(poses) == 1 and poses[0].kind == 'point' and
                not self.paused and self.single.cursor is not None):
            self.last_point_pose, self.last_point_time = poses[0], now
        else:
            self.last_point_pose = self.last_point_time = None
        if self.drag_enabled and len(poses) == 1:
            for i, action in enumerate(actions):
                if action.name == 'click' and action.value is not None:
                    p = poses[0]
                    use_preview = p.screen_palm is not None
                    self.drag = dict(hand=p.hand, preview=use_preview,
                        origin=p.screen_palm if use_preview else p.palm,
                        base=action.value, moving=False, filter=PrecisionFilter(),
                        gain=(self.single.distance.gain*self.single.cursor_gain*self.single.cursor_gain_x,
                              self.single.distance.gain*self.single.cursor_gain*self.single.cursor_gain_y),
                        smooth=self.single.smooth if self.single.cursor_smooth is None else self.single.cursor_smooth)
                    actions[i] = Action('drag_down', action.value)
                    self.status = 'Button held · move hand to drag'
                elif action.name == 'click':
                    # Never press without a confirmed pointer destination.
                    actions[i] = None
        return [action for action in actions if action is not None]

    def _update(self, poses, now):
        signature = tuple(sorted((p.hand, p.kind) for p in poses))
        if self.last is not None and now-self.last > .35:
            pending = (self.tab_blocked, self.app_blocked, self.release, self.reset_fist_held)
            self.reset()
            self.tab_blocked, self.app_blocked, self.release, self.reset_fist_held = pending
        self.last = now
        if self.reset_fist_held:
            if poses and all(p.kind == 'fist' for p in poses):
                self.reset_open_since = None
                self.status = 'Ready · open your hand for the next gesture'
                self.progress = 0
                return []
            if self.reset_open_since is None:
                self.reset_open_since = now
            if now-self.reset_open_since < .15:
                self.status = 'Ready · open your hand for the next gesture'
                return []
            # The reset fist is consumed until it opens; it never becomes mute,
            # play/pause, or zoom reset, even if held for several seconds.
            self.reset()
            self.last = now
        if self.tab_blocked or self.app_blocked or self.release:
            if poses and all(p.kind == 'fist' for p in poses):
                if self.in_view_reset_since is None:
                    self.in_view_reset_since = now
                self.progress = min(1, (now-self.in_view_reset_since)/.25)
                self.status = 'Briefly close your hand to reset'
                if self.progress >= 1:
                    self.reset()
                    self.last = now
                    self.reset_fist_held = True
                    self.status = 'Ready · open your hand for the next gesture'
                return []
            self.in_view_reset_since = None
        if self.tab_blocked or self.app_blocked:
            released = not poses or all(p.kind == 'neutral' for p in poses)
            if released:
                if self.tab_release_since is None:
                    self.tab_release_since = now
                if now - self.tab_release_since >= .22:
                    self.tab_blocked = False
                    self.app_blocked = False
                    self.signature = None
                    self.tab_history.clear()
            else:
                self.tab_release_since = None
            self.status = 'Close your hand briefly, then make the next gesture'
            return []
        if self.release:
            if not poses or all(p.kind == 'neutral' for p in poses):
                self.release = False
            self.status = 'Close your visible hands briefly to continue'
            return []
        # A curled index may briefly be classified as a different pose
        # during a pinch. Freeze, rather than discard a live cursor session.
        # Only tolerate a short, same-hand interruption; never override
        # two-hand actions, missing hands, or a switch to the other hand.
        point_session = (self.signature is not None and len(self.signature) == 1
                         and self.signature[0][1] == 'point'
                         and self.single.cursor is not None)
        if (point_session and len(poses) == 1 and
                poses[0].hand == self.signature[0][0] and
                poses[0].kind in ('neutral', 'fist', 'adjust')):
            if self.point_flicker_since is None:
                self.point_flicker_since = now
            if now - self.point_flicker_since < .18:
                self.single.freeze_cursor()
                self.single.click_since = None
                self.status = 'Pointer frozen · keep pointing'
                self.progress = 0
                return []
        self.point_flicker_since = None
        if signature != self.signature:
            self.signature, self.since = signature, now
            self.anchor = None
            self.latched = False
            self.single.reset()
            self.tab_history.clear()
            self.app_history.clear()
        self.progress = 0
        if len(poses) == 1 and poses[0].kind == 'thumb_up' and poses[0].hand == 'Left':
            self.status = 'Hold LEFT thumbs-up to resume' if self.paused else 'Hold LEFT thumbs-up to pause'
            return self.hold('toggle_pause', now, .9)
        if self.paused:
            self.status = 'Paused · LEFT thumbs-up to resume'
            return []
        if len(poses) == 2:
            self.single.reset()
            a, b = poses
            kinds = {a.kind,b.kind}
            if all(p.kind in ('point','adjust') and p.ratio < .32 for p in poses):
                distance=math.dist(a.pointer,b.pointer)
                self.status='Two-hand zoom · spread or bring hands together'
                if self.anchor is None:
                    self.anchor=distance
                if now-self.since < .3: return []
                delta=distance-self.anchor
                if abs(delta) > .055 and now-self.last_emit > .16:
                    self.anchor=distance
                    self.last_emit=now
                    return [Action('zoom', 1 if delta>0 else -1)]
            elif kinds == {'fist'}:
                self.status='Hold both fists · reset zoom'
                return self.hold('zoom_reset', now, .9)
            elif kinds == {'peace'}:
                self.status='Hold two V signs · screenshot'
                return self.hold('screenshot', now, 1.2)
            elif kinds == {'palm'}:
                self.status='Hold both palms · show desktop'
                return self.hold('desktop', now, 1.2)
            else:
                self.status='Two hands detected · pinch both to zoom'
            return []
        if not poses:
            self.single.update(None, now)
            self.status='Ready · show one or both hands'
            return []
        pose=poses[0]
        if pose.kind == 'middle_only':
            # Require a stationary, uninterrupted single-hand hold. The normal
            # release latch prevents closing several windows with one pose.
            if self.anchor is None or math.dist(self.anchor, pose.palm) > .05:
                self.anchor = pose.palm
                self.since = now
            self.status = 'Hold middle finger only · close focused app'
            return self.hold('close_app', now, 1.2)
        if pose.kind == 'thumb_up':
            self.status='Right hand ready · use LEFT thumbs-up to pause'
            return []
        if pose.kind == 'four':
            self.status='Four fingers, thumb tucked · swipe for desktop apps'
            self.app_history.append((now, *pose.palm))
            while self.app_history and now-self.app_history[0][0] > 1.1:
                self.app_history.popleft()
            t0, x0, y0 = self.app_history[0]
            dx, dy = pose.palm[0]-x0, pose.palm[1]-y0
            self.progress=min(1,abs(dx)/.16)
            if now-self.since >= .24 and now-t0 >= .12 and abs(dx) > .16 and abs(dy) < .12:
                self.app_blocked=True
                self.tab_release_since=None
                self.status='Alt + Tab' if dx>0 else 'Alt + Shift + Tab'
                return [Action('app_next' if dx>0 else 'app_previous')]
            return []
        if pose.kind == 'three':
            self.status='Three fingers · swipe left or right for tabs'
            self.tab_history.append((now, *pose.palm))
            while self.tab_history and now-self.tab_history[0][0] > 1.1:
                self.tab_history.popleft()
            t0, x0, y0 = self.tab_history[0]
            dx, dy = pose.palm[0]-x0, pose.palm[1]-y0
            self.progress=min(1,abs(dx)/.16)
            # Rolling history means waiting with three fingers raised never
            # disables the gesture. One swipe produces exactly one shortcut.
            if now-t0 >= .12 and abs(dx) > .16 and abs(dy) < .12:
                self.tab_blocked=True
                self.tab_release_since=None
                self.status='Next tab' if dx>0 else 'Previous tab'
                return [Action('tab_next' if dx>0 else 'tab_previous')]
            return []
        if pose.kind == 'peace':
            self.status='V sign · move vertically to scroll'
            if self.anchor is None: self.anchor=pose.palm[1]
            delta=self.anchor-pose.palm[1]
            if abs(delta)>.06 and now-self.last_emit>.15:
                self.anchor=pose.palm[1]; self.last_emit=now
                return [Action('scroll',1 if delta>0 else -1)]
            return []
        # Left fist = media playback, right fist = mute. No hold/scroll conflict.
        if pose.kind == 'fist' and pose.hand == 'Left':
            self.status='Left fist · hold to play / pause'
            return self.hold('play_pause', now, .8)
        actions=self.single.update(pose,now)
        self.status,self.progress=self.single.status,self.single.progress
        if any(a.name in ('mute','next_track','previous_track') for a in actions):
            self.release = True
        return actions

    def hold(self, action, now, duration):
        self.progress=min(1,(now-self.since)/duration)
        if self.progress>=1 and not self.latched:
            self.latched=True
            self.release=True
            if action=='toggle_pause': self.paused=not self.paused
            return [Action(action)]
        return []
