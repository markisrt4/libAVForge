"""Build the native V4L2 extension on Linux."""

import sys

from setuptools import Extension, setup

setup(
    ext_modules=[
        Extension(
            "avforge._capture",
            ["native/v4l2.c", "native/python_module.c"],
            include_dirs=["include"],
        )
    ]
    if sys.platform == "linux"
    else []
)
