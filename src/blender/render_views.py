"""Render a reconstructed mesh from several fixed angles (for reports and slides).

    blender -b --factory-startup --python-exit-code 1 -P render_views.py -- jobs.json

jobs.json: [{"name", "mesh_path", "orient_matrix" (3x3), "out_dir",
             "views": [{"tag", "azimuth_deg", "elevation_deg"}], "resolution": [w, h]}]
Azimuth 0 = the object's front (local -Y, after the pipeline's axis fix and
alignment), positive = counter-clockwise seen from above. Background is
transparent so the slide colour shows through. The mesh is the raw TripoSR
output (vertex colours, no decimation, no manual cleanup).
"""
import json
import math
import os
import sys

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_scene import (bake_to_bottom_center, import_mesh, make_material,  # noqa: E402
                         mesh_bounds, pick_engine, reset_scene)


def light(name, kind, energy, loc, size=None):
    d = bpy.data.lights.new(name, kind)
    d.energy = energy
    if size and kind == "AREA":
        d.size = size
    o = bpy.data.objects.new(name, d)
    bpy.context.scene.collection.objects.link(o)
    o.location = loc
    tgt = Vector((0, 0, 0.9))
    o.rotation_euler = (tgt - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return o


def render_job(job):
    reset_scene()
    scn = bpy.context.scene
    scn.render.engine = pick_engine("EEVEE")
    try:
        scn.eevee.taa_render_samples = 48
    except Exception:
        pass
    scn.render.resolution_x, scn.render.resolution_y = job.get("resolution", [1194, 708])
    scn.render.film_transparent = True
    scn.render.image_settings.file_format = "PNG"
    scn.render.image_settings.color_mode = "RGBA"
    if "Standard" in [i.identifier for i in scn.view_settings.bl_rna.properties["view_transform"].enum_items]:
        scn.view_settings.view_transform = "Standard"
    world = bpy.data.worlds.new("w")
    scn.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.85, 0.86, 0.88, 1.0)
    bg.inputs["Strength"].default_value = 0.6

    obj = import_mesh(job["mesh_path"])
    obj.data.transform(Matrix(job["orient_matrix"]).to_4x4())
    mn, mx = mesh_bounds(obj)
    s = 2.0 / max((mx - mn).x, (mx - mn).y, (mx - mn).z, 1e-6)     # largest dimension = 2 m
    obj.data.transform(Matrix.Scale(s, 4))
    bake_to_bottom_center(obj)
    for p in obj.data.polygons:
        p.use_smooth = True
    obj.data.materials.clear()
    col = obj.data.color_attributes[0].name if len(obj.data.color_attributes) else None
    obj.data.materials.append(make_material("m", (0.7, 0.7, 0.7), use_vertex_color=col, roughness=0.55))
    mn, mx = mesh_bounds(obj)
    center = (mn + mx) / 2
    radius = (mx - mn).length / 2

    light("key", "AREA", 450, (3.0, -3.5, 4.0), size=3)
    light("fill", "AREA", 200, (-4.0, -2.0, 2.5), size=4)
    light("rim", "AREA", 250, (0.5, 4.0, 3.5), size=3)

    cam_data = bpy.data.cameras.new("cam")
    cam_data.lens = 50
    cam = bpy.data.objects.new("cam", cam_data)
    scn.collection.objects.link(cam)
    scn.camera = cam
    w, h = scn.render.resolution_x, scn.render.resolution_y
    hfov = 2 * math.atan(18.0 / cam_data.lens)
    vfov = 2 * math.atan(math.tan(hfov / 2) * h / w)
    dist = radius / math.sin(min(hfov, vfov) / 2) * 1.02
    os.makedirs(job["out_dir"], exist_ok=True)
    outs = []
    for v in job["views"]:
        az, el = math.radians(v["azimuth_deg"]), math.radians(v["elevation_deg"])
        d = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))
        cam.location = center + d * dist
        cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
        path = os.path.join(job["out_dir"], f"{job['name']}_{v['tag']}.png")
        scn.render.filepath = path
        bpy.ops.render.render(write_still=True)
        outs.append(path)
    return {"name": job["name"], "faces": len(obj.data.polygons), "renders": outs}


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    jobs = json.load(open(argv[0]))
    report = [render_job(j) for j in jobs]
    json.dump(report, open(os.path.splitext(argv[0])[0] + "_report.json", "w"), indent=2)
