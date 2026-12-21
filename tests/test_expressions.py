"""The expression parsers must follow the usual precedence rules: unary minus binds less than ^.

Each node has its own copy of the parser that builds Math nodes, and Calculate Surface has a Python
evaluator: all of them are checked against Python's own evaluation.
"""
import math
import re
import unittest

from mathutils import Vector

import helpers
from helpers import evaluate, group_node, new_tree, points_node

MODS = None  # set by run_tests.py

EXPRESSIONS = [
    "t", "2*t+3", "-t", "t^2", "-t^2", "1-t^2", "1+-t^2", "-2^2", "2^-t", "t^3", "2^t^2",
    "2*(1-t)^3", "t/2/2", "1-t-t", "-t*t", "2*-t", "-(t+1)", "sin(t)*cos(2*t)", "-sin(t)",
    "cos(t)-t*sin(t)", "pi*t", "e^t", "sqrt(t+3)", "abs(-t)", "min(t,0.5)", "3*t*(1-t)^2",
    "-t+1", "-t-1", "-t^2+1", "-2*t+3", "2^-t+1", "-sin(t)+1", "(-t)^2",
]
T_VALUES = [-1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5]
TOL = 1e-4

PY_NAMES = {"sin": math.sin, "cos": math.cos, "tan": math.tan, "sqrt": math.sqrt, "abs": abs,
            "exp": math.exp, "ln": math.log, "min": min, "max": max, "pi": math.pi, "e": math.e}


def expected(expr, t):
    return eval(expr.replace("^", "**"), {"__builtins__": {}}, {**PY_NAMES, "t": t})


def rename_variable(expr, name):
    return re.sub(r"\bt\b", name, expr)


class TestParametricCurveParser(unittest.TestCase):
    def test_expressions(self):
        pc = MODS["parametric_curve_node"]
        for expr in EXPRESSIONS:
            with self.subTest(expr=expr):
                obj, tree, join = new_tree()
                node = group_node(tree, pc.build_group_from_expressions(expr, "0", "0"))
                node.inputs["t Min"].default_value = T_VALUES[0]
                node.inputs["t Max"].default_value = T_VALUES[-1]
                node.inputs["Resolution"].default_value = len(T_VALUES)
                tree.links.new(node.outputs[0], join.inputs[0])
                got = [p.x for p in evaluate(obj)["curves"]["position"]]
                exp = [expected(expr, t) for t in T_VALUES]
                self.assertEqual(len(got), len(exp))
                for t, g, x in zip(T_VALUES, got, exp):
                    self.assertAlmostEqual(g, x, delta=TOL, msg=f"x(t) = {expr} at t = {t}")


class TestParametricSurfaceParser(unittest.TestCase):
    def test_expressions(self):
        ps = MODS["parametric_surface_node"]
        for expr in EXPRESSIONS:
            with self.subTest(expr=expr):
                obj, tree, join = new_tree()
                node = group_node(tree, ps.build_group_from_expressions(rename_variable(expr, "u"), "0", "v"))
                inputs = {"u Min": T_VALUES[0], "u Max": T_VALUES[-1], "v Min": 0.0, "v Max": 1.0,
                          "u Resolution": len(T_VALUES), "v Resolution": 2}
                for name, value in inputs.items():
                    node.inputs[name].default_value = value
                tree.links.new(node.outputs[0], join.inputs[0])
                got = sorted(round(p.x, 6) for p in evaluate(obj)["mesh"]["position"] if abs(p.z) < 1e-9)
                exp = sorted(round(expected(expr, t), 6) for t in T_VALUES)
                self.assertEqual(len(got), len(exp))
                for g, x in zip(got, exp):
                    self.assertAlmostEqual(g, x, delta=TOL, msg=f"x(u, v) = {rename_variable(expr, 'u')}")


class TestTransformationMatrixParser(unittest.TestCase):
    def test_expressions(self):
        pm = MODS["parametric_transformation_matrix_node"]
        for expr in EXPRESSIONS:
            with self.subTest(expr=expr):
                obj, tree, join = new_tree()
                entries = ["1", "0", "0", rename_variable(expr, "s"), "0", "1", "0", "0",
                           "0", "0", "1", "0", "0", "0", "0", "1"]
                matrices = []
                for t in T_VALUES:
                    mat = group_node(tree, pm.build_group_from_expressions(*entries))
                    mat.inputs["s"].default_value = t
                    transform = tree.nodes.new("GeometryNodeTransform")
                    transform.inputs["Mode"].default_value = "Matrix"
                    tree.links.new(points_node(tree, (0, 0, 0)).outputs[0], transform.inputs["Geometry"])
                    tree.links.new(mat.outputs[0], transform.inputs["Transform"])
                    tree.links.new(transform.outputs[0], join.inputs[0])
                    matrices.append(mat)
                got = sorted(round(p.x, 6) for p in evaluate(obj)["pointcloud"]["position"])
                exp = sorted(round(expected(expr, t), 6) for t in T_VALUES)
                for g, x in zip(got, exp):
                    self.assertAlmostEqual(g, x, delta=TOL, msg=f"m03(s) = {rename_variable(expr, 's')}")


class TestCalculateSurfaceEvaluator(unittest.TestCase):
    def test_expressions(self):
        cs = MODS["calculate_surface_node"]
        for expr in EXPRESSIONS:
            with self.subTest(expr=expr):
                rpn = cs.to_rpn(expr)
                for t in T_VALUES:
                    self.assertAlmostEqual(cs.eval_rpn(rpn, {"t": t}), expected(expr, t), delta=TOL,
                                           msg=f"{expr} at t = {t}")
