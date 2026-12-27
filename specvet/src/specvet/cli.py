"""The command. The result file is the answer; the exit code only repeats it."""
from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from . import __version__
from .check import open_case
from .drafts import drafts
from .report import EXIT, CheckerError, Report

TOOL = f"specvet {__version__}"
ASK_SECONDS = 1200


def main(argv: list[str] | None = None) -> int:
    try:
        return _main(sys.argv[1:] if argv is None else argv)
    except Exception as error:  # Python's own code for a crash is 1, which here means that the spec is at fault
        print(str(error) if isinstance(error, CheckerError) else f"{type(error).__name__}: {error}", file=sys.stderr)
        return EXIT["validator_error"]


def _main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="specvet", description="Decides whether a written specification is ready to build.", allow_abbrev=False)
    parser.add_argument("--version", action="version", version=TOOL)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, what in (("check", "scripted rules; no network, no model"), ("judge", "the same rules, then a model's answers, each proved by a quote")):
        p = commands.add_parser(name, help=what, allow_abbrev=False)
        p.add_argument("specs", nargs="*", metavar="SPEC_DIR", help="default: those in the story's files, else every spec that changed")
        p.add_argument("--repo", default=".", metavar="DIR")
        p.add_argument("--base", metavar="REF", help="what the branch will merge into (default: origin/HEAD, origin/main, ...)")
        p.add_argument("--head", metavar="COMMIT", help="check this commit merged with the base, not the working folder")
        p.add_argument("--story", metavar="FILE", help="the story file, with the owner's answers (decisions)")
        p.add_argument("--settings", metavar="FILE")
        p.add_argument("--out", metavar="FILE", help="the result as JSON; no file means the checker is broken")
        if name == "judge":
            p.add_argument("--ask", required=True, metavar="COMMAND", help="gets a prompt on stdin, prints JSON as `claude -p --output-format json` does")
            p.add_argument("--model", required=True, metavar="ID", help="the model that has to answer")
            p.add_argument("--previous", metavar="FILE", help="the last result, so that the judge doesn't start over")
    p = commands.add_parser("stories", help="drafts of story files, one per user story")
    p.add_argument("spec", metavar="SPEC_DIR")
    p.add_argument("--repo", default=".", metavar="DIR")
    p.add_argument("--commit", metavar="REF", help="default: HEAD")
    commands.add_parser("guide", help="how to write and repair a spec, for an agent")

    out = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    out.add_argument("--out", nargs="?")
    for old in {out.parse_known_args(argv)[0].out} - {None}:  # before anything can fail: an old result must never pass for a new one
        Path(old).unlink(missing_ok=True)
    args = parser.parse_args(argv)
    if args.command == "guide":
        print(Path(__file__).with_name("guide.md").read_text(encoding="utf-8"), end="")
        return 0
    if args.command == "stories":
        print(json.dumps(drafts(args.repo, args.spec, args.commit), indent=1, ensure_ascii=False))
        return 0
    report = _report(args)
    if args.out:
        report.write(args.out, TOOL)
    _print(report)
    return EXIT[report.result]


def _report(args: argparse.Namespace) -> Report:
    report = Report()
    try:
        with open_case(args.repo, args.specs, args.base, args.head, args.story, args.settings) as case:
            report = case.report
            if args.command == "judge" and report.specs and report.result in ("accepted", "needs_person"):
                from .judge import review

                previous = json.loads(Path(args.previous).read_text(encoding="utf-8")) if args.previous else None
                review(case, ask=_asker(args.ask), model=args.model, previous=previous)
    except Exception as error:  # whatever it is, it isn't the spec
        report.could_not_run[args.command] = str(error) if isinstance(error, CheckerError) else f"{type(error).__name__}: {error}"
    return report


def _asker(command: str):
    def ask(prompt: str) -> str:
        """Starts in an empty folder, so that a tool like `claude` finds no settings or hooks of the branch."""
        with tempfile.TemporaryDirectory(prefix="specvet-ask-") as empty:
            try:
                p = subprocess.run(shlex.split(command), input=prompt, capture_output=True, encoding="utf-8", errors="replace", cwd=empty, timeout=ASK_SECONDS)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                raise CheckerError(f"the command given with --ask failed: {error}") from error
        if p.returncode and not p.stdout.strip():
            raise CheckerError(f"the command given with --ask ended with {p.returncode}: {p.stderr[-300:]}")
        return p.stdout
    return ask


def _print(report: Report) -> None:
    print(report.told(sys.maxsize, sys.maxsize) or ("accepted" if report.specs or report.findings else "accepted: no spec changed"))
    said = [f for level in ("advisory", "note") for f in report.of(level) if f.path or not report.of("question")]
    if said:
        print("\nAdvice. None of it blocks:")
    for f in said:
        print(f"- {f.path or ''}{f':{f.line}' if f.line else ''} [{f.rule}] {f.message}{f'. {f.fix}' if f.fix else ''}")


if __name__ == "__main__":
    sys.exit(main())
