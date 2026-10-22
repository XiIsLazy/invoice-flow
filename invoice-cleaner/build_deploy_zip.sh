#!/usr/bin/env bash
set -euo pipefail

project_dir="$(cd "$(dirname "$0")" && pwd)"
build_dir="$project_dir/.build"
output_dir="$project_dir/dist"

rm -rf "$build_dir"
mkdir -p "$build_dir" "$output_dir"
if [[ -n "${INVOICE_DEPENDENCY_ARCHIVE:-}" ]]; then
  python3 "$project_dir/scripts/reuse_deploy_dependencies.py" "$INVOICE_DEPENDENCY_ARCHIVE" "$build_dir"
else
  python3 -m pip install --disable-pip-version-check -r "$project_dir/requirements.txt" -t "$build_dir"
fi
cp "$project_dir/index.py" "$build_dir/index.py"
cp -R "$project_dir/invoice_cleaner" "$build_dir/invoice_cleaner"
cp -R "$project_dir/config" "$build_dir/config"
find "$build_dir" -type d -name '__pycache__' -prune -exec rm -rf {} +
find "$build_dir" -type f -name '*.pyc' -delete
find "$build_dir" -type f -name '*-darwin.so' -delete
staging_zip="$output_dir/invoice-cleaner.build.zip"
rm -f "$staging_zip"
(cd "$build_dir" && zip -q -r "$staging_zip" .)
mv "$staging_zip" "$output_dir/invoice-cleaner.zip"
echo "$output_dir/invoice-cleaner.zip"
