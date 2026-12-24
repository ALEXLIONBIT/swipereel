#!/bin/sh
# Compila il client PC per Linux e Windows (serve il .NET SDK 10; Windows si compila da Linux).
# Risultato in client/dist/
set -e
cd "$(dirname "$0")"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
rm -rf dist bin obj
mkdir -p dist/linux/swipereel

dotnet publish SwipeReel.csproj -c Release -r win-x64 -o bin/win "$@"
cp bin/win/SwipeReel.exe dist/SwipeReel-windows-x64.exe

dotnet publish SwipeReel.csproj -c Release -r linux-x64 -o bin/linux "$@"
cp bin/linux/SwipeReel swipereel.png install-linux.sh dist/linux/swipereel/
tar -C dist/linux -czf dist/SwipeReel-linux-x64.tar.gz swipereel
rm -rf dist/linux
ls -lh dist
