#!/bin/sh
# PulseAudio provides the virtual speakers the bots record from.
pulseaudio -D --exit-idle-time=-1 --disallow-exit 2>/dev/null || true
exec "$@"
