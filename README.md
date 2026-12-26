# gate-test-check

Throwaway test. Decides what may merge into `gate-test-app`.

- `.github/workflows/validate.yml`: an organization ruleset runs this on every pull request there, pinned to one commit.
- `validation/validate.py`, `validation/run.sh`: the check itself, read from this repository's `main`.
- `validation/always.py`: the few promises no story may break, run on every pull request.
- `validation/<story>/`: one folder per story, with `story.json` (which files it may change, what must be true) and `acceptance.py`.
  The branch `floor/<story>` is held to that folder. To add a story, push its folder here first, then open the pull request there.

Whoever can push to `main` here decides what passes there. Agents, and the account that pushes their work, should not be able to.

- **Delete a story once it has merged.** Otherwise its branch name can be used again. This removes every merged one; commit and push after:

      for d in validation/*/; do s=$(basename "$d")
        [ "$(gh pr list -R bryantharpeorg/gate-test-app --state merged --head "floor/$s" --json number --jq length)" = 0 ] || git rm -rq "$d"; done

- **After changing or deleting a story, `always.py` or the validator, repeat the check on every open pull request it affects.** Nothing here
  starts a check there, so an old pass would stay: `gh api -X POST repos/bryantharpeorg/gate-test-app/actions/runs/<run>/rerun`.
- A story with `"protected_ok": true` may change files such as `.github/*`, but only the ones it lists. Whoever pushes that branch
  writes their content, so read the change before merging it.
- A pass means the code behaved correctly in the check. Code can be written to notice it is being checked, so someone still reads it.

## How this stays small

Nothing here grows with the number of stories. A story leaves its lasting checks in the product's own tests, which change along with the
code, and its folder here is deleted. `always.py` is the one file that stays:

- The check refuses it above 60 lines and stops it after 60 seconds. When it is full, combine or drop a promise to add one.
- It holds what users rely on, not what a story added, and no detail that changes on purpose, such as a version number.
- It exists because a story may change test files, and so could switch the product's tests off. No branch can change this file.
- It must pass on the product's `main` at all times. If it doesn't, every pull request stops and asks for a person. So change a promise in
  three steps: let it accept the old or the new behaviour, merge the story, then drop the old. The story's own script asks for the new.
