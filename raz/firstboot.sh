#!/usr/bin/env bash
# On a card made by the JazAI Imager. cloud-init runs "install" once, as root, on the first start; that makes a service
# which sets Raz up when there is internet, and tries again at every start until it has worked.
# Log: journalctl -u jazai-raz-firstboot
set -euo pipefail
BOOT="${JAZAI_BOOT:-/boot/firmware}"
KEEP=/var/lib/jazai-raz-firstboot
SUDO_RULE=/etc/sudoers.d/jazai-raz-firstboot
work=""

clean_up() {          # also when setup.sh fails: the rule must never outlive it
  rm -f "$SUDO_RULE"
  [ -z "$work" ] || rm -rf "$work"
}

install_it() {
  install -d -m 700 "$KEEP"
  cp "$BOOT/jazai-raz-firstboot.sh" "$KEEP/firstboot.sh"
  cp "$BOOT/jazai-raz.tgz" "$KEEP/raz.tgz"
  install -m 600 "$BOOT/jazai-raz.json" "$KEEP/raz.json"
  rm -f "$BOOT/jazai-raz.json"                 # it holds the key for your PC, and any computer can read this partition
  sync
  cat > /etc/systemd/system/jazai-raz-firstboot.service <<UNIT
[Unit]
Description=JazAI Raz first setup
After=network-online.target
Wants=network-online.target
ConditionPathExists=$KEEP/raz.json

[Service]
Type=oneshot
ExecStart=/bin/bash $KEEP/firstboot.sh run
TimeoutStartSec=2h
Restart=on-failure
RestartSec=60

[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload
  systemctl enable jazai-raz-firstboot.service
  systemctl start --no-block jazai-raz-firstboot.service
}

run_it() {
  local who home
  who="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["user"])' "$KEEP/raz.json")"
  [[ "$who" =~ ^[a-z][a-z0-9_-]{0,30}$ ]] || { echo "No usable user name on the card."; exit 1; }
  home="$(getent passwd "$who" | cut -d: -f6)"
  [ -d "$home" ] || { echo "The user $who does not exist yet."; exit 1; }
  # Straight into the PC with a network cable: nobody hands out addresses there, so after DHCP fails both make up their own.
  if command -v nmcli >/dev/null 2>&1 && python3 -c 'import json,sys; sys.exit("ethernet" not in json.load(open(sys.argv[1]))["links"])' "$KEEP/raz.json"; then
    nmcli -t -f NAME connection show | grep -qx jazai-cable || nmcli connection add type ethernet con-name jazai-cable \
      ifname eth0 ipv4.method link-local ipv6.method link-local connection.autoconnect yes connection.autoconnect-priority -50 || true
  fi
  trap clean_up EXIT
  trap 'exit 1' TERM INT
  work="$(mktemp -d /var/tmp/jazai-raz.XXXXXX)"
  tar -xzf "$KEEP/raz.tgz" -C "$work"
  install -m 600 "$KEEP/raz.json" "$work/raz.json"
  chown -R "$who": "$work"
  printf '%s ALL=(ALL) NOPASSWD: ALL\n' "$who" > "$SUDO_RULE"      # only while setup.sh runs
  chmod 440 "$SUDO_RULE"
  runuser -u "$who" -- env HOME="$home" USER="$who" bash "$work/raz/setup.sh" --card "$work/raz.json"
  rm -rf "$KEEP"
  systemctl disable jazai-raz-firstboot.service
  echo "JazAI Raz is set up."
}

case "${1:-}" in
  install) install_it ;;
  run) run_it ;;
  *) echo "firstboot.sh install | run"; exit 2 ;;
esac
