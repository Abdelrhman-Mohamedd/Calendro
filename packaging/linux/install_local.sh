#!/usr/bin/env bash
# Install or uninstall Calendro's local Linux desktop launcher and icon.
# Usage:
#   ./packaging/linux/install_local.sh
#   ./packaging/linux/install_local.sh --uninstall

set -euo pipefail

APP_ID="io.github.abdelrhman_mohamedd.Calendro"
LEGACY_APP_ID="io.github.calendro.Calendar"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
DATA_HOME="${XDG_DATA_HOME:-${HOME}/.local/share}"
APPS_DIR="${DATA_HOME}/applications"
ICON_DIR="${DATA_HOME}/icons/hicolor/scalable/apps"
DESKTOP_DST="${APPS_DIR}/${APP_ID}.desktop"
ICON_DST="${ICON_DIR}/${APP_ID}.svg"

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -f "${DESKTOP_DST}" "${ICON_DST}" \
        "${APPS_DIR}/${LEGACY_APP_ID}.desktop" "${ICON_DIR}/${LEGACY_APP_ID}.svg"
    echo "Removed Calendro desktop entry and icon from ${DATA_HOME}."
    exit 0
fi

EXEC_BIN="${PROJECT_ROOT}/.venv/bin/calendro"
if [[ ! -x "${EXEC_BIN}" ]]; then
    if command -v calendro >/dev/null 2>&1; then
        EXEC_BIN="$(command -v calendro)"
    else
        echo "Error: Could not find executable at ${EXEC_BIN}." >&2
        echo "Run 'uv pip install -e .' inside ${PROJECT_ROOT} first." >&2
        exit 1
    fi
fi

mkdir -p "${APPS_DIR}" "${ICON_DIR}" "${HOME}/.local/bin"
# Remove legacy v0.1.0 desktop entry and icon to prevent duplicate launcher icons
rm -f "${APPS_DIR}/${LEGACY_APP_ID}.desktop" "${ICON_DIR}/${LEGACY_APP_ID}.svg"
ln -sf "${EXEC_BIN}" "${HOME}/.local/bin/calendro"
cp "${PROJECT_ROOT}/resources/icons/calendro.svg" "${ICON_DST}"

cat > "${DESKTOP_DST}" <<EOF
[Desktop Entry]
Type=Application
Name=Calendro
GenericName=Calendar and Task Manager
Comment=Offline-first desktop calendar, task manager, and rich document workspace
Exec=${EXEC_BIN}
Icon=${APP_ID}
Terminal=false
Categories=Office;Calendar;Utility;
StartupWMClass=${APP_ID}
EOF

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${APPS_DIR}" 2>/dev/null || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "${DATA_HOME}/icons/hicolor" 2>/dev/null || true
fi

echo "Installed Calendro launcher to ${DESKTOP_DST}"
echo "Installed Calendro icon to ${ICON_DST}"

