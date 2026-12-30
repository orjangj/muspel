#!/usr/bin/env bash
# Drive the installed command through a fresh realm, the way a user would. MUSPEL names the command to run
# (default: muspel). The realm and the user config live in a temporary folder, so your own realm is never touched.
set -euo pipefail

read -r -a muspel <<< "${MUSPEL:-muspel}"
tmp="$(mktemp -d)"
trap 'rm -r "$tmp"' EXIT
export XDG_CONFIG_HOME="$tmp/config"
unset MUSPEL_REALM
realm="$tmp/realm"

set -x
"${muspel[@]}" --version
"${muspel[@]}" realm init "$realm"
# realm init takes the first snapshot.
test "$(git -C "$realm" log --format=%s)" = "realm init"
"${muspel[@]}" --realm "$realm" project add demo "Demo project"
"${muspel[@]}" issue new "Smoke test bug" --type bug --evidence static -p demo --realm "$realm"
"${muspel[@]}" issue new "Smoke test idea" -p demo --realm "$realm"
"${muspel[@]}" --realm "$realm" forge
"${muspel[@]}" --realm "$realm" forge --check
# A new bug states no actual and expected behaviour yet, so check warns about it.
"${muspel[@]}" --realm "$realm" forge --check | grep -F 'warning: `## Symptom` does not give the actual and the expected behaviour'
"${muspel[@]}" --realm "$realm" issue edit demo:2 --type feature
"${muspel[@]}" --realm "$realm" issue edit demo:1 --upstream https://github.com/acme/demo/issues/1
"${muspel[@]}" --realm "$realm" issue edit demo:1 --append --upstream https://github.com/acme/demo/pull/2
"${muspel[@]}" --realm "$realm" issue list --json | grep -F '"https://github.com/acme/demo/pull/2"'
"${muspel[@]}" --realm "$realm" forge --prune
# Each command took its own snapshot, so nothing is left to commit.
test -z "$(git -C "$realm" status --porcelain --untracked-files=all)"
"${muspel[@]}" --realm "$realm" log --all | grep -F "issue edit: demo:2"
# The note as the snapshot before its type changed: still a draft.
"${muspel[@]}" --realm "$realm" issue show demo:2 --at "$(git -C "$realm" log -1 --format=%H --grep='^issue edit: demo:2')~1" | grep -Fx "type:"
"${muspel[@]}" --realm "$realm" list --json > /dev/null
