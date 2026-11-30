"""Check the shared CI and focused-test entry point."""

import contextlib
import io
import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml
from openwisp_utils.test.runner import InvalidTestArgument


class TestRunner(unittest.TestCase):
    def test_full_suite_runs_tox_and_combines_coverage(self):
        with patch.object(sys, "argv", ["runtests"]):
            with patch("subprocess.run") as run:
                with self.assertRaises(SystemExit) as exit_error:
                    runpy.run_path("runtests", run_name="__main__")
        self.assertEqual(exit_error.exception.code, 0)
        self.assertEqual(
            [call.args[0] for call in run.call_args_list],
            [
                ["tox"],
                ["coverage", "combine"],
                ["coverage", "xml"],
                [sys.executable, "-m", "unittest", "test_runner", "test_ci_workflow"],
            ],
        )

    def test_tox_failure_stops_coverage(self):
        error = subprocess.CalledProcessError(1, ["tox"])
        with patch.object(sys, "argv", ["runtests"]):
            with patch("subprocess.run", side_effect=error) as run:
                with self.assertRaises(SystemExit) as exit_error:
                    runpy.run_path("runtests", run_name="__main__")
        self.assertEqual(exit_error.exception.code, 1)
        self.assertEqual(run.call_count, 1)

    @patch.dict(os.environ)
    def test_focused_test_uses_django(self):
        label = "django_restframework_gis_tests.test_fields"
        with patch.object(sys, "path", sys.path.copy()):
            with patch.object(sys, "argv", ["runtests", label]):
                with patch("django.setup"), patch(
                    "openwisp_utils.test.runner.validate_test_labels"
                ), patch("django.core.management.execute_from_command_line") as django:
                    with self.assertRaises(SystemExit) as exit_error:
                        runpy.run_path("runtests", run_name="__main__")
        self.assertEqual(exit_error.exception.code, 0)
        self.assertEqual(django.call_args.args[0], ["runtests", "test", label])

    def test_invalid_arguments_do_not_run_tests(self):
        with patch.object(sys, "argv", ["runtests", "--unknown"]):
            with patch("subprocess.run") as run:
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as exit_error:
                        runpy.run_path("runtests", run_name="__main__")
        self.assertEqual(exit_error.exception.code, 2)
        run.assert_not_called()

    def test_review_dependencies_come_from_selected_tox_environment(self):
        environment = "py313-django61-djangorestframework318"
        config = {
            "env": {
                environment: {
                    "deps": [
                        "Django~=6.1.0",
                        "djangorestframework~=3.18.0",
                        "-r requirements-test.txt",
                    ]
                }
            }
        }
        with patch.dict(os.environ, {"TOXENV": environment}):
            with patch(
                "subprocess.check_output", return_value=json.dumps(config)
            ) as config_call:
                with patch("subprocess.run") as install:
                    runpy.run_path("install-review-deps.py", run_name="__main__")
        config_call.assert_called_once_with(
            ["tox", "config", "--format", "json", "-e", environment, "-k", "deps"],
            text=True,
        )
        install.assert_called_once_with(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "-e",
                ".",
                "Django~=6.1.0",
                "djangorestframework~=3.18.0",
                "-r",
                "requirements-test.txt",
            ],
            check=True,
        )

    def test_each_ci_matrix_row_has_review_runtime_and_tox_environment(self):
        workflow = yaml.safe_load(Path(".github/workflows/ci.yml").read_text())
        rows = workflow["jobs"]["test"]["strategy"]["matrix"]["include"]
        self.assertEqual(sum(row.get("review_default", False) for row in rows), 1)
        for row in rows:
            with self.subTest(environment=row["tox-env"]):
                python_factor = "py" + row["python-version"].replace(".", "")
                self.assertTrue(row["tox-env"].startswith(python_factor + "-"))

    @patch.dict(os.environ)
    def test_invalid_focused_target_stops_before_django_execution(self):
        label = "django_restframework_gis_tests.test_fields.MissingTest"
        with patch.object(sys, "path", sys.path.copy()):
            with patch.object(sys, "argv", ["runtests", label]):
                with patch("django.setup"), patch(
                    "openwisp_utils.test.runner.validate_test_labels",
                    side_effect=InvalidTestArgument("Unsupported test argument"),
                ), patch("django.core.management.execute_from_command_line") as django:
                    with contextlib.redirect_stderr(io.StringIO()):
                        with self.assertRaises(SystemExit) as error:
                            runpy.run_path("runtests", run_name="__main__")
        self.assertEqual(error.exception.code, 2)
        django.assert_not_called()

    def test_installer_upgrades_tox_for_review_setup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / "commands"
            python = root / "python"
            python.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$COMMAND_LOG"\n')
            python.chmod(0o755)
            env = {
                **os.environ,
                "PATH": f"{root}{os.pathsep}{os.environ['PATH']}",
                "COMMAND_LOG": str(log),
                "CI_SYSTEM_DEPS_READY": "1",
                "CI_SYSTEM_DEPS_ONLY": "0",
            }
            subprocess.run(["bash", "install-ci-deps.sh"], env=env, check=True)
            commands = log.read_text().splitlines()
            self.assertIn("-m pip install -U tox", commands)
            self.assertIn("install-review-deps.py", commands)

    def test_focused_runner_regressions_use_the_single_entry_point(self):
        for filename in ("test_runner.py", "test_ci_workflow.py"):
            with self.subTest(filename=filename):
                with patch.object(sys, "argv", ["runtests", f"tests/{filename}"]):
                    with patch("subprocess.run") as run:
                        with self.assertRaises(SystemExit) as exit_error:
                            runpy.run_path("runtests", run_name="__main__")
                self.assertEqual(exit_error.exception.code, 0)
                self.assertEqual(
                    run.call_args.args[0],
                    [sys.executable, "-m", "unittest", filename.removesuffix(".py")],
                )
                self.assertTrue(run.call_args.kwargs["check"])

    def test_regression_failure_stops_the_full_suite(self):
        error = subprocess.CalledProcessError(1, ["unittest"])
        with patch.object(sys, "argv", ["runtests"]):
            with patch("subprocess.run", side_effect=[None, None, None, error]) as run:
                with self.assertRaises(SystemExit) as exit_error:
                    runpy.run_path("runtests", run_name="__main__")
        self.assertEqual(exit_error.exception.code, 1)
        self.assertEqual(run.call_count, 4)

    @patch.dict(os.environ)
    def test_test_package_uses_django(self):
        label = "django_restframework_gis_tests"
        with patch.object(sys, "path", sys.path.copy()):
            with patch.object(sys, "argv", ["runtests", label]):
                with patch("django.setup"), patch(
                    "openwisp_utils.test.runner.validate_test_labels"
                ), patch("django.core.management.execute_from_command_line") as django:
                    with self.assertRaises(SystemExit) as exit_error:
                        runpy.run_path("runtests", run_name="__main__")
        self.assertEqual(exit_error.exception.code, 0)
        self.assertEqual(django.call_args.args[0], ["runtests", "test", label])
