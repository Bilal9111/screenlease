#!/bin/sh
# Builds build/ScreenLease.app, the menu bar button.
set -e
cd "$(dirname "$0")"
app=build/ScreenLease.app
mkdir -p "$app/Contents/MacOS"
cp app/Info.plist "$app/Contents/Info.plist"
swiftc -O app/ScreenLease.swift -o "$app/Contents/MacOS/ScreenLease"
codesign --force --sign - "$app"
echo "Built $PWD/$app"
