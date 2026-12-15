#!/bin/sh
set -eu

su -s /bin/sh nginx -c 'exec /usr/local/bin/routing-queue' &
for attempt in 1 2 3 4 5 6 7 8 9 10; do
    if wget -q -O /dev/null http://127.0.0.1:8081/healthz; then
        exit 0
    fi
    sleep 1
done
echo "Routing queue failed to start" >&2
exit 1
