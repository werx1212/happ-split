"""Окно Happ Split для Windows (tkinter)."""
import http.client
import json
import ntpath
import os
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import config as C
from . import system as S

try:  # сборка Lite идёт без драйвера WinDivert
    import pydivert  # noqa: F401
    HAS_DRIVER = True
except ImportError:
    HAS_DRIVER = False

ROUTES = [("default", "По режиму"), ("direct", "Напрямую"), ("vpn", "Через VPN")]
MODES = [("vpn", "Всё через VPN, кроме исключений"), ("direct", "Всё напрямую, кроме выбранного")]

HELP = """Happ держит туннель. Это окно решает, какое приложение и какие адреса идут через него, а какие — напрямую.

Без драйвера (по умолчанию):
  • Kill switch для приложений: если туннель упал, приложение теряет интернет, а не уходит мимо VPN.
    Работает через Брандмауэр Windows — он должен быть включён.
  • Хосты напрямую: IP, подсети и домены (*.example.com — с поддоменами) идут мимо VPN.
  • Маршрут «Напрямую» для приложения и режим «Всё напрямую» недоступны.

С драйвером WinDivert (галочка «Драйвер»):
  • Дополнительно маршрут «Напрямую» для приложений и режим «Всё напрямую, кроме выбранного».
  • Драйвер подписан, но некоторые антивирусы его не любят. Нагрузка на процессор выше.

Только с VPN (кнопка у приложения): программа не откроется, пока туннель Happ не включён — появится окно
«Нельзя открыть без VPN». Заодно включаются маршрут «Через VPN» и kill switch. Если VPN выключится,
когда программа уже открыта, у неё пропадёт интернет и появится вопрос, закрыть ли её.
Работает при запуске любым способом (ярлык, меню Пуск, двойной щелчок): Windows сначала запускает
HappSplit-Launch.exe (настройка «Image File Execution Options» для этого файла).

Фоновая задача HappSplit (Планировщик заданий, от SYSTEM) запускается при загрузке и раз в 10 секунд
поддерживает правила в актуальном состоянии; домены переразрешаются каждые 2 минуты.
Правила брандмауэра сохраняются после перезагрузки, поэтому kill switch действует сразу.

«Проверить» показывает внешний IP через туннель и напрямую (запрос к трассировке Cloudflare).
Только IPv4 для маршрутов; IPv6 у приложений с kill switch блокируется полностью."""


def label_of(pairs, key):
    return dict(pairs).get(key, key)


def key_of(pairs, label):
    return {v: k for k, v in pairs}.get(label, label)


# ipinfo.io, ipify и подобные часто стоят в правилах Happ «напрямую» и всегда показывают домашний IP.
# Трассировка Cloudflare в такие списки не входит.
IP_CHECK_HOSTS = ("www.cloudflare.com", "cloudflare-dns.com")


def myip(source_ip=None):
    err = None
    for host in IP_CHECK_HOSTS:
        try:
            conn = http.client.HTTPSConnection(host, timeout=8,
                                               source_address=(source_ip, 0) if source_ip else None)
            conn.request("GET", "/cdn-cgi/trace", headers={"User-Agent": "happsplit-check"})
            kv = dict(x.split("=", 1) for x in conn.getresponse().read().decode().splitlines() if "=" in x)
            if kv.get("ip"):
                return f"{kv['ip']}  {kv.get('loc', '')}"
        except (OSError, ValueError) as e:
            err = e
    return f"не удалось ({err})"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Happ Split" + ("" if HAS_DRIVER else " Lite"))
        self.geometry("860x560")
        self.cfg = C.load_cfg()

        top = ttk.Frame(self, padding=8)
        top.pack(fill="x")
        self.enabled = tk.BooleanVar(value=self.cfg["enabled"])
        ttk.Checkbutton(top, text="Включено", variable=self.enabled).pack(side="left")
        ttk.Label(top, text="   Режим:").pack(side="left")
        self.mode = ttk.Combobox(top, state="readonly", width=32, values=[v for _, v in MODES])
        self.mode.set(label_of(MODES, self.cfg["mode"]))
        self.mode.pack(side="left")
        self.driver = tk.BooleanVar(value=self.cfg["driver"] and HAS_DRIVER)
        if HAS_DRIVER:
            ttk.Checkbutton(top, text="Драйвер (маршрут по приложениям)", variable=self.driver).pack(side="left", padx=8)
        else:
            ttk.Label(top, text="   версия Lite, без драйвера").pack(side="left")
        ttk.Button(top, text="Применить", command=self.on_apply).pack(side="right")
        ttk.Button(top, text="Проверить", command=self.on_check).pack(side="right", padx=4)

        self.status = ttk.Label(self, padding=(8, 0), anchor="w", justify="left")
        self.status.pack(fill="x")

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=8, pady=8)
        nb.add(self.apps_page(nb), text="Приложения")
        nb.add(self.hosts_page(nb), text="Хосты напрямую")
        nb.add(self.help_page(nb), text="Справка")
        self.update_status()

    # --- вкладки ---
    def apps_page(self, parent):
        f = ttk.Frame(parent, padding=6)
        cols = ("name", "path", "route", "ks", "need")
        tv = self.apps = ttk.Treeview(f, columns=cols, show="headings", selectmode="browse")
        for c, t, w in (("name", "Приложение", 160), ("path", "Файл", 360), ("route", "Маршрут", 110),
                        ("ks", "Kill switch", 80), ("need", "Только с VPN", 100)):
            tv.heading(c, text=t)
            tv.column(c, width=w)
        tv.pack(fill="both", expand=True)
        for a in self.cfg["apps"]:
            self.add_row(a["name"], a["path"], a["route"], a["killswitch"], a.get("require_vpn", False))
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="Добавить .exe…", command=self.add_exe).pack(side="left")
        ttk.Button(row, text="Удалить", command=lambda: self.remove(tv)).pack(side="left", padx=4)
        ttk.Label(row, text="   Маршрут:").pack(side="left")
        self.route_box = ttk.Combobox(row, state="readonly", width=14, values=[v for _, v in ROUTES])
        self.route_box.pack(side="left")
        self.route_box.bind("<<ComboboxSelected>>", self.on_route)
        ttk.Button(row, text="Kill switch вкл/выкл", command=self.on_ks).pack(side="left", padx=4)
        ttk.Button(row, text="Только с VPN вкл/выкл", command=self.on_need).pack(side="left")
        tv.bind("<<TreeviewSelect>>", self.on_select)
        return f

    def hosts_page(self, parent):
        f = ttk.Frame(parent, padding=6)
        ttk.Label(f, wraplength=760, text="Трафик к этим хостам от любого приложения идёт мимо VPN. "
                                          "*.example.com — домен со всеми поддоменами.").pack(anchor="w")
        lb = self.hosts = tk.Listbox(f)
        lb.pack(fill="both", expand=True, pady=6)
        for h in self.cfg["hosts"]:
            lb.insert("end", h)
        row = ttk.Frame(f)
        row.pack(fill="x")
        entry = ttk.Entry(row)
        entry.pack(side="left", fill="x", expand=True)

        def add(*_):
            v = entry.get().strip()
            if not v:
                return
            try:
                v = C.clean_host(v)
            except ValueError as e:
                messagebox.showerror("Happ Split", str(e))
                return
            if v not in lb.get(0, "end"):
                lb.insert("end", v)
            entry.delete(0, "end")
        entry.bind("<Return>", add)
        ttk.Button(row, text="Добавить", command=add).pack(side="left", padx=4)
        ttk.Button(row, text="Удалить", command=lambda: [lb.delete(i) for i in reversed(lb.curselection())]
                   ).pack(side="left")
        return f

    def help_page(self, parent):
        t = tk.Text(parent, wrap="word", padx=10, pady=10)
        t.insert("1.0", HELP)
        t.configure(state="disabled")
        return t

    # --- приложения ---
    def add_row(self, name, path, route, ks, need=False):
        if need:
            route, ks = "vpn", True
        self.apps.insert("", "end", values=(name, path, label_of(ROUTES, route), "да" if ks else "",
                                            "да" if need else ""))

    def add_exe(self):
        path = filedialog.askopenfilename(title="Программа", filetypes=[("Программы", "*.exe")])
        if not path:
            return
        try:
            path = C.clean_exe(path)
        except ValueError as e:
            messagebox.showerror("Happ Split", str(e))
            return
        if any(self.apps.item(i)["values"][1].lower() == path.lower() for i in self.apps.get_children()):
            return
        self.add_row(ntpath.basename(path)[:-4], path, "vpn", True)

    def remove(self, tv):
        for i in tv.selection():
            tv.delete(i)

    def on_select(self, *_):
        sel = self.apps.selection()
        if sel:
            self.route_box.set(self.apps.item(sel[0])["values"][2])

    def on_route(self, *_):
        sel = self.apps.selection()
        if not sel:
            return
        v = list(self.apps.item(sel[0])["values"])
        v[2] = self.route_box.get()
        if key_of(ROUTES, v[2]) == "direct":
            v[3] = v[4] = ""  # «только с VPN» и «напрямую» несовместимы
        elif v[4]:
            v[2] = label_of(ROUTES, "vpn")
        self.apps.item(sel[0], values=v)

    def on_ks(self):
        sel = self.apps.selection()
        if not sel:
            return
        v = list(self.apps.item(sel[0])["values"])
        if key_of(ROUTES, v[2]) != "direct" and not v[4]:
            v[3] = "" if v[3] else "да"
            self.apps.item(sel[0], values=v)

    def on_need(self):
        sel = self.apps.selection()
        if not sel:
            return
        v = list(self.apps.item(sel[0])["values"])
        v[4] = "" if v[4] else "да"
        if v[4]:
            v[2], v[3] = label_of(ROUTES, "vpn"), "да"
        self.apps.item(sel[0], values=v)

    # --- действия ---
    def collect(self):
        return {"enabled": self.enabled.get(), "mode": key_of(MODES, self.mode.get()),
                "driver": self.driver.get(), "tun": self.cfg.get("tun", ""),
                "apps": [{"name": v[0], "path": v[1], "route": key_of(ROUTES, v[2]), "killswitch": v[3] == "да",
                          "require_vpn": v[4] == "да"}
                         for v in (self.apps.item(i)["values"] for i in self.apps.get_children())],
                "hosts": list(self.hosts.get(0, "end"))}

    def on_apply(self):
        try:
            cfg = C.validate(self.collect())
        except (ValueError, KeyError) as e:
            messagebox.showerror("Happ Split", str(e))
            return
        if C.needs_driver(cfg) and not HAS_DRIVER:
            messagebox.showerror("Happ Split", "Маршрут «Напрямую» для приложений и режим «Всё напрямую» есть "
                                               "только в версии HappSplit-Full.exe (с драйвером WinDivert).")
            return
        if C.needs_driver(cfg) and not cfg["driver"]:
            if not messagebox.askyesno("Happ Split", "Маршрут «Напрямую» и режим «Всё напрямую» работают только "
                                                     "с драйвером. Включить драйвер?"):
                return
            cfg["driver"] = True
            self.driver.set(True)
        self.status.configure(text="Применяю…")

        def work():
            try:
                C.save_json(C.CFG, cfg)
                st = S.sync(cfg)
                exe = sys.executable if getattr(sys, "frozen", False) else None
                if exe and not S.task_installed():
                    S.install_task(exe)
                msg = (f"Готово. Kill switch: {st['ks_rules']} прил., маршрутов напрямую: {st['routes']}."
                       + ("" if exe else "\nФоновая задача не установлена (запуск не из .exe)."))
                ok = True
            except Exception as e:  # noqa: BLE001
                ok, msg = False, str(e)
            self.after(0, lambda: (messagebox.showinfo("Happ Split", msg) if ok
                                   else messagebox.showerror("Happ Split", msg), self.update_status(once=True)))
            if ok:
                self.cfg = cfg

        threading.Thread(target=work, daemon=True).start()

    def on_check(self):
        st = C.load_json(C.STATUS, {})
        phys_ip = (st.get("phys") or {}).get("ip")
        self.status.configure(text="Проверяю внешний IP…")

        def work():
            vpn = myip()
            direct = myip(phys_ip) if phys_ip else "физический интерфейс не найден"
            text = f"Через туннель (обычный маршрут): {vpn}\nНапрямую ({phys_ip}): {direct}"
            if vpn.split()[0] == direct.split()[0]:
                text += "\n\nIP совпадают — туннель Happ не работает или трафик идёт мимо него."
            self.after(0, lambda: (messagebox.showinfo("Внешний IP", text), self.update_status(once=True)))

        threading.Thread(target=work, daemon=True).start()

    def update_status(self, once=False):
        st = C.load_json(C.STATUS, {})
        if st:
            phys = st.get("phys") or {}
            self.status.configure(text=(
                f"Туннель Happ: {st.get('tun') or 'НЕ НАЙДЕН'}   •   Сеть: {phys.get('alias') or 'не найдена'}"
                f"   •   Kill switch: {st.get('ks_rules', 0)} прил.   •   Хостов напрямую: {st.get('routes', 0)}"
                + ("" if S.task_installed() else "   •   фоновая задача не установлена")))
        else:
            self.status.configure(text="Ещё не применялось")
        if not once:
            self.after(5000, self.update_status)


def main():
    App().mainloop()
