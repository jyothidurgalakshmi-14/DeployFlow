#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if [ ! -d .venv ];then python3 -m venv .venv;fi
. .venv/bin/activate
pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
exec python app.py
