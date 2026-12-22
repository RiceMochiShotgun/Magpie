#!/bin/sh
cd "$(dirname "$0")" || exit 1
if ! command -v uv >/dev/null; then
    echo "Install uv first: https://docs.astral.sh/uv/getting-started/installation/"
    exit 1
fi
exec uv run --no-dev magpie
