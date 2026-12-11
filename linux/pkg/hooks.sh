# Действия при установке и удалении пакета: общие для .deb, .rpm и AUR (вставляются в их сценарии).
HS_LIB=/usr/local/lib/happsplit
HS_SLICES="happsplitdirect.slice happsplitforce.slice happsplitonly.slice happsplitautoks.slice"

hs_post() {
    install -d -m 755 /etc/happsplit /var/lib/happsplit
    systemctl daemon-reload >/dev/null 2>&1 || true
    systemctl enable happsplit-boot.service happsplitd.service happsplit.timer >/dev/null 2>&1 || true
    systemctl restart happsplitd.service happsplit.timer >/dev/null 2>&1 || true
    if [ -f /etc/happsplit/config.json ]; then
        python3 -I $HS_LIB/helper.py refresh || true
    fi
    nft delete table inet appks 2>/dev/null || true
    systemctl --global enable $HS_SLICES >/dev/null 2>&1 || true
    for u in $(loginctl list-users --no-legend 2>/dev/null | awk '{print $2}'); do
        systemctl --user -M "$u@" daemon-reload >/dev/null 2>&1 || true
        systemctl --user -M "$u@" start $HS_SLICES >/dev/null 2>&1 || true
    done
    gtk-update-icon-cache -q /usr/share/icons/hicolor 2>/dev/null || true
}

# При удалении снимаем правила и возвращаем обёрнутые программы и ярлыки (иначе они не запустятся).
hs_remove() {
    systemctl disable --now happsplit.timer happsplit-boot.service happsplitd.service >/dev/null 2>&1 || true
    systemctl --global disable $HS_SLICES >/dev/null 2>&1 || true
    pkill -f $HS_LIB/tray.py 2>/dev/null || true
    python3 -I $HS_LIB/helper.py uninstall || true
    for f in /home/*/.local/share/applications/*.desktop /root/.local/share/applications/*.desktop; do
        grep -q '^X-Happsplit=' "$f" 2>/dev/null || continue
        if grep -q '^X-Happsplit=copy' "$f"; then rm -f "$f"
        else sed -i -e '/^X-Happsplit=/d' -e '/^Exec=/d' -e 's/^X-Happsplit-Exec=/Exec=/' "$f"; fi
    done
}
