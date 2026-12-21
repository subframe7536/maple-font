#!/usr/bin/env bash
set -euo pipefail

# The selected tag generates the assets and release metadata, but this workflow
# controls which tag the GitHub CLI may release.
if [[ ${1-} != release || ${2-} != create || ${3-} != "$RELEASE_TAG" ]]; then
  echo "Error: Expected gh release create for $RELEASE_TAG." >&2
  exit 1
fi
shift 2

# Older publishers pass a literal glob, which older GitHub CLIs do not expand.
args=()
for arg in "$@"; do
  if [[ "$arg" == 'release/*.zip' ]]; then
    shopt -s globstar nullglob
    archives=(release/**/*.zip)
    if (( ${#archives[@]} == 0 )); then
      echo "Error: No release archives found." >&2
      exit 1
    fi
    args+=("${archives[@]}")
  else
    args+=("$arg")
  fi
done

if [[ "$(git rev-parse HEAD)" != "$RELEASE_SHA" ]] ||
   ! local_sha="$(git rev-parse --verify "refs/tags/${RELEASE_TAG}^{commit}")" ||
   [[ "$local_sha" != "$RELEASE_SHA" ]]; then
  echo "Error: Local release sources do not match build commit $RELEASE_SHA." >&2
  exit 1
fi

# Fetch the exact remote ref into FETCH_HEAD without relying on local tags.
if ! git fetch --quiet --no-tags origin "refs/tags/$RELEASE_TAG" ||
   ! remote_sha="$(git rev-parse --verify 'FETCH_HEAD^{commit}')" ||
   [[ "$remote_sha" != "$RELEASE_SHA" ]]; then
  echo "Error: Remote tag $RELEASE_TAG no longer points to build commit $RELEASE_SHA." >&2
  exit 1
fi
has_verify_tag=false
for arg in "${args[@]}"; do
  if [[ "$arg" == "--verify-tag" ]]; then
    has_verify_tag=true
    break
  fi
done
if [[ "$has_verify_tag" == false ]]; then
  args=(--verify-tag "${args[@]}")
fi
exec "$RELEASE_GH" release create "${args[@]}"
