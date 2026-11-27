#!/usr/bin/env bash
# Instalacja Radaru OLX na serwerze Ubuntu 24.04 (Hetzner CAX11 ARM albo CX x86; działa też na Oracle). Uruchamiane z katalogu ~/radar:
#     bash deploy/instaluj.sh <ADRES, np. 1-2-3-4.sslip.io> <HASŁO DLA ZESPOŁU>
# Robi: pakiety + Caddy (HTTPS z Let's Encrypt), otwarcie portów 80/443, Python venv, klucz odbiornika (RADAR_TOKEN),
# usługi systemd (panel + odbiornik, same wstają po restarcie), Caddy: panel za hasłem, /odbiornik za kluczem,
# codzienna kopia bazy o 4:00 (backup/baza, 5 ostatnich). Można uruchomić ponownie – nic się nie zdubluje.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive        # iptables-persistent nie pyta o nic w trakcie instalacji
HOST="${1:?podaj adres serwera}"; HASLO="${2:?podaj hasło dla zespołu}"
APP="$(cd "$(dirname "$0")/.." && pwd)"
cd "$APP"

echo "== pakiety"
sudo -E apt-get update -y
sudo -E apt-get install -y python3-venv python3-pip sqlite3 curl gpg debian-keyring debian-archive-keyring \
    apt-transport-https iptables-persistent
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
    | sudo gpg --batch --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
    | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  sudo apt-get update -y && sudo -E apt-get install -y caddy
fi

echo "== porty 80/443 (obraz Ubuntu w Oracle blokuje wszystko poza SSH)"
for p in 80 443; do
  sudo iptables -C INPUT -p tcp --dport "$p" -j ACCEPT 2>/dev/null || sudo iptables -I INPUT 1 -p tcp --dport "$p" -j ACCEPT
done
sudo netfilter-persistent save

echo "== Python"
[ -d venv ] || python3 -m venv venv
venv/bin/pip install --quiet --upgrade pip
venv/bin/pip install --quiet -r requirements.txt

echo "== klucz odbiornika"
touch .env && chmod 600 .env
grep -q '^RADAR_TOKEN=' .env || echo "RADAR_TOKEN=$(openssl rand -hex 24)" >> .env

echo "== usługi"
for s in radar-odbiornik radar-panel; do
  sed "s#__APP__#$APP#g; s#__USER__#$USER#g" "deploy/$s.service" | sudo tee "/etc/systemd/system/$s.service" >/dev/null
done
sudo systemctl daemon-reload
sudo systemctl enable radar-odbiornik radar-panel
sudo systemctl restart radar-odbiornik radar-panel

echo "== Caddy (HTTPS, hasło)"
HASH="$(caddy hash-password --plaintext "$HASLO")"
sed "s#__HOST__#$HOST#g; s#__HASH__#$HASH#g" deploy/Caddyfile.szablon | sudo tee /etc/caddy/Caddyfile >/dev/null
sudo systemctl reload caddy || sudo systemctl restart caddy

echo "== kopia bazy codziennie 4:00"
( crontab -l 2>/dev/null | grep -v radar-kopia || true
  echo "0 4 * * * cd $APP && venv/bin/python -c 'from src import admin; admin.kopia_bazy()' >/dev/null 2>&1 # radar-kopia"
) | crontab -

echo "GOTOWE: https://$HOST  (login: zespol)"
