#!/bin/bash
# Set up / restart everything the local Strinova server needs on the real device.
# Usage: device_server_setup.sh [DEVICE_ID] [--dns] [--no-iptables]
#   --dns          : also start the DNS logging/sinkhole proxy and redirect port 53
#   --no-iptables  : only (re)start the python servers
D=${1:-3B659R00RHQ00000}
WITH_DNS=0
WITH_IPT=1
for a in "$@"; do
  [ "$a" = "--dns" ] && WITH_DNS=1
  [ "$a" = "--no-iptables" ] && WITH_IPT=0
done
A="adb -s $D"
BASE=/data/data/com.termux/files/home/strinova
PY=/data/data/com.termux/files/usr/bin/python
HERE=$(cd "$(dirname "$0")" && pwd)

# Termux uid changes with every reinstall (u0_a191 = 10191 on 2026-11-17).
TUID=$($A shell "su -c 'stat -c %u /data/data/com.termux/files/home'" | tr -d '\r')
[ -n "$TUID" ] || { echo "cannot read Termux home uid"; exit 1; }

echo "[setup] pushing scripts (termux uid $TUID)"
$A push "$HERE/dirsrv.py"    /data/local/tmp/dirsrv.py    >/dev/null
$A push "$HERE/dns_proxy.py" /data/local/tmp/dns_proxy.py >/dev/null
$A push "$HERE/sinkhole.txt" /data/local/tmp/sinkhole.txt >/dev/null
$A push "$HERE/../work/sessions/r12/reply.bin" /data/local/tmp/reply.bin >/dev/null
$A shell "su -c 'cp /data/local/tmp/dirsrv.py /data/local/tmp/dns_proxy.py $BASE/ && chown $TUID:$TUID $BASE/dirsrv.py $BASE/dns_proxy.py && chmod 644 /data/local/tmp/reply.bin /data/local/tmp/sinkhole.txt'"

echo "[setup] (re)starting dirsrv 11001 + 11002, tconnd2 udp/8700"
$A shell "su -c 'pkill -f dirsrv.py; pkill -f tconnd2.py; true'"
sleep 1
$A shell "su -c 'cd $BASE && rm -f d1.log d2.log d1.out d2.out t.log t.out; nohup $PY dirsrv.py 11001 d1.log 11002 > d1.out 2>&1 </dev/null & nohup $PY dirsrv.py 11002 d2.log > d2.out 2>&1 </dev/null & nohup $PY tconnd2.py t.log > t.out 2>&1 </dev/null &'"
sleep 3
$A shell "su -c 'ss -tln | grep 1100; ss -uln | grep 8700'"

if [ "$WITH_IPT" = "1" ]; then
  echo "[setup] iptables rules (custom chain STRINOVA)"
  cat > /tmp/rules.sh <<'EOS'
for t in iptables ip6tables; do
  $t -t nat -N STRINOVA 2>/dev/null
  $t -t nat -F STRINOVA
  $t -t nat -C OUTPUT -j STRINOVA 2>/dev/null || $t -t nat -A OUTPUT -j STRINOVA
  $t -t nat -A STRINOVA -p tcp --dport 11001 -j REDIRECT --to-ports 11001
  $t -t nat -A STRINOVA -p tcp --dport 11002 -j REDIRECT --to-ports 11002
  $t -t nat -A STRINOVA -p udp --dport 11001 -j REDIRECT --to-ports 11001
  $t -t nat -A STRINOVA -p udp --dport 11002 -j REDIRECT --to-ports 11002
  $t -t nat -A STRINOVA -p udp --dport 8700 -j REDIRECT --to-ports 8700
done
echo RULES_OK
EOS
  $A push /tmp/rules.sh /data/local/tmp/rules.sh >/dev/null
  $A shell "su -c 'sh /data/local/tmp/rules.sh'"
fi

if [ "$WITH_DNS" = "1" ]; then
  UP=${DNS_UPSTREAM:-192.168.15.1}
  echo "[setup] starting DNS logging/sinkhole proxy (upstream $UP)"
  $A shell "su -c 'pkill -f dns_proxy.py; true'"
  sleep 1
  $A shell "su -c 'cd $BASE && nohup $PY dns_proxy.py $UP /data/local/tmp/sinkhole.txt dns.log > dns.out 2>&1 </dev/null &'"
  sleep 2
  cat > /tmp/dnsrule.sh <<'EOS'
for t in iptables ip6tables; do
  $t -t nat -A STRINOVA -p udp --dport 53 -m mark ! --mark 0x1 -j REDIRECT --to-ports 5353
  $t -t nat -A STRINOVA -p tcp --dport 53 -m mark ! --mark 0x1 -j REDIRECT --to-ports 5353
done
echo DNS_RULE_OK
EOS
  $A push /tmp/dnsrule.sh /data/local/tmp/dnsrule.sh >/dev/null
  $A shell "su -c 'sh /data/local/tmp/dnsrule.sh'"
fi

echo "[setup] done. Logs: $BASE/d1.log d2.log t.log dns.log"
