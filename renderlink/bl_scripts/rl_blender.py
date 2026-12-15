"""Runs INSIDE Blender (blender -b file.blend --disable-autoexec --python rl_blender.py -- args.json).

Modes:
  inspect : report version, camera, frame range, missing files, output settings
  pack    : pack textures/caches into a COPY of the .blend (original never saved)
  render  : render a list of frames to PNG, one file per frame

Rule: samples, resolution and look are never changed. Only the output format
(PNG) and the compute device (GPU) are set, and only in memory.
"""
import bpy
import json
import os
import shutil
import sys
import time

ARGS = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
MODE = ARGS["mode"]
IS_MAC = sys.platform == "darwin"


def emit(obj):
    print("RL_JSON_BEGIN" + json.dumps(obj) + "RL_JSON_END", flush=True)


def pick_scene():
    name = ARGS.get("scene")
    if name and name in bpy.data.scenes:
        return bpy.data.scenes[name]
    return bpy.context.scene


def samples_of(scene):
    eng = scene.render.engine
    try:
        if eng == "CYCLES":
            return scene.cycles.samples
        if "EEVEE" in eng:
            return scene.eevee.taa_render_samples
    except Exception:
        pass
    return None


def abspath(fp, lib=None):
    try:
        return os.path.normpath(bpy.path.abspath(fp, library=lib))
    except TypeError:
        return os.path.normpath(bpy.path.abspath(fp))


def external_issues():
    missing, warnings, caches = [], [], []
    for img in bpy.data.images:
        if img.users == 0 or img.packed_file or not img.filepath:
            continue
        if img.source not in ("FILE", "SEQUENCE", "MOVIE", "TILED"):
            continue
        p = abspath(img.filepath, img.library)
        if img.source in ("SEQUENCE", "TILED"):
            ok = os.path.isdir(os.path.dirname(p))
        else:
            ok = os.path.exists(p)
        if not ok:
            missing.append({"kind": "texture", "name": img.name, "path": p})
    for lib in bpy.data.libraries:
        p = abspath(lib.filepath)
        if not os.path.exists(p):
            missing.append({"kind": "library", "name": lib.name, "path": p})
        else:
            warnings.append("Linked library '%s' will be made local in the packed copy." % lib.name)
    for cf in getattr(bpy.data, "cache_files", []):
        p = abspath(cf.filepath)
        if not os.path.exists(p):
            missing.append({"kind": "cache", "name": cf.name, "path": p})
        else:
            caches.append(p)
    for vol in getattr(bpy.data, "volumes", []):
        if vol.packed_file or not vol.filepath:
            continue
        p = abspath(vol.filepath, vol.library)
        if not os.path.exists(p) and not os.path.isdir(os.path.dirname(p)):
            missing.append({"kind": "volume", "name": vol.name, "path": p})
    for ob in bpy.data.objects:
        for md in ob.modifiers:
            if md.type == "FLUID" and getattr(md, "fluid_type", "") == "DOMAIN":
                d = abspath(md.domain_settings.cache_directory)
                if os.path.isdir(d):
                    caches.append(d)
                else:
                    warnings.append("Fluid cache folder for '%s' not found: %s" % (ob.name, d))
            if md.type == "NODES" and getattr(md, "bake_directory", ""):
                d = abspath(md.bake_directory)
                if os.path.isdir(d):
                    caches.append(d)
        for ps in getattr(ob, "particle_systems", []):
            pc = ps.point_cache
            if pc.use_disk_cache:
                warnings.append("Particles on '%s' use a disk cache that is not packed; they may re-simulate on the render PC." % ob.name)
    for t in bpy.data.texts:
        if getattr(t, "use_module", False):
            warnings.append("Script '%s' runs on file open. Scripts are disabled on both machines." % t.name)
    py_drivers = 0
    for coll in (bpy.data.objects, bpy.data.materials, bpy.data.node_groups, bpy.data.shape_keys, bpy.data.scenes):
        for idb in coll:
            ad = getattr(idb, "animation_data", None)
            if not ad:
                continue
            for fc in ad.drivers:
                d = fc.driver
                if d.type == "SCRIPTED" and not getattr(d, "is_simple_expression", True):
                    py_drivers += 1
    if py_drivers:
        warnings.append("%d drivers need Python, which is disabled. Check the preview frames carefully." % py_drivers)
    return missing, warnings, caches


def inspect():
    scene = pick_scene()
    r = scene.render
    missing, warnings, caches = external_issues()
    errors = []
    if scene.camera is None:
        errors.append("Scene '%s' has no active camera." % scene.name)
    if scene.frame_end < scene.frame_start:
        errors.append("Invalid frame range (%d-%d)." % (scene.frame_start, scene.frame_end))
    for m in missing:
        errors.append("Missing %s: %s (%s)" % (m["kind"], m["name"], m["path"]))
    ignore_seq = False
    se = scene.sequence_editor
    if r.use_sequencer and se:
        strips = list(getattr(se, "strips_all", None) or getattr(se, "sequences_all", []) or [])
        visual = [st for st in strips if st.type != "SOUND" and not getattr(st, "mute", False)]
        if visual and all(st.type in ("IMAGE", "MOVIE") for st in visual):
            ignore_seq = True
            warnings.append("The Video Sequencer holds %d image/movie strip(s) (e.g. '%s', likely an old render preview). "
                            "Blender would render those instead of the 3D scene, so RenderLink renders the 3D scene and skips the sequencer."
                            % (len(visual), visual[0].name))
        elif visual:
            warnings.append("Video Sequencer strips (scene/effect) will be part of the output. Check the preview frames.")
    ims = r.image_settings
    out_fmt = ims.file_format
    if out_fmt != "PNG":
        warnings.append("Output format is %s; frames are written as PNG instead. The look is unchanged." % out_fmt)
    emit({
        "blender_version": "%d.%d.%d" % bpy.app.version,
        "file": bpy.data.filepath,
        "scene": scene.name,
        "scenes": [s.name for s in bpy.data.scenes],
        "camera": scene.camera.name if scene.camera else None,
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "fps": round(r.fps / (r.fps_base or 1), 3),
        "resolution": [int(r.resolution_x * r.resolution_percentage / 100), int(r.resolution_y * r.resolution_percentage / 100)],
        "engine": r.engine,
        "samples": samples_of(scene),
        "output_format": out_fmt,
        "output_path": r.filepath,
        "film_transparent": bool(r.film_transparent),
        "errors": errors,
        "warnings": warnings,
        "caches": caches,
        "ignore_sequencer": ignore_seq,
    })


def localize_libraries():
    try:
        bpy.ops.file.pack_libraries()
        return
    except Exception:
        pass
    for attr in dir(bpy.data):
        coll = getattr(bpy.data, attr, None)
        if not isinstance(coll, bpy.types.bpy_prop_collection) or attr in ("libraries", "window_managers", "screens", "workspaces"):
            continue
        for idb in list(coll):
            try:
                if getattr(idb, "library", None) is not None:
                    idb.make_local()
            except Exception:
                pass


def pack():
    dst = ARGS["dst"]
    dst_dir = os.path.dirname(dst)
    cache_root = os.path.join(dst_dir, "caches")
    copied = {}

    def copy_cache(src, label):
        if src in copied:
            return copied[src]
        os.makedirs(cache_root, exist_ok=True)
        name = "%02d_%s" % (len(copied), bpy.path.clean_name(label))
        target = os.path.join(cache_root, name)
        if os.path.isdir(src):
            shutil.copytree(src, target, dirs_exist_ok=True)
            rel = "//caches/" + name
        else:
            os.makedirs(target, exist_ok=True)
            shutil.copy2(src, target)
            rel = "//caches/%s/%s" % (name, os.path.basename(src))
        copied[src] = rel
        return rel

    if bpy.data.libraries:
        localize_libraries()
    for cf in getattr(bpy.data, "cache_files", []):
        p = abspath(cf.filepath)
        if os.path.exists(p):
            cf.filepath = copy_cache(p, cf.name)
    for ob in bpy.data.objects:
        for md in ob.modifiers:
            if md.type == "FLUID" and getattr(md, "fluid_type", "") == "DOMAIN":
                d = abspath(md.domain_settings.cache_directory)
                if os.path.isdir(d):
                    md.domain_settings.cache_directory = copy_cache(d, ob.name + "_fluid")
            if md.type == "NODES" and getattr(md, "bake_directory", ""):
                d = abspath(md.bake_directory)
                if os.path.isdir(d):
                    md.bake_directory = copy_cache(d, ob.name + "_bake")
    try:
        bpy.ops.file.pack_all()
    except Exception as e:
        print("pack_all warning:", e)
    # relative paths are resolved against the NEW location after save_as
    bpy.ops.wm.save_as_mainfile(filepath=dst, copy=True, compress=True, relative_remap=False)
    emit({"ok": True, "dst": dst, "caches": list(copied.values())})


def setup_gpu(scene):
    info = {"engine": scene.render.engine, "device": "CPU", "backend": None, "gpus": []}
    if scene.render.engine != "CYCLES":
        info["device"] = "GPU"
        info["backend"] = "EEVEE/Workbench"
        return info
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
    except Exception:
        scene.cycles.device = "CPU"
        return info
    order = ["METAL"] if IS_MAC else ["OPTIX", "CUDA", "HIP", "ONEAPI"]
    forced = ARGS.get("backend")
    if forced:
        order = [forced]
    for be in order:
        try:
            prefs.compute_device_type = be
        except Exception:
            continue
        try:
            prefs.refresh_devices()
        except Exception:
            try:
                prefs.get_devices()
            except Exception:
                pass
        gpus = [d for d in prefs.devices if d.type == be]
        if not gpus:
            continue
        for d in prefs.devices:
            d.use = d.type == be
        scene.cycles.device = "GPU"
        info.update(device="GPU", backend=be, gpus=[d.name for d in gpus])
        return info
    scene.cycles.device = "CPU"
    return info


def setup_output(scene, tmpdir):
    r = scene.render
    if ARGS.get("ignore_sequencer"):
        r.use_sequencer = False
    ims = r.image_settings
    try:
        ims.media_type = "IMAGE"
    except Exception:
        pass
    keep16 = ims.file_format == "PNG" and ims.color_depth == "16"
    ims.file_format = "PNG"
    ims.color_mode = "RGBA" if r.film_transparent else "RGB"
    ims.color_depth = "16" if keep16 else "8"
    ims.compression = 15
    r.use_file_extension = True


def render():
    scene = pick_scene()
    tmpdir = ARGS["tmpdir"]
    os.makedirs(tmpdir, exist_ok=True)
    info = setup_gpu(scene)
    setup_output(scene, tmpdir)
    emit({"gpu": info, "blender_version": "%d.%d.%d" % bpy.app.version})
    for f in ARGS["frames"]:
        scene.frame_set(f)
        out = os.path.join(tmpdir, "f_%05d.png" % f)
        scene.render.filepath = out
        t = time.time()
        bpy.ops.render.render(write_still=True, scene=scene.name)
        print("RL_FRAME %d %.3f %s" % (f, time.time() - t, out), flush=True)
    print("RL_BATCH_DONE", flush=True)


{"inspect": inspect, "pack": pack, "render": render}[MODE]()
