"""A small repository with one good spec, damaged as each test needs."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
SPEC = "specs/012-late-fees"


def git(folder, *args, **kw):
    """Every commit has the same author and date, so its hash is known: tests/record.md names the first one."""
    who = ("-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "commit.gpgsign=false", "-c", "protocol.file.allow=always")
    return subprocess.run(["git", "-C", str(folder), *who, *args], check=True, capture_output=True, text=True,
                          env={**os.environ, "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}, **kw).stdout.strip()


def commit(folder, message="c"):
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "--allow-empty", "-m", message)
    return git(folder, "rev-parse", "HEAD")


def edit(folder, path, old, new):
    """Replaces `old` once; without `old` the file is written, without either it is removed. A path is the spec's, or starts with `/`."""
    file = Path(folder) / (path[1:] if path.startswith("/") else f"{SPEC}/{path}")
    if new is None:
        file.unlink()
        return
    text = file.read_text(encoding="utf-8") if old else ""
    if old and old not in text:
        raise AssertionError(f"{path} doesn't hold {old!r}")
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text.replace(old, new, 1) if old else new, encoding="utf-8", errors="surrogateescape")


def example(folder):
    """Two commits: the code, then its specs, the second of which was reviewed against the first commit."""
    shutil.copytree(HERE / "example", folder, dirs_exist_ok=True)
    git(folder, "init", "-q", "-b", "main")
    git(folder, "add", "library", "tests", "specvet.toml")
    git(folder, "commit", "-q", "-m", "code")
    with (Path(folder) / SPEC / "plan.md").open("a", encoding="utf-8") as plan:
        plan.write("\n" + (HERE / "record.md").read_text(encoding="utf-8"))
    return commit(folder)


class RepoTest(unittest.TestCase):
    """Each test gets the example, committed on main, with a branch checked out."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.repo = self.tmp / "repo"
        self.first = example(self.repo)
        git(self.repo, "checkout", "-q", "-b", "work")

    def edit(self, path, old, new):
        edit(self.repo, path, old, new)

    def write(self, path, text):
        edit(self.repo, "/" + path, "", text)

    def commit(self):
        return commit(self.repo)

    def check(self, *specs, **options):
        from specvet.check import check

        return check(self.repo, specs, **options)

    def rows(self, report, *rules):
        return [(f.rule, f.level, f"{f.path.rpartition('/')[2]}:{f.line}", f.key) for f in report.findings if not rules or f.rule in rules]
