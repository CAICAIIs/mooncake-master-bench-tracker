#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="${HOME}/mooncake-bench-work/logs"
mkdir -p "${LOG_DIR}"

export PATH="${HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin:${PATH}"
LOG_FILE="${LOG_DIR}/daily-$(date +%Y%m%d-%H%M%S).log"

# Keep last 30 cron logs
ls -1t "${LOG_DIR}"/daily-*.log 2>/dev/null | tail -n +31 | xargs -r rm -f

echo "=== Mooncake Master Daily Bench start: $(date -Iseconds) ===" | tee -a "${LOG_FILE}"
cd "${REPO_DIR}"
"${REPO_DIR}/.venv/bin/python" "${REPO_DIR}/scripts/run_daily.py" \
  --config "${REPO_DIR}/config/bench.yaml" "$@" 2>&1 | tee -a "${LOG_FILE}"
echo "=== Mooncake Master Daily Bench end: $(date -Iseconds) ===" | tee -a "${LOG_FILE}"
