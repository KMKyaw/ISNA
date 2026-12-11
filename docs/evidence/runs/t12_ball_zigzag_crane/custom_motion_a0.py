# LLM-written motion for: hop towards the cube in a zig-zag: three low hops (about 0.4 m high), alternating about 0.3 m to the left and right, covering most of the gap to the cube and stopping just short of it, ending centred
# validated in sandbox; NOT executed in Blender
def motion(p, ctx):
    gap = ctx["target_distance_m"]
    if gap > 0:
        D = max(0.0, min(gap - 0.25, 7.5))
    else:
        D = 1.5
    n = 3
    h = 0.4
    x = p * n
    i = int(math.floor(x))
    if i > n - 1:
        i = n - 1
    if i < 0:
        i = 0
    s = x - i
    if s < 0.0:
        s = 0.0
    if s > 1.0:
        s = 1.0
    e = s * s * (3.0 - 2.0 * s)
    if i == 0:
        a = 0.0
        b = -0.3
    elif i == 1:
        a = -0.3
        b = 0.3
    else:
        a = 0.3
        b = 0.0
    step = D / n
    fwd = step * (i + e)
    right = a + (b - a) * e
    up = 4.0 * h * s * (1.0 - s)
    if up < 0.0:
        up = 0.0
    r = max(ctx["size_m"] * 0.5, 0.05)
    pitch = -math.degrees(fwd / r)
    if pitch < -1080.0:
        pitch = -1080.0
    if p <= 0.0:
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    return (fwd, right, up, 0.0, pitch, 0.0)
