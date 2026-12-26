# gate-test-check

Throwaway test. Decides what may merge into `gate-test-app`.

- `.github/workflows/validate.yml`: an organization ruleset runs this on every pull request there, pinned to one commit.
- `validation/validate.py`, `validation/run.sh`: the check itself, read from this repository's `main`.
- `validation/<story>/`: one folder per story, with `story.json` (which files it may change, what must be true) and `acceptance.py`.
  The branch `floor/<story>` is held to that folder. To add a story, push its folder here first, then open the pull request there.

Whoever can push to `main` here decides what passes there. Agents, and the account that pushes their work, should not be able to.
A story with `"protected_ok": true` may change files such as `.github/*`, but only the ones it lists. Delete it once it has merged.
