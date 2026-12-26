"""What floorreport must always do, whatever the story. Run on every pull request, with `python3 -I`, in a fresh merged checkout.

The check refuses this file above 60 lines, so it can't grow with the stories: to add a promise to a full list, drop or
combine another. Promise what users rely on, never details that change on purpose, such as the version or the wording.
It must pass on main at all times. To change a promise, let it accept the old or the new behaviour, merge the story, then drop the old.
Never import the branch's code here: it could end this script with a pass. Run it as a program.
"""
import json, pathlib, subprocess, sys, tempfile

tmp = pathlib.Path(tempfile.mkdtemp())
row = {"model": "m1", "started": "2026-01-01T00:00:00Z", "ended": "2026-01-01T00:01:00Z"}
rows = [("A", 1, "RETRY"), ("A", 2, "PASS"), ("B", 1, "PASS"), ("C", 1, "FAIL")]
(tmp / "good").write_text("".join(json.dumps({**row, "story": s, "attempt": n, "verdict": v}) + "\n" for s, n, v in rows))
(tmp / "bad").write_text("not json\n")


def run(*args):
    p = subprocess.run([sys.executable, "-B", "-m", "floorreport", *map(str, args)], text=True, capture_output=True, timeout=20)
    return p.returncode, p.stdout, p.stderr


def promise(what, kept, got):
    if not kept:
        sys.exit(f"{what}. Got exit {got[0]}, stdout {got[1][:300]!r}, stderr {got[2][-300:]!r}")


got = run(tmp / "good")
promise("A good log gives a text report with 3 stories, 2 landed, 4 attempts",
        got[0] == 0 and {"Stories: 3", "Landed: 2", "Attempts: 4"} <= set(got[1].splitlines()), got)
got = run(tmp / "good", "--json", "--html", tmp / "page.html")
try:
    same = {"stories": 3, "landed": 2, "attempts": 4}.items() <= json.loads(got[1]).items()
except (ValueError, AttributeError):
    same = False
promise("--json gives the same numbers as one JSON object", got[0] == 0 and same, got)
page = tmp / "page.html"
promise("--html writes a page", page.is_file() and "<html" in page.read_text().lower(), got)
for what, args in [("no log", []), ("a missing log", [tmp / "none"]), ("a log with a bad line", [tmp / "bad"])]:
    got = run(*args)
    promise(f"Called with {what}, it exits 2, explains itself on stderr and prints no report",
            got[0] == 2 and not got[1] and got[2] and "Traceback" not in got[2], got)
print("ok")
