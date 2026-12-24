"""Ecosite API."""
import os

# OpenBLAS reserves memory per core. The matrices here are tiny, so one thread is enough.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
