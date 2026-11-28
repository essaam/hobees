#!/bin/sh
set -eu

# The exit code is what a pipeline reads: 0 completed, 1 failed, 2 stopped for an
# approval a headless run cannot answer. `set -eu` and `exec` keep it intact, so
# nothing between hobees and the container exit code can swallow it.

HOME_DIR="${HOME:-/home/hobees}"
CONFIG="${HOBEES_CONFIG_PATH:-${HOME_DIR}/config/hobees.yaml}"
GOAL="${HOBEES_GOAL_FILE:-${HOME_DIR}/goal.txt}"
HIVE="${HOBEES_RUN_HIVE:-}"

# 1. Initialize hobees with the configuration copied into the image.
if [ -f "$CONFIG" ]; then
  hobees init --config "$CONFIG"
fi

# 2. Container args override the default command.
if [ "$#" -gt 0 ]; then
  exec hobees "$@"
fi

# 3. Build positional arguments for `hobees run` (dash-compatible, no bash arrays).
set --
if [ -n "$HIVE" ]; then
  set -- --hive "$HIVE"
fi

# 4. Run the goal from file if mounted; otherwise read from stdin.
if [ -f "$GOAL" ]; then
  exec hobees run "$@" --json "$(cat "$GOAL")"
fi
exec hobees run "$@" - --json
