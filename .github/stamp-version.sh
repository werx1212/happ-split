#!/bin/bash
# Вписать версию сборки в ui/happsplit_ui/version.py (по ней программа сравнивает себя с релизами).
# Печатает версию: тег v1.4.0 -> 1.4.0, иначе 0.0.0~devN (SEP задаёт разделитель, для macOS «-»).
set -e
VER="${GITHUB_REF_NAME#v}"
[[ "${GITHUB_REF:-}" == refs/tags/v* ]] || VER="0.0.0${SEP:-~}dev${GITHUB_RUN_NUMBER:-0}"
printf '"""Версия сборки. CI и установщик перезаписывают эту строку."""\nVERSION = "%s"\n' "$VER" \
    > "$(dirname "$0")/../ui/happsplit_ui/version.py"
echo "$VER"
