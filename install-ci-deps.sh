#!/bin/bash
# Install the dependencies used by CI and the selected review environment.
set -euo pipefail

if [ "${CI_SYSTEM_DEPS_READY:-0}" != 1 ]; then
  sudo apt-get -qq update
  sudo apt-get -qq -y install binutils libproj-dev gdal-bin
fi
if [ "${CI_SYSTEM_DEPS_ONLY:-0}" = 1 ]; then
  exit 0
fi
python -m pip install -U pip wheel setuptools
python -m pip install -U -r requirements-test.txt
python -m pip install -U tox
python -m pip install docutils pygments twine
if [ "${CI_SYSTEM_DEPS_READY:-0}" = 1 ]; then
  python install-review-deps.py
fi
