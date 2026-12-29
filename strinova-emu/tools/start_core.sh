#!/system/bin/sh
BASE=/data/data/com.termux/files/home/strinova
PY=/data/data/com.termux/files/usr/bin/python
cd "$BASE" || exit 1
nohup "$PY" dirsrv.py 11001 d1.log 11002 >d1.out 2>&1 </dev/null &
nohup "$PY" dirsrv.py 11002 d2.log >d2.out 2>&1 </dev/null &
nohup "$PY" tconnd2.py t.log >t.out 2>&1 </dev/null &
sleep 2
echo "--- procs ---"
ps -A -o PID,ARGS | grep -E "[d]irsrv|[t]connd2"
echo "--- tcp ---"
ss -tln | grep 1100
echo "--- udp ---"
ss -uln | grep 8700
