"""Hysteretic pinch intent detection; small ratio changes are not clicks."""
from collections import deque


class PinchGuard:
    def __init__(self):
        self.reset()

    def reset(self):
        self.samples = deque()
        self.reference = None
        self.confirmed = False
        self.still_since = None
        self.still_ratio = None

    def update(self, ratio, now, arm_threshold, extension=None):
        """Return True only while a credible pinch or reopening is in progress.

        Extension is the index MCP-to-tip distance divided by palm length.
        A simultaneous index curl corroborates smaller thumb/index changes.
        """
        if self.reference is not None:
            if ratio <= arm_threshold:
                self.confirmed = True
                self.still_since = self.still_ratio = None
                return True
            if ratio >= self.reference - .035:
                self.reset()
            else:
                if self.still_ratio is None or abs(ratio - self.still_ratio) > .035:
                    self.still_ratio, self.still_since = ratio, now
                # A false approach releases quickly; a real pinch must reopen.
                if now - self.still_since < (.25 if self.confirmed else .10):
                    return True
                self.reset()
        while self.samples and now - self.samples[0][0] > .16:
            self.samples.popleft()
        if self.samples:
            peak = max(value for _, value, _ in self.samples)
            previous = self.samples[-1][1]
            extensions = [e for _, _, e in self.samples if e is not None]
            curl = max(extensions) - extension if extensions and extension is not None else 0
            readings = [v for _, v, _ in self.samples] + [ratio]
            declines = sum(a - b >= .012 for a, b in zip(readings, readings[1:]))
            # A rapid closure, a sustained monotonic closure, or simultaneous
            # index deformation is evidence. Ordinary jitter is not.
            strong = (previous - ratio >= .09 or
                      (peak - ratio >= .085 and declines >= 2) or
                      (peak - ratio >= .035 and curl >= .035))
            if ratio <= arm_threshold or strong:
                self.reference = max(peak, arm_threshold)
                self.confirmed = ratio <= arm_threshold
                return True
        elif ratio <= arm_threshold:
            self.reference = arm_threshold
            self.confirmed = True
            return True
        self.samples.append((now, ratio, extension))
        return False
