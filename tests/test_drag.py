import unittest
from unittest.mock import Mock, patch
from auraflow.gestures import Action, Pose
from auraflow.handsfree import HandsFree
from auraflow.system import SystemController
from auraflow.workers import ControlWorker


def p(hand='Right', ratio=.8, palm=(.4,.4), tip=(.3,.3), kind='point'):
    return Pose(kind,ratio,hand=hand,palm=palm,fingertip=tip)


def start(router, hand='Right'):
    router.single.cursor_smooth=0
    router.update([p(hand)],0)
    router.update([p(hand)],.2)
    router.update([p(hand,.1,tip=(.2,.2))],.23)
    return router.update([p(hand,.1,tip=(.2,.2))],.43)


class DragTests(unittest.TestCase):
    def test_either_hand_down_at_target_then_drag_and_release(self):
        for hand in ('Left','Right'):
            r=HandsFree(drag_enabled=True)
            r.single.cursor_gain=2
            self.assertEqual(start(r,hand),[Action('drag_down',(.3,.3))])
            self.assertEqual(r.update([p(hand,.1,tip=(.1,.1))],.46),[])
            actions=r.update([p(hand,.1,palm=(.45,.4))],.49)
            self.assertEqual(actions[0].name,'drag_move')
            self.assertAlmostEqual(actions[0].value[0],.4)
            self.assertAlmostEqual(actions[0].value[1],.3)
            self.assertEqual(r.update([p(hand)],.52),[Action('drag_up',actions[0].value)])
            self.assertIsNone(r.drag)
            self.assertEqual(r.update([p(hand)],.55),[Action('move',actions[0].value)])

    def test_stationary_pinch_is_normal_click(self):
        r=HandsFree(drag_enabled=True)
        down=start(r)
        self.assertEqual(r.update([p(ratio=.1,palm=(.401,.399))],.46),[])
        self.assertEqual(r.update([p()],.49),[Action('drag_up',down[0].value)])

    def test_drag_cancel_on_missing_hand_switch_two_hands_pause_or_gap(self):
        for mode in ('missing','switch','two','pause','gap','other'):
            r=HandsFree(drag_enabled=True)
            start(r)
            poses=[p(ratio=.1)]
            now=.46
            if mode=='missing': poses=[]
            elif mode=='switch': poses=[p('Left',.1)]
            elif mode=='two': poses.append(p('Left',.1))
            elif mode=='pause': r.paused=True
            elif mode=='gap': now=1
            elif mode=='other': poses=[p(kind='fist')]
            self.assertEqual(r.update(poses,now),[Action('drag_up')])
            self.assertIsNone(r.drag)

    def test_gain_snapshot_during_slider_drag(self):
        r=HandsFree(drag_enabled=True)
        start(r)
        r.single.cursor_gain=5
        self.assertAlmostEqual(r.update([p(ratio=.1,palm=(.45,.4))],.46)[0].value[0],.35)

    def test_system_press_move_release_and_cancel_idempotent(self):
        with patch('auraflow.system.WindowsInput',return_value=Mock()) as factory:
            c=SystemController()
            inp=factory.return_value
            c.perform(Action('drag_down',(.2,.3)))
            c.perform(Action('drag_move',(.4,.3)))
            c.perform(Action('drag_up',(.4,.3)))
            c.release_drag()
            self.assertEqual([call.args for call in inp.mouse_button.call_args_list],[(True,),(False,)])
            self.assertFalse(c.drag_held)
            self.assertEqual(inp.move.call_count,3)

    def test_queue_keeps_down_up_order_and_invalidation_releases(self):
        w=ControlWorker()
        for action in (Action('drag_down',(.2,.2)),Action('drag_move',(.3,.2)),
                       Action('drag_move',(.4,.2)),Action('drag_up',(.4,.2))):
            w.submit(action)
        self.assertEqual([x[0].name for x in w.queue],['drag_down','drag_move','drag_up'])
        w.invalidate()
        self.assertEqual([x[0].name for x in w.queue],['drag_up'])

    def test_queue_full_still_accepts_release(self):
        w=ControlWorker()
        for _ in range(12): w.submit(Action('scroll',1))
        w.submit(Action('drag_up'))
        self.assertEqual(w.queue[-1][0].name,'drag_up')

    def test_drag_cancel_and_new_point_resume_last_drag_location(self):
        r=HandsFree(drag_enabled=True)
        start(r)
        destination=r.update([p(ratio=.1,palm=(.55,.4))],.46)[0].value
        self.assertEqual(r.update([], .49),[Action('drag_up')])
        r.update([p(tip=(.8,.8))],.52)
        self.assertEqual(r.update([p(tip=(.8,.8))],.73),[Action('move',destination)])
