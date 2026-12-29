#!/system/bin/sh
# Re-apply everything that is lost on reboot, then start the local servers.
# Run as root:  su -c 'sh /data/local/tmp/boot_restore.sh'
BASE=/data/data/com.termux/files/home/strinova

# 1. DNS override (hosts bind mount) -- /system is read-only/reset on reboot.
chcon u:object_r:system_file:s0 /data/local/tmp/hosts
mount --bind /data/local/tmp/hosts /system/etc/hosts

# 2. Port redirects for the dir/lobby/tunnel endpoints.
sh /data/local/tmp/rules.sh

# 3. Restart the Python emulators.
for p in $(ps -A -o PID,ARGS | grep "python dirsrv.py" | grep -v grep | awk '{print $1}'); do
  kill "$p"
done
for p in $(ps -A -o PID,ARGS | grep "python tconnd2.py" | grep -v grep | awk '{print $1}'); do
  kill "$p"
done
sleep 1
cd "$BASE" || exit 1
rm -f d1.log d2.log d1.out d2.out
sh /data/local/tmp/start_core.sh

echo "=== hosts ==="
grep strinova /system/etc/hosts
echo "=== iptables ==="
iptables -t nat -S STRINOVA | head -8
