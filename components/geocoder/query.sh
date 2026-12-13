#!/bin/bash
# Minimal HTTP GET against the local Photon (the image has no curl): query.sh '/status'
set -eu
exec 3<>/dev/tcp/127.0.0.1/2322
printf 'GET %s HTTP/1.0\r\nHost: localhost\r\nConnection: close\r\n\r\n' "$1" >&3
cat <&3
