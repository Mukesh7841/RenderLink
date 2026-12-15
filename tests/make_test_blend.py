# blender -b --python make_test_blend.py -- out.blend : tiny animated cycles scene for tests
import bpy, sys, math
out = sys.argv[sys.argv.index("--")+1]
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "CYCLES"; sc.cycles.samples = 8
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 320, 180, 100
sc.frame_start, sc.frame_end = 1, 48
bpy.ops.mesh.primitive_monkey_add()
ob = bpy.context.object
ob.rotation_euler = (0,0,0); ob.keyframe_insert("rotation_euler", frame=1)
ob.rotation_euler = (0,0,math.tau); ob.keyframe_insert("rotation_euler", frame=48)
bpy.ops.object.light_add(type="SUN", location=(3,-3,5)); bpy.context.object.data.energy = 4
bpy.ops.object.camera_add(location=(0,-5,0.4), rotation=(math.radians(88),0,0)); sc.camera = bpy.context.object
w = bpy.data.worlds.new("w"); sc.world = w; w.color = (0.05,0.07,0.12)
sc.render.image_settings.file_format = "JPEG"
bpy.ops.wm.save_as_mainfile(filepath=out)
