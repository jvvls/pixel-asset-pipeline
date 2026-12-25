"""Exporta a malha de jogo em FBX para a Unity, com material simples apontando para o PNG.

blender --background clean.blend --python export_fbx.py -- '{json}'
blender --background --python export_fbx.py -- '{"probe": true, ...}'   (sonda de eixos)

Eixos: forward -Z, up Y com "Apply Transform" (bake_space_transform), escala em
unidades FBX: o objeto entra na Unity com rotação 0 e escala 1, 1 unidade = 1 m.
A sonda é uma malha assimétrica (marcador na frente -Y e no topo +Z) exportada com
a mesma função, para conferir na Unity para onde a frente aponta.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import bmesh  # noqa: E402
import bpy  # noqa: E402
from _common import (  # noqa: E402
    get_args, image_material, reset_scene, select_only, set_single_material, tri_count, world_bbox, write_result,
)


def export_fbx(obj, path):
    select_only(obj)
    bpy.ops.export_scene.fbx(
        filepath=path,
        use_selection=True,
        object_types={"MESH"},
        apply_unit_scale=True,
        apply_scale_options="FBX_SCALE_UNITS",
        axis_forward="-Z",
        axis_up="Y",
        bake_space_transform=True,
        mesh_smooth_type="FACE",
        use_mesh_modifiers=True,
        use_tspace=False,
        add_leaf_bones=False,
        bake_anim=False,
        path_mode="STRIP",  # a Unity procura a textura pelo nome do arquivo ao lado do FBX
        embed_textures=False,
    )


def build_probe():
    """Cubo de 1 m na origem + marcador de 0,5 m na frente (-Y) + marcador no topo (+Z)."""
    reset_scene()
    me = bpy.data.meshes.new("probe")
    bm = bmesh.new()
    for center, size in (((0, 0, 0.5), 1.0), ((0, -0.75, 0.5), 0.5), ((0, 0, 1.25), 0.5)):
        geom = bmesh.ops.create_cube(bm, size=size)
        bmesh.ops.translate(bm, vec=center, verts=geom["verts"])
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("game", me)
    bpy.context.scene.collection.objects.link(obj)
    me.uv_layers.new(name="UVMap")
    return obj


def main():
    a = get_args()
    if a.get("probe"):
        game = build_probe()
    else:
        raw = bpy.data.objects.get("raw")
        if raw:
            bpy.data.objects.remove(raw)
        game = bpy.data.objects["game"]
    game.name = a["name"]
    game.data.name = a["name"]
    if a.get("texture"):
        mat, _ = image_material(f"{a['name']}_mat", a["texture"], interpolation="Closest")
        set_single_material(game, mat)

    fbx = os.path.join(a["out_dir"], f"{a['name']}.fbx")
    export_fbx(game, fbx)
    mn, mx = world_bbox(game)
    write_result(a, {
        "fbx": fbx,
        "triangles": tri_count(game),
        "vertices": len(game.data.vertices),
        "uv_layers": [uv.name for uv in game.data.uv_layers],
        "bbox_min": list(mn),
        "bbox_max": list(mx),
    })


main()
