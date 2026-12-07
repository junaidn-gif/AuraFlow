"""Early pinch detection for stable pointer clicks, independent of camera/OS."""
from collections import deque


class PinchGuard:
    def __init__(self):
        self.reset()

    def reset(self):
        self.samples = deque()
        self.reference = None
        self.still_since = None
        self.still_ratio = None

    def update(self, ratio, now, arm_threshold):
        """True means cursor motion must remain frozen for this frame."""
        if self.reference is not None:
            # Keep the cursor frozen during reopening, not just while closed.
            if ratio <= arm_threshold:
                self.still_since = self.still_ratio = None
                return True
            if ratio >= self.reference - .035:
                self.reset()
            else:
                # Recover even if the user reopens to a different spacing.
                if self.still_ratio is None or abs(ratio - self.still_ratio) > .025:
                    self.still_ratio, self.still_since = ratio, now
                if now - self.still_since < .25:
                    return True
                self.reset()
        while self.samples and now - self.samples[0][0] > .35:
            self.samples.popleft()
        if self.samples:
            peak = max(value for _, value in self.samples)
            previous = self.samples[-1][1]
            # Catch both a fast initial closure and a gradual closing trend,
            # well before the regular click threshold is reached.
            if ratio <= arm_threshold or previous - ratio >= .025 or peak - ratio >= .045:
                self.reference = max(peak, arm_threshold)
                return True
        elif ratio <= arm_threshold:
            self.reference = arm_threshold
            return True
        self.samples.append((now, ratio))
        return False
