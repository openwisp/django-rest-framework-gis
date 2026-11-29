"""Check the shared CI and focused-test entry point."""

import contextlib
import io
import json
import os
import runpy
import subprocess
import sys
import unittest
from unittest.mock import patch


class TestRunner(unittest.TestCase):
    def test_full_suite_runs_tox_and_combines_coverage(self):
        with patch.object(sys, "argv", ["runtests"]):
            with patch("subprocess.run") as run:
                with self.assertRaises(SystemExit) as exit_error:
                    runpy.run_path("runtests", run_name="__main__")
        self.assertEqual(exit_error.exception.code, 0)
        self.assertEqual(
            [call.args[0] for call in run.call_args_list],
            [["tox"], ["coverage", "combine"], ["coverage", "xml"]],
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
                environment: {"deps": ["Django~=6.1.0", "-r requirements-test.txt"]}
            }
        }
        with patch.dict(os.environ, {"TOXENV": environment}):
            with patch("subprocess.check_output", return_value=json.dumps(config)):
                with patch("subprocess.run") as install:
                    runpy.run_path("install-review-deps.py", run_name="__main__")
        self.assertEqual(
            install.call_args.args[0][-5:],
            ["-e", ".", "Django~=6.1.0", "-r", "requirements-test.txt"],
        )
