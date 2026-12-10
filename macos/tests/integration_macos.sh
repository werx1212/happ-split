#!/bin/bash
# Проверка на настоящем Mac (GitHub Actions, sudo без пароля): ставим хелпер из собранного
# приложения, включаем правила, смотрим, что появился utun и интернет работает, удаляем.
set -euo pipefail
cd "$(dirname "$0")/.."
RES=build/resources
sudo ./install-helper.sh "$RES"
test -S /var/run/happsplit.sock
call() { python3 -c "import sys,json; sys.path.insert(0,'.'); from happsplit_mac import helperd as H; print(json.dumps(H.call(*sys.argv[1:2], **json.loads(sys.argv[2]))))" "$@"; }

call apply '{"cfg": {"mode": "vpn", "apps": [{"path": "/usr/bin/curl", "route": "direct"}], "hosts": ["*.example.com"]}}' | tee /tmp/apply.json
grep -q '"ok": true' /tmp/apply.json
sleep 3
call status '{}' | tee /tmp/status.json
grep -q '"rules_active": true' /tmp/status.json
ifconfig | grep -q '^utun' 
netstat -rn -f inet | head -20
# Happ на раннере нет: всё идёт напрямую, но через TUN sing-box
curl -fsS -m 15 https://www.cloudflare.com/cdn-cgi/trace | grep '^ip='
sudo tail -5 "/Library/Application Support/HappSplit/sing-box.log" || true

call off '{}' | grep -q '"ok": true'
sleep 2
curl -fsS -m 15 https://www.cloudflare.com/cdn-cgi/trace | grep '^ip='
sudo ./uninstall.sh
test ! -e /Library/PrivilegedHelperTools/org.happsplit.helper
echo "интеграционная проверка macOS пройдена"
