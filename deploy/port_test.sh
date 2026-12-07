#!/usr/bin/env bash
set +e
ufw allow 27180/tcp >/dev/null 2>&1 && echo "ufw allowed 27180"
mkdir -p /tmp/porttest && cd /tmp/porttest
nohup python3 -m http.server 27180 --bind 0.0.0.0 >/tmp/porttest.log 2>&1 &
echo $! > /tmp/porttest.pid
sleep 2
ss -ltnp | grep 27180
curl -s -m 3 -o /dev/null -w "local:%{http_code}\n" http://127.0.0.1:27180/
