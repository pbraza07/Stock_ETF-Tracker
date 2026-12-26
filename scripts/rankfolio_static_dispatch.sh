#!/usr/bin/env bash
# Dispatch RankFolio's static publisher only after data is successfully persisted.
# Failure is non-fatal: the publisher's quarter-hour reconciliation will retry.
set -u
message="${1:-}"
if [[ "${GITHUB_ACTIONS:-}" != "true" || -z "${RANKFOLIO_RELEASE_TOKEN:-}" || "${GITHUB_REPOSITORY:-}" != "pbraza07/Stock_ETF-Tracker" ]]; then
  exit 0
fi
case "${message,,}" in
  *"[skip render]"*|*"[render skip]"*) exit 0 ;;
esac
changed="$(git diff-tree --no-commit-id --name-only -r HEAD)"
if [[ -n "$changed" ]] && ! grep -qEv '^data/top100_recession_balanced_(not_)?rebalanced_10y\.csv$' <<< "$changed"; then
  exit 0
fi
if ! GH_TOKEN="$RANKFOLIO_RELEASE_TOKEN" timeout 12s gh api --method POST "repos/$GITHUB_REPOSITORY/dispatches" -f event_type=rankfolio-static-data -f "client_payload[source_sha]=$(git rev-parse HEAD)" >/dev/null; then
  echo "::warning::RankFolio static publication dispatch failed; scheduled reconciliation will retry."
fi
exit 0
