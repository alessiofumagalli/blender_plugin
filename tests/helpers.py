"""Shared helpers for the plug-in tests: load the plug-ins, build node trees, read evaluated geometry."""
import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

import bpy
from mathutils import Vector

PLUGINS_DIR = Path(__file__).resolve().parent.parent / "plugins"
PLUGIN_NAMES = [
    "bezier_node",
    "bezier_c1_connection_node",
    "parametric_curve_node",
    "parametric_surface_node",
    "parametric_transformation_matrix_node",
    "calculate_surface_node",
    "plane_node",
    "vector_arrow_node",
]


def load_plugins():
    """Import and register every plug-in from the repository (not from the user's add-ons)."""
    sys.path.insert(0, str(PLUGINS_DIR))
    mods = {}
    for name in PLUGIN_NAMES:
        mod = importlib.import_module(name)
        mod.register()
        mods[name] = mod
        print(f"[tests] registered {name} from {Path(mod.__file__)}")
    return mods


def new_tree():
    """Empty object with a Geometry Nodes modifier; returns (object, tree, join node)."""
    obj = bpy.data.objects.new("TestObject", bpy.data.meshes.new("TestMesh"))
    bpy.context.scene.collection.objects.link(obj)
    tree = bpy.data.node_groups.new("TestTree", "GeometryNodeTree")
    tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    obj.modifiers.new("GeometryNodes", "NODES").node_group = tree
    out = tree.nodes.new("NodeGroupOutput")
    join = tree.nodes.new("GeometryNodeJoinGeometry")
    tree.links.new(join.outputs[0], out.inputs[0])
    return obj, tree, join


def group_node(tree, node_group):
    node = tree.nodes.new("GeometryNodeGroup")
    node.node_tree = node_group
    return node


def points_node(tree, position):
    node = tree.nodes.new("GeometryNodePoints")
    node.inputs["Count"].default_value = 1
    node.inputs["Position"].default_value = position
    return node


def evaluate(obj):
    """Evaluated geometry of obj as {component: {attribute: [Vector]}} (copied, safe to keep)."""
    geometry = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).evaluated_geometry()
    result = {}
    for key in ("curves", "mesh", "pointcloud"):
        comp = getattr(geometry, key)
        if comp is None:
            continue
        result[key] = {
            name: [Vector(item.vector) for item in comp.attributes[name].data]
            for name in ("position", "handle_left", "handle_right")
            if name in comp.attributes
        }
    return result


def all_positions(evaluated):
    return [p for comp in evaluated.values() for p in comp["position"]]


def bake_surface(calc_surface_mod, tree, node):
    """Run the 'Build Surface' operator code of the Calculate Surface node; returns (result, reports, object)."""
    tree.nodes.active = node
    reports = []
    context = SimpleNamespace(
        space_data=SimpleNamespace(edit_tree=tree),
        collection=bpy.context.scene.collection,
        scene=bpy.context.scene,
        view_layer=bpy.context.view_layer,
    )
    operator = SimpleNamespace(report=lambda level, msg: reports.append(msg))
    result = calc_surface_mod.GEOMETRY_OT_calculate_surface.execute(operator, context)
    print(f"[tests] Build Surface on {node.name!r}: {result} {reports}")
    return result, reports, bpy.data.objects.get(f"Surface_{node.name}")


def set_matrix_props(node, rows):
    """Store the 16 entries on the node as the add-on panel does."""
    for i, expr in enumerate(e for row in rows for e in row):
        node[f"m{i // 4}{i % 4}"] = expr
