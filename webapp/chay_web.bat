@echo off
rem GATE VISION - bam doi file nay de chay Web + AI tren Windows (thu tren PC truoc khi nap len Pi).
rem - Da du thu vien (fastapi, uvicorn, multipart, ultralytics, ncnn, onnxruntime, cv2) thi chay luon.
rem - Thieu thi tu cai: torch/torchvision ban CPU roi requirements-pi.txt, sau do chay.
rem Doi GV_DEV thanh 0 neu muon chay that (khong co du lieu mau, khong co cong cu thu).
setlocal
cd /d "%~dp0"
title GATE VISION server

rem Co file cloud.env thi day du lieu len web public. Xem deploy\HUONG_DAN_WEB_PUBLIC.md
if exist cloud.env for /f "usebackq eol=# tokens=1,* delims==" %%a in ("cloud.env") do (
  if /i "%%a"=="GV_CLOUD_URL" set "GV_CLOUD_URL=%%b"
  if /i "%%a"=="GV_SYNC_TOKEN" set "GV_SYNC_TOKEN=%%b"
  if /i "%%a"=="GV_CLOUD_APPROVE" set "GV_CLOUD_APPROVE=%%b"
)
if not defined GV_DEV set GV_DEV=1
if not defined GV_GPIO set GV_GPIO=mock
if not defined GV_C2_SOURCE set GV_C2_SOURCE=http
if not defined GV_DEV_C2_DELAY_S set GV_DEV_C2_DELAY_S=9999
if not defined GV_TIMING_CSV set GV_TIMING_CSV=server/data/timing_pc.csv
if not defined PORT set PORT=8000
if not defined HOST set HOST=127.0.0.1
set LIBS=fastapi, uvicorn, multipart, ultralytics, ncnn, onnxruntime, cv2

set PYCMD=
where py >nul 2>nul && set PYCMD=py
if not defined PYCMD (
  where python >nul 2>nul && set PYCMD=python
)
if not defined PYCMD (
  echo Khong tim thay Python. Hay cai Python 3.10 tro len tu https://www.python.org/downloads/
  echo va tick "Add python.exe to PATH" khi cai.
  pause
  exit /b 1
)

%PYCMD% -c "import %LIBS%" >nul 2>nul
if not errorlevel 1 (
  echo Da co du thu vien -^> bo qua buoc cai dat.
) else (
  echo Thieu thu vien, dang cai dat lan dau ^(co the mat 5-15 phut^)...
  %PYCMD% -m pip install --upgrade pip
  %PYCMD% -c "import torch, torchvision" >nul 2>nul
  if errorlevel 1 (
    %PYCMD% -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
    if errorlevel 1 (
      echo Cai torch ban CPU that bai. Kiem tra ket noi mang roi chay lai.
      pause
      exit /b 1
    )
  )
  %PYCMD% -m pip install -r requirements-pi.txt
  if errorlevel 1 (
    echo Cai requirements-pi.txt that bai. Chup man hinh loi gui lai.
    pause
    exit /b 1
  )
  %PYCMD% -c "import %LIBS%; print('ALL LIBS OK')"
  if errorlevel 1 (
    echo Cai xong nhung van thieu thu vien ^(xem loi o tren^).
    pause
    exit /b 1
  )
)

if not exist "server\models\plate_ocr.onnx" (
  echo Thieu server\models\plate_ocr.onnx - hay git pull lai.
  pause
  exit /b 1
)

echo.
echo Server dang chay tai http://localhost:%PORT%  (bam Ctrl+C de tat)
echo Doi 5-15 giay toi khi thay "[ai] da nap model ..." roi moi ban anh thu.
echo.
start "" cmd /c "timeout /t 3 /nobreak >nul & start http://localhost:%PORT%"
%PYCMD% -m uvicorn server.main:app --host %HOST% --port %PORT%

echo.
echo Server da dung. Neu thay loi o tren, chup man hinh gui lai.
pause
