# slower scene, frames 40-41 go black (light + world off) to test the black-frame warning
import bpy, sys, math
out = sys.argv[sys.argv.index("--")+1]
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "CYCLES"; sc.cycles.samples = 400; sc.cycles.use_denoising = False
sc.render.resolution_x, sc.render.resolution_y = 960, 540
sc.frame_start, sc.frame_end = 1, 72
bpy.ops.mesh.primitive_monkey_add(); ob = bpy.context.object
bpy.ops.object.modifier_add(type="SUBSURF"); ob.modifiers[0].render_levels = 3
for f, r in ((1, 0), (72, math.tau)):
    ob.rotation_euler = (0, 0, r); ob.keyframe_insert("rotation_euler", frame=f)
bpy.ops.object.light_add(type="AREA", location=(2,-3,4)); L = bpy.context.object.data; L.energy = 800; L.size = 3
bpy.ops.object.camera_add(location=(0,-5,0.4), rotation=(math.radians(88),0,0)); sc.camera = bpy.context.object
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
bg = w.node_tree.nodes["Background"]; bg.inputs[0].default_value = (0.2,0.3,0.5,1)
for f, e, s in ((39, 800, 1.0), (40, 0, 0.0), (41, 0, 0.0), (42, 800, 1.0)):
    L.energy = e; L.keyframe_insert("energy", frame=f)
    bg.inputs[1].default_value = s; bg.inputs[1].keyframe_insert("default_value", frame=f)
for fc in (L.animation_data.action.fcurves if hasattr(L.animation_data.action, "fcurves") else []):
    for k in fc.keyframe_points: k.interpolation = "CONSTANT"
try:
    for fc in w.node_tree.animation_data.action.fcurves:
        for k in fc.keyframe_points: k.interpolation = "CONSTANT"
except Exception as e: print("interp", e)
bpy.ops.wm.save_as_mainfile(filepath=out)
