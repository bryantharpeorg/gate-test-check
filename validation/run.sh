#!/usr/bin/env bash
# run.sh code|judge: run one half of the check. Start it in a checkout of the product's base branch. The stories sit beside
# this script, in the check repository, and the branch name picks one: floor/us6 is held to us6/story.json.
# If that story is a spec, spec.sh takes over; only then does `run.sh previous` have anything to do.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); id=${BRANCH#floor/}
[[ $BRANCH == floor/* && $id =~ ^[a-z0-9-]+$ && -f $here/$id/story.json ]] || { echo "no story for branch $BRANCH" >&2; exit 2; }
export JUDGE_MODEL=${JUDGE_MODEL:-claude-sonnet-5-6}
# A story of code names its acceptance test. Whoever wrote an answer over the whole file has lost that, or the kind.
kind=$(jq -er 'select(.id and (.kind == "spec" or .acceptance)) | .kind // "code"' "$here/$id/story.json") || {
  echo "::error::validation/$id/story.json is empty, no valid JSON, or has lost its \`id\` or \`kind\`; correct it there, or take it back from git" >&2; exit 2; }
if [ "$kind" = spec ]; then STORY=$here/$id/story.json exec "$here/spec.sh" "$1"; fi
[ "$1" != previous ] || exit 0
export JUDGE_CMD="claude -p --tools '' --output-format json --model $JUDGE_MODEL"
# The branch's code runs with no network, no secrets, and nothing but its own checkout writable.
export TEST_SANDBOX="docker run --rm -i --network none --user $(id -u):$(id -g) -e HOME=/tmp -v {dir}:{dir} -w {dir} python:3.12-slim"
exec python3 -B "$here/validate.py" --repo . --base "$(git rev-parse HEAD)" --head "$HEAD" --story "$here/$id/story.json" --out verdict.json --only "$1"
