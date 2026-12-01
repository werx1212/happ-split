#!/usr/bin/env python3
"""Окно «Нельзя открыть приложение без VPN» (вызывается из launch от имени пользователя).

notice.py novpn <имя приложения>
"""
import os
import subprocess
import sys

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

SETTINGS = 1


def novpn(name):
    d = Gtk.MessageDialog(message_type=Gtk.MessageType.ERROR, buttons=Gtk.ButtonsType.NONE,
                          text=f"Нельзя открыть «{name}» без VPN")
    d.format_secondary_text(
        "Сначала включите VPN в Happ, затем откройте приложение снова.\n\n"
        "В Happ Split для этого приложения включено «Только с VPN». "
        "Изменить это можно в настройках Happ Split.")
    d.set_title("Happ Split")
    d.set_icon_name("network-vpn-disconnected")
    d.add_button("Настройки Happ Split", SETTINGS)
    d.add_button("OK", Gtk.ResponseType.OK)
    d.set_default_response(Gtk.ResponseType.OK)
    d.set_keep_above(True)
    if d.run() == SETTINGS:
        subprocess.Popen(["/usr/bin/python3", os.path.join(os.path.dirname(os.path.abspath(__file__)), "gui.py")],
                         start_new_session=True)
    d.destroy()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "novpn":
        novpn(sys.argv[2][:100])
