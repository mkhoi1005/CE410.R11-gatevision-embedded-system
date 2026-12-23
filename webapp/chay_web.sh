#!/usr/bin/env bash
# GATE VISION - chay Web + AI (Linux, Raspberry Pi 4). Cach dung:
#     cd ~/CE410.R11-gatevision-embedded-system/webapp && bash chay_web.sh
#
# - Neu .venv da co DU thu vien (fastapi, uvicorn, multipart, ultralytics, ncnn, onnxruntime, cv2)
#   thi KHONG tai gi ca, chay web ngay.
# - Neu thieu thi cai theo quy trinh da chay thanh cong tren Pi 4 (the 32 GB):
#     venv rieng + TMPDIR=~/pip_tmp + --no-cache-dir + torch/torchvision ban CPU (khong keo CUDA)
#     roi moi cai requirements-pi.txt.
#
# Bien tuy chon (dat truoc lenh):  PORT=8000  HOST=0.0.0.0  GV_DEV=1  GV_GPIO=mock
#   CAI_LAI=1 bash chay_web.sh   -> xoa .venv va cai lai tu dau
#   CHI_CAI=1 bash chay_web.sh   -> chi cai/kiem tra thu vien, khong chay web
set -u
cd "$(dirname "$0")" || exit 1
WEBAPP_DIR="$(pwd)"
VENV="$WEBAPP_DIR/.venv"
PY_SYS="${PYTHON:-python3}"
LIBS="fastapi, uvicorn, multipart, ultralytics, ncnn, onnxruntime, cv2"

say()  { printf '\n\033[1;36m[gatevision]\033[0m %s\n' "$*"; }
fail() { printf '\n\033[1;31m[LOI]\033[0m %s\n' "$*"; exit 1; }

libs_ok() { "$1" -c "import $LIBS" >/dev/null 2>&1; }

command -v "$PY_SYS" >/dev/null 2>&1 || fail "Khong tim thay python3. Chay: sudo apt install -y python3 python3-venv python3-pip"
"$PY_SYS" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
  || fail "Can Python 3.10 tro len (dang co: $("$PY_SYS" --version 2>&1))."

if [ "${CAI_LAI:-0}" = "1" ] && [ -d "$VENV" ]; then
  say "CAI_LAI=1: xoa .venv cu de cai lai tu dau"
  rm -rf "$VENV"
fi

# ------------------------------------------------------------------ 1. da du thu vien chua?
PY=""
if [ -x "$VENV/bin/python" ] && libs_ok "$VENV/bin/python"; then
  PY="$VENV/bin/python"
  say "Da co du thu vien trong .venv -> bo qua buoc cai dat."
elif [ ! -d "$VENV" ] && libs_ok "$PY_SYS"; then
  PY="$PY_SYS"
  say "Python he thong da co du thu vien -> bo qua buoc cai dat."
fi

# ------------------------------------------------------------------ 2. cai dat (chi khi thieu)
if [ -z "$PY" ]; then
  say "Thieu thu vien, bat dau cai dat (chi lam lan dau, mat 10-30 phut tren Pi 4)."

  # 2.1 kiem tra cho trong tren the nho: torch CPU + ultralytics can khoang 3 GB
  AVAIL_KB=$(df -Pk "$HOME" | awk 'NR==2 {print $4}')
  if [ -n "$AVAIL_KB" ] && [ "$AVAIL_KB" -lt 3000000 ]; then
    df -h /
    fail "The nho chi con $((AVAIL_KB / 1024)) MB trong (can >= 3 GB).
  - Don rac: rm -rf ~/.cache/pip /tmp/pip-* ~/pip_tmp
  - Neu cot Size o dong '/' chi 4-8G (the chua mo het): sudo raspi-config --expand-rootfs && sudo reboot"
  fi

  # 2.2 venv rieng cho webapp (tranh loi externally-managed-environment cua Raspberry Pi OS).
  #     Tao khong duoc (thieu python3-venv) thi cai goi he thong bang apt roi tao lai.
  if [ ! -x "$VENV/bin/pip" ]; then
    rm -rf "$VENV"
    if ! "$PY_SYS" -m venv "$VENV" >/dev/null 2>&1; then
      say "Cai python3-venv / python3-pip bang apt (can mat khau sudo)"
      rm -rf "$VENV"
      sudo apt update && sudo apt install -y python3-venv python3-pip || fail "apt install that bai."
      "$PY_SYS" -m venv "$VENV" || fail "Khong tao duoc .venv"
    fi
  fi
  PY="$VENV/bin/python"

  # 2.4 cai vao thu muc tam tren the nho thay vi /tmp (tmpfs nho -> 'No space left on device')
  PIP_TMP="$HOME/pip_tmp"
  mkdir -p "$PIP_TMP"
  export TMPDIR="$PIP_TMP"
  PIP="$PY -m pip install --no-cache-dir"

  $PIP --upgrade pip || fail "Nang cap pip that bai (kiem tra mang)."

  # torch/torchvision ban CPU (ultralytics can). Cai TRUOC de requirements khong keo ban CUDA nang.
  if ! "$PY" -c "import torch, torchvision" >/dev/null 2>&1; then
    $PIP torch torchvision --index-url https://download.pytorch.org/whl/cpu \
      || fail "Cai torch ban CPU that bai. Chay lai: CAI_LAI=1 bash chay_web.sh"
  fi

  $PIP -r requirements-pi.txt || fail "Cai requirements-pi.txt that bai. Chep nguyen doan loi o tren gui lai."

  rm -rf "$PIP_TMP"
  unset TMPDIR

  libs_ok "$PY" || { "$PY" -c "import $LIBS"; fail "Cai xong nhung van thieu thu vien (xem loi o tren)."; }
  say "ALL LIBS OK - da cai xong thu vien."
fi

if [ "${CHI_CAI:-0}" = "1" ]; then
  "$PY" -c "import $LIBS; print('ALL LIBS OK')"
  exit 0
fi

# ------------------------------------------------------------------ 3. chay web + AI
# Mac dinh cho Pi 4 khi chua noi phan cung that (giong quy trinh test). Doi khi chay that:
#   GV_DEV=0 GV_GPIO=pigpio bash chay_web.sh
# Co file cloud.env (GV_CLOUD_URL, GV_SYNC_TOKEN) thi day du lieu len web public. Xem deploy/HUONG_DAN_WEB_PUBLIC.md
if [ -f cloud.env ]; then
  while IFS='=' read -r k v; do
    case "$k" in GV_CLOUD_URL|GV_SYNC_TOKEN|GV_CLOUD_APPROVE) export "$k=$(printf '%s' "$v" | tr -d '\r')" ;; esac
  done < cloud.env
fi
export GV_DEV="${GV_DEV:-1}"
export GV_GPIO="${GV_GPIO:-mock}"
export GV_C2_SOURCE="${GV_C2_SOURCE:-http}"
export GV_DEV_C2_DELAY_S="${GV_DEV_C2_DELAY_S:-9999}"
export GV_TIMING_CSV="${GV_TIMING_CSV:-server/data/timing_pi.csv}"
PORT="${PORT:-8000}"
HOST="${HOST:-0.0.0.0}"

# Model AI phai co san (nap len cung repo)
[ -f server/models/plate_ocr.onnx ] || fail "Thieu server/models/plate_ocr.onnx - hay git pull lai."
[ -f server/models/plate_ncnn_model/model.ncnn.bin ] || fail "Thieu server/models/plate_ncnn_model - hay git pull lai."

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
say "Server dang chay. Mo trinh duyet: http://${IP:-localhost}:$PORT  (Ctrl+C de tat)"
echo "    Doi 5-15 giay toi khi thay '[ai] da nap model ...' roi moi ban anh thu."
exec "$PY" -m uvicorn server.main:app --host "$HOST" --port "$PORT"
