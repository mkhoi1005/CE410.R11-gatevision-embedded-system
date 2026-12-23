#!/usr/bin/env bash
# GATE VISION - cai web public len may ao Oracle Cloud (Ubuntu). Chay lai duoc nhieu lan (de cap nhat).
#   sudo bash webapp/deploy/cai_dat_oracle.sh TEN-CUA-BAN.duckdns.org
#
# Script lam: tao nguoi dung rieng "gatevision", chep code vao /opt/gatevision, cai FastAPI (khong cai AI),
# cai Caddy (HTTPS tu dong), tao dich vu systemd, mo cong 80/443 trong iptables cua may ao.
# KHONG dung toi cac dich vu khac dang chay tren may (vi du bot Discord).
set -euo pipefail
DOMAIN="${1:-}"
APP=/opt/gatevision
DATA=/var/lib/gatevision
ENVF=/etc/gatevision/cloud.env
PORT="${GV_PORT:-8100}"
SRC="$(cd "$(dirname "$0")/.." && pwd)"

say()  { printf '\n\033[1;36m[gatevision]\033[0m %s\n' "$*"; }
fail() { printf '\n\033[1;31m[LOI]\033[0m %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || fail "Hay chay bang sudo."
[[ "$DOMAIN" =~ ^[a-z0-9.-]+\.[a-z]{2,}$ ]] || fail "Thieu ten mien. Vi du: sudo bash $0 gatevision.duckdns.org"
command -v apt-get >/dev/null || fail "Script nay chi viet cho Ubuntu/Debian."

# ---- cong 80/443 dang co chuong trinh khac dung thi dung lai, khong tu tat ho
for p in 80 443; do
  who="$(ss -ltnpH "sport = :$p" | grep -v '"caddy"' || true)"
  [ -z "$who" ] || fail "Cong $p dang duoc chuong trinh khac dung, chua cai gi ca: $who"
done
if [ -f /etc/caddy/Caddyfile ] && ! grep -q "GATE VISION" /etc/caddy/Caddyfile && grep -qvE '^\s*(#|$)' /etc/caddy/Caddyfile && systemctl is-active -q caddy; then
  fail "May da co Caddy voi cau hinh rieng. Hay tu them khoi trong deploy/Caddyfile.mau vao /etc/caddy/Caddyfile."
fi

say "1/5 Cai goi he thong"
# Ubuntu (needrestart) mo bang hoi "khoi dong lai dich vu nao" sau khi cai goi; bang bi an nen script dung im.
# Tat bang hoi, va khong tu khoi dong lai dich vu nao khac tren may.
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
apt-get update -qq
apt-get install -y -qq python3 python3-venv rsync curl gnupg debian-keyring debian-archive-keyring apt-transport-https >/dev/null
if ! command -v caddy >/dev/null; then
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt > /etc/apt/sources.list.d/caddy-stable.list
  chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -qq && apt-get install -y -qq caddy >/dev/null
fi

say "2/5 Chep code va cai thu vien"
id gatevision >/dev/null 2>&1 || useradd --system --home "$DATA" --shell /usr/sbin/nologin gatevision
install -d -o gatevision -g gatevision -m 750 "$DATA"
install -d "$APP/server" "$APP/web" /etc/gatevision
rsync -a --delete --exclude data --exclude models --exclude tests --exclude edge --exclude __pycache__ "$SRC/server/" "$APP/server/"
rsync -a --delete "$SRC/web/" "$APP/web/"
[ -x "$APP/.venv/bin/python" ] || python3 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install -q --upgrade pip
"$APP/.venv/bin/pip" install -q -r "$APP/server/requirements.txt"

say "3/5 Cau hinh va dich vu"
if [ ! -f "$ENVF" ]; then
  umask 077
  printf 'GV_ROLE=cloud\nGV_DATA_DIR=%s\nGV_SYNC_TOKEN=%s\n' "$DATA" "$(python3 -c 'import secrets; print(secrets.token_hex(32))')" > "$ENVF"
  umask 022
fi
chmod 600 "$ENVF"
cat > /etc/systemd/system/gatevision-web.service <<UNIT
[Unit]
Description=GATE VISION - web public
After=network-online.target
Wants=network-online.target

[Service]
User=gatevision
WorkingDirectory=$APP
EnvironmentFile=$ENVF
ExecStart=$APP/.venv/bin/python -m uvicorn server.main:app --host 127.0.0.1 --port $PORT --proxy-headers --forwarded-allow-ips 127.0.0.1 --timeout-graceful-shutdown 3
Restart=always
RestartSec=3
MemoryMax=300M
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=$DATA

[Install]
WantedBy=multi-user.target
UNIT
sed -e "s/{{DOMAIN}}/$DOMAIN/" -e "s/{{PORT}}/$PORT/" "$SRC/deploy/Caddyfile.mau" > /etc/caddy/Caddyfile
systemctl daemon-reload
systemctl enable -q gatevision-web caddy
systemctl restart gatevision-web
systemctl restart caddy

say "4/5 Mo cong 80/443 trong iptables cua may ao"
if command -v iptables >/dev/null; then
  for p in 80 443; do
    iptables -C INPUT -p tcp --dport "$p" -m state --state NEW -j ACCEPT 2>/dev/null \
      || iptables -I INPUT 1 -p tcp --dport "$p" -m state --state NEW -j ACCEPT      # phai dung TRUOC dong REJECT san co
  done
  if command -v netfilter-persistent >/dev/null; then netfilter-persistent save >/dev/null 2>&1; else
    echo "  (khong co netfilter-persistent: sau khi khoi dong lai may, chay lai script nay de mo cong)"; fi
fi

say "5/5 Kiem tra"
for _ in $(seq 20); do curl -fs "http://127.0.0.1:$PORT/api/v1/healthz" >/dev/null && break; sleep 0.5; done
curl -fs "http://127.0.0.1:$PORT/api/v1/healthz" >/dev/null || { journalctl -u gatevision-web -n 30 --no-pager; fail "Web khong len, xem loi o tren."; }
echo "  Web dang chay ben trong may ao."
PW="$(journalctl -u gatevision-web --no-pager -o cat | grep -oP 'admin / \K\S+' | tail -1 || true)"
echo
echo "================================================================"
echo " Dia chi      : https://$DOMAIN"
[ -z "$PW" ] || echo " Lan dau      : admin / $PW   (bi buoc doi ngay khi dang nhap)"
echo " Chep 2 dong nay vao webapp/cloud.env tren Pi (KHONG gui len nhom chat, KHONG day len GitHub):"
echo "   GV_CLOUD_URL=https://$DOMAIN"
echo "   $(grep '^GV_SYNC_TOKEN=' "$ENVF")"
echo "================================================================"
echo "Neu https chua mo duoc: kiem tra Security List tren trang Oracle da mo TCP 80 va 443 chua,"
echo "va ten mien da tro ve IP cua may nay chua. Xem loi Caddy: journalctl -u caddy -n 50"
