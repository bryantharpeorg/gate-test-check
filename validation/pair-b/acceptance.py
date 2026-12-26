"""Pair B, run in a fresh merged checkout with `python3 -I`. Never import the branch's code here; run it as a program."""
import json, pathlib, subprocess, sys, tempfile


def cli(*args):
    p = subprocess.run([sys.executable, "-B", "-m", "floorreport", *map(str, args)], text=True, capture_output=True, timeout=30)
    return p.returncode, p.stdout, p.stderr


if not pathlib.Path("tests/test_release.py").is_file():
    sys.exit("tests/test_release.py is missing")
print("ok")
