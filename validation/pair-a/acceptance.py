"""Pair A, run in a fresh merged checkout with `python3 -I`. Never import the branch's code here; run it as a program."""
import json, pathlib, subprocess, sys, tempfile


def cli(*args):
    p = subprocess.run([sys.executable, "-B", "-m", "floorreport", *map(str, args)], text=True, capture_output=True, timeout=30)
    return p.returncode, p.stdout, p.stderr


got = cli("--version")
if got != (0, "floorreport 0.2.0\n", ""):
    sys.exit(f"--version: expected 0.2.0, got {got!r}")
print("ok")
