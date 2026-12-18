#!/bin/sh
set -eu

for script in /docker-entrypoint.d/*.sh; do
    "$script"
done

# The renderer only serves loopback requests from nginx; if it cannot start, tiles answer 502 and the rest still works.
su -s /bin/sh node -c 'exec /usr/local/bin/tile-renderer' &
exec nginx -g 'daemon off;'
