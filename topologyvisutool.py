bl_info = {
    "name": "TopoVisualizer",
    "author": "Mrittika",
    "version": (1, 5),
    "blender": (3, 0, 0),
    "location": "View3D > Sidebar > TopoVisualizer",
    "description": (
        "Structured grid generation with smart non-overlapping placement, "
        "topology-aware mesh merging, enhanced UX feedback, and session statistics"
    ),
    "category": "Object",
}

import bpy
import bmesh
import math
from mathutils import Vector

# --------------------------------------------------
# MESSAGE BOX OPERATOR (ERROR DIALOGS)
# --------------------------------------------------

class MessageBox(bpy.types.Operator):
    bl_idname = "message.messagebox"
    bl_label = "Message"

    message: bpy.props.StringProperty(default="")

    def execute(self, context):
        return {'FINISHED'}

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=400)

    def draw(self, context):
        self.layout.label(text=self.message)

# --------------------------------------------------
# COLLECTION UTILITY
# --------------------------------------------------

def get_or_create_collection(name):
    if name in bpy.data.collections:
        return bpy.data.collections[name]

    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col

# --------------------------------------------------
# BOUNDING BOX UNION UTILITY
# --------------------------------------------------

def get_collection_world_bbox(collection):
    min_v = Vector((float('inf'), float('inf'), float('inf')))
    max_v = Vector((float('-inf'), float('-inf'), float('-inf')))

    for obj in collection.objects:
        if obj.type != 'MESH':
            continue

        for corner in obj.bound_box:
            world_corner = obj.matrix_world @ Vector(corner)

            min_v.x = min(min_v.x, world_corner.x)
            min_v.y = min(min_v.y, world_corner.y)
            min_v.z = min(min_v.z, world_corner.z)

            max_v.x = max(max_v.x, world_corner.x)
            max_v.y = max(max_v.y, world_corner.y)
            max_v.z = max(max_v.z, world_corner.z)

    return min_v, max_v

# --------------------------------------------------
# FEATURE SET 1: CREATE GRID
# --------------------------------------------------

class OBJECT_OT_topovisualizer_create_grid(bpy.types.Operator):
    bl_idname = "object.topovisualizer_create_grid"
    bl_label = "Create Cube Grid"

    def execute(self, context):
        scene = context.scene
        n = scene.topovisualizer_count

        # Validation
        if n <= 0 or n > 19:
            bpy.ops.message.messagebox(
                'INVOKE_DEFAULT',
                message="The number is out of range.\nPlease enter a number less than or equal to 19."
            )
            return {'CANCELLED'}

        collection = get_or_create_collection("TopoVisualizer_Grid")

        spacing = 1.0
        cols = math.ceil(math.sqrt(n))
        rows = math.ceil(n / cols)

        start_x = 0.0
        start_y = 0.0

        if collection.objects:
            min_bb, max_bb = get_collection_world_bbox(collection)
            mode = scene.topovisualizer_placement

            if mode == 'AUTO':
                d = scene.topovisualizer_direction % 4
                if d == 0:
                    start_x = max_bb.x + spacing
                elif d == 1:
                    start_y = max_bb.y + spacing
                elif d == 2:
                    start_x = min_bb.x - cols * spacing
                else:
                    start_y = min_bb.y - rows * spacing
                scene.topovisualizer_direction += 1

            elif mode == 'RIGHT':
                start_x = max_bb.x + spacing
            elif mode == 'UP':
                start_y = max_bb.y + spacing
            elif mode == 'LEFT':
                start_x = min_bb.x - cols * spacing
            elif mode == 'DOWN':
                start_y = min_bb.y - rows * spacing

        # Grid creation
        new_cubes = []
        count = 0

        for i in range(rows):
            for j in range(cols):
                if count >= n:
                    break

                location = Vector((start_x + j * spacing, start_y + i * spacing, 0))
                bpy.ops.mesh.primitive_cube_add(size=1, location=location)
                cube = context.active_object

                collection.objects.link(cube)
                context.scene.collection.objects.unlink(cube)

                new_cubes.append(cube)
                count += 1

        # Auto-select & auto-focus
        bpy.ops.object.select_all(action='DESELECT')
        for obj in new_cubes:
            obj.select_set(True)

        if new_cubes:
            context.view_layer.objects.active = new_cubes[0]
              for area in context.screen.areas:
                   if area.type == 'VIEW_3D':
                       for region in area.regions:
                           if region.type == 'WINDOW':
                                with context.temp_override(area=area, region=region):
                                    bpy.ops.view3d.view_selected()
                                break
                       break 


        # Session stats
        scene.tv_stats_grids += 1
        scene.tv_stats_cubes += len(new_cubes)

        # Toast message
        self.report({'INFO'}, "Grid generated")

        return {'FINISHED'}

# --------------------------------------------------
# DELETE SELECTED
# --------------------------------------------------

class OBJECT_OT_topovisualizer_delete_selected(bpy.types.Operator):
    bl_idname = "object.topovisualizer_delete_selected"
    bl_label = "Delete Selected Cubes"

    def execute(self, context):
        count = len(context.selected_objects)
        bpy.ops.object.delete()

        context.scene.tv_stats_deleted += count
        self.report({'INFO'}, f"Deleted {count} cube(s)")

        return {'FINISHED'}

# --------------------------------------------------
# FEATURE SET 2: SMART MERGE
# --------------------------------------------------

class OBJECT_OT_topovisualizer_smart_merge(bpy.types.Operator):
    bl_idname = "object.topovisualizer_smart_merge"
    bl_label = "Smart Merge Meshes"

    def execute(self, context):
        objs = [o for o in context.selected_objects if o.type == 'MESH']

        if len(objs) < 2:
            bpy.ops.message.messagebox(
                'INVOKE_DEFAULT',
                message="Select at least two mesh objects that share a common face."
            )
            return {'CANCELLED'}

        context.view_layer.objects.active = objs[0]
        bpy.ops.object.join()

        bm = bmesh.new()
        bm.from_mesh(objs[0].data)

        centers = {}
        for face in bm.faces:
            c = tuple(round(v, 4) for v in face.calc_center_median())
            centers.setdefault(c, []).append(face)

        removed = False
        for faces in centers.values():
            if len(faces) > 1:
                for f in faces:
                    bm.faces.remove(f)
                removed = True

        if not removed:
            bm.free()
            bpy.ops.message.messagebox(
                'INVOKE_DEFAULT',
                message="Merge failed.\nNo common face found."
            )
            return {'CANCELLED'}

        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0001)
        bm.to_mesh(objs[0].data)
        bm.free()

        context.scene.tv_stats_merges += 1
        self.report({'INFO'}, "Cubes merged successfully")

        return {'FINISHED'}

# --------------------------------------------------
# UI PANELS
# --------------------------------------------------

class VIEW3D_PT_topovisualizer(bpy.types.Panel):
    bl_label = "TopoVisualizer"
    bl_idname = "VIEW3D_PT_topovisualizer"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'TopoVisualizer'

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        layout.prop(scene, "topovisualizer_count")
        layout.prop(scene, "topovisualizer_placement")
        layout.operator("object.topovisualizer_create_grid", icon='MESH_CUBE')
        layout.operator("object.topovisualizer_delete_selected", icon='TRASH')
        layout.separator()
        layout.operator("object.topovisualizer_smart_merge", icon='AUTOMERGE_ON')

class VIEW3D_PT_topovisualizer_stats(bpy.types.Panel):
    bl_label = "Session Statistics"
    bl_idname = "VIEW3D_PT_topovisualizer_stats"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'TopoVisualizer'
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        col = layout.column(align=True)
        col.label(text=f"Grids Generated: {scene.tv_stats_grids}")
        col.label(text=f"Cubes Generated: {scene.tv_stats_cubes}")
        col.label(text=f"Cubes Deleted: {scene.tv_stats_deleted}")
        col.label(text=f"Successful Merges: {scene.tv_stats_merges}")

# --------------------------------------------------
# REGISTER / UNREGISTER
# --------------------------------------------------

classes = [
    MessageBox,
    OBJECT_OT_topovisualizer_create_grid,
    OBJECT_OT_topovisualizer_delete_selected,
    OBJECT_OT_topovisualizer_smart_merge,
    VIEW3D_PT_topovisualizer,
    VIEW3D_PT_topovisualizer_stats,
]

def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.Scene.topovisualizer_count = bpy.props.IntProperty(
        name="Grid Count",
        default=4,
        min=1,
        soft_max=100
    )

    bpy.types.Scene.topovisualizer_direction = bpy.props.IntProperty(
        name="Auto Direction Index",
        default=0
    )

    bpy.types.Scene.topovisualizer_placement = bpy.props.EnumProperty(
        name="Placement Strategy",
        items=[
            ('AUTO', "Auto (Smart)", "Cycle placement directions"),
            ('RIGHT', "Right (+X)", ""),
            ('UP', "Up (+Y)", ""),
            ('LEFT', "Left (-X)", ""),
            ('DOWN', "Down (-Y)", ""),
        ],
        default='AUTO'
    )

    bpy.types.Scene.tv_stats_grids = bpy.props.IntProperty(default=0)
    bpy.types.Scene.tv_stats_cubes = bpy.props.IntProperty(default=0)
    bpy.types.Scene.tv_stats_deleted = bpy.props.IntProperty(default=0)
    bpy.types.Scene.tv_stats_merges = bpy.props.IntProperty(default=0)

def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

    del bpy.types.Scene.topovisualizer_count
    del bpy.types.Scene.topovisualizer_direction
    del bpy.types.Scene.topovisualizer_placement
    del bpy.types.Scene.tv_stats_grids
    del bpy.types.Scene.tv_stats_cubes
    del bpy.types.Scene.tv_stats_deleted
    del bpy.types.Scene.tv_stats_merges

if __name__ == "__main__":
    register()
