"""Speed-adaptive cursor filtering in normalized screen coordinates."""
import math


def smooth_cursor(current, target, gain_x, gain_y, dt, smoothing):
    """Slow small fluctuations, respond faster to deliberate larger motion.

    Estimate error before gain so a high sensitivity does not masquerade as
    rapid physical motion. Zero smoothing deliberately bypasses the filter.
    """
    if smoothing <= 0:
        return target
    dx, dy = target[0] - current[0], target[1] - current[1]
    error = math.hypot(dx / max(.01, gain_x), dy / max(.01, gain_y))
    speed = error / max(.016, smoothing, dt)
    tau = smoothing / (1 + min(5.0, 5 * speed))
    alpha = 1 - math.exp(-dt / max(.008, tau))
    return (current[0] + dx * alpha, current[1] + dy * alpha)


class PrecisionFilter:
    """Two-dimensional One Euro filter with a bounded, observation-only lead.

    Work in pre-gain coordinates for speed estimation; retain floating point
    positions until Windows converts them to physical pixels.
    """
    def __init__(self):
        self.reset()

    def reset(self):
        self.raw = None
        self.velocity = (0.0, 0.0)
        self.output = None

    def update(self, current, target, gx, gy, dt, smoothing):
        dt = max(.001, min(.15, dt))
        if smoothing <= 0:
            self.reset()
            return target
        if self.raw is None:
            self.raw = current
            self.output = current
        # A change of coordinate origin or click target must never retain
        # momentum from the previous motion sequence.
        if self.output != current:
            self.reset()
            self.raw = current
            self.output = current
        gains = (max(.01,gx), max(.01,gy))
        derivative = tuple((b-a)/dt/g for a,b,g in zip(self.raw,target,gains))
        # One Euro's low-pass derivative; reduce responsiveness to single
        # noisy samples while preserving genuine changes of direction.
        da = 1-math.exp(-2*math.pi*2.0*dt)
        self.velocity = tuple(v+(d-v)*da for v,d in zip(self.velocity,derivative))
        speed = math.hypot(*self.velocity)
        cutoff = 1/(2*math.pi*max(.008,smoothing)) + min(18, 9*speed)
        alpha = 1-math.exp(-2*math.pi*cutoff*dt)
        filtered = tuple(a+(b-a)*alpha for a,b in zip(current,target))
        # Compensate filter lag by up to 12 ms, only in the direction of
        # the current observed error, never past the measured target.
        result=[]
        for i,(old,new,measured) in enumerate(zip(current,filtered,target)):
            lead=self.velocity[i]*gains[i]*min(.012,dt*.5)
            if lead*(measured-old)>0:
                new += math.copysign(min(abs(lead),abs(measured-new)*.35),lead)
            result.append(max(min(old,measured),min(max(old,measured),new)))
        self.raw=target
        self.output=tuple(result)
        return self.output
