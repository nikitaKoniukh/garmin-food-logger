#!/bin/bash
# Build the Food Logger watch app for Fenix 8 Pro.
# Usage:
#   bash watch/build.sh                  # device build, empty settings
#   bash watch/build.sh --bake           # bake FOODLOGGER_SERVER_URL and FOODLOGGER_TOKEN
#   bash watch/build.sh export           # store package (.iq)
#
# Environment:
#   CIQ_SDK              Connect IQ SDK folder
#   GARMIN_DEV_KEY       developer key (.der). Generated locally if missing.
#   FOODLOGGER_SERVER_URL / FOODLOGGER_TOKEN   used only with --bake
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

if [ -n "${JAVA_HOME:-}" ]; then
  export PATH="$JAVA_HOME/bin:$PATH"
fi
if ! java -version >/dev/null 2>&1; then
  echo "Java 17+ is required." >&2
  exit 2
fi

if [ -n "${CIQ_SDK:-}" ]; then
  SDK="${CIQ_SDK%/}"
elif [ -f "$HOME/.Garmin/ConnectIQ/current-sdk.cfg" ]; then
  SDK="$(cat "$HOME/.Garmin/ConnectIQ/current-sdk.cfg")"
else
  SDK_ROOT="$HOME/.Garmin/ConnectIQ/Sdks"
  SDK="$SDK_ROOT/$(ls "$SDK_ROOT" | tail -1)"
fi
[ -x "$SDK/bin/monkeyc" ] || { echo "Connect IQ SDK not found. Set CIQ_SDK." >&2; exit 2; }

KEY="${GARMIN_DEV_KEY:-$HERE/developer_key.der}"
if [ ! -f "$KEY" ]; then
  echo "Generating a local developer key at $KEY (git-ignored)."
  openssl genrsa -out "$HERE/developer_key.pem" 4096 >/dev/null 2>&1
  openssl pkcs8 -topk8 -inform PEM -outform DER -in "$HERE/developer_key.pem" -out "$KEY" -nocrypt
  rm -f "$HERE/developer_key.pem"
fi

DEVICE="fenix8pro47mm"
BAKE=0
EXPORT=0
for arg in "$@"; do
  case "$arg" in
    --bake) BAKE=1 ;;
    export) EXPORT=1 ;;
    fenix8pro47mm) DEVICE="$arg" ;;
  esac
done

WORK="$HERE/.build"
rm -rf "$WORK"
mkdir -p "$WORK" "$HERE/bin"
cp -R "$HERE/manifest.xml" "$HERE/monkey.jungle" "$HERE/source" "$HERE/resources" "$WORK/"

if [ "$BAKE" -eq 1 ]; then
  URL="${FOODLOGGER_SERVER_URL:-}"
  TOKEN="${FOODLOGGER_TOKEN:-}"
  [[ "$URL" =~ ^https:// ]] || { echo "--bake needs FOODLOGGER_SERVER_URL=https://..." >&2; exit 2; }
  [[ "$TOKEN" =~ ^[A-Za-z0-9]{16,}$ ]] || { echo "--bake needs FOODLOGGER_TOKEN of 16+ letters/digits" >&2; exit 2; }
  python3 - "$WORK/resources/settings/properties.xml" "$URL" "$TOKEN" <<'PY'
import pathlib, sys
path = pathlib.Path(sys.argv[1])
url, token = sys.argv[2].rstrip("/"), sys.argv[3]
text = path.read_text()
text = text.replace('<property id="serverUrl" type="string"></property>',
                    f'<property id="serverUrl" type="string">{url}</property>')
text = text.replace('<property id="token" type="string"></property>',
                    f'<property id="token" type="string">{token}</property>')
path.write_text(text)
PY
  echo "Baked server URL into this sideload build. Do not commit the .prg if it contains a real token."
fi

if [ ! -d "$HOME/.Garmin/ConnectIQ/Devices/$DEVICE" ]; then
  echo "Device files for $DEVICE are missing." >&2
  echo "Log in to Garmin and download them:" >&2
  echo "  connect-iq-sdk-manager login" >&2
  echo "  connect-iq-sdk-manager device download -d $DEVICE" >&2
  exit 3
fi

cd "$WORK"
if [ "$EXPORT" -eq 1 ]; then
  "$SDK/bin/monkeyc" -e -r -f monkey.jungle -y "$KEY" -o "$HERE/bin/foodlogger.iq" -w
  echo "exported $HERE/bin/foodlogger.iq"
else
  "$SDK/bin/monkeyc" -f monkey.jungle -d "$DEVICE" -y "$KEY" -o "$HERE/bin/foodlogger-$DEVICE.prg" -w -r
  echo "built $HERE/bin/foodlogger-$DEVICE.prg"
fi
