"""Geometric checks of every node against the formulas of the course."""
import math
import random
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import bpy

from mathutils import Matrix, Vector

from helpers import (all_positions, bake_surface, evaluate, group_node, new_tree, points_node,
                     set_matrix_props)

MODS = None  # set by run_tests.py
TOL = 1e-5


def bernstein(ctrl, t):
    n = len(ctrl) - 1
    return sum((math.comb(n, i) * t ** i * (1 - t) ** (n - i) * c for i, c in enumerate(ctrl)), Vector())


def bezier_node(tree, ctrl_sockets):
    """Bezier Curve node fed by the given output sockets (2, 3 or 4 control points)."""
    node = group_node(tree, MODS["bezier_node"].build_group())
    node.inputs["Use P2 (Quadratic)"].default_value = len(ctrl_sockets) == 3
    node.inputs["Use P3 (Cubic)"].default_value = len(ctrl_sockets) == 4
    for i, sock in enumerate(ctrl_sockets):
        tree.links.new(sock, node.inputs[f"P{i}"])
    return node


def cubic_segments(curves):
    """Control points of each 2-knot Bezier spline: knot, right handle, left handle, knot."""
    pos, hl, hr = curves["position"], curves["handle_left"], curves["handle_right"]
    return [(pos[i], hr[i], hl[i + 1], pos[i + 1]) for i in range(0, len(pos), 2)]


class TestBezierCurve(unittest.TestCase):
    def test_degrees(self):
        random.seed(1)
        for degree in (1, 2, 3):
            with self.subTest(degree=degree):
                ctrl = [Vector([random.uniform(-3, 3) for _ in range(3)]) for _ in range(degree + 1)]
                obj, tree, join = new_tree()
                node = bezier_node(tree, [points_node(tree, c).outputs[0] for c in ctrl])
                tree.links.new(node.outputs[0], join.inputs[0])
                (seg,) = cubic_segments(evaluate(obj)["curves"])
                for k in range(11):
                    t = k / 10
                    self.assertLess((bernstein(list(seg), t) - bernstein(ctrl, t)).length, TOL, f"t = {t}")


class TestBezierConnectionHandles(unittest.TestCase):
    """C1/G1 join: Q1 = A_end + G1 * (n_in / n_out) * (A_end - A_prev)."""

    def test_all_degrees(self):
        c1 = MODS["bezier_c1_connection_node"]
        a_end, a_prev = Vector((4, 3, 1)), Vector((1, 0, 2))
        for cubic_in in (False, True):
            for cubic_out in (False, True):
                for g1 in (1.0, 0.5):
                    with self.subTest(cubic_in=cubic_in, cubic_out=cubic_out, g1=g1):
                        obj, tree, join = new_tree()
                        node = group_node(tree, c1.build_group())
                        tree.links.new(points_node(tree, a_end).outputs[0], node.inputs["A End"])
                        tree.links.new(points_node(tree, a_prev).outputs[0], node.inputs["A Prev"])
                        node.inputs["Input Is Cubic (Deg3)"].default_value = cubic_in
                        node.inputs["Output Is Cubic (Deg3)"].default_value = cubic_out
                        node.inputs["G1"].default_value = g1
                        tree.links.new(node.outputs[0], join.inputs[0])
                        got = all_positions(evaluate(obj))
                        self.assertEqual(len(got), 1)
                        n_in, n_out = (3 if cubic_in else 2), (3 if cubic_out else 2)
                        exp = a_end + g1 * n_in / n_out * (a_end - a_prev)
                        self.assertLess((got[0] - exp).length, TOL, f"got {got[0]}, expected {exp}")

    def test_join_is_c1(self):
        """Quadratic followed by a cubic whose P1 comes from the node: equal tangent vectors."""
        p = [Vector((0, 0, 0)), Vector((1, 0, 0)), Vector((4, 3, 0))]
        q2, q3 = Vector((7, 4, 0)), Vector((8, 2, 0))
        obj, tree, join = new_tree()
        pn = [points_node(tree, v) for v in p]
        handle = group_node(tree, MODS["bezier_c1_connection_node"].build_group())
        tree.links.new(pn[2].outputs[0], handle.inputs["A End"])
        tree.links.new(pn[1].outputs[0], handle.inputs["A Prev"])
        handle.inputs["Output Is Cubic (Deg3)"].default_value = True
        second = bezier_node(tree, [pn[2].outputs[0], handle.outputs[0],
                                    points_node(tree, q2).outputs[0], points_node(tree, q3).outputs[0]])
        tree.links.new(second.outputs[0], join.inputs[0])
        (seg,) = cubic_segments(evaluate(obj)["curves"])
        tangent_in = 2 * (p[2] - p[1])
        tangent_out = 3 * (seg[1] - seg[0])
        self.assertLess((tangent_in - tangent_out).length, TOL, f"{tangent_in} vs {tangent_out}")


class TestTransformationMatrix(unittest.TestCase):
    def test_row_major_entries(self):
        rows = [["1", "2", "0", "1"], ["0", "1", "3", "-2"], ["4", "0", "1", "0.5"], ["0", "0", "0", "1"]]
        obj, tree, join = new_tree()
        mat = group_node(tree, MODS["parametric_transformation_matrix_node"].build_group_from_expressions(
            *[e for row in rows for e in row]))
        pts = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 2, 3)]
        for p in pts:
            transform = tree.nodes.new("GeometryNodeTransform")
            transform.inputs["Mode"].default_value = "Matrix"
            tree.links.new(points_node(tree, p).outputs[0], transform.inputs["Geometry"])
            tree.links.new(mat.outputs[0], transform.inputs["Transform"])
            tree.links.new(transform.outputs[0], join.inputs[0])
        got = all_positions(evaluate(obj))
        m = Matrix([[float(x) for x in row] for row in rows])
        for p in pts:
            exp = (m @ Vector((*p, 1))).xyz
            self.assertLess(min((g - exp).length for g in got), TOL, f"M p for p = {p}")


class TestParametricCurve(unittest.TestCase):
    def test_parameter_range(self):
        obj, tree, join = new_tree()
        node = group_node(tree, MODS["parametric_curve_node"].build_group_from_expressions("cos(t)", "sin(t)", "t"))
        node.inputs["t Min"].default_value, node.inputs["t Max"].default_value = 0.0, math.pi
        node.inputs["Resolution"].default_value = 5
        tree.links.new(node.outputs[0], join.inputs[0])
        got = evaluate(obj)["curves"]["position"]
        exp = [Vector((math.cos(t), math.sin(t), t)) for t in (k * math.pi / 4 for k in range(5))]
        self.assertEqual(len(got), 5)
        for g, x in zip(got, exp):
            self.assertLess((g - x).length, TOL)


class TestParametricSurface(unittest.TestCase):
    def test_grid(self):
        obj, tree, join = new_tree()
        node = group_node(tree, MODS["parametric_surface_node"].build_group_from_expressions("u+2*v", "u*v", "v-u^2"))
        inputs = {"u Min": -1, "u Max": 2, "v Min": 0, "v Max": 1, "u Resolution": 4, "v Resolution": 3}
        for name, value in inputs.items():
            node.inputs[name].default_value = value
        tree.links.new(node.outputs[0], join.inputs[0])
        got = evaluate(obj)["mesh"]["position"]
        exp = [Vector((u + 2 * v, u * v, v - u * u)) for u in (-1, 0, 1, 2) for v in (0, 0.5, 1)]
        self.assertEqual(len(got), len(exp))
        for x in exp:
            self.assertLess(min((g - x).length for g in got), TOL, f"missing grid point {x}")


class TestCalculateSurface(unittest.TestCase):
    def test_parametric_curve(self):
        """Sweep of x = 1+t, y = t^2, z = -t by a rotation about z plus a translation."""
        rows = [["cos(s)", "-sin(s)", "0", "1"], ["sin(s)", "cos(s)", "0", "0"], ["0", "0", "1", "s"], ["0", "0", "0", "1"]]
        cs = MODS["calculate_surface_node"]
        obj, tree, join = new_tree()
        curve = group_node(tree, MODS["parametric_curve_node"].build_group_from_expressions("1+t", "t^2", "-t"))
        curve["x_expr"], curve["y_expr"], curve["z_expr"] = "1+t", "t^2", "-t"
        curve.inputs["t Min"].default_value, curve.inputs["t Max"].default_value = -1.0, 2.0
        mat = group_node(tree, MODS["parametric_transformation_matrix_node"].build_group_from_expressions(
            *[e for row in rows for e in row]))
        set_matrix_props(mat, rows)
        node = group_node(tree, cs.build_group())
        tree.links.new(curve.outputs[0], node.inputs["Curve Geometry"])
        tree.links.new(mat.outputs[0], node.inputs["Matrix"])
        node.inputs["s Min"].default_value, node.inputs["s Max"].default_value = 0.0, 3.0
        node.inputs["Resolution"].default_value = 5
        result, reports, surface = bake_surface(cs, tree, node)
        self.assertEqual(result, {"FINISHED"}, reports)
        got = [Vector(v.co) for v in surface.data.vertices]
        for i_s in range(50):
            s = 3.0 * i_s / 49
            for i_t in range(5):
                t = -1.0 + 3.0 * i_t / 4
                x, y, z = 1 + t, t * t, -t
                exp = Vector((math.cos(s) * x - math.sin(s) * y + 1, math.sin(s) * x + math.cos(s) * y, z + s))
                self.assertLess((got[i_s * 5 + i_t] - exp).length, 1e-4, f"s = {s}, t = {t}")

    def test_bezier_with_connection_handle(self):
        """A Bezier curve whose P1 comes from Bezier Connection Handles; identity sweep gives the curve."""
        cs = MODS["calculate_surface_node"]
        identity = [["1", "0", "0", "0"], ["0", "1", "0", "0"], ["0", "0", "1", "0"], ["0", "0", "0", "1"]]
        p1, p2, q2, q3 = Vector((1, 0, 0)), Vector((4, 3, 0)), Vector((7, 4, 0)), Vector((8, 2, 0))
        obj, tree, join = new_tree()
        pn = [points_node(tree, v) for v in (p1, p2, q2, q3)]
        handle = group_node(tree, MODS["bezier_c1_connection_node"].build_group())
        tree.links.new(pn[1].outputs[0], handle.inputs["A End"])
        tree.links.new(pn[0].outputs[0], handle.inputs["A Prev"])
        handle.inputs["Output Is Cubic (Deg3)"].default_value = True
        curve = bezier_node(tree, [pn[1].outputs[0], handle.outputs[0], pn[2].outputs[0], pn[3].outputs[0]])
        mat = group_node(tree, MODS["parametric_transformation_matrix_node"].build_group_from_expressions(
            *[e for row in identity for e in row]))
        set_matrix_props(mat, identity)
        node = group_node(tree, cs.build_group())
        tree.links.new(curve.outputs[0], node.inputs["Curve Geometry"])
        tree.links.new(mat.outputs[0], node.inputs["Matrix"])
        node.inputs["Resolution"].default_value = 11
        result, reports, surface = bake_surface(cs, tree, node)
        self.assertEqual(result, {"FINISHED"}, reports)
        ctrl = [p2, p2 + 2 / 3 * (p2 - p1), q2, q3]
        got = [Vector(v.co) for v in surface.data.vertices][:11]
        for k, g in enumerate(got):
            self.assertLess((g - bernstein(ctrl, k / 10)).length, 1e-4, f"t = {k / 10}")


class TestPlane(unittest.TestCase):
    def test_point_and_normal(self):
        obj, tree, join = new_tree()
        node = group_node(tree, MODS["plane_node"].build_plane_from_point_normal_group())
        point, normal = Vector((1, 2, -1)), Vector((1, -1, 2))
        node.inputs["Point"].default_value = point
        node.inputs["Normal"].default_value = normal
        node.inputs["Size"].default_value = 4.0
        tree.links.new(node.outputs[0], join.inputs[0])
        got = evaluate(obj)["mesh"]["position"]
        for g in got:
            self.assertAlmostEqual(normal.normalized().dot(g - point), 0.0, delta=TOL)
        centroid = sum(got, Vector()) / len(got)
        self.assertLess((centroid - point).length, TOL)


class TestVectorArrow(unittest.TestCase):
    def test_arrow_spans_start_to_start_plus_vector(self):
        """The arrow must start at Start and its tip must be exactly at Start + Vector, also for short vectors."""
        for vector in (Vector((0, 2, 2)), Vector((0.2, 0, 0.2))):
            with self.subTest(vector=vector):
                obj, tree, join = new_tree()
                node = group_node(tree, MODS["vector_arrow_node"].build_vector_arrow_group())
                start = Vector((1, 1, 0))
                node.inputs["Start"].default_value = start
                node.inputs["Vector"].default_value = vector
                tree.links.new(node.outputs[0], join.inputs[0])
                along = [(g - start).dot(vector.normalized()) for g in evaluate(obj)["mesh"]["position"]]
                self.assertAlmostEqual(min(along), 0.0, delta=1e-3, msg="arrow does not start at Start")
                self.assertAlmostEqual(max(along), vector.length, delta=1e-3, msg="arrow tip is not at Start + Vector")


class _Layout:
    """Stand-in for UILayout: accepts every call and records labels."""

    def __init__(self):
        self.labels = []

    def label(self, text="", **_):
        self.labels.append(text)

    def __getattr__(self, name):
        return lambda *args, **kwargs: self


class TestParametricSurfaceLegacy(unittest.TestCase):
    """Nodes saved by v1.0.x keep the expressions as node custom properties and have no settings record."""

    EXPRS = ("u", "v", "u*v")

    def legacy_tree(self):
        ps = MODS["parametric_surface_node"]
        obj, tree, join = new_tree()
        node = group_node(tree, ps.build_group_from_expressions(*self.EXPRS))
        node["x_expr"], node["y_expr"], node["z_expr"] = self.EXPRS
        tree.links.new(node.outputs[0], join.inputs[0])
        tree.nodes.active = node
        return tree, node

    def test_panel_draw_does_not_write(self):
        ps = MODS["parametric_surface_node"]
        tree, node = self.legacy_tree()
        records = getattr(tree, ps.SETTINGS_COLLECTION)
        self.assertEqual(len(records), 0)
        layout = _Layout()
        context = SimpleNamespace(space_data=SimpleNamespace(edit_tree=tree), active_node=node)
        ps.NODE_PT_parametric_surface.draw(SimpleNamespace(layout=layout), context)
        self.assertEqual(len(records), 0, "draw() created a settings record (forbidden in Blender UI drawing)")
        self.assertIn(f"z(u,v) = {self.EXPRS[2]}", layout.labels)

    def test_migrated_on_load(self):
        ps = MODS["parametric_surface_node"]
        tree, node = self.legacy_tree()
        tree_name, node_name = tree.name, node.name
        path = Path(tempfile.mkdtemp()) / "legacy.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(path))
        bpy.ops.wm.open_mainfile(filepath=str(path))
        records = getattr(bpy.data.node_groups[tree_name], ps.SETTINGS_COLLECTION)
        record = next((r for r in records if r.node_name == node_name), None)
        self.assertIsNotNone(record, "no settings record after loading a legacy file")
        self.assertEqual((record.x_expr, record.y_expr, record.z_expr), self.EXPRS)
