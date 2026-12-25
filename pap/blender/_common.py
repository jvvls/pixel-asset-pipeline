"""Utilitários compartilhados pelos scripts rodados dentro do Blender."""

import json
import math
import sys

import bpy


def get_args() -> dict:
    argv = sys.argv
    return json.loads(argv[argv.index("--") + 1]) if "--" in argv else {}


def write_result(args: dict, data: dict):
    with open(args["result_json"], "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def image_material(name: str, image_path: str | None, interpolation: str = "Closest", new_image=None):
    """Material Principled com uma textura de imagem na cor base."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Roughness"].default_value = 1.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.interpolation = interpolation
    if new_image is not None:
        tex.image = new_image
    elif image_path:
        tex.image = bpy.data.images.load(image_path, check_existing=True)
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.nodes.active = tex
    return mat, tex


def set_single_material(obj, mat):
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def select_only(*objs):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[-1]


def world_bbox(obj):
    import mathutils

    pts = [obj.matrix_world @ mathutils.Vector(c) for c in obj.bound_box]
    mn = [min(p[i] for p in pts) for i in range(3)]
    mx = [max(p[i] for p in pts) for i in range(3)]
    return mn, mx


def tri_count(obj) -> int:
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


def deg(x: float) -> float:
    return math.radians(x)
