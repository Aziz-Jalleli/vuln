#!/usr/bin/env bash
# Back up every v1 artifact before any v2 work. Never deletes anything. Run from the AI service directory.
set -euo pipefail
dest="archive/$(date +%Y-%m-%d)_label-v1"
[ -e "$dest" ] && { echo "$dest already exists; refusing to overwrite"; exit 1; }
mkdir -p "$dest"
for p in data/dataset_train.csv data/dataset_test.csv data/dataset_info.json data/data_quality.json \
         data/dataset_maven_train.csv data/dataset_maven_test.csv data/dataset_maven_info.json \
         models reports app/features.py; do
  [ -e "$p" ] && { mkdir -p "$dest/$(dirname "$p")"; cp -a "$p" "$dest/$p"; }
done
( cd "$dest" && find . -type f -print0 | sort -z | xargs -0 sha256sum > MANIFEST.sha256 )
echo "v1 archived in $dest ($(wc -l < "$dest/MANIFEST.sha256") files)"
