#!/usr/bin/env bash
# Kör appen i emulatorn mot en lokal Underhåll-server (10.0.2.2 = datorn som kör emulatorn).
set -x
mkdir -p testresultat
adb install -r ut/Underhall.apk
adb logcat -c
adb shell am start -a android.intent.action.VIEW -d "underhall://connect?url=http://10.0.2.2:8090" se.underhall.app
sleep 25
adb exec-out screencap -p > testresultat/1-start.png
adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1 && adb pull /sdcard/ui.xml testresultat/1-ui.xml
# Byt till Arbetsordrar via adressen (testar navigering)
adb shell input swipe 500 1500 500 600 300
sleep 3
adb exec-out screencap -p > testresultat/2-efter-scroll.png
adb logcat -d -v time > testresultat/logcat-allt.txt
grep -iE "Underhall|chromium|AndroidRuntime|WebView|cr_" testresultat/logcat-allt.txt > testresultat/logcat.txt || true
adb shell dumpsys activity activities | grep -iE "mResumedActivity|topResumedActivity" > testresultat/aktivitet.txt || true
cp server.log testresultat/ 2>/dev/null || true
ls -la testresultat
