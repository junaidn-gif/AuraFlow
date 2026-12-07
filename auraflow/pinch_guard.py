"""Pinch intent detection with a non-blocking approach candidate."""
from collections import deque


class PinchGuard:
    def __init__(self):
        self.reset()

    def reset(self):
        self.samples = deque()
        self.candidate = None
        self.candidate_min = None
        self.candidate_progress = None
        self.reference = None
        self.confirmed = False
        self.still_since = None
        self.still_ratio = None
        self.lock_since = None

    def update(self, ratio, now, arm_threshold, extension=None):
        """Only lock near contact; early closing evidence records an aim point.

        A ratio change during open pointing can come from perspective, not a
        pinch. It must never stop ordinary pointer movement by itself.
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
                if self.confirmed:
                    if now - self.still_since < .25:
                        return True
                elif now - self.lock_since < .12:
                    return True
                self.reset()

        while self.samples and now - self.samples[0][0] > .16:
            self.samples.popleft()
        if self.candidate is not None:
            peak, started = self.candidate
            if ratio < self.candidate_min - .015:
                self.candidate_min, self.candidate_progress = ratio, now
            if (ratio >= peak - .025 or now-started > .40 or
                    now-self.candidate_progress > .13):
                self.candidate = None

        if self.samples and self.candidate is None:
            peak = max(v for _, v, _ in self.samples)
            previous = self.samples[-1][1]
            extensions = [e for _, _, e in self.samples if e is not None]
            curl = max(extensions) - extension if extensions and extension is not None else 0
            readings = [v for _, v, _ in self.samples] + [ratio]
            declines = sum(a-b >= .012 for a,b in zip(readings, readings[1:]))
            if (previous-ratio >= .09 or
                (peak-ratio >= .085 and declines >= 2) or
                (peak-ratio >= .035 and curl >= .035)):
                self.candidate = (max(peak, arm_threshold), now)
                self.candidate_min = ratio
                self.candidate_progress = now

        near_contact = max(arm_threshold + .06, .50)
        if ratio <= arm_threshold or (self.candidate is not None and ratio <= near_contact):
            self.reference = self.candidate[0] if self.candidate is not None else max(
                [arm_threshold] + [v for _, v, _ in self.samples])
            self.confirmed = ratio <= arm_threshold
            self.lock_since = now
            return True
        self.samples.append((now, ratio, extension))
        return False
