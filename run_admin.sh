#!/data/data/com.termux/files/usr/bin/bash
cd "$(dirname "$0")"
while true; do
  python -m admin.app
  echo "admin site exited, restarting in 5s..."
  sleep 5
done
