#!/usr/bin/env bash
# Download feed.json, history.json and ratings.json from the rolling `feed` release into ./feed.
# A repository without that release yet is fine (first run). Any other failure stops the run:
# going on without the feed would publish a new one with all earlier episodes missing.
set -euo pipefail
mkdir -p feed
for attempt in 1 2 3; do
  if assets=$(gh release view feed --json assets --jq '.assets[].name' 2> feed-error.txt); then
    ok=true
    for name in feed.json history.json ratings.json; do
      if grep -qx "$name" <<< "$assets"; then
        gh release download feed -p "$name" -D feed --clobber || ok=false
      fi
    done
    if $ok; then exit 0; fi
  elif grep -qi "release not found" feed-error.txt; then
    echo "No feed yet: starting one."
    exit 0
  fi
  sleep $((attempt * 10))
done
echo "::error::The published feed could not be downloaded."
cat feed-error.txt
exit 1
