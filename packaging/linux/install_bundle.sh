#!/usr/bin/env bash
# Install or uninstall a downloaded standalone Calendro Linux bundle into ~/.local.
# Usage:
#   ./install.sh
#   ./install.sh --uninstall

set -euo pipefail

APP_ID="io.github.abdelrhman_mohamedd.Calendro"
LEGACY_APP_ID="io.github.calendro.Calendar"
BUNDLE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-${HOME}/.local/share}"
INSTALL_DIR="${HOME}/.local/opt/calendro"
BIN_DIR="${HOME}/.local/bin"
APPS_DIR="${DATA_HOME}/applications"
ICON_DIR="${DATA_HOME}/icons/hicolor/scalable/apps"

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -rf "${INSTALL_DIR}" "${BIN_DIR}/calendro" \
        "${APPS_DIR}/${APP_ID}.desktop" "${ICON_DIR}/${APP_ID}.svg" \
        "${APPS_DIR}/${LEGACY_APP_ID}.desktop" "${ICON_DIR}/${LEGACY_APP_ID}.svg"
    echo "Uninstalled Calendro from ${HOME}/.local (your data in ${DATA_HOME}/calendro was kept)."
    exit 0
fi

# Back up existing user database before replacing an older installation
DB_FILE="${DATA_HOME}/calendro/calendro.db"
if [[ -f "${DB_FILE}" ]]; then
    mkdir -p "${DATA_HOME}/calendro/backups"
    BACKUP_PATH="${DATA_HOME}/calendro/backups/calendro-pre-upgrade-$(date +%Y%m%d-%H%M%S).db"
    cp -f "${DB_FILE}" "${BACKUP_PATH}"
    echo "Backed up existing database to ${BACKUP_PATH}"
fi

# Replace any previous installation cleanly (including hidden/internal files)
rm -rf "${INSTALL_DIR}"
mkdir -p "${INSTALL_DIR}" "${BIN_DIR}" "${APPS_DIR}" "${ICON_DIR}"
cp -a "${BUNDLE_DIR}/." "${INSTALL_DIR}/"
ln -sf "${INSTALL_DIR}/calendro" "${BIN_DIR}/calendro"

# Remove legacy v0.1.0 desktop entry and icon to prevent duplicate launcher icons
rm -f "${APPS_DIR}/${LEGACY_APP_ID}.desktop" "${ICON_DIR}/${LEGACY_APP_ID}.svg"

ICON_SRC="${INSTALL_DIR}/_internal/resources/icons/calendro.svg"
if [[ ! -f "${ICON_SRC}" ]]; then
    ICON_SRC="${INSTALL_DIR}/resources/icons/calendro.svg"
fi
if [[ -f "${ICON_SRC}" ]]; then
    cp "${ICON_SRC}" "${ICON_DIR}/${APP_ID}.svg"
fi

cat > "${APPS_DIR}/${APP_ID}.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Calendro
GenericName=Calendar and Task Manager
Comment=Offline-first desktop calendar, task manager, and rich document workspace
Exec=${INSTALL_DIR}/calendro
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

echo "Calendro installed! Launch it from your app menu or run: ${BIN_DIR}/calendro"

