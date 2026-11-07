#!/bin/sh
# Install or update galshan on Debian 12, as root, from a clone of this repo. Safe to run again.
set -eu
cd "$(dirname "$0")"
PW=1.48.0
export DEBIAN_FRONTEND=noninteractive
apt-get install -y -qq python3-venv nftables sudo >/dev/null
getent group galshan-browsers >/dev/null || groupadd --system galshan-browsers
id galshan >/dev/null 2>&1 || useradd --system --home-dir /var/lib/galshan --shell /usr/sbin/nologin galshan
# one Linux user per site; "public" has no logins at all
id galshan-public >/dev/null 2>&1 || useradd --system --create-home --home-dir /home/galshan-public \
  --gid galshan-browsers --shell /usr/sbin/nologin galshan-public
chmod 700 /home/galshan-public
install -d -o root -g galshan -m 750 /etc/galshan
install -d -o galshan -g galshan -m 750 /var/lib/galshan /var/log/galshan
install -d -o root -g root -m 755 /opt/galshan /opt/galshan/bin
[ -x /opt/galshan/venv/bin/python3 ] || python3 -m venv /opt/galshan/venv
/opt/galshan/venv/bin/pip install -q "playwright==$PW"
PLAYWRIGHT_BROWSERS_PATH=/opt/galshan/browsers /opt/galshan/venv/bin/playwright install --with-deps chromium >/dev/null
install -o root -g root -m 755 bin/galshan-api bin/galshan-browse /opt/galshan/bin/
for f in callers telegram.env; do [ -e /etc/galshan/$f ] || install -o root -g galshan -m 640 /dev/null /etc/galshan/$f; done
[ -e /etc/galshan/galshan.env ] || install -o root -g galshan -m 640 galshan.env.example /etc/galshan/galshan.env
# the API user may start the browser as a site user, and nothing else
printf '%s\n' 'Defaults:galshan !use_pty' \
  'galshan ALL=(%galshan-browsers) NOPASSWD: /opt/galshan/bin/galshan-browse' > /etc/sudoers.d/galshan
chmod 440 /etc/sudoers.d/galshan && visudo -c >/dev/null
install -o root -g root -m 644 setup/galshan.nft /etc/galshan/galshan.nft
grep -q 'include "/etc/galshan/galshan.nft"' /etc/nftables.conf || echo 'include "/etc/galshan/galshan.nft"' >> /etc/nftables.conf
systemctl enable -q --now nftables && systemctl restart nftables
install -o root -g root -m 644 setup/galshan.service /etc/systemd/system/galshan.service
systemctl daemon-reload && systemctl enable -q galshan && systemctl restart galshan
echo "galshan installed. Add a caller: galshan-api token <name>   (prints its key once)"
