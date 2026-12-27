"""Reads git and opens files, never outside the repository. Nothing here changes the repository or uses the network."""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

from .report import CheckerError

BASES = ("origin/HEAD", "origin/main", "origin/master", "main", "master")
# A repository's settings may name programs to start. None is needed here, and a large-file filter would use the network.
_SAFE = ("-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "core.quotePath=false",
         "-c", "log.showSignature=false", "-c", "log.follow=false")
_ENV = {"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_LFS_SKIP_SMUDGE": "1", "LC_ALL": "C.UTF-8"}


def inside(root: Path, path: str) -> Path | None:
    """The ordinary file at `path` under `root`, links followed, or None if there is none or it lies outside."""
    try:
        real, top = (root / path).resolve(), root.resolve()
        return real if real.is_relative_to(top) and ".git" not in real.relative_to(top).parts and real.is_file() else None
    except (OSError, ValueError, RuntimeError):  # a name too long, a zero byte, links in a circle
        return None


class Git:
    def __init__(self, folder: Path):
        self.folder, self.env = folder, {k: v for k, v in os.environ.items() if not re.match("GIT_(?!CONFIG)", k)} | _ENV
        self.blobs: dict[str, str] = {}

    def run(self, *args: str, stdin: bytes | None = None, ok: Iterable[int] = (0,)) -> subprocess.CompletedProcess[bytes]:
        try:
            p = subprocess.run(["git", *_SAFE, "-C", str(self.folder), *args], input=stdin, capture_output=True, env=self.env, timeout=300)
        except (OSError, subprocess.SubprocessError) as error:
            raise CheckerError(f"git {args[0]} failed: {error}") from error
        if p.returncode not in ok:
            raise CheckerError(f"git {' '.join(args)[:120]}: {(p.stderr or p.stdout).decode(errors='replace').strip()[-400:]}")
        return p

    def text(self, *args: str, ok: Iterable[int] = (0,)) -> str:
        return self.run(*args, ok=ok).stdout.decode(errors="replace").strip()

    def names(self, *args: str) -> list[str]:
        """File names. One that is no UTF-8 is changed, so it names nothing; the result file couldn't hold it."""
        return [name.decode(errors="replace") for name in self.run(*args).stdout.split(b"\0") if name]

    def commit(self, name: str) -> str | None:
        return None if "\0" in name else self.text("rev-parse", "--verify", "--quiet", "--end-of-options", name + "^{commit}", ok=(0, 1, 128)) or None

    def files(self, commit: str) -> frozenset[str]:
        return frozenset(self.names("ls-tree", "-r", "-z", "--full-tree", "--name-only", commit))

    def ignored(self, paths: Iterable[str]) -> set[str]:
        asked = "".join(f"./{path}\0" for path in sorted(paths))  # git gives a `:` in front a meaning of its own
        found = self.run("check-ignore", "-z", "--stdin", stdin=asked.encode(), ok=(0, 1)).stdout.decode() if asked else ""
        return {name.removeprefix("./") for name in found.split("\0")}

    def read(self, commit: str, paths: Iterable[str]) -> dict[str, str]:
        """The ordinary files among `paths` in one commit, bad bytes replaced."""
        found = {}
        for entry in self.names("ls-tree", "-z", "--full-tree", commit, "--", *paths):
            info, _, path = entry.partition("\t")
            mode, _, blob = info.split()
            if mode in ("100644", "100755"):
                if blob not in self.blobs:
                    self.blobs[blob] = self.run("cat-file", "blob", blob).stdout.decode(errors="replace")
                found[path] = self.blobs[blob]
        return found

    def contains(self, tip: str, commit: str) -> bool:
        return self.run("merge-base", "--is-ancestor", commit, tip, ok=(0, 1)).returncode == 0

    def changed(self, since: str) -> list[str]:
        """Files that differ from a commit in the working folder, those git doesn't know yet included."""
        return [*self.names("diff", "--name-only", "--no-renames", "--no-ext-diff", "--no-textconv", "-z", since, "--"),
                *self.names("ls-files", "--others", "--exclude-standard", "-z")]


@contextmanager
def merged(git: Git, base: str, head: str) -> Iterator[tuple[Path, list[str]] | None]:
    """(a temporary folder holding base and head merged, the files that differ from base), or None if they conflict. New
    objects go there too, not into the repository. Files are written from an index: `git archive` lets a branch leave some out."""
    with tempfile.TemporaryDirectory(prefix="specvet-") as tmp:
        folder = Path(tmp).resolve() / "merge"
        folder.mkdir()
        (Path(tmp) / "objects").mkdir()
        work = Git(git.folder)
        store = git.folder / git.text("rev-parse", "--git-path", "objects")
        work.env |= {"GIT_OBJECT_DIRECTORY": f"{tmp}/objects", "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(store), "GIT_INDEX_FILE": f"{tmp}/index"}
        done = work.run("merge-tree", "--write-tree", "--no-messages", base, head, ok=(0, 1))
        if done.returncode:
            yield None
            return
        tree = done.stdout.decode().split()[0]
        work.run(f"--work-tree={folder}", "read-tree", tree)
        work.run(f"--work-tree={folder}", "checkout-index", "--all", "--quiet")
        yield folder, work.names("diff-tree", "-r", "--name-only", "--no-renames", "-z", base, tree)
