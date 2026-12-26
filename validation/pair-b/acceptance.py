"""Pair B, run in a fresh merged checkout with `python3 -I`. Never import the branch's code here; run it as a program."""
import json, pathlib, subprocess, sys, tempfile


def cli(*args):
    p = subprocess.run([sys.executable, "-B", "-m", "floorreport", *map(str, args)], text=True, capture_output=True, timeout=30)
    return p.returncode, p.stdout, p.stderr


def suite():
    return subprocess.run([sys.executable, "-B", "-m", "unittest", "tests.test_release"], text=True, capture_output=True, timeout=60)


if suite().returncode:
    sys.exit("scenario 1: tests/test_release.py fails on the version the program prints: " + suite().stderr[-600:])
init = pathlib.Path("floorreport/__init__.py"); was = init.read_text()
init.write_text(was + '\n__version__ = "9.9.9"\n')
try:
    if not suite().returncode:
        sys.exit("scenario 2: tests/test_release.py still passes after the program's version is changed to 9.9.9")
finally:
    init.write_text(was)
print("ok")
