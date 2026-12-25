"""Caminho B: projeta as vistas de referência nas UVs da malha de jogo.

blender --background clean.blend --python project_texture.py -- '{json}'

Para cada vista fornecida (frente, lado, costas), faz três bakes no atlas:
  color  : a imagem de referência projetada ortograficamente (alinhada pelo bbox)
  alpha  : o alpha da referência projetado (fora da silhueta = 0)
  weight : iluminação direta de um sol na direção da câmera sobre material branco,
           ou seja, max(0, N·V) vezes visibilidade (sombra = parte oculta naquela vista)
A combinação dos pesos e o preenchimento do que nenhuma vista viu ficam em pap/stages/texture.py.
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import bpy  # noqa: E402
from _common import get_args, select_only, write_result  # noqa: E402

# direção do objeto para a câmera e vetor "direita" da tela, com Z para cima
VIEWS = {
    "front": ((0, -1, 0), (1, 0, 0)),
    "side": ((1, 0, 0), (0, 1, 0)),   # vista do lado esquerdo do personagem (+X)
    "back": ((0, 1, 0), (-1, 0, 0)),
}


def new_image(name, size, non_color):
    img = bpy.data.images.new(name, size, size, alpha=False, float_buffer=False)
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    return img


def bake_target(nt, img):
    node = nt.nodes.new("ShaderNodeTexImage")
    node.image = img
    nt.nodes.active = node
    node.select = True
    return node


def projection_material(ref_path, right, mapping, emit_alpha, target_img):
    mat = bpy.data.materials.new("proj")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    coord = nt.nodes.new("ShaderNodeTexCoord")
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = right
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    mu = nt.nodes.new("ShaderNodeMath")
    mu.operation = "MULTIPLY_ADD"
    mu.inputs[1].default_value, mu.inputs[2].default_value = mapping["su"], mapping["ou"]
    mv = nt.nodes.new("ShaderNodeMath")
    mv.operation = "MULTIPLY_ADD"
    mv.inputs[1].default_value, mv.inputs[2].default_value = mapping["sv"], mapping["ov"]
    comb = nt.nodes.new("ShaderNodeCombineXYZ")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(ref_path, check_existing=True)
    tex.extension = "CLIP"
    tex.interpolation = "Linear"
    nt.links.new(coord.outputs["Object"], dot.inputs[0])
    nt.links.new(coord.outputs["Object"], sep.inputs[0])
    nt.links.new(dot.outputs["Value"], mu.inputs[0])
    nt.links.new(sep.outputs["Z"], mv.inputs[0])
    nt.links.new(mu.outputs["Value"], comb.inputs["X"])
    nt.links.new(mv.outputs["Value"], comb.inputs["Y"])
    nt.links.new(comb.outputs["Vector"], tex.inputs["Vector"])
    nt.links.new(tex.outputs["Alpha" if emit_alpha else "Color"], emit.inputs["Color"])
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    bake_target(nt, target_img)
    return mat


def white_material(target_img):
    mat = bpy.data.materials.new("white")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Color"].default_value = (1, 1, 1, 1)
    nt.links.new(diff.outputs["BSDF"], out.inputs["Surface"])
    bake_target(nt, target_img)
    return mat


def save(img, path):
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()


def main():
    a = get_args()
    scene = bpy.context.scene
    game = bpy.data.objects["game"]
    raw = bpy.data.objects.get("raw")
    if raw:
        raw.hide_render = True
    select_only(game)
    verts = [game.matrix_world @ v.co for v in game.data.vertices]
    zmin, zmax = min(v.z for v in verts), max(v.z for v in verts)

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 8
    scene.render.bake.use_selected_to_active = False
    scene.render.bake.margin = 4
    if scene.world is None:
        scene.world = bpy.data.worlds.new("w")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Strength"].default_value = 0.0

    size = int(a["bake_size"])
    out_dir = a["out_dir"]
    result = {"views": {}}
    for view in a["views"]:
        name = view["name"]
        to_cam, right = VIEWS[name]
        hs = [v.x * right[0] + v.y * right[1] + v.z * right[2] for v in verts]
        hmin, hmax = min(hs), max(hs)
        S = float(view["image_size"])
        bx1, by1, bx2, by2 = view["bbox"]
        mapping = {
            "su": (bx2 - bx1) / S / (hmax - hmin),
            "ou": bx1 / S - hmin * (bx2 - bx1) / S / (hmax - hmin),
            "sv": (by2 - by1) / S / (zmax - zmin),
            "ov": (1 - by2 / S) - zmin * (by2 - by1) / S / (zmax - zmin),
        }
        files = {}
        for kind, non_color in (("color", False), ("alpha", True)):
            img = new_image(f"{name}_{kind}", size, non_color)
            mat = projection_material(view["image"], right, mapping, kind == "alpha", img)
            game.data.materials.clear()
            game.data.materials.append(mat)
            bpy.ops.object.bake(type="EMIT", margin=4)
            files[kind] = os.path.join(out_dir, f"proj_{name}_{kind}.png")
            save(img, files[kind])

        # peso: sol vindo da câmera (luz viaja em -to_cam), sombra dura
        sun_data = bpy.data.lights.new("sun", "SUN")
        sun_data.energy = 1.0
        sun_data.angle = 0.0
        sun = bpy.data.objects.new("sun", sun_data)
        scene.collection.objects.link(sun)
        d = to_cam
        # o sol ilumina ao longo do seu -Z local; apontamos -Z para -to_cam
        import mathutils

        sun.rotation_euler = mathutils.Vector(d).to_track_quat("Z", "Y").to_euler()
        img = new_image(f"{name}_weight", size, True)
        game.data.materials.clear()
        game.data.materials.append(white_material(img))
        select_only(game)
        bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT"}, margin=4)
        files["weight"] = os.path.join(out_dir, f"proj_{name}_weight.png")
        save(img, files["weight"])
        bpy.data.objects.remove(sun)
        result["views"][name] = {"files": files, "mapping": mapping}

    write_result(a, result)


main()
