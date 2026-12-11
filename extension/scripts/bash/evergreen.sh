#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Thin launcher for the sdd-evergreen CLI. Requires Python 3.9+.
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cli="${script_dir}/../python/evergreen.py"

for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 \
        && "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
        exec "$candidate" "$cli" "$@"
    fi
done

echo "sdd-evergreen: Python 3.9 or newer is required on PATH (python3 or python)." >&2
# Fail open for the runtime guard so a missing interpreter never blocks the agent.
if [[ "${1:-}" == "guard" ]]; then
    exit 0
fi
exit 1
