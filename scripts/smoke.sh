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
"${muspel[@]}" --realm "$realm" project add demo "Demo project"
"${muspel[@]}" issue new "Smoke test bug" --type bug -p demo --realm "$realm"
"${muspel[@]}" issue new "Smoke test idea" -p demo --realm "$realm"
"${muspel[@]}" --realm "$realm" forge
"${muspel[@]}" --realm "$realm" forge --check
# A new bug states no actual and expected behaviour yet, so check warns about it.
"${muspel[@]}" --realm "$realm" forge --check | grep -F 'warning: `## Symptom` does not give the actual and the expected behaviour'
"${muspel[@]}" --realm "$realm" issue edit demo:2 --type feature
"${muspel[@]}" --realm "$realm" forge --prune
"${muspel[@]}" --realm "$realm" list --json > /dev/null
