# LLM-written motion for: a celebratory standing backflip: crouch slightly, jump straight up about 0.8 m while rotating backwards a full turn, land on the same spot
# validated in sandbox; NOT executed in Blender
def motion(p, ctx):
    """Celebratory standing backflip."""
    p = max(0.0, min(1.0, p))
    up = 0.0
    pitch = 0.0
    t0 = 0.22
    t1 = 0.82
    if p < t0:
        q = p / t0
        pitch = -10.0 * math.sin(math.pi * q)
    elif p < t1:
        q = (p - t0) / (t1 - t0)
        up = 0.8 * 4.0 * q * (1.0 - q)
        s = q * q * (3.0 - 2.0 * q)
        pitch = 360.0 * s
    else:
        q = (p - t1) / (1.0 - t1)
        pitch = 360.0 - 8.0 * math.sin(math.pi * q)
    return (0.0, 0.0, max(0.0, up), 0.0, pitch, 0.0)
