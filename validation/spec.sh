#!/usr/bin/env bash
# spec.sh previous|code|judge: the steps for a story with "kind": "spec". run.sh hands over to it, with STORY, HEAD, BRANCH
# and JUDGE_MODEL set. As for code, both jobs have to pass, and no verdict.json means that the check is broken.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); tool=$RUNNER_TEMP/specvet; last=$RUNNER_TEMP/previous.json
die() { echo "::error::$*" >&2; exit 2; }
api() { gh api "repos/$GITHUB_REPOSITORY/actions/$1" "${@:2}"; }

if [ ! -x "$tool/bin/specvet" ]; then # here and not in a step of its own, so that a workflow made for code needs no change
  grep -Eq '^specvet @ git\+https://[^ @]+@[0-9a-f]{40}(#subdirectory=[A-Za-z0-9._/-]+)?$' "$here/specvet.txt" ||
    die "validation/specvet.txt doesn't pin specvet by its repository and a full commit hash; until it does, no spec can be checked"
  python3 -I -m venv "$tool"
  "$tool/bin/pip" install -q --disable-pip-version-check -r "$here/specvet.txt"
fi
case $1 in
previous) # the last review of this branch, or nothing
  # After a repeat GitHub lists only the new attempt's files. The judge would no longer know what it asked the owner.
  [ "${GITHUB_RUN_ATTEMPT:-1}" = 1 ] || die "a repeated run has lost its last review; close and reopen the pull request instead"
  # A branch's own workflow can leave a file of the same name. Only runs that the organization's rule started count.
  runs=$(api "runs?branch=$BRANCH&event=pull_request&per_page=100" --jq '.workflow_runs | sort_by(.created_at) | reverse[]
    | select(.workflow_url | contains("/actions/required_workflows/")) | .id')
  for run in $runs; do
    files=$(api "runs/$run/artifacts?name=verdict-judge" --jq '.artifacts[] | select(.expired | not) | .id')
    for file in $files; do
      api "artifacts/$file/zip" > "$RUNNER_TEMP/last.zip"
      python3 -I -m zipfile -e "$RUNNER_TEMP/last.zip" "$RUNNER_TEMP/last"
      # The model isn't asked while the rules refuse the spec, so the newest result often holds no review.
      if jq -e .judge "$RUNNER_TEMP/last/verdict.json" >/dev/null; then mv "$RUNNER_TEMP/last/verdict.json" "$last"; exit; fi
    done
  done
  exit ;;
code) # Its "accepted" counts for the scope only, so it stays out of the log and out of verdict.json.
  said=$(python3 -B "$here/validate.py" --repo . --base "$(git rev-parse HEAD)" --head "$HEAD" --story "$STORY" --out verdict.json --only scope) ||
    { code=$?; echo "$said"; exit "$code"; }
  rm verdict.json
  set -- check ;;
judge) # with the command whose results were measured, not the one that reviews code
  ask=$("$tool/bin/python" -Ic 'import shlex; from specvet.judge import COMMAND; print(shlex.join(COMMAND))')
  set -- judge --ask "$ask --model $JUDGE_MODEL" --model "$JUDGE_MODEL"
  [ ! -f "$last" ] || set -- "$@" --previous "$last" ;;
esac
code=0
"$tool/bin/specvet" "$@" --base "$(git rev-parse HEAD)" --head "$HEAD" --story "$STORY" --settings "$here/specvet.toml" --out verdict.json || code=$?
if [ "$code" = 3 ]; then # the owner may read only this log
  echo "The story file is validation/${STORY#"$here/"} in $(git -C "$here" remote get-url origin), on main."
  echo "Push your answer there, then close and reopen this pull request."
fi
exit "$code"
