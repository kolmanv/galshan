# galshan in a container behind a tachles v2 keeper: one key from the environment (CALLER_KEY), the owner's websites and
# accounts (README "Behind a keeper"), no Telegram bot. The browser runs as the API's own user (BROWSE_AS=-), no sudo; setup/container-start keeps it off
# private networks. Run with cap_add NET_ADMIN, SETUID, SETGID, SETPCAP (used once at start, then dropped).
FROM debian:12-slim@sha256:8fc23199a66929a35c183c2592c022cd5a99f07fd512fc0e1b9cee4b7329fe2c
ARG PW=1.60.0
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/galshan/browsers DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends python3-venv nftables >/dev/null \
 && python3 -m venv /opt/galshan/venv && /opt/galshan/venv/bin/pip install -q "playwright==$PW" \
 && /opt/galshan/venv/bin/playwright install --with-deps chromium && rm -rf /var/lib/apt/lists/* \
 && useradd --system --uid 10001 --create-home --home-dir /var/lib/galshan galshan && install -d -o galshan /var/log/galshan
COPY bin/galshan-api bin/galshan-browse setup/container-start /opt/galshan/bin/
ENV BROWSE_AS=- LISTEN=0.0.0.0:8790 HOME=/var/lib/galshan GUARD_MINUTES=0
# GUARD_MINUTES=0: the keeper's assistant asks for every new site instead (no Telegram bot here for the leak guard)
ENTRYPOINT ["/opt/galshan/bin/container-start"]
CMD ["/opt/galshan/bin/galshan-api", "serve"]
