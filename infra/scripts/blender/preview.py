"""Turntable and pose check renders of the generated T-shirt (P14-T02 visual validation).

    blender --background --python infra/scripts/blender/preview.py -- <out_dir> <basecolor.png> <tag>

Writes <out_dir>/preview_<tag>_{front,back,side,threequarter,arms_up,turned}.png (Workbench-free EEVEE render).
"""

import math
import sys
from pathlib import Path

import bpy
from mathutils import Euler, Vector

ARGS = sys.argv[sys.argv.index("--") + 1:]
OUT, TEXTURE, TAG = Path(ARGS[0]), ARGS[1], ARGS[2]

bpy.ops.wm.open_mainfile(filepath=str(OUT / "tshirt_template.blend"))
scene = bpy.context.scene
scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items] else "BLENDER_EEVEE"
scene.render.resolution_x, scene.render.resolution_y = 700, 800
scene.render.film_transparent = False
world = bpy.data.worlds.new("World")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.82, 0.84, 0.86, 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.9
scene.world = world

mat = bpy.data.materials["Fabric"]
for node in mat.node_tree.nodes:
    if node.type == "TEX_IMAGE" and "basecolor" in node.image.name:
        node.image = bpy.data.images.load(TEXTURE)

sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
sun.data.energy = 3.0
sun.rotation_euler = Euler((math.radians(50), 0, math.radians(-30)))
scene.collection.objects.link(sun)

cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
cam.data.lens = 50
scene.collection.objects.link(cam)
scene.camera = cam
target = Vector((0, 0, 0.38))


def shoot(name: str, azimuth_deg: float) -> None:
    a = math.radians(azimuth_deg)
    cam.location = target + Vector((math.sin(a) * 2.2, -math.cos(a) * 2.2, 0.15))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = str(OUT / f"preview_{TAG}_{name}.png")
    bpy.ops.render.render(write_still=True)


rig = bpy.data.objects["Rig"]
shoot("front", 0)
shoot("back", 180)
shoot("side", 90)
shoot("threequarter", 35)

# Pose check: arms raised to horizontal and forward, torso turned 25°.
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="POSE")
pose = rig.pose.bones
from mathutils import Quaternion
for side, sign in (("L", -1), ("R", 1)):
    # raise the arm 45° to horizontal: rotation about the world Y axis, expressed in the bone's rest frame
    bone = pose[f"upper_arm.{side}"]
    local_axis = bone.bone.matrix_local.to_3x3().inverted() @ Vector((0, 1, 0))
    bone.rotation_mode = "QUATERNION"
    bone.rotation_quaternion = Quaternion(local_axis, sign * math.radians(45))
bpy.ops.object.mode_set(mode="OBJECT")
shoot("arms_up", 0)
bpy.ops.object.mode_set(mode="POSE")
pose["spine"].rotation_mode = "XYZ"
pose["spine"].rotation_euler = Euler((0, math.radians(25), 0))
bpy.ops.object.mode_set(mode="OBJECT")
shoot("turned", 0)
print("PREVIEWS", OUT)
