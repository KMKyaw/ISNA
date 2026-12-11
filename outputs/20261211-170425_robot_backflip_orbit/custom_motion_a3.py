# LLM-written motion for: a celebratory standing backflip: crouch slightly, jump straight up about 0.8 m while rotating backwards a full turn, land on the same spot
# validated in sandbox; NOT executed in Blender
def motion(p, ctx):
    p = max(0.0, min(1.0, p))
    t0 = 0.25
    t1 = 0.8
    h = 0.8
    up = 0.0
    pitch = 0.0
    if p < t0:
        s = p / t0
        pitch = -10.0 * math.sin(math.pi * s) * (1.0 - 0.0 * s)
    elif p < t1:
        s = (p - t0) / (t1 - t0)
        up = 4.0 * h * s * (1.0 - s)
        e = s * s * (3.0 - 2.0 * s)
        pitch = 360.0 * e
    else:
        s = (p - t1) / (1.0 - t1)
        pitch = 360.0 - 8.0 * math.sin(math.pi * s)
    return (0.0, 0.0, max(0.0, up), 0.0, pitch, 0.0)
