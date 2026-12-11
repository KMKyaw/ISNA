# LLM-written motion for: hop forward in a zig-zag: three low hops (about 0.4 m high), each hop moving about 0.6 m forward and alternating 0.3 m to the left and right, ending centred
# validated in sandbox; NOT executed in Blender
def motion(p, ctx):
    t = max(0.0, min(1.0, p)) * 3.0
    i = int(math.floor(t))
    if i > 2:
        i = 2
    s = t - i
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
    forward = 0.6 * (i + e)
    right = a + (b - a) * e
    up = 4.0 * 0.4 * s * (1.0 - s)
    if up < 0.0:
        up = 0.0
    if p <= 0.0:
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    return (forward, right, up, 0.0, 0.0, 0.0)
