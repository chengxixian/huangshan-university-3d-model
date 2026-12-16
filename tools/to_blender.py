"""blender -b --factory-startup -P tools/to_blender.py -- campus.hsu campus.blend"""
from pathlib import Path
import json, math, sys, tempfile
import bpy
import numpy as np
from mathutils import Vector

src, dst = map(Path, sys.argv[sys.argv.index('--')+1:])
raw = src.read_bytes()
assert raw[:8] == b'HSUMESH1'
data = json.loads(raw[-4-int.from_bytes(raw[-4:], 'little'):-4])
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'
scene['sourceSHA256'] = data['sourceSHA256']
scene.world = bpy.data.worlds.new("阴天")
scene.world.color = (.55, .63, .74)
scene.render.engine = 'CYCLES'
scene.cycles.samples = 12
scene.cycles.transparent_max_bounces = 8
scene.render.resolution_x, scene.render.resolution_y = 1440, 960
collections = {}
images = []
materials = {}


def array(ref, size, dtype='<f4'):
    return np.frombuffer(raw, dtype, ref[1]//4, ref[0]).reshape(-1, size)


def attach(obj, names):
    parent = scene.collection
    for i, name in enumerate(names):
        key = tuple(names[:i+1])
        if key not in collections:
            col = bpy.data.collections.new(name or '校园')
            parent.children.link(col)
            collections[key] = col
        parent = collections[key]
    parent.objects.link(obj)


with tempfile.TemporaryDirectory() as tmp:
    for i, entry in enumerate(data['images']):
        path = Path(tmp)/f'Campus_{i:03}.png'
        start, length = entry['png']
        path.write_bytes(raw[start:start+length])
        image = bpy.data.images.load(str(path))
        image.filepath_raw = '//' + path.name
        image.pack(data=raw[start:start+length], data_len=length)
        images.append(image)


def material(index, tinted):
    key = index, tinted
    if key in materials:
        return materials[key]
    row = data['materials'][index]
    mat = bpy.data.materials.new(row['name'] or f"材质 {index:03}")
    materials[key] = mat
    mat.use_nodes = True
    nodes, link = mat.node_tree.nodes, mat.node_tree.links.new
    inputs = nodes.get('Principled BSDF').inputs
    alpha = row['opacity'] if row['transparent'] else 1
    mat.diffuse_color = (*row['color'], alpha)
    inputs['Base Color'].default_value = mat.diffuse_color
    inputs['Roughness'].default_value = row['rough']
    inputs['Metallic'].default_value = row['metal']
    inputs['Emission Color'].default_value = (*row['emission'], 1)
    inputs['Emission Strength'].default_value = 1
    inputs['Alpha'].default_value = alpha
    if row['transparent'] and row['texture'] is None and row['rough'] <= 0.35:
        inputs['Roughness'].default_value = min(row['rough'], 0.08)
        if 'IOR' in inputs:
            inputs['IOR'].default_value = 1.52
        if 'Coat Weight' in inputs:
            inputs['Coat Weight'].default_value = 0.55
        if 'Coat Roughness' in inputs:
            inputs['Coat Roughness'].default_value = 0.06
    factors = []
    if row['texture'] is not None:
        tex = nodes.new('ShaderNodeTexImage')
        tex.location = -1050, 450
        tex.image = images[row['texture']]
        factors.append(tex.outputs[0])
        if row['transparent'] or row['alphaTest']:
            mul = nodes.new('ShaderNodeMath')
            mul.operation = 'MULTIPLY'
            mul.inputs[1].default_value = alpha
            mul.location = -400, -230
            link(tex.outputs[1], mul.inputs[0])
            link(mul.outputs[0], inputs['Alpha'])
    if tinted:
        attr = nodes.new('ShaderNodeVertexColor')
        attr.location = -1050, 70
        attr.layer_name = 'Tint'
        factors.append(attr.outputs[0])
    color = None
    for i, factor in enumerate(factors):
        mix = nodes.new('ShaderNodeMixRGB')
        mix.location = -730+i*220, 300
        mix.blend_type = 'MULTIPLY'
        mix.inputs[0].default_value = 1
        mix.inputs[1].default_value = mat.diffuse_color
        if color is not None:
            link(color, mix.inputs[1])
        link(factor, mix.inputs[2])
        color = mix.outputs[0]
        link(color, inputs['Base Color'])
    return mat


# Bake each Three batch separately, with a local origin for editing in Blender.
axis = np.array([[1,0,0],[0,0,-1],[0,1,0]], dtype=float)
for o in data['objects']:
    g = data['geometries'][o['geom']]
    if not o['count'] or not g['idx'][1]:
        continue
    m = data['materials'][o['mat']]
    v = array(g['p'], 3)
    world = np.array(o['world']).reshape(4,4).T
    matrices = world[None]
    if 'inst' in o:
        matrices = world @ array(o['inst'], 16).reshape(-1,4,4).transpose(0,2,1)
    coords = ((v @ matrices[:,:3,:3].transpose(0,2,1)
               + matrices[:,None,:3,3]) @ axis.T).reshape(-1,3)
    faces = array(g['idx'], 3, '<u4')[None] + len(v)*np.arange(len(matrices))[:,None,None]
    mirrored = np.linalg.det(matrices[:,:3,:3]) < 0
    faces[mirrored] = faces[mirrored,:,::-1]
    ids = faces.ravel().astype(np.int32)
    names = o['group'] or ['场景']
    name = o['name'] or names[-1] or '校园'
    mesh = bpy.data.meshes.new(name)
    origin = (coords.min(0)+coords.max(0))/2
    mesh.vertices.add(len(coords))
    mesh.vertices.foreach_set('co', (coords-origin).astype('f').ravel())
    mesh.loops.add(len(ids))
    mesh.loops.foreach_set('vertex_index', ids)
    mesh.polygons.add(len(ids)//3)
    mesh.polygons.foreach_set('loop_start', np.arange(0,len(ids),3,dtype=np.int32))
    mesh.update()
    if g['uv'] and m['texture'] is not None:
        tex = data['images'][m['texture']]
        t = np.array(tex['transform']).reshape(3,3).T
        uv = array(g['uv'],2) @ t[:2,:2].T + t[:2,2]
        if not tex['flip']:
            uv[:,1] = 1-uv[:,1]
        layer = mesh.uv_layers.new()
        layer.data.foreach_set('uv', uv[ids%len(v)].astype('f').ravel())
    tinted = bool(o.get('tint') or (m['vertexColors'] and g['rgb']))
    if tinted:
        color = np.ones((len(matrices),len(v),4),dtype='f')
        if o.get('tint'):
            color[:,:,:3] *= array(o['tint'],3)[:len(matrices),None,:]
        if m['vertexColors'] and g['rgb']:
            color[:,:,:3] *= array(g['rgb'],3)
        attr = mesh.color_attributes.new(name='Tint',type='BYTE_COLOR',domain='POINT')
        attr.data.foreach_set('color',color.ravel())
    mesh.materials.append(material(o['mat'], tinted))
    mesh.validate(verbose=False)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = origin
    attach(obj, names[:2])

for name, target, pos, fov in data['views']:
    cam = bpy.data.cameras.new(name)
    cam.sensor_fit = 'VERTICAL'
    cam.sensor_height = 24
    cam.lens = 12/math.tan(math.radians(fov)/2)
    cam.clip_end = 5000
    obj = bpy.data.objects.new(name, cam)
    obj.location = axis @ pos
    obj.rotation_euler = (Vector(axis @ target)-obj.location).to_track_quat('-Z','Y').to_euler()
    attach(obj,['实景机位'])
    scene.camera = obj
sun = bpy.data.lights.new('日光', 'SUN')
sun.energy, sun.angle = 2.1, .18
obj = bpy.data.objects.new('日光', sun)
obj.rotation_euler = (.5,-.6,-.3)
attach(obj,['照明'])
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type == 'VIEW_3D':
            space = area.spaces.active
            space.clip_end = 6000
            space.region_3d.view_location = (223,-506,12)
            space.region_3d.view_distance = 138
            space.region_3d.view_rotation = Vector((1,.6,-1)).to_track_quat('-Z','Y')
            space.shading.color_type = 'MATERIAL'
            space.overlay.show_overlays = False
bpy.ops.wm.save_as_mainfile(filepath=str(dst.resolve()), compress=True)
