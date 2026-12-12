#!/bin/sh
# The native program owns setup, so the CLI and desktop follow identical steps.
set -eu
program=${ACEMUSIC_BIN:-acemusic}
exec "$program" setup "$@"
