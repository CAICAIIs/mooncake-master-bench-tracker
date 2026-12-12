#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="${HOME}/mooncake-bench-work/logs"
mkdir -p "${LOG_DIR}"

export PATH="${HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin:${PATH}"
LOG_FILE="${LOG_DIR}/daily-$(date +%Y%m%d-%H%M%S).log"

# Open current log first, then safely prune old logs (>30) without failing on empty dir.
{
  echo "=== Mooncake Master Bench start: $(date -Iseconds) ==="
  shopt -s nullglob
  old_logs=("${LOG_DIR}"/daily-*.log)
  shopt -u nullglob
  if (( ${#old_logs[@]} > 31 )); then
    # Filenames are lexicographically ordered by timestamp; drop oldest entries.
    drop_count=$(( ${#old_logs[@]} - 31 ))
    rm -f -- "${old_logs[@]:0:${drop_count}}"
  fi

  cd "${REPO_DIR}"
  "${REPO_DIR}/.venv/bin/python" "${REPO_DIR}/scripts/run_daily.py" \
    --config "${REPO_DIR}/config/bench.yaml" "$@"
  echo "=== Mooncake Master Bench end: $(date -Iseconds) ==="
} 2>&1 | tee -a "${LOG_FILE}"
