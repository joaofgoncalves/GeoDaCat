"""GeoDaCat: a local catalogue for geospatial data."""

import os

__version__ = "0.20.0"

# Before NumPy is loaded: its linear algebra would reserve 2 GB in every process for one thread per
# processor core. Nothing here needs more than one.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
