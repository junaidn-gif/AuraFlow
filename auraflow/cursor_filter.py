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
    # Subpixel-scale deadband avoids continual Windows cursor churn.
    if math.hypot(dx, dy) <= .00065:
        return current
    return (current[0] + dx * alpha, current[1] + dy * alpha)
