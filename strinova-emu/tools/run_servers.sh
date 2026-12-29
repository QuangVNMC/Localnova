#!/system/bin/sh
BASE=/data/data/com.termux/files/home/strinova
PY=/data/data/com.termux/files/usr/bin/python
pkill -f dirsrv.py 2>/dev/null
pkill -f tconnd2.py 2>/dev/null
sleep 1
cd "$BASE" || exit 1
rm -f d1.log d2.log d1.out d2.out t.log t.out
nohup "$PY" dirsrv.py 11001 d1.log 11002 >d1.out 2>&1 &
nohup "$PY" dirsrv.py 11002 d2.log >d2.out 2>&1 &
nohup "$PY" tconnd2.py t.log >t.out 2>&1 &
sleep 2
echo "--- pids ---"
ps -A -o PID,USER,ARGS | grep -E "dirsrv|tconnd" | grep -v grep
echo "--- listeners ---"
ss -tln | grep 1100
