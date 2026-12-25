"""Limpeza da malha bruta e criação da malha de jogo.

blender --background --python cleanup.py -- '{json}'

Passos: importa a malha bruta mantendo eixos, orienta (frente para -Y, Z para cima),
escala para a altura pedida, origem no centro da base, remove pedaços soltos,
corrige normais, decima até o orçamento, marca arestas duras por ângulo, refaz as UVs
e transfere a textura original da malha bruta para as novas UVs (bake Cycles
selected-to-active). Salva clean.blend com os dois objetos.
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import bmesh  # noqa: E402
import bpy  # noqa: E402
from _common import (  # noqa: E402
    deg, get_args, image_material, reset_scene, select_only, set_single_material, tri_count, world_bbox, write_result,
)


def import_obj(path):
    before = set(bpy.data.objects)
    bpy.ops.wm.obj_import(filepath=path, forward_axis="Y", up_axis="Z")
    return [o for o in bpy.data.objects if o not in before][0]


def remove_small_islands(obj, min_fraction=0.01):
    """Remove componentes desconectados pequenos (sujeira típica do marching cubes)."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    seen, islands = set(), []
    for f in bm.faces:
        if f.index in seen:
            continue
        stack, comp = [f], []
        seen.add(f.index)
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for e in cur.edges:
                for nf in e.link_faces:
                    if nf.index not in seen:
                        seen.add(nf.index)
                        stack.append(nf)
        islands.append(comp)
    total = len(bm.faces)
    removed = 0
    largest = max(len(c) for c in islands)
    for comp in islands:
        if len(comp) < max(min_fraction * total, 1) and len(comp) != largest:
            bmesh.ops.delete(bm, geom=comp, context="FACES")
            removed += 1
    bm.to_mesh(obj.data)
    bm.free()
    return {"islands": len(islands), "removed": removed}


DIRECTIONS = [(0, -1, 0), (0, 1, 0), (1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)]  # frente, costas, ...
DIR_WEIGHT = [1.15, 1.15, 1.0, 1.0, 0.9, 0.9]  # favorece frente/costas: ilhas grandes e legíveis


HEAD_FRONT = 6  # rótulo extra: frente da cabeça, ganha mais texels


def segment_seams(obj, head_top_fraction=0.0, smooth_iters=12, min_fraction=0.015):
    """Marca costuras separando a malha em poucas regiões por direção dominante.

    Smart UV Project em malha de marching cubes decimada gera centenas de ilhas
    (medido: 400–480 ilhas, 15–20% do atlas). Aqui cada face recebe uma das 6
    direções pela normal, os rótulos são suavizados por votação dos vizinhos e
    regiões pequenas são absorvidas pela vizinha mais comum.
    """
    from collections import Counter

    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    faces = bm.faces
    n = len(faces)
    neigh = [[nf.index for e in f.edges for nf in e.link_faces if nf.index != f.index] for f in faces]
    area = [f.calc_area() for f in faces]

    def best_dir(normal):
        scores = [w * (normal.x * d[0] + normal.y * d[1] + normal.z * d[2]) for d, w in zip(DIRECTIONS, DIR_WEIGHT)]
        return max(range(6), key=lambda i: scores[i])

    label = [best_dir(f.normal) for f in faces]
    for _ in range(smooth_iters):
        new = label[:]
        for i in range(n):
            votes = Counter({label[i]: area[i] * 1.5})
            for j in neigh[i]:
                votes[label[j]] += area[j]
            new[i] = votes.most_common(1)[0][0]
        label = new

    # separa a frente da cabeça (faixa superior da altura) numa ilha própria
    if head_top_fraction > 0:
        zs = [f.calc_center_median().z for f in faces]
        zcut = max(zs) - head_top_fraction * (max(zs) - min(zs))
        for i in range(n):
            if label[i] == 0 and zs[i] >= zcut:
                label[i] = HEAD_FRONT

    def components():
        comp = [-1] * n
        comps = []
        for s in range(n):
            if comp[s] != -1:
                continue
            cid = len(comps)
            stack, members = [s], []
            comp[s] = cid
            while stack:
                c = stack.pop()
                members.append(c)
                for j in neigh[c]:
                    if comp[j] == -1 and label[j] == label[c]:
                        comp[j] = cid
                        stack.append(j)
            comps.append(members)
        return comp, comps

    min_faces = max(int(min_fraction * n), 8)
    for _ in range(20):
        comp, comps = components()
        small = [m for m in comps if len(m) < min_faces]
        if not small:
            break
        for members in small:
            mset = set(members)
            border = Counter(label[j] for i in members for j in neigh[i] if j not in mset)
            if border:
                lab = border.most_common(1)[0][0]
                for i in members:
                    label[i] = lab
    comp, comps = components()

    for e in bm.edges:
        lf = e.link_faces
        e.seam = len(lf) != 2 or comp[lf[0].index] != comp[lf[1].index]
    bm.to_mesh(obj.data)
    bm.free()
    head_faces = [i for i in range(n) if label[i] == HEAD_FRONT]
    info = {"regions": len(comps), "region_sizes": sorted((len(m) for m in comps), reverse=True),
            "head_front_faces": len(head_faces)}
    return info, head_faces


def scale_uv_faces(obj, face_ids, factor):
    """Escala as UVs das faces dadas em torno do centro delas (antes do pack)."""
    if not face_ids or factor == 1.0:
        return
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    uv = bm.loops.layers.uv.active
    loops = [l for i in face_ids for l in bm.faces[i].loops]
    cu = sum(l[uv].uv.x for l in loops) / len(loops)
    cv = sum(l[uv].uv.y for l in loops) / len(loops)
    for l in loops:
        l[uv].uv.x = cu + (l[uv].uv.x - cu) * factor
        l[uv].uv.y = cv + (l[uv].uv.y - cv) * factor
    bm.to_mesh(obj.data)
    bm.free()


def main():
    a = get_args()
    reset_scene()
    scene = bpy.context.scene

    raw = import_obj(a["raw_obj"])
    raw.name = "raw"
    raw_mat, _ = image_material("raw_mat", a["raw_texture"], interpolation="Linear")
    set_single_material(raw, raw_mat)
    raw_faces = tri_count(raw)

    # orientação: o TripoSR entrega Z para cima com a frente para +X; giramos para a frente ficar em -Y
    raw.rotation_euler = (0.0, 0.0, deg(-90))
    select_only(raw)
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)

    # escala para a altura pedida e origem no centro da base
    mn, mx = world_bbox(raw)
    height = mx[2] - mn[2]
    s = a["height_m"] / height if a.get("height_m") else 1.0
    raw.scale = (s, s, s)
    raw.location = (-(mn[0] + mx[0]) / 2 * s, -(mn[1] + mx[1]) / 2 * s, -mn[2] * s)
    bpy.ops.object.transform_apply(location=True, rotation=False, scale=True)

    # malha de jogo
    game = raw.copy()
    game.data = raw.data.copy()
    game.name = "game"
    scene.collection.objects.link(game)
    select_only(game)

    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.remove_doubles(threshold=a["merge_distance"])
    bpy.ops.object.mode_set(mode="OBJECT")
    islands = remove_small_islands(game)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.delete_loose()
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")

    # decimação até o orçamento de triângulos
    cur = tri_count(game)
    target = int(a["target_polygons"])
    if cur > target:
        mod = game.modifiers.new("decimate", "DECIMATE")
        mod.decimate_type = "COLLAPSE"
        mod.ratio = target / cur
        mod.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.quads_convert_to_tris()
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")

    # sombreamento: suave com arestas duras acima do ângulo
    bpy.ops.object.shade_smooth_by_angle(angle=deg(a["auto_smooth_angle"]))

    # UVs novas
    me = game.data
    while me.uv_layers:
        me.uv_layers.remove(me.uv_layers[0])
    me.uv_layers.new(name="UVMap")
    head_scale = float(a.get("head_texel_scale", 1.0))
    uv_info, head_faces = segment_seams(game, a.get("head_top_fraction", 0.0) if head_scale != 1.0 else 0.0)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.unwrap(method="CONFORMAL", margin=a["uv_island_margin"])
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.average_islands_scale()
    bpy.ops.object.mode_set(mode="OBJECT")
    # mais texels na frente da cabeça (razão linear; a área cresce com o quadrado)
    scale_uv_faces(game, head_faces, head_scale)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.pack_islands(margin=a["uv_island_margin"], rotate=True)
    bpy.ops.object.mode_set(mode="OBJECT")

    # bake: textura da malha bruta -> UVs da malha de jogo
    size = int(a["bake_size"])
    img = bpy.data.images.new("bake_a", size, size, alpha=False)
    game_mat, _ = image_material("game_mat", None, interpolation="Closest", new_image=img)
    set_single_material(game, game_mat)

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 4
    bake = scene.render.bake
    bake.use_selected_to_active = True
    hgt = a["height_m"] or height
    bake.cage_extrusion = 0.02 * hgt
    bake.max_ray_distance = 0.06 * hgt
    bake.use_pass_direct = False
    bake.use_pass_indirect = False
    bake.use_pass_color = True
    bake.margin = 4
    raw.hide_render = False
    select_only(raw, game)  # raw selecionado, game ativo
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"}, use_clear=True, margin=4)
    out_dir = a["out_dir"]
    bake_path = os.path.join(out_dir, "bake_a.png")
    img.filepath_raw = bake_path
    img.file_format = "PNG"
    img.save()

    # exporta a malha de jogo (OBJ com UV) para inspeção e testes
    select_only(game)
    obj_path = os.path.join(out_dir, "game.obj")
    bpy.ops.wm.obj_export(filepath=obj_path, export_selected_objects=True, export_materials=False,
                          forward_axis="Y", up_axis="Z", export_normals=True, export_uv=True)
    mn, mx = world_bbox(game)
    blend_path = os.path.join(out_dir, "clean.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)

    write_result(a, {
        "raw_triangles": raw_faces,
        "game_triangles": tri_count(game),
        "game_vertices": len(game.data.vertices),
        "islands": islands,
        "uv_regions": uv_info,
        "scale_applied": s,
        "bbox_min": mn,
        "bbox_max": mx,
        "outputs": {"blend": blend_path, "obj": obj_path, "bake_a": bake_path},
    })


main()
