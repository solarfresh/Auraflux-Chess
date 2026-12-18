"""Compile the Chess API packages with Cython for production deployment.

The production Docker image builds with AURAFLUX_CYTHON_PRODUCTION=1: every
compiled module's .py source (and the generated .c) is removed after its .so
is verified to exist, so the runtime image ships compiled extensions instead
of source for those modules. Without that variable the sources are kept, so
running this script in a development checkout cannot delete them.

Modules that Django or tooling introspects from source stay as .py:
__init__.py, apps.py, models.py, settings.py, and everything under
migrations/. manage.py is not part of a package and is never compiled.
"""

import glob
import os
import shutil

from Cython.Build import cythonize
from setuptools import setup

PACKAGE_LIST = [
    "agents",
    "canvases",
    "core",
    "embeddings",
    "iam",
    "messaging",
    "projects",
    "realtime",
    "repositories",
    "services",
]

# Source files kept as .py in the production image because Django app
# loading, model/migration introspection, or settings handling reads them.
KEEP_SOURCE = {"__init__.py", "apps.py", "models.py", "settings.py"}

CURRENT_PATH = os.path.dirname(os.path.abspath(__file__))


def collect_sources():
    sources = []
    for package in PACKAGE_LIST:
        for root, dirs, fnames in os.walk(os.path.join(CURRENT_PATH, package)):
            if "migrations" in dirs:
                dirs.remove("migrations")
            if "__pycache__" in dirs:
                dirs.remove("__pycache__")
            for fname in sorted(fnames):
                if not fname.endswith(".py") or fname in KEEP_SOURCE:
                    continue
                if fname.startswith("test_") or fname.endswith("_test.py"):
                    continue
                sources.append(os.path.join(root, fname))
    return sources


SOURCES = collect_sources()

setup(
    name="auraflux_chess",
    ext_modules=cythonize(
        SOURCES,
        compiler_directives={
            "language_level": "3",
            "binding": True,
            "annotation_typing": False,
        },
    ),
)

if os.environ.get("AURAFLUX_CYTHON_PRODUCTION") == "1":
    # Verify every compiled extension exists before removing any source,
    # so a failed compile cannot leave the image without the module.
    missing = [
        source
        for source in SOURCES
        if not glob.glob(os.path.splitext(source)[0] + ".*.so")
    ]
    if missing:
        raise SystemExit(f"Compiled extension missing for: {missing}")

    for source in SOURCES:
        os.remove(source)
        generated_c = os.path.splitext(source)[0] + ".c"
        if os.path.exists(generated_c):
            os.remove(generated_c)

    shutil.rmtree(os.path.join(CURRENT_PATH, "build"), ignore_errors=True)
    for root, dirs, _ in os.walk(CURRENT_PATH):
        if "__pycache__" in dirs:
            shutil.rmtree(os.path.join(root, "__pycache__"), ignore_errors=True)
            dirs.remove("__pycache__")

    # The build script itself is not needed at runtime.
    os.remove(os.path.abspath(__file__))
else:
    print(
        "AURAFLUX_CYTHON_PRODUCTION is not set; compiled extensions were "
        "built in place and .py sources were kept."
    )
