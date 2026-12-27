"""Writes Ergane's answers into tests/recorded.json, for the cases that are listed there.

    PYTHON parity/record.py ERGANE
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ERGANE, HERE = Path(sys.argv[1]).resolve(), Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tests"), str(ERGANE)]
sys.dont_write_bytecode = True

import support  # noqa: E402
from compare import from_ergane  # noqa: E402

MANIFEST = 'version: 2\nruntime: bwrap\ngates:\n  test: "python -m unittest"\n'
RECORDED = HERE.parent / "tests" / "recorded.json"
cases = json.loads(RECORDED.read_text(encoding="utf-8"))
for case in cases:
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)  # Ergane leaves an empty `.ergane` in the folder it is started in
        repo = Path(tmp).resolve() / "repo"
        support.example(repo)
        if case.get("settings", True):
            (repo / "ergane.yaml").write_text(MANIFEST)
        support.commit(repo)
        support.git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        support.git(repo, "remote", "add", "origin", "/nonexistent")
        for path, old, new in case["edits"]:
            support.edit(repo, path, old, new)
        rows, _ = from_ergane(repo / support.SPEC, repo)
        case["ergane"] = [{"rule": r.rule, "level": r.level, "place": r.place, "key": r.key, "text": r.text.replace(str(repo), "REPO")}
                          for r in rows if r.level != "skipped"]
    os.chdir("/")
RECORDED.write_text(json.dumps(cases, indent=1) + "\n", encoding="utf-8")
print(f"{len(cases)} cases, {sum(len(case['ergane']) for case in cases)} findings")
