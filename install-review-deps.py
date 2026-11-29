#!/usr/bin/env python3
"""Install the selected CI tox dependencies into the AI review environment.

Focused review tests run outside tox, so they need the selected matrix
dependencies installed in the review environment.
"""

import json
import os
import shlex
import subprocess
import sys


def main():
    environment = os.environ["TOXENV"]
    config = subprocess.check_output(
        ["tox", "config", "--format", "json", "-e", environment, "-k", "deps"],
        text=True,
    )
    dependencies = json.loads(config)["env"][environment]["deps"]
    # tox resolves factor-specific requirements; keep them in tox.ini only.
    arguments = []
    for dependency in dependencies:
        arguments.extend(shlex.split(dependency))
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-e", ".", *arguments],
        check=True,
    )


if __name__ == "__main__":
    main()
