"""Check CI coverage flags and APT cache setup."""

import os
import re
import subprocess
import tempfile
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


class AptCacheTest(unittest.TestCase):
    def test_apt_cache_is_configured_before_dependency_installation(self):
        workflow_path = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"
        steps = yaml.safe_load(workflow_path.read_text())["jobs"]["test"]["steps"]
        by_name = {step.get("name"): step for step in steps}
        prepare = by_name["Prepare APT cache"]
        cache = by_name["Cache APT downloads"]
        install = by_name["Install Dependencies"]
        self.assertLess(steps.index(prepare), steps.index(cache))
        self.assertLess(steps.index(cache), steps.index(install))
        self.assertEqual(cache["with"]["path"], "~/.cache/apt-ci/staging/*.deb")
        self.assertIn("steps.platform.outputs.image_version", cache["with"]["key"])

    def test_apt_cache_setup_retains_downloads_in_the_cached_directory(self):
        workflow_path = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"
        steps = yaml.safe_load(workflow_path.read_text())["jobs"]["test"]["steps"]
        prepare = next(
            step for step in steps if step.get("name") == "Prepare APT cache"
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sudo = root / "sudo"
            sudo.write_text('#!/bin/sh\ncat > "$APT_CONFIG"\n')
            sudo.chmod(0o755)
            config = root / "apt.conf"
            subprocess.run(
                ["bash", "-e", "-c", prepare["run"]],
                env={
                    **os.environ,
                    "HOME": directory,
                    "PATH": f"{directory}:{os.environ['PATH']}",
                    "APT_CONFIG": str(config),
                },
                check=True,
                capture_output=True,
            )
            self.assertTrue((root / ".cache/apt-ci/staging/partial").is_dir())
            self.assertEqual(
                config.read_text(),
                f'Dir::Cache::archives "{directory}/.cache/apt-ci/staging/";\n'
                'Binary::apt::APT::Keep-Downloaded-Packages "true";\n',
            )


class ComposeTest(unittest.TestCase):
    def test_compose_uses_the_shared_test_entrypoint(self):
        root = Path(__file__).resolve().parents[1]
        compose = yaml.safe_load((root / "docker-compose.yml").read_text())
        service = compose["services"]["test"]
        self.assertIn("./runtests django_restframework_gis_tests", service["command"])
        self.assertNotIn("manage.py test", service["command"])
        self.assertIn("./runtests:/project/runtests", service["volumes"])
        self.assertIn("./run-qa-checks:/project/run-qa-checks", service["volumes"])
