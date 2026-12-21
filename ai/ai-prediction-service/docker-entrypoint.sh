#!/bin/sh
set -eu

# A named volume masks the image's /srv/data directory. Seed only missing files so
# existing collections and admin-built datasets in the volume are never overwritten.
mkdir -p /srv/data /srv/candidates
cp -an /srv/data-seed/. /srv/data/
chown -R appuser:appuser /srv/data /srv/candidates

exec gosu appuser "$@"
