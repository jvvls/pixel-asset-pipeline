"""Renders de inspeção: frente, lado, costas e perspectiva, mais vistas a distâncias diferentes.

blender --background clean.blend --python preview.py -- '{json}'

Sem textura: Workbench, luz de estúdio, cor única (mostra silhueta e forma).
Com textura: Workbench, luz FLAT (a cor exata da textura, como um material unlit),
interpolação Closest (pixel nítido).
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import bpy  # noqa: E402
import mathutils  # noqa: E402
from _common import get_args, image_material, set_single_material, world_bbox, write_result  # noqa: E402


def look_at(cam, target):
    d = mathutils.Vector(target) - cam.location
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def main():
    a = get_args()
    scene = bpy.context.scene
    raw = bpy.data.objects.get("raw")
    if raw:
        bpy.data.objects.remove(raw)
    game = bpy.data.objects["game"]
    mn, mx = world_bbox(game)
    center = mathutils.Vector([(mn[i] + mx[i]) / 2 for i in range(3)])
    ext = max(mx[i] - mn[i] for i in range(3))
    height = mx[2] - mn[2]

    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = scene.render.resolution_y = int(a["size"])
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    sh = scene.display.shading
    if a.get("texture"):
        mat, _ = image_material("preview_mat", a["texture"], interpolation="Closest")
        set_single_material(game, mat)
        sh.light = "FLAT"
        sh.color_type = "TEXTURE"
    else:
        sh.light = "STUDIO"
        sh.color_type = "SINGLE"
        sh.single_color = (0.75, 0.75, 0.75)
        sh.show_cavity = True
    scene.display.render_aa = "OFF" if a.get("texture") else "8"

    cam_data = bpy.data.cameras.new("cam")
    cam = bpy.data.objects.new("cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam

    out_dir, prefix = a["out_dir"], a["prefix"]
    files = {}
    dist = ext * 3
    ortho = {"front": (0, -1, 0), "side": (1, 0, 0), "back": (0, 1, 0)}
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = ext * 1.1
    for name, d in ortho.items():
        cam.location = center + mathutils.Vector(d) * dist
        look_at(cam, center)
        path = os.path.join(out_dir, f"{prefix}_{name}.png")
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        files[name] = path

    cam_data.type = "PERSP"
    cam_data.lens_unit = "FOV"
    cam_data.angle = math.radians(40)
    az, el = math.radians(-35), math.radians(15)
    d = mathutils.Vector((math.sin(-az) * math.cos(el) * 1, -math.cos(az) * math.cos(el), math.sin(el)))
    fit = (ext * 0.6) / math.tan(cam_data.angle / 2)
    cam.location = center + d.normalized() * fit
    look_at(cam, center)
    path = os.path.join(out_dir, f"{prefix}_persp.png")
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    files["persp"] = path

    # distâncias em múltiplos da altura, campo de visão fixo: mostra quantos pixels de tela o asset ocupa
    for k in a.get("distances", []):
        cam.location = center + d.normalized() * (height * k + fit * 0.5)
        look_at(cam, center)
        path = os.path.join(out_dir, f"{prefix}_dist_{k:g}.png")
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        files[f"dist_{k:g}"] = path

    write_result(a, {"files": files})


main()
