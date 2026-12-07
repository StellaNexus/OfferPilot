#!/usr/bin/env bash
set +e
echo "--- host"
hostname; uname -sr
echo "--- python"
python3 -V; python3 -c "import venv; print('venv-ok')" 2>&1 | tail -1
echo "--- net"
ss -ltnp 2>/dev/null | grep -E ':(80|443|27180|8080|20292|3306) ' | sed 's/users:.*//'
echo "--- nginx"
ls /etc/nginx/sites-enabled/ 2>/dev/null
nginx -v 2>&1
echo "--- res"
free -m | sed -n '1,2p'; df -h / | tail -1
echo "--- pypi"
curl -s -m 8 -o /dev/null -w 'pypi:%{http_code}\n' https://pypi.org/simple/ 
echo "--- ufw"
ufw status 2>/dev/null | head -3
echo "--- diag"
ls /opt /srv 2>/dev/null
