#!/usr/bin/env python3
"""Happ Split — значок в трее и уведомления.

Показывает состояние туннеля, предупреждает, когда туннель Happ упал или kill switch начал
блокировать соединения, позволяет быстро сменить режим, профиль и открыть настройки.
"""
import os
import signal
import subprocess
import sys
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Notify", "0.7")
from gi.repository import GLib, Gtk, Notify  # noqa: E402

try:
    gi.require_version("AyatanaAppIndicator3", "0.1")
    from gi.repository import AyatanaAppIndicator3 as AppIndicator  # noqa: E402
except (ValueError, ImportError):
    AppIndicator = None

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import helper  # noqa: E402

ICON_OK, ICON_OFF, ICON_BAD = "network-vpn", "network-vpn-disconnected", "network-error"
MODES = [("vpn", "Всё через VPN"), ("direct", "Всё напрямую")]


class Tray:
    def __init__(self):
        Notify.init("Happ Split")
        self.state = None
        self.blocked_seen = None
        self.last_block_note = 0
        self.busy = False
        self.updating_menu = False

        self.menu = Gtk.Menu()
        self.status_item = Gtk.MenuItem(label="Happ Split")
        self.status_item.set_sensitive(False)
        self.menu.append(self.status_item)
        self.menu.append(Gtk.SeparatorMenuItem())
        self.enabled_item = Gtk.CheckMenuItem(label="Включено")
        self.enabled_item.connect("toggled", self.on_enabled)
        self.menu.append(self.enabled_item)
        group = []
        self.mode_items = {}
        for key, label in MODES:
            it = Gtk.RadioMenuItem.new_with_label(group, label)
            group = it.get_group()
            it.connect("toggled", self.on_mode, key)
            self.mode_items[key] = it
            self.menu.append(it)
        self.profiles_item = Gtk.MenuItem(label="Профиль")
        self.menu.append(self.profiles_item)
        self.menu.append(Gtk.SeparatorMenuItem())
        for label, cb in (("Проверить IP", self.on_check), ("Открыть настройки…", self.on_open),
                          ("Скрыть значок", lambda *_: Gtk.main_quit())):
            it = Gtk.MenuItem(label=label)
            it.connect("activate", cb)
            self.menu.append(it)
        self.menu.connect("show", lambda *_: self.fill_profiles())
        self.menu.show_all()

        if AppIndicator:
            self.ind = AppIndicator.Indicator.new("happsplit", ICON_OK,
                                                  AppIndicator.IndicatorCategory.SYSTEM_SERVICES)
            self.ind.set_status(AppIndicator.IndicatorStatus.ACTIVE)
            self.ind.set_menu(self.menu)
            self.icon = None
        else:
            self.ind = None
            self.icon = Gtk.StatusIcon.new_from_icon_name(ICON_OK)
            self.icon.connect("popup-menu", lambda i, b, t: self.menu.popup(None, None, None, None, b, t))
            self.icon.connect("activate", self.on_open)
        self.fill_profiles()
        self.poll()
        GLib.timeout_add_seconds(5, self.poll)

    # --- меню ---
    def fill_profiles(self):
        sub = Gtk.Menu()
        names = common.list_profiles()
        for name in names:
            it = Gtk.MenuItem(label=name)
            it.connect("activate", self.on_profile, name)
            sub.append(it)
        if not names:
            it = Gtk.MenuItem(label="(сохраните профиль в настройках)")
            it.set_sensitive(False)
            sub.append(it)
        sub.show_all()
        self.profiles_item.set_submenu(sub)

    def set_icon(self, name, tip):
        if self.ind:
            self.ind.set_icon_full(name, tip)
            self.ind.set_title(tip)
        else:
            self.icon.set_from_icon_name(name)
            self.icon.set_tooltip_text(tip)

    def notify(self, title, body, urgent=False):
        n = Notify.Notification.new(title, body, ICON_BAD if urgent else ICON_OK)
        if urgent:
            n.set_urgency(Notify.Urgency.CRITICAL)
        try:
            n.show()
        except GLib.Error:
            pass

    # --- опрос ---
    def poll(self):
        def work():
            GLib.idle_add(self.show, common.get_status())
        threading.Thread(target=work, daemon=True).start()
        return True

    def show(self, s):
        if not s:
            self.set_icon(ICON_BAD, "Happ Split: статус недоступен")
            return
        tun = s["tun_up"]
        if not s["enabled"]:
            icon, tip = ICON_OFF, "Happ Split выключен"
        elif not tun:
            icon, tip = ICON_BAD, "Туннель Happ не работает"
        else:
            icon, tip = ICON_OK, f"Happ Split: {dict(MODES).get(s.get('mode'), '')}"
        self.set_icon(icon, tip)
        self.status_item.set_label(tip + (f" • заблокировано: {s['ks_blocked']}" if s.get("ks_blocked") else ""))
        self.updating_menu = True
        self.enabled_item.set_active(s["enabled"])
        if s.get("mode") in self.mode_items:
            self.mode_items[s["mode"]].set_active(True)
        self.updating_menu = False

        prev = self.state
        self.state = s
        if prev is not None and s["enabled"]:
            if prev["tun_up"] and not tun:
                self.notify("Туннель Happ упал",
                            "Приложения с kill switch остались без интернета, остальные идут напрямую.", True)
                self.ask_close()
            elif not prev["tun_up"] and tun:
                self.notify("Туннель Happ снова работает", "Трафик идёт по настройкам Happ Split.")
            if s.get("broken_wrappers") and not prev.get("broken_wrappers"):
                self.notify("Обёртка приложения слетела",
                            "Приложение обновилось: " + ", ".join(s["broken_wrappers"])
                            + ". Исправится автоматически в течение 2 минут.")
        blocked = s.get("ks_blocked")
        if blocked is not None:
            if self.blocked_seen is not None and blocked > self.blocked_seen \
                    and time.time() - self.last_block_note > 300:
                self.notify("Kill switch блокирует соединения",
                            f"Заблокировано попыток: {blocked - self.blocked_seen}. "
                            "Приложение с kill switch пытается выйти в сеть мимо VPN.", True)
                self.last_block_note = time.time()
            self.blocked_seen = blocked

    def ask_close(self):
        """VPN упал: приложения «только с VPN» уже без интернета — спросить, закрыть ли их."""
        try:
            running = common.require_vpn_running(helper.validate(common.load_cfg()))
        except (ValueError, KeyError, TypeError, AttributeError):
            return
        if not running:
            return
        names = ", ".join(f"«{name}»" for name, _ in running.values())
        d = Gtk.MessageDialog(message_type=Gtk.MessageType.WARNING, buttons=Gtk.ButtonsType.NONE,
                              text="VPN выключился")
        d.format_secondary_text(f"{names} работают только с VPN. Сейчас у них нет интернета.\n\n"
                                "Закрыть их?")
        d.set_title("Happ Split")
        d.set_keep_above(True)
        d.add_button("Оставить открытыми", Gtk.ResponseType.NO)
        d.add_button("Закрыть", Gtk.ResponseType.YES)
        d.set_default_response(Gtk.ResponseType.NO)
        if d.run() == Gtk.ResponseType.YES:
            for _name, pids in running.values():
                for pid in pids:
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except OSError:
                        pass
        d.destroy()

    # --- действия ---
    def change(self, **kw):
        if self.busy or self.updating_menu:
            return
        cfg = common.load_cfg()
        try:
            cfg = helper.validate(cfg)
        except (ValueError, KeyError, TypeError):
            return
        cfg.update(kw)
        self.apply(cfg)

    def apply(self, cfg, title="Настройки применены"):
        self.busy = True

        def work():
            ok, msg = common.apply_cfg(cfg)
            GLib.idle_add(done, ok, msg)

        def done(ok, msg):
            self.busy = False
            self.notify(title if ok else "Не удалось применить", msg, not ok)
            self.poll()

        threading.Thread(target=work, daemon=True).start()

    def on_enabled(self, item):
        self.change(enabled=item.get_active())

    def on_mode(self, item, key):
        if item.get_active():
            self.change(mode=key)

    def on_profile(self, _item, name):
        try:
            cfg = helper.validate(common.load_profile(name))
        except (OSError, ValueError, KeyError, TypeError) as e:
            self.notify("Профиль не загружен", str(e), True)
            return
        self.apply(cfg, f"Профиль «{name}» применён")

    def on_check(self, *_):
        def work():
            res = common.check_ip() or []
            lines = [f"{r['route']}: {r.get('ip') or r.get('error')} {r.get('country') or ''}" for r in res]
            GLib.idle_add(self.notify, "Внешний IP", "\n".join(lines) or "Проверка не удалась")
        threading.Thread(target=work, daemon=True).start()

    def on_open(self, *_):
        subprocess.Popen(["/usr/bin/python3", os.path.join(os.path.dirname(os.path.abspath(__file__)), "gui.py")])


def main():
    Tray()
    Gtk.main()


if __name__ == "__main__":
    main()
