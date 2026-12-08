import bpy, bmesh, math, mathutils, random, sys
from pathlib import Path

Vector = mathutils.Vector

BASE_DIR = Path(__file__).resolve().parent
BLEND_PATH = BASE_DIR / 'chocolate.blend'
RENDER_DIR = BASE_DIR / 'render'

ALLOWED_BSDF = {
    'Base Color', 'Metallic', 'Roughness', 'IOR',
    'Transmission Weight', 'Emission Color', 'Emission Strength',
}


def set_bsdf(bsdf, sock, value):
    if sock in ALLOWED_BSDF and sock in bsdf.inputs:
        bsdf.inputs[sock].default_value = value


def new_material(name):
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None and hasattr(mat, 'use_nodes'):
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    out.location = (600, 0)
    bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled')
    bsdf.location = (280, 0)
    nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    return mat, nt, bsdf, out


def add_color_mix(nt, fac_sock, col_a, col_b, blend='MIX'):
    mix = nt.nodes.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    mix.blend_type = blend
    if fac_sock is not None:
        nt.links.new(fac_sock, mix.inputs['Factor'])
    sock_a = next(s for s in mix.inputs if s.name == 'A' and s.type == 'RGBA')
    sock_b = next(s for s in mix.inputs if s.name == 'B' and s.type == 'RGBA')
    res = next(s for s in mix.outputs if s.name == 'Result' and s.type == 'RGBA')
    sock_a.default_value = col_a
    sock_b.default_value = col_b
    return mix, res


def add_map_range(nt, val_sock, fmin, fmax, tmin, tmax):
    mr = nt.nodes.new('ShaderNodeMapRange')
    mr.clamp = True
    mr.inputs['From Min'].default_value = fmin
    mr.inputs['From Max'].default_value = fmax
    mr.inputs['To Min'].default_value = tmin
    mr.inputs['To Max'].default_value = tmax
    nt.links.new(val_sock, mr.inputs['Value'])
    return mr.outputs['Result']


def add_bump(nt, height_sock, strength, distance, bsdf):
    if 'Normal' not in bsdf.inputs:
        return
    bump = nt.nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = strength
    bump.inputs['Distance'].default_value = distance
    nt.links.new(height_sock, bump.inputs['Height'])
    nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])


def shade_smooth(mesh):
    n = len(mesh.polygons)
    if n:
        mesh.polygons.foreach_set('use_smooth', [True] * n)
    mesh.update()


def link_obj(col, name, data, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0)):
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    obj.rotation_euler = rotation
    col.objects.link(obj)
    return obj


def aim_at(obj, target):
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()


def build_materials():
    mats = {}

    # 1. Dark beveled artisan chocolate (rich glossy cocoa butter finish)
    mat, nt, bsdf, _ = new_material('DarkChocolate')
    tc = nt.nodes.new('ShaderNodeTexCoord')
    noise = nt.nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value = 16.0
    noise.inputs['Detail'].default_value = 6.0
    noise.inputs['Roughness'].default_value = 0.55
    nt.links.new(tc.outputs['Object'], noise.inputs['Vector'])

    fine = nt.nodes.new('ShaderNodeTexNoise')
    fine.inputs['Scale'].default_value = 95.0
    fine.inputs['Detail'].default_value = 5.0
    fine.inputs['Roughness'].default_value = 0.62
    nt.links.new(tc.outputs['Object'], fine.inputs['Vector'])

    lw = nt.nodes.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.25
    _, col_out = add_color_mix(
        nt, lw.outputs['Facing'],
        (0.032, 0.010, 0.004, 1.0), (0.068, 0.023, 0.008, 1.0),
    )
    if 'Base Color' in bsdf.inputs:
        nt.links.new(col_out, bsdf.inputs['Base Color'])
    set_bsdf(bsdf, 'Metallic', 0.0)
    set_bsdf(bsdf, 'IOR', 1.56)
    if 'Roughness' in bsdf.inputs:
        r_out = add_map_range(nt, noise.outputs['Fac'], 0.28, 0.72, 0.11, 0.21)
        nt.links.new(r_out, bsdf.inputs['Roughness'])
    add_bump(nt, fine.outputs['Fac'], 0.035, 0.004, bsdf)
    mats['dark_choc'] = mat

    # 2. Silky melted chocolate (animated longitudinal flow sheen)
    mat, nt, bsdf, _ = new_material('MeltedChocolate')
    tc = nt.nodes.new('ShaderNodeTexCoord')
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (14.0, 2.8, 2.8)
    mp.inputs['Location'].default_value = (0.0, 0.0, 0.0)
    mp.inputs['Location'].keyframe_insert(data_path='default_value', frame=1)
    mp.inputs['Location'].default_value = (-5.2, 0.0, 0.0)
    mp.inputs['Location'].keyframe_insert(data_path='default_value', frame=240)
    nt.links.new(tc.outputs['UV'], mp.inputs['Vector'])

    flow = nt.nodes.new('ShaderNodeTexNoise')
    flow.inputs['Scale'].default_value = 3.2
    flow.inputs['Detail'].default_value = 4.0
    flow.inputs['Distortion'].default_value = 0.9
    nt.links.new(mp.outputs['Vector'], flow.inputs['Vector'])

    lw = nt.nodes.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.32
    _, col_out = add_color_mix(
        nt, lw.outputs['Facing'],
        (0.048, 0.015, 0.005, 1.0), (0.125, 0.044, 0.014, 1.0),
    )
    if 'Base Color' in bsdf.inputs:
        nt.links.new(col_out, bsdf.inputs['Base Color'])
    set_bsdf(bsdf, 'Metallic', 0.0)
    set_bsdf(bsdf, 'IOR', 1.59)
    if 'Roughness' in bsdf.inputs:
        r_out = add_map_range(nt, flow.outputs['Fac'], 0.25, 0.75, 0.038, 0.078)
        nt.links.new(r_out, bsdf.inputs['Roughness'])
    add_bump(nt, flow.outputs['Fac'], 0.045, 0.006, bsdf)
    mats['melted_choc'] = mat

    # 3. Luminous golden glossy caramel (refractive amber + volume absorption + animated ripples)
    mat, nt, bsdf, out = new_material('GoldenCaramel')
    tc = nt.nodes.new('ShaderNodeTexCoord')
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (12.0, 2.5, 2.5)
    mp.inputs['Location'].default_value = (0.0, 0.0, 0.0)
    mp.inputs['Location'].keyframe_insert(data_path='default_value', frame=1)
    mp.inputs['Location'].default_value = (-5.8, 0.0, 0.0)
    mp.inputs['Location'].keyframe_insert(data_path='default_value', frame=240)
    nt.links.new(tc.outputs['UV'], mp.inputs['Vector'])

    flow = nt.nodes.new('ShaderNodeTexNoise')
    flow.inputs['Scale'].default_value = 2.8
    flow.inputs['Detail'].default_value = 3.5
    flow.inputs['Distortion'].default_value = 0.85
    nt.links.new(mp.outputs['Vector'], flow.inputs['Vector'])

    lw = nt.nodes.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.36
    _, col_out = add_color_mix(
        nt, lw.outputs['Facing'],
        (0.98, 0.56, 0.08, 1.0), (0.58, 0.18, 0.014, 1.0),
    )
    if 'Base Color' in bsdf.inputs:
        nt.links.new(col_out, bsdf.inputs['Base Color'])
    set_bsdf(bsdf, 'Metallic', 0.0)
    set_bsdf(bsdf, 'IOR', 1.50)
    set_bsdf(bsdf, 'Transmission Weight', 0.74)
    set_bsdf(bsdf, 'Emission Color', (1.0, 0.48, 0.045, 1.0))
    set_bsdf(bsdf, 'Emission Strength', 0.22)
    if 'Roughness' in bsdf.inputs:
        r_out = add_map_range(nt, flow.outputs['Fac'], 0.25, 0.75, 0.025, 0.055)
        nt.links.new(r_out, bsdf.inputs['Roughness'])
    add_bump(nt, flow.outputs['Fac'], 0.032, 0.005, bsdf)

    vol = nt.nodes.new('ShaderNodeVolumeAbsorption')
    vol.inputs['Color'].default_value = (0.88, 0.36, 0.03, 1.0)
    vol.inputs['Density'].default_value = 11.0
    nt.links.new(vol.outputs['Volume'], out.inputs['Volume'])
    mats['caramel'] = mat

    # 4. Velvety cocoa-dusted truffle (matte micro-granular finish)
    mat, nt, bsdf, _ = new_material('CocoaDusted')
    tc = nt.nodes.new('ShaderNodeTexCoord')
    vor = nt.nodes.new('ShaderNodeTexVoronoi')
    vor.feature = 'F1'
    vor.inputs['Scale'].default_value = 150.0
    nt.links.new(tc.outputs['Object'], vor.inputs['Vector'])

    clump = nt.nodes.new('ShaderNodeTexNoise')
    clump.inputs['Scale'].default_value = 28.0
    clump.inputs['Detail'].default_value = 8.0
    clump.inputs['Roughness'].default_value = 0.72
    nt.links.new(tc.outputs['Object'], clump.inputs['Vector'])

    m_add = nt.nodes.new('ShaderNodeMath')
    m_add.operation = 'MULTIPLY_ADD'
    m_add.inputs[1].default_value = 0.45
    nt.links.new(vor.outputs['Distance'], m_add.inputs[0])
    nt.links.new(clump.outputs['Fac'], m_add.inputs[2])

    lw = nt.nodes.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.42
    _, col_out = add_color_mix(
        nt, lw.outputs['Facing'],
        (0.042, 0.015, 0.006, 1.0), (0.115, 0.044, 0.018, 1.0),
    )
    if 'Base Color' in bsdf.inputs:
        nt.links.new(col_out, bsdf.inputs['Base Color'])
    set_bsdf(bsdf, 'Metallic', 0.0)
    set_bsdf(bsdf, 'IOR', 1.44)
    if 'Roughness' in bsdf.inputs:
        r_out = add_map_range(nt, clump.outputs['Fac'], 0.2, 0.8, 0.78, 0.94)
        nt.links.new(r_out, bsdf.inputs['Roughness'])
    add_bump(nt, m_add.outputs['Value'], 0.42, 0.012, bsdf)
    mats['cocoa_truffle'] = mat

    # 5. Glossy ganache truffle shell
    mat, nt, bsdf, _ = new_material('GlossyGanache')
    tc = nt.nodes.new('ShaderNodeTexCoord')
    n_s = nt.nodes.new('ShaderNodeTexNoise')
    n_s.inputs['Scale'].default_value = 22.0
    n_s.inputs['Detail'].default_value = 5.0
    nt.links.new(tc.outputs['Object'], n_s.inputs['Vector'])
    set_bsdf(bsdf, 'Base Color', (0.042, 0.014, 0.005, 1.0))
    set_bsdf(bsdf, 'Metallic', 0.0)
    set_bsdf(bsdf, 'IOR', 1.57)
    if 'Roughness' in bsdf.inputs:
        r_out = add_map_range(nt, n_s.outputs['Fac'], 0.25, 0.75, 0.075, 0.145)
        nt.links.new(r_out, bsdf.inputs['Roughness'])
    add_bump(nt, n_s.outputs['Fac'], 0.03, 0.004, bsdf)
    mats['glossy_truffle'] = mat

    # 6. Edible 24k gold leaf accent
    mat, nt, bsdf, _ = new_material('GoldLeaf')
    tc = nt.nodes.new('ShaderNodeTexCoord')
    crinkle = nt.nodes.new('ShaderNodeTexNoise')
    crinkle.inputs['Scale'].default_value = 65.0
    crinkle.inputs['Detail'].default_value = 7.0
    crinkle.inputs['Roughness'].default_value = 0.65
    nt.links.new(tc.outputs['Object'], crinkle.inputs['Vector'])
    set_bsdf(bsdf, 'Base Color', (1.0, 0.77, 0.26, 1.0))
    set_bsdf(bsdf, 'Metallic', 1.0)
    set_bsdf(bsdf, 'IOR', 1.50)
    if 'Roughness' in bsdf.inputs:
        r_out = add_map_range(nt, crinkle.outputs['Fac'], 0.25, 0.75, 0.12, 0.28)
        nt.links.new(r_out, bsdf.inputs['Roughness'])
    add_bump(nt, crinkle.outputs['Fac'], 0.22, 0.006, bsdf)
    mats['gold_leaf'] = mat

    # 7. Dark artisan slate tiles (per-tile tone variation + cleaved stone relief)
    mat, nt, bsdf, _ = new_material('DarkSlate')
    tc = nt.nodes.new('ShaderNodeTexCoord')
    oi = nt.nodes.new('ShaderNodeObjectInfo')
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (1.6, 3.8, 1.6)
    nt.links.new(tc.outputs['Object'], mp.inputs['Vector'])

    cleft = nt.nodes.new('ShaderNodeTexNoise')
    cleft.noise_type = 'MULTIFRACTAL'
    cleft.inputs['Scale'].default_value = 4.2
    cleft.inputs['Detail'].default_value = 9.0
    cleft.inputs['Roughness'].default_value = 0.62
    cleft.inputs['Distortion'].default_value = 0.45
    nt.links.new(mp.outputs['Vector'], cleft.inputs['Vector'])

    grain = nt.nodes.new('ShaderNodeTexNoise')
    grain.inputs['Scale'].default_value = 34.0
    grain.inputs['Detail'].default_value = 7.0
    grain.inputs['Roughness'].default_value = 0.68
    nt.links.new(tc.outputs['Object'], grain.inputs['Vector'])

    h_mix = nt.nodes.new('ShaderNodeMath')
    h_mix.operation = 'MULTIPLY_ADD'
    h_mix.inputs[1].default_value = 0.72
    nt.links.new(cleft.outputs['Fac'], h_mix.inputs[0])
    nt.links.new(grain.outputs['Fac'], h_mix.inputs[2])

    _, base_tile = add_color_mix(
        nt, oi.outputs['Random'],
        (0.016, 0.015, 0.016, 1.0), (0.036, 0.033, 0.031, 1.0),
    )
    _, col_final = add_color_mix(
        nt, cleft.outputs['Fac'],
        (0.013, 0.012, 0.013, 1.0), (0.044, 0.039, 0.035, 1.0),
        blend='OVERLAY',
    )
    nt.links.new(base_tile, next(s for s in col_final.node.inputs if s.name == 'A' and s.type == 'RGBA'))
    if 'Base Color' in bsdf.inputs:
        nt.links.new(col_final, bsdf.inputs['Base Color'])
    set_bsdf(bsdf, 'Metallic', 0.0)
    set_bsdf(bsdf, 'IOR', 1.54)
    if 'Roughness' in bsdf.inputs:
        r_out = add_map_range(nt, cleft.outputs['Fac'], 0.22, 0.78, 0.22, 0.44)
        nt.links.new(r_out, bsdf.inputs['Roughness'])
    add_bump(nt, h_mix.outputs['Value'], 0.20, 0.014, bsdf)
    mats['slate'] = mat

    # 8. Matte dark grout / studio cyclorama
    mat, nt, bsdf, _ = new_material('StudioGrout')
    set_bsdf(bsdf, 'Base Color', (0.009, 0.008, 0.008, 1.0))
    set_bsdf(bsdf, 'Roughness', 0.88)
    mats['grout'] = mat

    mat, nt, bsdf, _ = new_material('StudioBackdrop')
    set_bsdf(bsdf, 'Base Color', (0.024, 0.012, 0.006, 1.0))
    set_bsdf(bsdf, 'Roughness', 0.82)
    mats['backdrop'] = mat

    # 9. Floating cocoa-gold dust motes (champagne bokeh gold + warm cocoa bronze)
    mat, nt, bsdf, _ = new_material('GoldDustMote')
    set_bsdf(bsdf, 'Base Color', (1.0, 0.80, 0.34, 1.0))
    set_bsdf(bsdf, 'Metallic', 0.95)
    set_bsdf(bsdf, 'Roughness', 0.16)
    set_bsdf(bsdf, 'Emission Color', (1.0, 0.72, 0.24, 1.0))
    set_bsdf(bsdf, 'Emission Strength', 1.45)
    mats['gold_dust'] = mat

    mat, nt, bsdf, _ = new_material('CocoaDustMote')
    set_bsdf(bsdf, 'Base Color', (0.36, 0.17, 0.06, 1.0))
    set_bsdf(bsdf, 'Metallic', 0.25)
    set_bsdf(bsdf, 'Roughness', 0.62)
    set_bsdf(bsdf, 'Emission Color', (0.65, 0.30, 0.09, 1.0))
    set_bsdf(bsdf, 'Emission Strength', 0.18)
    mats['cocoa_dust'] = mat

    return mats


def create_slate_floor_and_backdrop(col, mats, rng):
    tile_w, tile_d, tile_h, gap = 1.56, 1.06, 0.12, 0.032
    step_x, step_y = tile_w + gap, tile_d + gap

    # Shared beveled slate tile mesh base, per-object random seed drives shader variety
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(tile_w, tile_d, tile_h), verts=bm.verts)
    bmesh.ops.translate(bm, vec=(0.0, 0.0, -tile_h * 0.5), verts=bm.verts)
    bmesh.ops.bevel(
        bm, geom=list(bm.edges), offset=0.018, offset_type='OFFSET',
        segments=3, profile=0.55, affect='EDGES', clamp_overlap=True,
    )
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    tile_mesh = bpy.data.meshes.new('SlateTileMesh')
    bm.to_mesh(tile_mesh)
    bm.free()
    shade_smooth(tile_mesh)
    tile_mesh.materials.append(mats['slate'])

    for row in range(-6, 7):
        stagger = (step_x * 0.5) if (row % 2) else 0.0
        for c in range(-6, 7):
            x = c * step_x + stagger
            y = row * step_y
            in_hero = (abs(x) < 2.8 and abs(y) < 2.4)
            z = rng.uniform(-0.0025, 0.0) if in_hero else rng.uniform(-0.008, 0.006)
            yaw = math.pi if rng.random() < 0.5 else 0.0
            tilt_x = 0.0 if in_hero else rng.uniform(-0.004, 0.004)
            tilt_y = 0.0 if in_hero else rng.uniform(-0.004, 0.004)
            obj = link_obj(col, f'Slate_{row}_{c}', tile_mesh, (x, y, z), (tilt_x, tilt_y, yaw))
            wn = obj.modifiers.new('WN', 'WEIGHTED_NORMAL')
            wn.weight = 80

    # Grout base slab
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=2, y_segments=2, size=18.0)
    grout_mesh = bpy.data.meshes.new('GroutPlane')
    bm.to_mesh(grout_mesh)
    bm.free()
    grout_mesh.materials.append(mats['grout'])
    link_obj(col, 'Slate_Grout', grout_mesh, (0.0, 0.0, -0.032))

    # Curved dark studio cyclorama behind the stage
    bm = bmesh.new()
    segs_a, segs_z, radius = 40, 12, 10.6
    rings = []
    for iz in range(segs_z + 1):
        fz = iz / segs_z
        z = -0.25 + fz * 9.0
        cove = radius + (1.0 - min(1.0, fz * 3.5)) ** 2 * 0.65
        row_v = []
        for ia in range(segs_a + 1):
            ang = math.radians(-30.0 + 240.0 * ia / segs_a)
            row_v.append(bm.verts.new((cove * math.cos(ang), cove * math.sin(ang), z)))
        rings.append(row_v)
    for iz in range(segs_z):
        for ia in range(segs_a):
            bm.faces.new((
                rings[iz][ia], rings[iz][ia + 1],
                rings[iz + 1][ia + 1], rings[iz + 1][ia],
            ))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bg_mesh = bpy.data.meshes.new('BackdropMesh')
    bm.to_mesh(bg_mesh)
    bm.free()
    shade_smooth(bg_mesh)
    bg_mesh.materials.append(mats['backdrop'])
    link_obj(col, 'Studio_Backdrop', bg_mesh)


def make_chocolate_square_mesh(name, size=0.94, height=0.228, mat=None):
    scale = size / 0.94
    hs = height / 0.228
    # Molded luxury square profile: (half_width, z)
    profile = [
        (0.470 * scale, 0.000 * hs),
        (0.436 * scale, 0.164 * hs),
        (0.404 * scale, 0.228 * hs),
        (0.324 * scale, 0.228 * hs),
        (0.288 * scale, 0.191 * hs),
        (0.204 * scale, 0.191 * hs),
        (0.172 * scale, 0.224 * hs),
    ]
    bm = bmesh.new()
    rings = []
    quads = [(1, 1, 0.0), (-1, 1, math.pi * 0.5), (-1, -1, math.pi), (1, -1, math.pi * 1.5)]
    pts_per_corner = 4

    for hw, z in profile:
        rc = min(0.056 * scale, hw * 0.28)
        ring = []
        for sx, sy, a0 in quads:
            for j in range(pts_per_corner):
                a = a0 + (math.pi * 0.5) * (j / (pts_per_corner - 1))
                x = sx * (hw - rc) + rc * math.cos(a)
                y = sy * (hw - rc) + rc * math.sin(a)
                ring.append(bm.verts.new((x, y, z)))
        rings.append(ring)

    n = len(rings[0])
    ring_edges = []
    for r_idx in range(len(rings) - 1):
        r0, r1 = rings[r_idx], rings[r_idx + 1]
        for i in range(n):
            ni = (i + 1) % n
            bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])

    bm.edges.ensure_lookup_table()
    ring_sets = [set(r) for r in rings]
    for e in bm.edges:
        v0, v1 = e.verts
        if any((v0 in rs and v1 in rs) for rs in ring_sets):
            ring_edges.append(e)

    bmesh.ops.bevel(
        bm, geom=ring_edges, offset=0.012 * scale, offset_type='OFFSET',
        segments=3, profile=0.55, affect='EDGES', clamp_overlap=True,
    )
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    shade_smooth(mesh)
    if mat is not None:
        mesh.materials.append(mat)
    return mesh


def create_gold_flake(col, name, mat, loc, rot, scale=1.0, seed=1, parent=None):
    rng = random.Random(seed)
    bm = bmesh.new()
    nx, ny = 6, 4
    w, h = 0.14 * scale, 0.085 * scale
    grid = []
    for iy in range(ny + 1):
        row = []
        v = iy / ny - 0.5
        for ix in range(nx + 1):
            u = ix / nx - 0.5
            jx = rng.uniform(-0.012, 0.012) * scale
            jy = rng.uniform(-0.010, 0.010) * scale
            curl = (0.016 * math.sin(u * 8.0 + v * 4.0) + 0.012 * (u * u + v * v)) * scale
            row.append(bm.verts.new((u * w + jx, v * h + jy, curl + rng.uniform(-0.004, 0.004) * scale)))
        grid.append(row)
    for iy in range(ny):
        for ix in range(nx):
            bm.faces.new((grid[iy][ix], grid[iy][ix + 1], grid[iy + 1][ix + 1], grid[iy + 1][ix]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name + 'Mesh')
    bm.to_mesh(mesh)
    bm.free()
    shade_smooth(mesh)
    mesh.materials.append(mat)
    obj = link_obj(col, name, mesh, loc, rot)
    sol = obj.modifiers.new('Solidify', 'SOLIDIFY')
    sol.thickness = 0.0035
    sol.offset = 1.0
    if parent is not None:
        obj.parent = parent
    return obj


def create_puddle(col, name, mat, loc, r_base, height, seed=1, grow_frames=None):
    rng = random.Random(seed)
    p1, p2, p3 = rng.uniform(0, 6.28), rng.uniform(0, 6.28), rng.uniform(0, 6.28)
    bm = bmesh.new()
    segs_a, segs_r = 44, 7
    center = bm.verts.new((0.0, 0.0, height))
    rings = []
    for ir in range(1, segs_r + 1):
        u = ir / segs_r
        z = height * (max(0.0, 1.0 - (u ** 4.4)) ** 0.52)
        if ir == segs_r:
            z = 0.0
        ring = []
        for ia in range(segs_a):
            a = 2.0 * math.pi * ia / segs_a
            lobe = 1.0 + 0.16 * math.sin(3 * a + p1) + 0.09 * math.cos(5 * a + p2) + 0.04 * math.sin(7 * a + p3)
            rad = r_base * u * lobe
            ripple = 0.003 * math.sin(u * 10.0 + 2 * a) * (1.0 - u)
            ring.append(bm.verts.new((rad * math.cos(a), rad * math.sin(a), z + ripple)))
        rings.append(ring)
    for ia in range(segs_a):
        ni = (ia + 1) % segs_a
        bm.faces.new((center, rings[0][ia], rings[0][ni]))
    for ir in range(len(rings) - 1):
        r0, r1 = rings[ir], rings[ir + 1]
        for ia in range(segs_a):
            ni = (ia + 1) % segs_a
            bm.faces.new((r0[ia], r1[ia], r1[ni], r0[ni]))
    bm.faces.new(list(reversed(rings[-1])))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new(name + 'Mesh')
    bm.to_mesh(mesh)
    bm.free()
    shade_smooth(mesh)
    mesh.materials.append(mat)
    obj = link_obj(col, name, mesh, loc)

    if grow_frames is not None:
        f0, f1, s0, s1 = grow_frames
        obj.scale = (s0, s0, 0.82)
        obj.keyframe_insert(data_path='scale', frame=1)
        obj.keyframe_insert(data_path='scale', frame=f0)
        obj.scale = (s1, s1, 1.04)
        obj.keyframe_insert(data_path='scale', frame=f1)
        obj.scale = (s1 * 1.03, s1 * 1.03, 1.05)
        obj.keyframe_insert(data_path='scale', frame=240)
    return obj


def create_crown_glaze(col, parent_sq, caramel_mat):
    # Thick glossy caramel blanket + 2 plump edge drips atop the hero square
    glaze = create_puddle(
        col, 'Hero_Caramel_Crown', caramel_mat,
        loc=(0.02, -0.02, 0.220), r_base=0.31, height=0.052, seed=19,
    )
    glaze.parent = parent_sq

    drip_specs = [
        ('Crown_Drip_Front', [
            (0.18, -0.18, 0.246, 0.90),
            (0.28, -0.34, 0.238, 1.00),
            (0.35, -0.425, 0.205, 0.85),
            (0.39, -0.455, 0.130, 0.78),
            (0.415, -0.468, 0.058, 1.38),
        ]),
        ('Crown_Drip_Side', [
            (-0.16, -0.16, 0.245, 0.85),
            (-0.34, -0.22, 0.236, 0.95),
            (-0.425, -0.24, 0.198, 0.82),
            (-0.455, -0.25, 0.115, 1.28),
        ]),
    ]
    for name, pts in drip_specs:
        cd = bpy.data.curves.new(name + 'Curve', 'CURVE')
        cd.dimensions = '3D'
        cd.resolution_u = 12
        cd.bevel_depth = 0.032
        cd.bevel_resolution = 5
        cd.use_fill_caps = True
        sp = cd.splines.new('NURBS')
        sp.points.add(len(pts) - 1)
        for i, (x, y, z, rad) in enumerate(pts):
            sp.points[i].co = (x, y, z, 1.0)
            sp.points[i].radius = rad
        sp.use_endpoint_u = True
        sp.order_u = min(4, len(pts))
        sp.use_smooth = True
        cd.materials.append(caramel_mat)
        obj = link_obj(col, name, cd)
        obj.parent = parent_sq


def create_truffle(col, name, loc, radius, shell_mat, drizzle_mat=None, gold_mat=None, seed=1):
    rng = random.Random(seed)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=4, radius=radius)
    rx = radius * rng.uniform(0.98, 1.04)
    ry = radius * rng.uniform(0.97, 1.03)
    rz = radius * 0.90
    p1, p2 = rng.uniform(0, 6.28), rng.uniform(0, 6.28)
    for v in bm.verts:
        nx, ny, nz = v.co.x / radius, v.co.y / radius, v.co.z / radius
        organic = 1.0 + 0.028 * math.sin(nx * 4.5 + p1) * math.cos(ny * 4.2 + p2) + 0.016 * math.sin(nz * 5.0)
        vx = nx * rx * organic
        vy = ny * ry * organic
        vz = (nz * rz * organic) + rz * 0.91
        if vz < 0.0:
            vz *= 0.08
        v.co = Vector((vx, vy, max(0.0, vz)))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name + 'Mesh')
    bm.to_mesh(mesh)
    bm.free()
    shade_smooth(mesh)
    mesh.materials.append(shell_mat)
    yaw = rng.uniform(0.0, math.tau)
    obj = link_obj(col, name, mesh, loc, (0.0, 0.0, yaw))

    if drizzle_mat is not None:
        cd = bpy.data.curves.new(name + 'Drizzle', 'CURVE')
        cd.dimensions = '3D'
        cd.resolution_u = 6
        cd.bevel_depth = 0.0125 * (radius / 0.29)
        cd.bevel_resolution = 4
        cd.use_fill_caps = True
        sp = cd.splines.new('NURBS')
        n_pts = 48
        sp.points.add(n_pts - 1)
        zc = rz * 0.91
        for i in range(n_pts):
            t = i / (n_pts - 1)
            u = -0.76 + 1.52 * t
            env = math.sqrt(max(0.02, 1.0 - u * u))
            lx = 0.86 * env * math.sin(t * 5.5 * math.pi)
            ly = u
            lz = math.sqrt(max(0.02, 1.0 - min(0.97, lx * lx + ly * ly)))
            pad = 1.032
            sp.points[i].co = (lx * rx * pad, ly * ry * pad, zc + lz * rz * pad, 1.0)
            sp.points[i].radius = 0.18 + 0.82 * (math.sin(math.pi * t) ** 0.35)
        sp.use_endpoint_u = True
        sp.order_u = 4
        sp.use_smooth = True
        cd.materials.append(drizzle_mat)
        d_obj = link_obj(col, name + '_Drizzle', cd)
        d_obj.parent = obj

    if gold_mat is not None:
        create_gold_flake(
            col, name + '_Gold', gold_mat,
            loc=(0.03 * radius, -0.02 * radius, rz * 1.91),
            rot=(0.12, -0.08, rng.uniform(0, 6.28)),
            scale=0.68, seed=seed + 77, parent=obj,
        )
    return obj


def make_ribbon_profile(helper_col, name, width, thick):
    cd = bpy.data.curves.new(name, 'CURVE')
    cd.dimensions = '2D'
    cd.resolution_u = 4
    sp = cd.splines.new('NURBS')
    n = 28
    sp.points.add(n - 1)
    for i in range(n):
        ang = math.tau * i / n
        ca, sa = math.cos(ang), math.sin(ang)
        rx = width * 0.5 * math.copysign(abs(ca) ** 0.82, ca)
        bead = 1.0 + 0.18 * (ca * ca)
        ry = thick * 0.5 * sa * bead
        sp.points[i].co = (rx, ry, 0.0, 1.0)
    sp.use_cyclic_u = True
    sp.order_u = 4
    obj = link_obj(helper_col, name, cd)
    obj.hide_viewport = True
    obj.hide_render = True
    return obj


def make_ribbon_taper(helper_col, name):
    cd = bpy.data.curves.new(name, 'CURVE')
    cd.dimensions = '3D'
    cd.resolution_u = 4
    sp = cd.splines.new('NURBS')
    n = 25
    sp.points.add(n - 1)
    for i in range(n):
        t = i / (n - 1)
        if t < 0.14:
            u = t / 0.14
            y = 0.05 + 0.95 * (u * u * (3.0 - 2.0 * u))
        elif t > 0.91:
            u = (1.0 - t) / 0.09
            y = 0.04 + 1.06 * (u * u * (3.0 - 2.0 * u))
        else:
            nose_bead = 0.10 * math.exp(-((t - 0.88) / 0.06) ** 2)
            y = 1.0 + nose_bead
        sp.points[i].co = (t, y, 0.0, 1.0)
    sp.use_endpoint_u = True
    sp.order_u = 4
    obj = link_obj(helper_col, name, cd)
    obj.hide_viewport = True
    obj.hide_render = True
    return obj


def create_swirling_ribbon(
    col, name, mat, profile_obj, taper_obj, parent,
    theta0, sweep, z_top, z_end, r_top, r_mid, r_end,
    tilt_phase, wave_amp, start_keys, end_keys, n_pts=56,
):
    cd = bpy.data.curves.new(name + 'Curve', 'CURVE')
    cd.dimensions = '3D'
    cd.resolution_u = 8
    cd.bevel_mode = 'OBJECT'
    cd.bevel_object = profile_obj
    cd.taper_object = taper_obj
    cd.taper_radius_mode = 'MULTIPLY'
    cd.use_map_taper = True
    cd.use_fill_caps = True
    cd.twist_mode = 'MINIMUM'
    cd.twist_smooth = 4.0
    cd.bevel_factor_mapping_start = 'SPLINE'
    cd.bevel_factor_mapping_end = 'SPLINE'
    cd.materials.append(mat)

    sp = cd.splines.new('NURBS')
    sp.points.add(n_pts - 1)
    base_pts = []
    for i in range(n_pts):
        t = i / (n_pts - 1)
        ang = theta0 + sweep * t
        bell = math.sin(math.pi * (t ** 0.82))
        rad = r_top * (1.0 - t) + r_end * t + (r_mid - 0.5 * (r_top + r_end)) * bell
        rad += 0.055 * math.sin(t * 4.5 * math.pi + tilt_phase) * bell
        z = z_top * ((1.0 - t) ** 1.18) + z_end * (t ** 0.90)
        z += 0.075 * math.sin(t * 4.0 * math.pi + tilt_phase) * math.sin(math.pi * t)
        x = rad * math.cos(ang)
        y = rad * math.sin(ang)
        tilt = 0.52 + 0.68 * math.sin(t * 3.6 * math.pi + tilt_phase)
        width_mod = 0.78 + 0.30 * math.sin(t * math.pi) + 0.09 * math.cos(t * 5.0 * math.pi)
        sp.points[i].co = (x, y, z, 1.0)
        sp.points[i].tilt = tilt
        sp.points[i].radius = width_mod
        base_pts.append((t, ang, x, y, z, tilt, width_mod))

    sp.use_endpoint_u = True
    sp.order_u = 4
    sp.use_smooth = True

    obj = link_obj(col, name, cd)
    obj.parent = parent

    # Traveling fluid wave using quadrature shape keys: sin(k*t - w*frame)
    obj.shape_key_add(name='Basis', from_mix=False)
    sk_a = obj.shape_key_add(name='WaveA', from_mix=False)
    sk_b = obj.shape_key_add(name='WaveB', from_mix=False)
    sk_a.slider_min = sk_b.slider_min = -1.0
    sk_a.slider_max = sk_b.slider_max = 1.0

    k = 6.0 * math.pi
    for i, (t, ang, x, y, z, tilt, rad_m) in enumerate(base_pts):
        env = math.sin(math.pi * t) ** 0.75
        sa, ca = math.sin(k * t), math.cos(k * t)
        nx, ny = math.cos(ang), math.sin(ang)
        sk_a.data[i].co = (x + nx * wave_amp * env * sa, y + ny * wave_amp * env * sa, z + wave_amp * 0.65 * env * sa)
        sk_b.data[i].co = (x + nx * wave_amp * env * ca, y + ny * wave_amp * env * ca, z + wave_amp * 0.65 * env * ca)
        sk_a.data[i].tilt = tilt + 0.28 * env * sa
        sk_b.data[i].tilt = tilt + 0.28 * env * ca
        sk_a.data[i].radius = rad_m
        sk_b.data[i].radius = rad_m

    for f in range(1, 241, 15):
        ph = 2.0 * math.tau * (f - 1) / 240.0
        sk_a.value = math.cos(ph)
        sk_b.value = -math.sin(ph)
        sk_a.keyframe_insert(data_path='value', frame=f)
        sk_b.keyframe_insert(data_path='value', frame=f)
    sk_a.value = 1.0
    sk_b.value = 0.0
    sk_a.keyframe_insert(data_path='value', frame=240)
    sk_b.keyframe_insert(data_path='value', frame=240)

    for f, val in start_keys:
        cd.bevel_factor_start = val
        cd.keyframe_insert(data_path='bevel_factor_start', frame=f)
    for f, val in end_keys:
        cd.bevel_factor_end = val
        cd.keyframe_insert(data_path='bevel_factor_end', frame=f)
    return obj


def create_macro_droplets(col, parent, mats, rng):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=3, radius=1.0)
    for v in bm.verts:
        nz = v.co.z
        taper = 1.0 - 0.34 * max(0.0, nz)
        v.co.x *= taper
        v.co.y *= taper
        v.co.z *= 1.32 if nz > 0.0 else 0.94
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    drop_mesh = bpy.data.meshes.new('DropletMesh')
    bm.to_mesh(drop_mesh)
    bm.free()
    shade_smooth(drop_mesh)

    for i in range(18):
        is_caramel = (i % 2 == 0)
        ang = math.tau * i / 18.0 + rng.uniform(-0.18, 0.18)
        rad = rng.uniform(0.84, 1.52)
        z0 = rng.uniform(0.55, 2.08)
        s = rng.uniform(0.028, 0.062)
        m_copy = drop_mesh.copy()
        m_copy.materials.append(mats['caramel'] if is_caramel else mats['melted_choc'])
        x0, y0 = rad * math.cos(ang), rad * math.sin(ang)
        tilt = (rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), ang)
        obj = link_obj(col, f'Droplet_{i:02d}', m_copy, (x0, y0, z0), tilt)
        obj.scale = (s, s, s)
        obj.parent = parent

        dz = rng.uniform(0.18, 0.42)
        obj.keyframe_insert(data_path='location', frame=1)
        obj.location = (x0 * 1.03, y0 * 1.03, max(0.22, z0 - dz * 0.5))
        obj.keyframe_insert(data_path='location', frame=120)
        obj.location = (x0 * 0.98, y0 * 0.98, max(0.14, z0 - dz))
        obj.keyframe_insert(data_path='location', frame=240)


def create_dust_motes(col, mats, rng):
    specs = [
        ('Dust_Gold_A', mats['gold_dust'], 44, 0.008, 0.020, 0.24, 0.16),
        ('Dust_Gold_B', mats['gold_dust'], 34, 0.011, 0.024, -0.18, 0.22),
        ('Dust_Cocoa_A', mats['cocoa_dust'], 42, 0.007, 0.017, 0.14, -0.10),
        ('Dust_Cocoa_B', mats['cocoa_dust'], 32, 0.006, 0.015, -0.22, 0.12),
    ]
    for name, mat, count, rmin, rmax, rot_z, drift_z in specs:
        bm = bmesh.new()
        for _ in range(count):
            ang = rng.uniform(0.0, math.tau)
            rad = rng.uniform(0.55, 3.85)
            z = rng.uniform(0.18, 2.55)
            r = rng.uniform(rmin, rmax)
            mat_x = mathutils.Matrix.Translation((rad * math.cos(ang), rad * math.sin(ang), z))
            mat_r = mathutils.Euler((rng.uniform(0, 6.28), rng.uniform(0, 6.28), rng.uniform(0, 6.28))).to_matrix().to_4x4()
            mat_s = mathutils.Matrix.Diagonal((1.0, rng.uniform(0.6, 1.2), rng.uniform(0.25, 0.8), 1.0))
            bmesh.ops.create_icosphere(bm, subdivisions=1, radius=r, matrix=mat_x @ mat_r @ mat_s)
        mesh = bpy.data.meshes.new(name + 'Mesh')
        bm.to_mesh(mesh)
        bm.free()
        shade_smooth(mesh)
        mesh.materials.append(mat)
        obj = link_obj(col, name, mesh)
        obj.keyframe_insert(data_path='location', frame=1)
        obj.keyframe_insert(data_path='rotation_euler', frame=1)
        obj.location = (rng.uniform(-0.18, 0.18), rng.uniform(-0.14, 0.14), drift_z)
        obj.rotation_euler = (0.0, 0.0, rot_z)
        obj.keyframe_insert(data_path='location', frame=240)
        obj.keyframe_insert(data_path='rotation_euler', frame=240)


def create_lighting(col, scene):
    world = bpy.data.worlds.new('LuxuryWorld')
    scene.world = world
    if world.node_tree is None and hasattr(world, 'use_nodes'):
        world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputWorld')
    bg = nt.nodes.new('ShaderNodeBackground')
    bg.inputs['Color'].default_value = (0.008, 0.004, 0.002, 1.0)
    bg.inputs['Strength'].default_value = 0.14
    nt.links.new(bg.outputs['Background'], out.inputs['Surface'])

    lights = [
        # (name, loc, target, size_x, size_y, energy, color_rgb, spread_deg)
        ('Key_Strip_Overhead', (-1.55, -2.05, 4.35), (0.0, 0.0, 0.50), 4.0, 0.62, 330.0, (1.0, 0.90, 0.76), 66.0),
        ('Overhead_Strip_Back', (1.45, 2.35, 3.85), (0.0, 0.0, 0.55), 4.4, 0.50, 270.0, (1.0, 0.79, 0.52), 60.0),
        ('Rim_Gold_Hero', (-0.35, 4.25, 1.88), (0.0, 0.0, 0.72), 2.7, 1.65, 620.0, (1.0, 0.60, 0.18), 46.0),
        ('Kicker_Warm_Right', (4.45, 0.75, 1.68), (0.25, 0.0, 0.52), 0.58, 2.6, 250.0, (1.0, 0.75, 0.42), 54.0),
        ('Fill_Cocoa_Left', (-4.85, -1.60, 1.48), (0.0, 0.0, 0.42), 3.6, 2.2, 88.0, (0.98, 0.80, 0.62), 95.0),
        ('Backdrop_Glow', (0.0, 5.40, 1.05), (0.0, 9.80, 1.35), 3.6, 1.3, 460.0, (1.0, 0.48, 0.11), 72.0),
    ]
    created = {}
    for name, loc, target, sx, sy, energy, color, spread in lights:
        ldata = bpy.data.lights.new(name, type='AREA')
        ldata.shape = 'RECTANGLE'
        ldata.size = sx
        ldata.size_y = sy
        ldata.energy = energy
        ldata.color = color
        if hasattr(ldata, 'spread'):
            ldata.spread = math.radians(spread)
        lobj = link_obj(col, name, ldata, loc)
        aim_at(lobj, target)
        if hasattr(lobj, 'visible_camera'):
            lobj.visible_camera = False
        created[name] = lobj

    # Subtle key strip sweep so specular ribbons glide smoothly across dark chocolate bevels
    key = created['Key_Strip_Overhead']
    key.keyframe_insert(data_path='location', frame=1)
    key.location = (-0.72, -1.85, 4.42)
    key.keyframe_insert(data_path='location', frame=120)
    key.location = (-0.15, -2.15, 4.30)
    key.keyframe_insert(data_path='location', frame=240)


def create_camera(col, scene):
    target = link_obj(col, 'Camera_Target', None, (-0.06, -0.08, 0.70))
    target.empty_display_size = 0.25

    cam_data = bpy.data.cameras.new('HeroCamera')
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 100.0
    cam_data.dof.use_dof = True
    cam_data.dof.focus_object = target
    cam_data.dof.aperture_blades = 7

    cam_obj = link_obj(col, 'HeroCamera', cam_data, (-2.75, -3.72, 1.24))
    con = cam_obj.constraints.new(type='TRACK_TO')
    con.target = target
    con.track_axis = 'TRACK_NEGATIVE_Z'
    con.up_axis = 'UP_Y'
    scene.camera = cam_obj

    # Continuous 10-second sweeping luxury macro orbit (4 beats)
    beats = [
        # (frame, cam_loc, target_loc, lens_mm, fstop)
        (1, (-2.75, -3.72, 1.24), (-0.06, -0.08, 0.70), 72.0, 2.8),
        (72, (-0.68, -5.92, 1.98), (0.00, 0.00, 0.88), 64.0, 3.2),
        (156, (3.05, -5.42, 1.78), (0.05, -0.02, 0.78), 62.0, 3.4),
        (240, (1.55, -7.15, 2.38), (0.00, 0.00, 0.78), 56.0, 4.0),
    ]
    for f, cloc, tloc, lens, fstop in beats:
        cam_obj.location = cloc
        cam_obj.keyframe_insert(data_path='location', frame=f)
        target.location = tloc
        target.keyframe_insert(data_path='location', frame=f)
        cam_data.lens = lens
        cam_data.keyframe_insert(data_path='lens', frame=f)
        cam_data.dof.aperture_fstop = fstop
        cam_data.dof.keyframe_insert(data_path='aperture_fstop', frame=f)


def configure_render(scene):
    scene.render.engine = 'CYCLES'
    prefs = bpy.context.preferences.addons['cycles'].preferences
    prefs.compute_device_type = 'METAL'
    prefs.get_devices()
    for dev in prefs.devices:
        dev.use = (dev.type == 'METAL')
    scene.cycles.device = 'GPU'
    scene.cycles.samples = 40
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 6
    scene.cycles.transparent_max_bounces = 6
    scene.cycles.volume_bounces = 1
    scene.cycles.sample_clamp_direct = 12.0
    scene.cycles.sample_clamp_indirect = 8.0

    scene.view_settings.view_transform = 'AgX'
    try:
        scene.view_settings.look = 'AgX - Punchy'
    except TypeError:
        scene.view_settings.look = 'None'
    scene.view_settings.exposure = 0.15
    scene.view_settings.gamma = 1.0

    scene.frame_start = 1
    scene.frame_end = 240
    scene.render.fps = 24
    scene.render.fps_base = 1.0
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.resolution_percentage = 100
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.35

    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.render.image_settings.color_depth = '8'
    scene.render.use_file_extension = True
    scene.render.filepath = str(Path(__file__).resolve().parent / 'render' / 'frame_')


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    if hasattr(bpy.context.preferences.edit, 'keyframe_new_interpolation_type'):
        bpy.context.preferences.edit.keyframe_new_interpolation_type = 'BEZIER'

    rng = random.Random(42)
    root = scene.collection
    col_stage = bpy.data.collections.new('Stage')
    col_hero = bpy.data.collections.new('HeroChocolate')
    col_ribbons = bpy.data.collections.new('SwirlingRibbons')
    col_fx = bpy.data.collections.new('AtmosphereAndLighting')
    col_helpers = bpy.data.collections.new('CurveHelpers')
    for c in (col_stage, col_hero, col_ribbons, col_fx, col_helpers):
        root.children.link(c)

    mats = build_materials()
    create_slate_floor_and_backdrop(col_stage, mats, rng)

    # Molded beveled dark chocolate squares
    sq_hero_mesh = make_chocolate_square_mesh('HeroSquareMesh', size=0.94, height=0.228, mat=mats['dark_choc'])
    sq_side_mesh = make_chocolate_square_mesh('SideSquareMesh', size=0.90, height=0.220, mat=mats['dark_choc'])

    def place_square(name, mesh, loc, rot_deg):
        rot = tuple(math.radians(a) for a in rot_deg)
        obj = link_obj(col_hero, name, mesh, loc, rot)
        wn = obj.modifiers.new('WN', 'WEIGHTED_NORMAL')
        wn.weight = 80
        return obj

    # Hero 3-high center stack + crown caramel glaze & gold leaf
    place_square('Hero_Sq_1', sq_hero_mesh, (0.00, 0.00, 0.000), (0, 0, 12))
    place_square('Hero_Sq_2', sq_hero_mesh, (-0.04, 0.03, 0.226), (0, 0, -21))
    sq3 = place_square('Hero_Sq_3', sq_hero_mesh, (0.04, -0.02, 0.452), (0, 0, 27))
    create_crown_glaze(col_hero, sq3, mats['caramel'])
    create_gold_flake(col_hero, 'Hero_Gold_Crown', mats['gold_leaf'], (-0.11, 0.09, 0.276), (0.14, -0.18, 0.65), 1.05, seed=7, parent=sq3)

    # Dynamic leaning hero square (bottom edge seated flush on z=0)
    lean_rad = math.radians(38.0)
    lean_z = 0.47 * math.sin(lean_rad) - 0.008
    sq_lean = place_square('Hero_Sq_Lean', sq_hero_mesh, (0.80, -0.14, lean_z), (0, 38.0, -12.0))
    create_gold_flake(col_hero, 'Lean_Gold_Accent', mats['gold_leaf'], (-0.22, -0.14, 0.232), (0.05, 0.08, 1.2), 0.72, seed=13, parent=sq_lean)

    # Flanking artisan chocolate squares
    place_square('Side_Sq_FL', sq_side_mesh, (-1.82, -0.78, 0.000), (0, 0, 32))
    place_square('Side_Sq_FR', sq_side_mesh, (1.46, -1.48, 0.000), (0, 0, 48))
    place_square('Side_Sq_BL1', sq_side_mesh, (-1.42, 1.48, 0.000), (0, 0, -38))
    place_square('Side_Sq_BL2', sq_side_mesh, (-1.46, 1.44, 0.218), (0, 0, 11))
    place_square('Side_Sq_BR', sq_side_mesh, (1.82, 0.96, 0.000), (0, 0, -18))

    # Rich artisan truffle spheres (cocoa-dusted, golden-drizzled, gold-leaf crowned)
    truffles = [
        ('Truffle_FL_Cocoa', (-0.84, -1.28, 0.0), 0.30, mats['cocoa_truffle'], None, None, 101),
        ('Truffle_FC_Caramel', (0.18, -1.46, 0.0), 0.28, mats['glossy_truffle'], mats['caramel'], None, 102),
        ('Truffle_ML_Gold', (-1.48, 0.28, 0.0), 0.31, mats['glossy_truffle'], mats['melted_choc'], mats['gold_leaf'], 103),
        ('Truffle_MR_Cocoa', (1.78, -0.28, 0.0), 0.29, mats['cocoa_truffle'], None, None, 104),
        ('Truffle_BR_Caramel', (0.62, 1.44, 0.0), 0.31, mats['glossy_truffle'], mats['caramel'], None, 105),
        ('Truffle_BC_Gold', (-0.32, 1.62, 0.0), 0.27, mats['cocoa_truffle'], None, mats['gold_leaf'], 106),
        ('Truffle_Outer_L', (-2.45, 0.42, 0.0), 0.29, mats['cocoa_truffle'], None, None, 107),
        ('Truffle_Outer_R', (2.48, -0.96, 0.0), 0.28, mats['glossy_truffle'], mats['caramel'], None, 108),
    ]
    for args in truffles:
        create_truffle(col_hero, *args)

    # Glossy pooling puddles on the dark slate beneath the twin pour landings
    create_puddle(col_ribbons, 'Puddle_Caramel_Hero', mats['caramel'], (0.38, -0.48, 0.001), 0.72, 0.028, seed=21, grow_frames=(42, 188, 0.68, 1.04))
    create_puddle(col_ribbons, 'Puddle_Choc_Hero', mats['melted_choc'], (-0.38, 0.46, 0.001), 0.76, 0.026, seed=29, grow_frames=(48, 196, 0.68, 1.05))
    create_puddle(col_ribbons, 'Puddle_Caramel_Drop', mats['caramel'], (-0.42, -0.78, 0.001), 0.24, 0.018, seed=37, grow_frames=(75, 190, 0.55, 1.0))

    # Twin swirling ribbons rig (gentle continuous helical swirl)
    ribbon_rig = link_obj(col_ribbons, 'Ribbon_Rig', None)
    ribbon_rig.rotation_euler = (0.0, 0.0, -0.14)
    ribbon_rig.keyframe_insert(data_path='rotation_euler', frame=1)
    ribbon_rig.rotation_euler = (0.018, -0.014, 0.04)
    ribbon_rig.keyframe_insert(data_path='rotation_euler', frame=120)
    ribbon_rig.rotation_euler = (0.0, 0.0, 0.20)
    ribbon_rig.keyframe_insert(data_path='rotation_euler', frame=240)

    prof_main = make_ribbon_profile(col_helpers, 'Profile_Main', width=0.28, thick=0.068)
    prof_choc = make_ribbon_profile(col_helpers, 'Profile_Choc', width=0.25, thick=0.064)
    prof_thin = make_ribbon_profile(col_helpers, 'Profile_Thin', width=0.075, thick=0.034)
    taper_main = make_ribbon_taper(col_helpers, 'Taper_Main')

    # Primary golden caramel cascade (sweeping 1.36 turns, landing in front-right puddle)
    create_swirling_ribbon(
        col_ribbons, 'Ribbon_Caramel_Main', mats['caramel'],
        prof_main, taper_main, ribbon_rig,
        theta0=-3.15, sweep=1.36 * math.tau,
        z_top=2.48, z_end=0.036,
        r_top=0.32, r_mid=1.10, r_end=0.88,
        tilt_phase=0.2, wave_amp=0.048,
        start_keys=[(1, 0.0), (240, 0.0)],
        end_keys=[(1, 0.34), (88, 0.76), (158, 1.0), (240, 1.0)],
    )

    # Intertwined silky melted chocolate cascade (180 deg counter-phase helix)
    create_swirling_ribbon(
        col_ribbons, 'Ribbon_Chocolate_Main', mats['melted_choc'],
        prof_choc, taper_main, ribbon_rig,
        theta0=-3.15 + math.pi, sweep=1.36 * math.tau,
        z_top=2.58, z_end=0.036,
        r_top=0.36, r_mid=1.16, r_end=0.88,
        tilt_phase=1.8, wave_amp=0.044,
        start_keys=[(1, 0.0), (240, 0.0)],
        end_keys=[(1, 0.28), (96, 0.72), (168, 1.0), (240, 1.0)],
    )

    # Secondary fine liquid accent streams chasing dynamically around the centerpiece
    create_swirling_ribbon(
        col_ribbons, 'Ribbon_Caramel_Thread', mats['caramel'],
        prof_thin, taper_main, ribbon_rig,
        theta0=-2.55, sweep=1.55 * math.tau,
        z_top=2.35, z_end=0.52,
        r_top=0.58, r_mid=1.38, r_end=1.18,
        tilt_phase=0.9, wave_amp=0.060,
        start_keys=[(1, 0.0), (90, 0.14), (240, 0.42)],
        end_keys=[(1, 0.36), (110, 0.78), (240, 1.0)],
        n_pts=48,
    )
    create_swirling_ribbon(
        col_ribbons, 'Ribbon_Chocolate_Thread', mats['melted_choc'],
        prof_thin, taper_main, ribbon_rig,
        theta0=0.65, sweep=1.50 * math.tau,
        z_top=2.42, z_end=0.60,
        r_top=0.62, r_mid=1.42, r_end=1.22,
        tilt_phase=2.6, wave_amp=0.056,
        start_keys=[(1, 0.0), (105, 0.18), (240, 0.46)],
        end_keys=[(1, 0.30), (125, 0.76), (240, 1.0)],
        n_pts=48,
    )

    create_macro_droplets(col_ribbons, ribbon_rig, mats, rng)
    create_dust_motes(col_fx, mats, rng)
    create_lighting(col_fx, scene)
    create_camera(col_fx, scene)
    configure_render(scene)

    scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))

    if '--render' in sys.argv:
        bpy.ops.render.render(animation=True)


if __name__ == '__main__':
    main()
