"""US7, run in a fresh merged checkout with `python3 -I`. Never import the branch's code here; run it as a program."""
import json, pathlib, subprocess, sys, tempfile


def cli(*args):
    p = subprocess.run([sys.executable, "-B", "-m", "floorreport", *map(str, args)], text=True, capture_output=True, timeout=30)
    return p.returncode, p.stdout, p.stderr


def need(ok, scenario, said):
    if not ok:
        sys.exit(f"scenario {scenario}: {said}")


tmp = pathlib.Path(tempfile.mkdtemp()); log = tmp / "log"
rows = [("A", 1, "alpha", "RETRY"), ("A", 2, "beta", "PASS"), ("B", 1, "alpha", "PASS")]
log.write_text("".join(json.dumps({"story": s, "attempt": n, "model": m, "verdict": v, "started": "2026-01-01T00:00:00Z",
                                   "ended": "2026-01-01T00:01:00Z"}) + "\n" for s, n, m, v in rows))

rc, out, err = cli(log, "--model", "beta")
need(rc == 0 and "Attempts: 1\n" in out and "beta" in out and "alpha" not in out, 1, f"the text report for beta was {out!r}, exit {rc}")
rc, out, err = cli(log, "--json", "--model", "alpha", "--html", tmp / "a.html")
need(rc == 0 and json.loads(out or "{}").get("by_model") == {"alpha": {"attempts": 2, "passes": 1}}, 1, f"--json for alpha was {out!r}, exit {rc}")
need("alpha" in (tmp / "a.html").read_text() and "beta" not in (tmp / "a.html").read_text(), 1, "the page for alpha is missing alpha or shows beta")

rc, out, err = cli(log, "--model", "gamma", "--html", tmp / "g.html")
need(rc == 2 and not out and "gamma" in err and "Traceback" not in err and not (tmp / "g.html").exists(), 2,
     f"a model that isn't in the log must exit 2, print nothing to stdout, name the model on stderr and write no page. "
     f"It exited {rc}, stdout {out[:80]!r}, stderr {err[-160:]!r}, page written: {(tmp / 'g.html').exists()}")

rc, out, err = cli(log)
need(rc == 0 and "Attempts: 3\n" in out and "alpha" in out and "beta" in out, 3, f"without --model the report was {out!r}, exit {rc}")
need(cli()[0] == 2 and cli("--version")[0] == 0, 3, "no arguments must still exit 2 and --version 0")
print("ok")
