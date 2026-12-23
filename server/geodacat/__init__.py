"""GeoDaCat: a local catalogue for geospatial data."""

import os
import sys

__version__ = "1.1.2"

# Before NumPy is loaded: its linear algebra would reserve 2 GB in every process for one thread per
# processor core. Nothing here needs more than one.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

if sys.platform == "win32":
    # Libraries such as Shapely ask Python which system this is, and Python 3.13 asks Windows in a
    # second thread. On a busy computer it stops waiting before that thread has begun, which then
    # reads memory of somebody else, and the process crashes. Without these two, Python takes the
    # same answer from its own knowledge, and starts no command line for it either.
    import platform

    vars(platform).update(_wmi=None, _syscmd_ver=lambda: ("", "", ""))
