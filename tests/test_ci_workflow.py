"""Check that parallel coverage uploads have distinct matrix flags."""

import re
import unittest
from pathlib import Path

import yaml


class CoverallsFlagsTest(unittest.TestCase):
    def test_each_matrix_job_has_a_unique_flag(self):
        workflow_path = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"
        workflow = yaml.safe_load(workflow_path.read_text())
        build = workflow["jobs"]["test"]
        matrix = build["strategy"]["matrix"]["include"]
        self.assertTrue(matrix, "Coverage matrix must not be empty")
        upload = next(
            step for step in build["steps"] if step.get("name") == "Upload Coverage"
        )
        flag = upload["with"]["flag-name"]
        expression = re.search(r"\$\{\{\s*matrix\.([\w-]+)\s*\}\}", flag)
        self.assertIsNotNone(expression, "Coverage flag must reference a matrix entry")
        key = expression.group(1)
        self.assertTrue(
            all(entry.get(key) for entry in matrix), f"Missing matrix field: {key}"
        )
        flags = [entry[key] for entry in matrix]
        self.assertEqual(len(flags), len(set(flags)), "Coverage flags must be unique")
