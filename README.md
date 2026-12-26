# gate-test-check

Throwaway test. Decides what may merge into `gate-test-app`.

- `.github/workflows/validate.yml`: an organization ruleset runs this on every pull request there, pinned to one commit.
- `validation/validate.py`, `validation/run.sh`: the check itself, read from this repository's `main`.
- `validation/<story>/`: one folder per story, with `story.json` (which files it may change, what must be true) and `acceptance.py`.
  The branch `floor/<story>` is held to that folder. To add a story, push its folder here first, then open the pull request there.

Whoever can push to `main` here decides what passes there. Agents, and the account that pushes their work, should not be able to.

- **Delete a story once it has merged.** Otherwise its branch name can be used again, and only that story's script would run.
- **After changing or deleting a story, or the validator, repeat the check on every open pull request it affects.** Nothing here
  starts a check there, so an old pass would stay: `gh api -X POST repos/bryantharpeorg/gate-test-app/actions/runs/<run>/rerun`.
- A story with `"protected_ok": true` may change files such as `.github/*`, but only the ones it lists. Whoever pushes that branch
  writes their content, so read the change before merging it.
- A pass means the code behaved correctly in the check. Code can be written to notice it is being checked, so someone still reads it.
