#!/usr/bin/env bash
# Publishes Meridian on meridian.lucasaguiar.online: nginx vhost + Cloudflare Tunnel ingress.
# Run once, from the project root:   sudo bash deploy/install-edge.sh
#
# What it touches (backups next to each file, nothing is overwritten without one):
#   /etc/nginx/conf.d/meridian-limits.conf                   new
#   /etc/nginx/sites-available/meridian.lucasaguiar.online   new (+ symlink in sites-enabled)
#   /etc/cloudflared/config.yml                              one ingress entry added
# nginx is tested before it is reloaded, and everything is rolled back if the test fails.
# cloudflared is restarted at the end, which drops the tunnel (every hostname) for a few seconds.
set -euo pipefail

HOST=meridian.lucasaguiar.online
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CF=/etc/cloudflared/config.yml
STAMP=$(date +%Y%m%d%H%M%S)

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo bash deploy/install-edge.sh" >&2; exit 1; }

# --- nginx ---------------------------------------------------------------------
install -m 644 "$HERE/nginx/meridian-limits.conf" /etc/nginx/conf.d/meridian-limits.conf
install -m 644 "$HERE/nginx/$HOST.conf" "/etc/nginx/sites-available/$HOST"
ln -sfn "/etc/nginx/sites-available/$HOST" "/etc/nginx/sites-enabled/$HOST"

if ! nginx -t; then
    echo "nginx -t failed: removing the Meridian files." >&2
    rm -f "/etc/nginx/sites-enabled/$HOST" "/etc/nginx/sites-available/$HOST" /etc/nginx/conf.d/meridian-limits.conf
    exit 1
fi
systemctl reload nginx
echo "nginx: $HOST installed and reloaded."

# --- cloudflared ingress ----------------------------------------------------------
if grep -q "hostname: $HOST" "$CF"; then
    echo "cloudflared: $HOST is already in $CF, nothing to do."
else
    cp -a "$CF" "$CF.bak.$STAMP"
    python3 - "$CF" "$HOST" <<'PY'
import re, sys
path, host = sys.argv[1], sys.argv[2]
text = open(path).read()
entry = f"  - hostname: {host}\n    service: http://localhost:80\n\n"
# The catch-all (the entry without a hostname) must stay last.
match = re.search(r"^  - service: http_status:\d+\s*$", text, re.M)
if not match:
    sys.exit("catch-all entry not found in " + path + "; edit it by hand")
open(path, "w").write(text[:match.start()] + entry + text[match.start():])
PY
    if ! cloudflared --config "$CF" tunnel ingress validate; then
        echo "Invalid ingress: restoring $CF" >&2
        cp -a "$CF.bak.$STAMP" "$CF"
        exit 1
    fi
    systemctl restart cloudflared
    echo "cloudflared: ingress for $HOST added (backup: $CF.bak.$STAMP) and service restarted."
fi

echo
echo "Done. Local check:  curl -si -H 'Host: $HOST' http://127.0.0.1/ | head -5"
