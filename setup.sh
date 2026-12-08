#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
sudo apt update
sudo apt install -y python3-opencv python3-numpy python3-dev python3-setuptools python3-psutil v4l-utils curl git
if ! python3 -c 'import RepkaPi.GPIO' 2>/dev/null; then
 tmp=$(mktemp -d)
 git clone https://gitflic.ru/project/repka_pi/repkapigpiofs.git "$tmp/repkapigpiofs"
 (cd "$tmp/repkapigpiofs" && sudo python3 setup.py install)
 rm -rf "$tmp"
fi
python3 -c 'import RepkaPi.GPIO as G; print(G.VERSION)'
mkdir -p models results
base=https://raw.githubusercontent.com/chuanqi305/MobileNet-SSD/master
for f in deploy.prototxt mobilenet_iter_73000.caffemodel; do
 curl -fL --retry 3 "$base/$f" -o "models/$f.tmp"
 mv "models/$f.tmp" "models/$f"
done
python3 -c 'import cv2; n=cv2.dnn.readNetFromCaffe("models/deploy.prototxt","models/mobilenet_iter_73000.caffemodel"); print(cv2.__version__, "model loaded")'
