#!/usr/bin/env bash
# Push the app to a Hugging Face Space.
# Usage: scripts/deploy_hf.sh https://huggingface.co/spaces/<user>/<space>
# Git asks for your Hugging Face credentials on the first push; no token is stored here.
set -euo pipefail

space_url="${1:?usage: scripts/deploy_hf.sh <space-git-url>}"
repo_root="$(cd "$(dirname "$0")/.." && pwd)"
build_dir="$(mktemp -d)"
trap 'rm -rf "$build_dir"' EXIT

cd "$repo_root"
cp -r app alembic alembic.ini pyproject.toml uv.lock "$build_dir/"
cp deploy/hf/Dockerfile "$build_dir/Dockerfile"
cp deploy/hf/start.sh "$build_dir/start.sh"
cp deploy/hf/README.md "$build_dir/README.md"
find "$build_dir" -name "__pycache__" -type d -prune -exec rm -rf {} +
# Keep shell scripts with LF line endings even when checked out on Windows.
sed -i 's/\r$//' "$build_dir/start.sh"

cd "$build_dir"
git init -q -b main
git add -A
git -c user.name="deploy" -c user.email="deploy@localhost" commit -q -m "Deploy $(git -C "$repo_root" rev-parse --short HEAD)"
git push --force "$space_url" main
