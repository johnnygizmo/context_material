bl_info = {
    "name": "ContextMaterial",
    "author": "Custom",
    "version": (4, 0, 0),
    "blender": (5, 0, 0),
    "location": "Right-click any Material picker button in a Geometry Nodes modifier",
    "description": (
        "Adds context menu options to Material socket pickers in Geometry Nodes modifiers. "
        "Create a new material or edit the existing one, both opening in a new Shader Editor window."
    ),
    "category": "Material",
}

import bpy

_pending_material = None


def _is_material_socket(context) -> bool:
    ptr  = getattr(context, 'button_pointer', None)
    prop = getattr(context, 'button_prop',    None)

    if ptr is None or prop is None:
        return False

    if not isinstance(ptr, bpy.types.NodesModifier):
        return False

    node_group = getattr(ptr, 'node_group', None)
    if node_group is None:
        return False

    for item in node_group.interface.items_tree:
        if (
            getattr(item, 'identifier', None) == prop.identifier
            and getattr(item, 'socket_type', None) == 'NodeSocketMaterial'
        ):
            return True

    return False


def _get_socket_material(context):
    """Return the material currently assigned to the right-clicked socket, or None."""
    ptr  = getattr(context, 'button_pointer', None)
    prop = getattr(context, 'button_prop',    None)

    if ptr is None or prop is None:
        return None

    try:
        val = ptr[prop.identifier]
        if isinstance(val, bpy.types.Material):
            return val
    except (KeyError, TypeError):
        pass

    return None


def _apply_material_to_shader_editor():
    """
    Timer callback — runs after the new window is fully initialized.
    Finds the newest Shader Editor and pins it to the pending material.
    """
    global _pending_material

    mat = _pending_material
    if mat is None:
        return

    _pending_material = None

    wm = bpy.context.window_manager
    for window in reversed(wm.windows):
        for area in window.screen.areas:
            if area.type == 'NODE_EDITOR':
                space = area.spaces.active
                if space.tree_type == 'ShaderNodeTree':
                    #space.pin       = True
                    space.node_tree = mat.node_tree
                    return

    # Window not ready yet — reschedule
    _pending_material = mat
    return 0.05


def _ensure_material_in_slot(obj, mat):
    """
    Make sure mat is in one of obj's material slots and set it active.
    Returns the slot index it ended up in.
    """
    # Check if it's already in a slot
    for i, slot in enumerate(obj.material_slots):
        if slot.material == mat:
            obj.active_material_index = i
            return i

    # Find the next empty slot
    for i, slot in enumerate(obj.material_slots):
        if slot.material is None:
            obj.material_slots[i].material = mat
            obj.active_material_index = i
            return i

    # No empty slot — append a new one
    obj.data.materials.append(mat)
    slot_index = len(obj.material_slots) - 1
    obj.active_material_index = slot_index
    return slot_index


def _open_in_shader_editor(mat):
    """Open a new window as a Shader Editor and schedule it to show mat."""
    global _pending_material

    bpy.ops.wm.window_new()
    new_window = bpy.context.window_manager.windows[-1]
    new_area   = new_window.screen.areas[0]
    new_area.type = 'NODE_EDITOR'

    space = new_area.spaces.active
    space.tree_type   = 'ShaderNodeTree'
    space.shader_type = 'OBJECT'
    #space.pin         = True

    _pending_material = mat
    bpy.app.timers.register(_apply_material_to_shader_editor, first_interval=0.05)


# ── Operator: New Material ────────────────────────────────────────────────────

class MATERIAL_OT_new_in_shader_editor(bpy.types.Operator):
    """Create a new material, assign it to the clicked socket and an object slot, then open in a Shader Editor"""
    bl_idname = "material.new_in_shader_editor"
    bl_label = "New Material in Shader Editor"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.object is not None

    def execute(self, context):
        obj = context.object

        # 1. Create a new material with nodes enabled
        new_mat = bpy.data.materials.new(name="Material")
        new_mat.use_nodes = True

        # 2. Assign to the right-clicked GN socket
        ptr  = getattr(context, 'button_pointer', None)
        prop = getattr(context, 'button_prop',    None)

        try:
            ptr[prop.identifier] = new_mat
        except (AttributeError, TypeError, KeyError) as e:
            self.report({'ERROR'}, f"Could not assign material to socket: {e}")
            return {'CANCELLED'}

        # 3. Add to a material slot and make it active
        slot_index = _ensure_material_in_slot(obj, new_mat)
        self.report({'INFO'}, f"'{new_mat.name}' assigned to socket and slot {slot_index + 1}.")

        # 4. Open Shader Editor in a new window
        _open_in_shader_editor(new_mat)

        return {'FINISHED'}


# ── Operator: Edit Existing Material ─────────────────────────────────────────

class MATERIAL_OT_edit_in_shader_editor(bpy.types.Operator):
    """Open the existing material from the clicked socket in a new Shader Editor window"""
    bl_idname = "material.edit_in_shader_editor"
    bl_label = "Edit Material in Shader Editor"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.object is not None

    def execute(self, context):
        obj = context.object

        # 1. Get the material already assigned to the socket
        mat = _get_socket_material(context)
        if mat is None:
            self.report({'ERROR'}, "No material found on this socket.")
            return {'CANCELLED'}

        # 2. Ensure it's in a material slot so the Shader Editor can access it
        slot_index = _ensure_material_in_slot(obj, mat)
        self.report({'INFO'}, f"'{mat.name}' is in slot {slot_index + 1}.")

        # 3. Open Shader Editor in a new window
        _open_in_shader_editor(mat)

        return {'FINISHED'}


# ── Context-menu hook ─────────────────────────────────────────────────────────

def button_context_menu_draw(self, context):
    if not _is_material_socket(context):
        return

    existing_mat = _get_socket_material(context)

    self.layout.separator()
    self.layout.operator(
        MATERIAL_OT_new_in_shader_editor.bl_idname,
        text="New Material in Shader Editor",
        icon='ADD',
    )

    if existing_mat is not None:
        op = self.layout.operator(
            MATERIAL_OT_edit_in_shader_editor.bl_idname,
            text=f"Edit \"{existing_mat.name}\" in Shader Editor",
            icon='NODE_MATERIAL',
        )


# ── Registration ──────────────────────────────────────────────────────────────

def register():
    bpy.utils.register_class(MATERIAL_OT_new_in_shader_editor)
    bpy.utils.register_class(MATERIAL_OT_edit_in_shader_editor)
    bpy.types.UI_MT_button_context_menu.append(button_context_menu_draw)


def unregister():
    bpy.types.UI_MT_button_context_menu.remove(button_context_menu_draw)
    bpy.utils.unregister_class(MATERIAL_OT_edit_in_shader_editor)
    bpy.utils.unregister_class(MATERIAL_OT_new_in_shader_editor)


if __name__ == "__main__":
    register()