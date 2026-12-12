#!/bin/sh
# Runs the TLS sidecar and watches that it still shares the engine's network.
# When the engine's container restarts, the engine gets a new network and this
# container is left on the old one, which has no eth0 any more. Then this script
# exits, and Docker starts the sidecar again inside the engine's new network.
nginx -c /etc/nginx/nginx.conf -g 'daemon off;' &
pid=$!
trap 'kill "$pid" 2>/dev/null; exit 0' TERM INT
while kill -0 "$pid" 2>/dev/null; do
    if ! ip link show eth0 >/dev/null 2>&1; then
        echo "tls-sidecar: the engine's network is gone. Exiting so Docker restarts the sidecar in the new one."
        sleep 3   # give Docker time to start the engine's container again
        kill "$pid" 2>/dev/null
        exit 1
    fi
    sleep 1
done
echo "tls-sidecar: nginx stopped."
exit 1
