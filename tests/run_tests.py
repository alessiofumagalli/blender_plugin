"""Run the headless plug-in tests inside Blender.

    blender -b --factory-startup --python-exit-code 1 --python tests/run_tests.py

Exits with a non-zero code if any test fails.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import helpers  # noqa: E402
import test_expressions  # noqa: E402
import test_nodes  # noqa: E402

mods = helpers.load_plugins()
test_expressions.MODS = mods
test_nodes.MODS = mods

loader = unittest.TestLoader()
suite = unittest.TestSuite([loader.loadTestsFromModule(test_expressions), loader.loadTestsFromModule(test_nodes)])
result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
print(f"[tests] run={result.testsRun} failures={len(result.failures)} errors={len(result.errors)}")
if not result.wasSuccessful():
    raise SystemExit(1)
