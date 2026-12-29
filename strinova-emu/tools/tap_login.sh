#!/bin/bash
# Quick tap-through login for the real device (OnePlus PKG110, 2780x1264 landscape).
# Usage: tap_login.sh [DEVICE_ID] [--fresh] [--first]
#   --fresh : force-stop the game first (clean start)
#   --first : also walk the first-run age/country form
D=${1:-3B659R00RHQ00000}
FRESH=0; FIRST=0
for a in "$@"; do
  [ "$a" = "--fresh" ] && FRESH=1
  [ "$a" = "--first" ] && FIRST=1
done
A="adb -s $D"

tap() { $A shell input tap "$1" "$2"; }

$A shell input keyevent KEYCODE_WAKEUP
$A shell input keyevent 82   # dismiss keyguard if any
sleep 1

if [ "$FRESH" = "1" ]; then
  echo "[tap] force-stop"
  $A shell am force-stop com.idreamsky.strinova
  sleep 2
fi
$A shell am start -n com.idreamsky.strinova/com.epicgames.ue4.SplashActivity >/dev/null
echo "[tap] waiting for title screen..."
sleep 50

echo "[tap] Log In / Start Game"
tap 1388 990
sleep 8
echo "[tap] consent Agree (if shown)"
tap 1704 882
sleep 6
echo "[tap] Log In / Start Game (post-consent)"
tap 1388 990
sleep 6
echo "[tap] MSDK Guest (if shown)"
tap 1434 986
sleep 6

if [ "$FIRST" = "1" ]; then
  echo "[tap] age form: DOB field"
  tap 1464 626; sleep 3
  echo "[tap] age form: Done (default 2008-10-25)"
  tap 2616 390; sleep 2
  echo "[tap] age form: Country field"
  tap 1464 826; sleep 3
  echo "[tap] age form: Done (Non-EU countries)"
  tap 2616 390; sleep 2
  echo "[tap] age form: NEXT STEP"
  tap 1464 1052; sleep 8
fi

echo "[tap] Start Game"
tap 1388 990
sleep 6
echo "[tap] Start Game (retry)"
tap 1388 990
sleep 8

# The "Have you played Strinova on PC?" page is opened by native login code on
# every launch (no server field suppresses it), so always auto-confirm it here
# to skip past it.  CONFIRM calls LoginSubSystem:StartGuideStep().  Set
# PC_PROMPT=0 only when debugging that page itself.
CONFIRM_TAP=${CONFIRM_TAP:-"1388 1113"}
SKIP_TAP=${SKIP_TAP:-"2652 96"}
if [ "${PC_PROMPT:-1}" = "1" ]; then
  echo "[tap] tutorial confirm ($CONFIRM_TAP)"
  tap $CONFIRM_TAP
  sleep 8
else
  echo "[tap] PC prompt skipped (server flag)"
fi
# Apartment / dorm quest cutscene: it opens right after the PC prompt with a
# SKIP button in the top-right. Clicking it asks "Do you wish to skip?" in a
# NOTICE dialog, which the next step confirms.
if [ "${DORM_QUEST_SKIP:-${TUTORIAL_SKIP:-1}}" = "1" ]; then
  echo "[tap] dorm quest skip ($SKIP_TAP)"
  tap $SKIP_TAP
  sleep 8
else
  echo "[tap] dorm quest skip disabled (debug)"
fi
# NOTICE ("Do you wish to skip?") -> CONFIRM, then tap SKIP once more in case a
# second apartment sequence was queued behind the first one.
if [ "${SKIP_NOTICE:-1}" = "1" ]; then
  echo "[tap] notice confirm (1668 815)"
  tap 1668 815
  sleep 8
  echo "[tap] dorm quest skip (second pass)"
  tap $SKIP_TAP
  sleep 6
fi
echo "[tap] done"
