"""Blender-side executor. Run as:

    blender -b --factory-startup --python-exit-code 1 -P build_scene.py -- plan.json

It only executes a *validated, data-only* build plan produced by the Scene
Builder + Animation agents (no code from the LLM ever reaches this file).
Outputs: .blend, preview PNG, PNG frame sequence and a JSON scene report with
ground-truth measurements used by the Verification Agent.
"""
import json
import math
import os
import sys
import time

import bpy
import bmesh
from mathutils import Vector, Quaternion, Matrix
from bpy_extras.object_utils import world_to_camera_view

T0 = time.time()
LOG = []


def log(msg):
    LOG.append(f"{time.time() - T0:7.2f}s {msg}")
    print("[blender]", msg, flush=True)


# ------------------------------------------------------------------ helpers

def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def pick_engine(name):
    items = bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items.keys()
    wanted = {
        "EEVEE": ["BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"],
        "WORKBENCH": ["BLENDER_WORKBENCH"],
        "CYCLES": ["CYCLES"],
    }.get(name.upper(), [name])
    for w in wanted:
        if w in items:
            return w
    return "BLENDER_WORKBENCH"


def make_material(name, color=None, use_vertex_color=None, roughness=0.6):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Roughness"].default_value = roughness
    if use_vertex_color:
        attr = nt.nodes.new("ShaderNodeVertexColor")
        attr.layer_name = use_vertex_color
        nt.links.new(attr.outputs["Color"], bsdf.inputs["Base Color"])
    elif color is not None:
        bsdf.inputs["Base Color"].default_value = (color[0], color[1], color[2], 1.0)
    return mat


def mesh_bounds(obj):
    vs = [v.co for v in obj.data.vertices]
    mn = Vector((min(v.x for v in vs), min(v.y for v in vs), min(v.z for v in vs)))
    mx = Vector((max(v.x for v in vs), max(v.y for v in vs), max(v.z for v in vs)))
    return mn, mx


def bake_to_bottom_center(obj):
    """Move mesh data so the object origin sits at its bottom-centre; returns the offset."""
    mn, mx = mesh_bounds(obj)
    off = Vector(((mn.x + mx.x) / 2, (mn.y + mx.y) / 2, mn.z))
    obj.data.transform(Matrix.Translation(-off))
    obj.data.update()
    return off


def create_primitive(spec):
    shape = spec.get("shape", "cube")
    dx, dy, dz = spec["dims_target"]
    if shape == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=0.5)
    elif shape == "cylinder":
        bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.5, depth=1.0)
    elif shape == "cone":
        bpy.ops.mesh.primitive_cone_add(vertices=32, radius1=0.5, depth=1.0)
    elif shape == "capsule":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=0.5)
    else:
        bpy.ops.mesh.primitive_cube_add(size=1.0)
    obj = bpy.context.active_object
    obj.data.transform(Matrix.Diagonal((dx, dy, dz, 1.0)))
    bake_to_bottom_center(obj)
    if shape in ("sphere", "capsule", "cylinder", "cone"):
        for p in obj.data.polygons:
            p.use_smooth = True
    obj.data.materials.append(make_material(f"mat_{spec['id']}", spec.get("color") or (0.7, 0.7, 0.7)))
    return obj, {"source": "primitive", "shape": shape}


def import_mesh(path):
    ext = os.path.splitext(path)[1].lower()
    before = set(bpy.data.objects)
    if ext == ".obj":
        bpy.ops.wm.obj_import(filepath=path, forward_axis="Y", up_axis="Z")
    elif ext == ".ply":
        bpy.ops.wm.ply_import(filepath=path, forward_axis="Y", up_axis="Z")
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".stl":
        bpy.ops.wm.stl_import(filepath=path, forward_axis="Y", up_axis="Z")
    else:
        raise RuntimeError(f"unsupported mesh format {ext}")
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH"]
    if not meshes:
        raise RuntimeError(f"no mesh objects imported from {path}")
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    # apply any importer transforms into the mesh data
    obj.parent = None
    obj.data.transform(obj.matrix_world)
    obj.matrix_world = Matrix.Identity(4)
    for o in new:
        if o.name in bpy.data.objects and o != obj and o.type != "MESH":
            bpy.data.objects.remove(o, do_unlink=True)
    return obj


def prepare_mesh_asset(spec):
    obj = import_mesh(spec["mesh_path"])
    info = {"source": "mesh", "mesh_path": spec["mesh_path"],
            "faces_raw": len(obj.data.polygons), "verts_raw": len(obj.data.vertices)}
    if spec.get("orient_matrix"):
        rot = Matrix(spec["orient_matrix"]).to_4x4()   # axis fix + ground alignment
        info["tilt_corrected_deg"] = spec.get("tilt_corrected_deg")
    else:
        rx, ry, rz = [math.radians(a) for a in spec.get("axis_fix_deg", [0, 0, 0])]
        rot = (Matrix.Rotation(rz, 4, "Z") @ Matrix.Rotation(ry, 4, "Y") @ Matrix.Rotation(rx, 4, "X"))
    obj.data.transform(rot)
    mn, mx = mesh_bounds(obj)
    ext = mx - mn
    s = spec["size_m"] / max(ext.x, ext.y, ext.z, 1e-6)
    obj.data.transform(Matrix.Scale(s, 4))
    off = bake_to_bottom_center(obj)
    info["normalize_scale"] = s
    info["_norm_offset"] = list(off)
    # low-poly simplification (project targets low-poly assets)
    target_faces = spec.get("target_faces", 12000)
    if len(obj.data.polygons) > target_faces:
        mod = obj.modifiers.new("decimate", "DECIMATE")
        mod.ratio = max(0.01, target_faces / len(obj.data.polygons))
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)
    info["faces"] = len(obj.data.polygons)
    info["verts"] = len(obj.data.vertices)
    for p in obj.data.polygons:
        p.use_smooth = True
    # material: vertex colours from TripoSR if present
    obj.data.materials.clear()
    col_name = None
    if getattr(obj.data, "color_attributes", None) and len(obj.data.color_attributes):
        col_name = obj.data.color_attributes[0].name
    info["vertex_colors"] = col_name
    obj.data.materials.append(make_material(
        f"mat_{spec['id']}", spec.get("color") or (0.7, 0.7, 0.7), use_vertex_color=col_name))
    return obj, info


# ------------------------------------------------------------------ procedural rig

def add_procedural_rig(obj, spec, kick_windows):
    """Lightweight procedural skinning (experimental, our contribution).

    Creates a 3-bone armature (root, body, kick_leg) fitted to the normalized
    bounding box and assigns smooth geometric vertex weights: vertices in the
    lower, front-right part of the mesh follow 'kick_leg', upper vertices follow
    'body'. Kick windows from the timeline drive bone rotations, which deform
    the mesh through an Armature modifier (true skeletal deformation, not just
    an object transform).
    """
    mn, mx = mesh_bounds(obj)
    h = mx.z - mn.z
    arm_data = bpy.data.armatures.new(f"{obj.name}_rig")
    arm = bpy.data.objects.new(f"{obj.name}_rig", arm_data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones
    root = eb.new("root"); root.head = (0, 0, 0); root.tail = (0, 0, 0.25 * h)
    body = eb.new("body"); body.head = (0, 0, 0.45 * h); body.tail = (0, 0, 0.95 * h); body.parent = root
    hip_x = 0.22 * (mx.x - mn.x)
    leg = eb.new("kick_leg"); leg.head = (hip_x, 0, 0.45 * h); leg.tail = (hip_x, 0, 0.0); leg.parent = root
    bpy.ops.object.mode_set(mode="OBJECT")

    vg_body = obj.vertex_groups.new(name="body")
    vg_leg = obj.vertex_groups.new(name="kick_leg")
    vg_root = obj.vertex_groups.new(name="root")
    width = max(mx.x - mn.x, 1e-6)
    n_leg = 0
    for v in obj.data.vertices:
        zr = (v.co.z - mn.z) / h
        xr = (v.co.x - mn.x) / width
        w_low = max(0.0, min(1.0, (0.45 - zr) / 0.15))           # lower part
        w_side = max(0.0, min(1.0, (xr - 0.45) / 0.1))            # right half
        w_leg = w_low * w_side
        w_body = max(0.0, min(1.0, (zr - 0.40) / 0.15))
        w_root = max(0.0, 1.0 - w_leg - w_body)
        if w_leg > 0:
            vg_leg.add([v.index], w_leg, "REPLACE"); n_leg += 1
        if w_body > 0:
            vg_body.add([v.index], w_body, "REPLACE")
        if w_root > 0:
            vg_root.add([v.index], w_root, "REPLACE")
    mod = obj.modifiers.new("rig", "ARMATURE")
    mod.object = arm
    obj.parent = arm  # armature object carries the object-level animation
    arm.rotation_mode = "QUATERNION"
    # bone animation for each kick window
    pb_leg = arm.pose.bones["kick_leg"]
    pb_body = arm.pose.bones["body"]
    for pb in (pb_leg, pb_body):
        pb.rotation_mode = "XYZ"
    bone_keys = 0
    for w in kick_windows:
        s, c, e = w["start_frame"], w["contact_frame"], w["end_frame"]
        wind = s + int(0.7 * (c - s))
        for fr, leg_ang, body_ang in ((s, 0, 0), (wind, 40, -5), (c, -55, 8), (e, 0, 0)):
            # sign verified by measurement: negative X rotation of the downward
            # leg bone moves the foot towards local -Y (the character's front)
            pb_leg.rotation_euler = (math.radians(leg_ang), 0, 0)
            pb_body.rotation_euler = (math.radians(body_ang), 0, 0)
            pb_leg.keyframe_insert("rotation_euler", frame=fr)
            pb_body.keyframe_insert("rotation_euler", frame=fr)
            bone_keys += 2
    return arm, {"rig": "procedural_3bone", "bones": ["root", "body", "kick_leg"],
                 "leg_weighted_vertices": n_leg, "bone_keyframes": bone_keys}


def add_learned_rig(obj, rig_npz, norm_scale, norm_offset, kick_windows):
    """Armature + skin weights predicted by UniRig (learned rigging on Kaggle).

    Joints/tails arrive in the oriented mesh frame; the same scale and bottom-centre
    offset applied to the mesh are applied here. Each mesh vertex takes the top-k weights
    of its nearest UniRig sample point. The kick drives the predicted leg chain.
    """
    import numpy as np
    from mathutils import kdtree
    d = np.load(rig_npz, allow_pickle=True)
    off = Vector(norm_offset)
    J = [Vector(j) * norm_scale - off for j in d["joints"]]
    T = [Vector(t) * norm_scale - off for t in d["tails"]]
    parents = [int(p) for p in d["parents"]]
    names = [str(n) for n in d["names"]]
    mn, mx = mesh_bounds(obj)
    h = mx.z - mn.z
    arm_data = bpy.data.armatures.new(f"{obj.name}_rig")
    arm = bpy.data.objects.new(f"{obj.name}_rig", arm_data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones
    bones = []
    for i, nm in enumerate(names):
        b = eb.new(nm)
        b.head = J[i]
        tail = T[i] if (T[i] - J[i]).length > 1e-4 else J[i] + Vector((0, 0, 0.03 * h))
        b.tail = tail
        bones.append(b)
    for i, p in enumerate(parents):
        if p >= 0:
            bones[i].parent = bones[p]
    bpy.ops.object.mode_set(mode="OBJECT")

    # skin weights: nearest UniRig sample point -> top-k weights
    pts = [Vector(p) * norm_scale - off for p in d["points"]]
    kd = kdtree.KDTree(len(pts))
    for i, p in enumerate(pts):
        kd.insert(p, i)
    kd.balance()
    groups = [obj.vertex_groups.new(name=nm) for nm in names]
    w_idx, w_val = d["w_idx"], d["w_val"]
    for v in obj.data.vertices:
        _, si, _ = kd.find(v.co)
        for j, wv in zip(w_idx[si], w_val[si]):
            if wv > 1e-3:
                groups[int(j)].add([v.index], float(wv), "ADD")

    # leg chain for the kick: a bone near hip height whose subtree reaches the floor on +X
    children = {i: [] for i in range(len(names))}
    for i, p in enumerate(parents):
        if p >= 0:
            children[p].append(i)

    def subtree(i):
        out, st = [], [i]
        while st:
            k = st.pop(); out.append(k); st += children[k]
        return out
    cands = []
    for i in range(len(names)):
        zr = (J[i].z - mn.z) / h
        sub = subtree(i)
        low = min(min(J[k].z, T[k].z) for k in sub)
        if 0.25 <= zr <= 0.7 and (low - mn.z) / h < 0.15 and len(sub) <= 6 and J[i].x > 0:
            cands.append((len(sub), J[i].x, i))      # prefer the hip: top of the longest leg chain
    info = {"rig": "unirig_learned", "bones": len(names), "bone_names": names[:40]}
    if not cands:
        info["kick_chain"] = None
        info["warning"] = "no leg chain found; skeleton imported without kick deformation"
    else:
        hip = max(cands)[2]
        chain = subtree(hip)
        chain_names = [names[k] for k in chain]
        info["kick_chain"] = chain_names
        # measurement-only group (no bone of this name, so it never deforms anything)
        meas = obj.vertex_groups.new(name="kick_leg")
        chain_set = {groups[k].index for k in chain}
        n_leg = 0
        for v in obj.data.vertices:
            wsum = sum(g.weight for g in v.groups if g.group in chain_set)
            if wsum > 0.5:
                meas.add([v.index], 1.0, "REPLACE"); n_leg += 1
        info["leg_weighted_vertices"] = n_leg
        foot = min((T[k] for k in chain), key=lambda q: q.z)
        dvec = foot - J[hip]
        axis = Vector((1.0, 0.0, 0.0))
        fwd_sign = 1.0 if (Matrix.Rotation(math.radians(30), 3, axis) @ dvec - dvec).y < 0 else -1.0
        info["forward_sign"] = fwd_sign
    mod = obj.modifiers.new("rig", "ARMATURE")
    mod.object = arm
    obj.parent = arm
    arm.rotation_mode = "QUATERNION"
    bone_keys = 0
    if cands:
        pb = arm.pose.bones[names[hip]]
        pb.rotation_mode = "QUATERNION"
        M = arm.data.bones[names[hip]].matrix_local.to_3x3()
        for w in kick_windows:
            s_, c_, e_ = w["start_frame"], w["contact_frame"], w["end_frame"]
            wind = s_ + int(0.7 * (c_ - s_))
            for fr, ang in ((s_, 0.0), (wind, -40.0), (c_, 55.0), (e_, 0.0)):
                R = Matrix.Rotation(math.radians(ang * fwd_sign), 3, axis)
                pb.rotation_quaternion = (M.inverted() @ R @ M).to_quaternion()
                pb.keyframe_insert("rotation_quaternion", frame=fr)
                bone_keys += 1
    info["bone_keyframes"] = bone_keys
    return arm, info


# ------------------------------------------------------------------ environment

def setup_world(env, lighting):
    world = bpy.data.worlds.new("World")
    bpy.context.scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    c = env.get("background_color", [0.7, 0.8, 0.95])
    bg.inputs["Color"].default_value = (c[0], c[1], c[2], 1.0)
    bg.inputs["Strength"].default_value = 0.45


def create_ground(env):
    bpy.ops.mesh.primitive_plane_add(size=400.0, location=(0, 0, 0))
    g = bpy.context.active_object
    g.name = "ground"
    g.data.materials.append(make_material("mat_ground", env.get("ground_color", [0.55, 0.6, 0.55]), roughness=0.9))
    return g


def configure_lighting(preset, center):
    def light(name, kind, energy, loc, rot, color=(1, 1, 1), size=None):
        d = bpy.data.lights.new(name, kind)
        d.energy = energy
        d.color = color
        if size and kind == "AREA":
            d.size = size
        o = bpy.data.objects.new(name, d)
        bpy.context.scene.collection.objects.link(o)
        o.location = loc
        o.rotation_euler = [math.radians(a) for a in rot]
        return o
    if preset == "sunset":
        light("sun", "SUN", 2.0, (0, 0, 10), (75, 0, 60), color=(1.0, 0.65, 0.4))
        light("fill", "AREA", 300, (center[0] - 4, center[1] - 5, 4), (60, 0, -40), color=(0.6, 0.7, 1.0), size=5)
    elif preset == "day":
        light("sun", "SUN", 2.5, (0, 0, 10), (40, 10, 30))
        light("fill", "AREA", 200, (center[0] - 4, center[1] - 5, 4), (60, 0, -40), size=5)
    else:  # studio
        light("key", "AREA", 350, (center[0] + 3, center[1] - 4, 5), (50, 0, 35), size=4)
        light("fill", "AREA", 120, (center[0] - 4, center[1] - 3, 3), (65, 0, -50), size=5)
        light("sun", "SUN", 1.0, (0, 0, 10), (30, 0, 20))


def configure_camera(cam_spec):
    cam_data = bpy.data.cameras.new("camera")
    cam_data.lens = cam_spec.get("lens", 35)
    cam = bpy.data.objects.new("camera", cam_data)
    bpy.context.scene.collection.objects.link(cam)
    cam.location = cam_spec["location"]
    target = bpy.data.objects.new("camera_target", None)
    bpy.context.scene.collection.objects.link(target)
    target.location = cam_spec["target"]
    con = cam.constraints.new("TRACK_TO")
    con.target = target
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    for k in cam_spec.get("target_keys", []):
        target.location = k["location"]
        target.keyframe_insert("location", frame=k["frame"])
    for k in cam_spec.get("track_keys", []):          # tracking camera
        target.location = k["target"]
        target.keyframe_insert("location", frame=k["frame"])
        cam.location = k["location"]
        cam.keyframe_insert("location", frame=k["frame"])
    bpy.context.scene.camera = cam
    return cam


def add_audio_strip(wav_path):
    scn = bpy.context.scene
    if not scn.sequence_editor:
        scn.sequence_editor_create()
    se = scn.sequence_editor
    coll = se.strips if hasattr(se, "strips") else se.sequences
    strip = coll.new_sound("sfx", wav_path, channel=1, frame_start=1)
    return strip.name


# ------------------------------------------------------------------ measurement

def world_bbox(obj, depsgraph):
    """Exact world AABB from evaluated vertices (includes armature deformation)."""
    ev = obj.evaluated_get(depsgraph)
    mw = ev.matrix_world
    me = ev.to_mesh()
    vs = [mw @ v.co for v in me.vertices]
    ev.to_mesh_clear()
    if not vs:
        vs = [mw @ Vector(c) for c in ev.bound_box]
    mn = [min(p[i] for p in vs) for i in range(3)]
    mx = [max(p[i] for p in vs) for i in range(3)]
    step = max(1, len(vs) // 400)
    return mn, mx, vs[::step]


def visible_fraction(scene, cam, pts):
    inside = 0
    for p in pts:
        co = world_to_camera_view(scene, cam, p)
        if 0.0 <= co.x <= 1.0 and 0.0 <= co.y <= 1.0 and co.z > 0:
            inside += 1
    return inside / len(pts)


def count_keyframes(id_owner):
    ad = getattr(id_owner, "animation_data", None)
    if not ad or not ad.action:
        return 0
    act = ad.action
    total = 0
    fcurves = None
    try:
        from bpy_extras import anim_utils
        cb = anim_utils.action_get_channelbag_for_slot(act, ad.action_slot)
        fcurves = cb.fcurves if cb else []
    except Exception:
        fcurves = getattr(act, "fcurves", [])
    for fc in fcurves:
        total += len(fc.keyframe_points)
    return total


def mesh_deformation(obj, depsgraph, frame_a, frame_b):
    """Skeletal check: local-space vertex displacement between two frames.

    Returns (max displacement, centroid displacement of 'kick_leg'-weighted
    vertices). Local -Y is the character's front, so a forward kick shows a
    negative Y component.
    """
    scn = bpy.context.scene
    vg = obj.vertex_groups.get("kick_leg")
    leg_idx = set()
    if vg:
        for v in obj.data.vertices:
            for g in v.groups:
                if g.group == vg.index and g.weight > 0.5:
                    leg_idx.add(v.index)

    def grab(f):
        scn.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        ev = obj.evaluated_get(dg)
        m = ev.to_mesh()
        co = [v.co.copy() for v in m.vertices]
        ev.to_mesh_clear()
        return co
    a, b = grab(frame_a), grab(frame_b)
    if len(a) != len(b) or not a:
        return 0.0, None
    mx = max((x - y).length for x, y in zip(a, b))
    cen = None
    if leg_idx:
        n = len(leg_idx)
        ca = sum((a[i] for i in leg_idx), Vector()) / n
        cb = sum((b[i] for i in leg_idx), Vector()) / n
        cen = [round(c, 4) for c in (cb - ca)]
    return mx, cen


# ------------------------------------------------------------------ main

def main(plan_path):
    plan = json.load(open(plan_path))
    out = plan["outputs"]
    report = {"plan": plan_path, "blender_version": bpy.app.version_string,
              "objects": {}, "errors": [], "warnings": []}
    reset_scene()
    scn = bpy.context.scene
    scn.render.fps = plan["fps"]
    scn.frame_start = 1
    scn.frame_end = plan["n_frames"]
    scn.render.resolution_x, scn.render.resolution_y = plan["resolution"]
    scn.render.resolution_percentage = 100
    engine = pick_engine(plan.get("engine", "EEVEE"))
    scn.render.engine = engine
    report["engine"] = engine
    try:
        if "EEVEE" in engine:
            scn.eevee.taa_render_samples = plan.get("samples", 16)
        elif engine == "CYCLES":
            scn.cycles.samples = plan.get("samples", 16)
    except Exception as e:  # noqa
        report["warnings"].append(f"sample setting: {e}")
    try:
        bpy.context.preferences.edit.keyframe_new_interpolation_type = "LINEAR"
    except Exception:
        pass
    scn.view_settings.view_transform = "Standard" if "Standard" in [
        i.identifier for i in scn.view_settings.bl_rna.properties["view_transform"].enum_items] else scn.view_settings.view_transform

    env = plan["environment"]
    setup_world(env, env.get("lighting", "studio"))
    create_ground(env)
    configure_lighting(env.get("lighting", "studio"), plan["camera"]["target"])

    tl = plan["timeline"]
    anim_roots = {}
    for spec in plan["objects"]:
        oid = spec["id"]
        try:
            if spec["source"] == "mesh":
                obj, info = prepare_mesh_asset(spec)
            else:
                obj, info = create_primitive(spec)
        except Exception as e:  # graceful degradation inside Blender
            report["errors"].append(f"{oid}: mesh import failed: {e}; using primitive")
            spec = dict(spec, source="primitive")
            obj, info = create_primitive(spec)
            info["fallback"] = "import_failed_primitive"
        obj.name = oid
        info["provenance"] = spec.get("provenance")
        anim_target = obj
        if spec.get("rig") == "unirig" and spec["source"] == "mesh" and spec.get("rig_npz"):
            try:
                arm, rinfo = add_learned_rig(obj, spec["rig_npz"], info["normalize_scale"], info["_norm_offset"],
                                             [w for w in tl.get("kick_windows", []) if w["actor"] == oid])
                info.update(rinfo)
                anim_target = arm
            except Exception as e:
                report["errors"].append(f"{oid}: learned rig failed: {e}; procedural rig used")
                spec = dict(spec, rig=True)
        if spec.get("rig") is True and spec["source"] == "mesh":
            try:
                arm, rinfo = add_procedural_rig(obj, spec, [w for w in tl.get("kick_windows", []) if w["actor"] == oid])
                info.update(rinfo)
                anim_target = arm
            except Exception as e:
                report["errors"].append(f"{oid}: rigging failed: {e}")
        anim_target.rotation_mode = "QUATERNION"
        for fr in tl["frames"][oid]:
            anim_target.location = fr["location"]
            anim_target.rotation_quaternion = Quaternion(fr["quat"])
            anim_target.keyframe_insert("location", frame=fr["frame"])
            anim_target.keyframe_insert("rotation_quaternion", frame=fr["frame"])
        info["anim_target"] = anim_target.name
        anim_roots[oid] = (obj, anim_target)
        report["objects"][oid] = info
        log(f"object {oid}: {info.get('source')} faces={info.get('faces', len(obj.data.polygons))}")

    cam = configure_camera(plan["camera"])
    if plan.get("audio", {}).get("wav") and os.path.exists(plan["audio"]["wav"]):
        try:
            report["audio_strip"] = add_audio_strip(plan["audio"]["wav"])
        except Exception as e:
            report["warnings"].append(f"audio strip: {e}")

    # ---- measurements
    depsgraph = bpy.context.evaluated_depsgraph_get()
    sample_frames = sorted(set([1, plan["n_frames"]] + [e["frame"] for e in tl.get("events", [])]
                               + list(range(1, plan["n_frames"] + 1, max(1, plan["fps"] // 4)))))
    sample_frames = [f for f in sample_frames if 1 <= f <= plan["n_frames"]]
    per_frame = {oid: [] for oid in anim_roots}
    cam_samples = []
    for f in sample_frames:
        scn.frame_set(f)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        cmw = cam.matrix_world
        look = cmw.to_3x3() @ Vector((0.0, 0.0, -1.0))
        cam_samples.append({"frame": f, "location": [round(x, 4) for x in cmw.translation],
                            "forward": [round(x, 5) for x in look]})
        for oid, (obj, root) in anim_roots.items():
            mn, mx, pts = world_bbox(obj, depsgraph)
            fwd = root.matrix_world.to_3x3() @ Vector((0.0, -1.0, 0.0))   # local front in world
            per_frame[oid].append({"frame": f, "heading_deg": round(math.degrees(math.atan2(fwd.x, -fwd.y)), 2),
                                   "root_location": [round(x, 4) for x in root.matrix_world.translation],
                                   "bbox_min": [round(x, 4) for x in mn],
                                   "bbox_max": [round(x, 4) for x in mx],
                                   "visible_fraction": round(visible_fraction(scn, cam, pts), 3)})
    for oid, (obj, root) in anim_roots.items():
        r = report["objects"][oid]
        r["samples"] = per_frame[oid]
        r["keyframes"] = count_keyframes(root)
        r["dims"] = [round(d, 4) for d in obj.dimensions]
        if root.type == "ARMATURE":
            r["bone_keyframes_counted"] = count_keyframes(root)  # includes pose bones
            kw = [w for w in tl.get("kick_windows", []) if w["actor"] == oid]
            if kw:
                mx, cen = mesh_deformation(obj, depsgraph, kw[0]["start_frame"], kw[0]["contact_frame"])
                r["max_skeletal_deformation_m"] = round(mx, 4)
                r["kick_leg_centroid_shift_local"] = cen
    report["camera"] = {"location": list(cam.location), "lens": cam.data.lens,
                        "samples": cam_samples, "move": plan["camera"].get("move")}

    os.makedirs(os.path.dirname(out["blend"]), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=out["blend"])
    log("saved blend")

    scn.render.image_settings.file_format = "PNG"
    pf = plan.get("preview_frame", 1)
    scn.frame_set(pf)
    scn.render.filepath = out["preview_png"]
    bpy.ops.render.render(write_still=True)
    log(f"preview rendered (frame {pf})")
    if plan.get("render_animation", True):
        os.makedirs(out["frames_dir"], exist_ok=True)
        scn.render.filepath = os.path.join(out["frames_dir"], "f_####")
        t = time.time()
        bpy.ops.render.render(animation=True)
        report["render_seconds"] = round(time.time() - t, 2)
        log(f"animation rendered in {report['render_seconds']}s")
    report["log"] = LOG
    report["total_seconds"] = round(time.time() - T0, 2)
    json.dump(report, open(out["report_json"], "w"), indent=2)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    main(argv[0])
