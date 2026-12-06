#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MyWhoosh 加速客户端（GUI 版）

纯 Python 界面 + 内置 Mihomo 内核，不依赖 Clash Verge。
两个功能页：
  1. 连接     —— 节点挖掘 / 测速 / 一键连接 / 系统代理与 TUN
  2. 诊断修复 —— 把这一路踩过的坑做成一键检查与修复
"""

import os
import sys
import json
import time
import ctypes
import socket
import shutil
import subprocess
import threading
import queue
import urllib.request
import urllib.error
import urllib.parse
import winreg
import tkinter as tk
from tkinter import ttk, messagebox

FROZEN = getattr(sys, "frozen", False)
APP_DIR = os.path.dirname(os.path.abspath(__file__))
# 打包后：资源在 _MEIPASS，可写数据在 exe 同目录；源码运行两者相同
RES_DIR = getattr(sys, "_MEIPASS", APP_DIR)
DATA_DIR = os.path.dirname(os.path.abspath(sys.executable)) if FROZEN else APP_DIR
if FROZEN:
    # exe 若放在 Program Files 等只读位置，退回用户目录
    try:
        probe = os.path.join(DATA_DIR, ".wtest")
        open(probe, "w").close()
        os.remove(probe)
    except Exception:
        DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
                                "MyWhooshClient")
        os.makedirs(DATA_DIR, exist_ok=True)

APP_NAME = "MyWhoosh 加速客户端"
APP_BRAND = "浅墨殇影"
APP_VERSION = "1.3.0"

# Wahoo 风格配色：白底 + 黑字 + 单一橙强调 + 细线分隔
W_BG = "#FFFFFF"
W_PANEL = "#F5F5F3"
W_LINE = "#E5E5E5"
W_TEXT = "#111111"
W_SUB = "#767676"
W_ORANGE = "#FF5A00"
W_ORANGE_DK = "#E04E00"
W_GREEN = "#00A651"
W_RED = "#D0342C"
NODES_FILE = os.path.join(DATA_DIR, "nodes.json")
WORK_DIR = os.path.join(DATA_DIR, "runtime")


def ensure_core():
    """把内置内核复制到数据目录，只需复制一次。"""
    dst = os.path.join(DATA_DIR, "core", "mihomo.exe")
    if os.path.isfile(dst) and os.path.getsize(dst) > 1_000_000:
        return dst
    src = os.path.join(RES_DIR, "core", "mihomo.exe")
    if not os.path.isfile(src):
        return dst
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        return dst
    except Exception:
        return src


CORE = ensure_core()


def ensure_nodes():
    """首次运行时把内置节点池释放到数据目录，省得刚开始没节点可用。"""
    if os.path.isfile(NODES_FILE):
        return
    src = os.path.join(RES_DIR, "nodes.json")
    if os.path.isfile(src):
        try:
            shutil.copy2(src, NODES_FILE)
        except Exception:
            pass


ensure_nodes()

LISTEN_PORT = 7899
API_PORT = 9099
API_SECRET = "mwclient"
API = f"http://127.0.0.1:{API_PORT}"

MYWHOOSH_AUMID = "MyWhooshTechnologyService.644173E064ED2_eps1123pz0kt0!MYWHOOSH"
CLASH_DIR = os.path.join(os.environ.get("APPDATA", ""), "io.github.clash-verge-rev.clash-verge-rev")

CREATE_NO_WINDOW = 0x08000000
SYS32 = r"C:\Windows\System32"


def run(cmd, timeout=15):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           creationflags=CREATE_NO_WINDOW, encoding="utf-8", errors="ignore")
        return (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        return f"执行失败: {e}"


def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


# ------------------------------------------------------------------ 系统代理

def set_system_proxy(enable, host="127.0.0.1", port=LISTEN_PORT):
    try:
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_ALL_ACCESS) as key:
            if enable:
                winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 1)
                winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, f"{host}:{port}")
            else:
                winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 0)
        ctypes.windll.wininet.InternetSetOptionW(0, 39, 0, 0)
        ctypes.windll.wininet.InternetSetOptionW(0, 37, 0, 0)
        return True
    except Exception:
        return False


def proxy_status():
    try:
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            en = winreg.QueryValueEx(key, "ProxyEnable")[0]
            try:
                srv = winreg.QueryValueEx(key, "ProxyServer")[0]
            except Exception:
                srv = ""
        return bool(en), srv
    except Exception:
        return False, ""


# ------------------------------------------------------------------ 诊断工具

class Tools:
    @staticmethod
    def port_owner(port):
        out = run([os.path.join(SYS32, "netstat.exe"), "-ano"])
        pids = set()
        for line in out.splitlines():
            if f":{port} " in line and "LISTENING" in line.upper():
                parts = line.split()
                if parts and parts[-1].isdigit():
                    pids.add(parts[-1])
        names = []
        for pid in pids:
            o = run([os.path.join(SYS32, "tasklist.exe"), "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"]).strip()
            parts = [x.strip('"') for x in o.split('","')]
            names.append(f"{parts[0]}(PID {pid})" if parts and parts[0] else f"PID {pid}")
        return sorted(names)

    @staticmethod
    def kill_port(port):
        out = run([os.path.join(SYS32, "netstat.exe"), "-ano"])
        killed = []
        for line in out.splitlines():
            if f":{port} " in line and "LISTENING" in line.upper():
                pid = line.split()[-1]
                if pid.isdigit() and pid != str(os.getpid()):
                    run([os.path.join(SYS32, "taskkill.exe"), "/F", "/PID", pid])
                    killed.append(pid)
        return killed

    @staticmethod
    def tun_adapters():
        ps = ("Get-NetAdapter -ErrorAction SilentlyContinue | "
              "Select-Object Name,InterfaceDescription,Status | ConvertTo-Json -Compress")
        out = run(["powershell", "-NoProfile", "-Command", ps], timeout=25)
        if not out.strip():
            return []
        try:
            data = json.loads(out)
            if isinstance(data, dict):
                data = [data]
        except Exception:
            return []
        res = []
        for a in data:
            name = a.get("Name", "")
            desc = (a.get("InterfaceDescription") or "").lower()
            if "wintun" in desc or name.lower().startswith(("meta", "mihomo", "clash")):
                res.append((name, a.get("Status", ""), a.get("InterfaceDescription", "")))
        return res

    @staticmethod
    def remove_tun(name):
        if not is_admin():
            return "需要管理员权限"
        run([os.path.join(SYS32, "netsh.exe"), "interface", "set", "interface", name, "admin=disable"])
        time.sleep(0.6)
        run(["powershell", "-NoProfile", "-Command",
             f"Remove-NetAdapter -Name '{name}' -Confirm:$false -ErrorAction SilentlyContinue"], timeout=25)
        return "已移除"

    @staticmethod
    def mywhoosh_pids():
        out = run([os.path.join(SYS32, "tasklist.exe"), "/FI", "IMAGENAME eq MyWhoosh.exe", "/FO", "CSV", "/NH"])
        pids = []
        for line in out.splitlines():
            if "MyWhoosh" in line:
                parts = line.split('","')
                if len(parts) >= 2:
                    pids.append(parts[1])
        return pids

    @staticmethod
    def launch_game():
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{MYWHOOSH_AUMID}"],
                         creationflags=CREATE_NO_WINDOW)

    @staticmethod
    def dns_resolve(hosts):
        res = []
        for h in hosts:
            t = time.time()
            try:
                ip = socket.getaddrinfo(h, 443, socket.AF_INET)[0][4][0]
                res.append((h, ip, int((time.time() - t) * 1000), True))
            except Exception as e:
                res.append((h, str(e)[:40], -1, False))
        return res

    @staticmethod
    def proxy_request(url, timeout=12):
        t = time.time()
        op = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": f"http://127.0.0.1:{LISTEN_PORT}",
                                         "https": f"http://127.0.0.1:{LISTEN_PORT}"}),
        )
        try:
            r = op.open(urllib.request.Request(url, headers={"User-Agent": "MW/1"}), timeout=timeout)
            return r.status, int((time.time() - t) * 1000)
        except urllib.error.HTTPError as e:
            return e.code, int((time.time() - t) * 1000)
        except Exception as e:
            return None, str(type(e).__name__)

    @staticmethod
    def clash_residue():
        items = []
        if os.path.isdir(CLASH_DIR):
            for f in os.listdir(CLASH_DIR):
                if f.startswith("singleton-instance"):
                    items.append(f)
        svc = run([os.path.join(SYS32, "sc.exe"), "query", "clash_verge_service"])
        return items, ("RUNNING" in svc.upper())

    @staticmethod
    def clean_clash():
        items, _ = Tools.clash_residue()
        n = 0
        for f in items:
            try:
                os.remove(os.path.join(CLASH_DIR, f))
                n += 1
            except Exception:
                pass
        return n


# ------------------------------------------------------------------ 引擎

class Engine:
    def __init__(self, log):
        self.log = log
        self.proc = None
        self.tmpdir = None
        self.connected = False
        self.node = None
        self.mode = None
        self._logf = None
        os.makedirs(WORK_DIR, exist_ok=True)

    @staticmethod
    def build_proxy(n, name):
        t = n["type"]
        p = {"name": name, "type": t, "server": n["server"], "port": int(n["port"]), "udp": True}
        if t == "trojan":
            p.update({"password": n["password"], "sni": n.get("sni") or n["server"], "skip-cert-verify": True})
        elif t == "vless":
            q = n.get("q", {})
            p["uuid"] = n["uuid"]
            sec = q.get("security", "")
            if sec in ("tls", "reality"):
                p["tls"] = True
                p["servername"] = q.get("sni") or n.get("sni") or n["server"]
                p["skip-cert-verify"] = True
                p["client-fingerprint"] = q.get("fp", "chrome")
            if sec == "reality":
                p["reality-opts"] = {"public-key": q.get("pbk", ""), "short-id": q.get("sid", "")}
            net = q.get("type", "tcp")
            p["network"] = net
            if net == "ws":
                p["ws-opts"] = {"path": q.get("path", "/"),
                                "headers": {"Host": q.get("host") or p.get("servername", "")}}
            elif net == "grpc":
                p["grpc-opts"] = {"grpc-service-name": q.get("serviceName", "")}
            if q.get("flow"):
                p["flow"] = q["flow"]
        elif t == "vmess":
            p["uuid"] = n["uuid"]
            p["alterId"] = int(n.get("aid", 0) or 0)
            p["cipher"] = "auto"
            if n.get("tls"):
                p["tls"] = True
                p["servername"] = n.get("sni") or n.get("host") or n["server"]
                p["skip-cert-verify"] = True
            net = n.get("net", "tcp")
            p["network"] = net
            if net == "ws":
                p["ws-opts"] = {"path": n.get("path") or "/",
                                "headers": {"Host": n.get("host") or p.get("servername", "")}}
        elif t == "ss":
            p["cipher"] = n["method"]
            p["password"] = n["password"]
        return p

    def make_config(self, proxies, tun=False):
        cfg = {
            "mixed-port": LISTEN_PORT,
            "allow-lan": False,
            "mode": "global",
            "log-level": "info",
            "external-controller": f"127.0.0.1:{API_PORT}",
            "secret": API_SECRET,
            "dns": {
                "enable": True,
                "listen": "0.0.0.0:15353",
                "ipv6": False,
                "enhanced-mode": "fake-ip",
                "fake-ip-range": "198.18.0.1/16",
                "nameserver": ["223.5.5.5", "119.29.29.29", "114.114.114.114"],
                "fallback": ["8.8.8.8", "1.1.1.1"],
            },
            "proxies": proxies,
            "proxy-groups": [{"name": "GLOBAL", "type": "select", "proxies": [p["name"] for p in proxies]}],
            "rules": ["MATCH,GLOBAL"],
        }
        if tun:
            cfg["tun"] = {
                "enable": True,
                "stack": "system",
                "auto-route": True,
                "auto-detect-interface": True,
                "dns-hijack": ["any:53"],
            }
        return cfg

    def start_core(self, cfg):
        self.stop_core()
        self.tmpdir = os.path.join(WORK_DIR, "current")
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        os.makedirs(self.tmpdir, exist_ok=True)
        cfg_path = os.path.join(self.tmpdir, "config.yaml")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=1)
        log_path = os.path.join(self.tmpdir, "core.log")
        self._logf = open(log_path, "w", encoding="utf-8", errors="ignore")
        self.proc = subprocess.Popen([CORE, "-d", self.tmpdir, "-f", cfg_path],
                                     stdout=self._logf, stderr=subprocess.STDOUT,
                                     creationflags=CREATE_NO_WINDOW)
        for _ in range(50):
            time.sleep(0.3)
            if self.proc.poll() is not None:
                break
            try:
                self._api_get("/version")
                return True
            except Exception:
                pass
        err = ""
        try:
            self._logf.flush()
            err = open(log_path, encoding="utf-8", errors="ignore").read()[-600:]
        except Exception:
            pass
        self.log(f"内核启动失败：{err}")
        self.stop_core()
        return False

    def stop_core(self):
        if self.proc:
            try:
                self.proc.kill()
                self.proc.wait(timeout=3)
            except Exception:
                pass
            self.proc = None
        try:
            if self._logf:
                self._logf.close()
                self._logf = None
        except Exception:
            pass

    def _api_get(self, path, timeout=3):
        req = urllib.request.Request(API + path, headers={"Authorization": f"Bearer {API_SECRET}"})
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return json.loads(op.open(req, timeout=timeout).read())

    def connect(self, node, tun=False):
        proxies = [self.build_proxy(node, "MW")]
        cfg = self.make_config(proxies, tun=tun)
        self.log(f"启动内核… 节点 {node['server']}:{node['port']}  {'TUN' if tun else '系统代理'}")
        if not self.start_core(cfg):
            return False
        if tun:
            self.log("TUN 已启用（全局接管，含 UDP）")
        else:
            set_system_proxy(True)
            self.log(f"系统代理已设为 127.0.0.1:{LISTEN_PORT}")
        self.connected = True
        self.node = node
        self.mode = "tun" if tun else "proxy"
        return True

    def disconnect(self):
        self.stop_core()
        if self.mode == "proxy":
            set_system_proxy(False)
            self.log("系统代理已还原")
        self.connected = False
        self.node = None
        self.mode = None

    def delay(self, name="MW", timeout=5000):
        q = urllib.parse.quote("http://www.gstatic.com/generate_204")
        try:
            j = self._api_get(f"/proxies/{name}/delay?url={q}&timeout={timeout}", timeout=timeout / 1000 + 3)
            return int(j.get("delay", 0))
        except Exception:
            return -1

    def test_nodes(self, nodes):
        proxies = [self.build_proxy(n, f"t{i}") for i, n in enumerate(nodes)]
        if not self.start_core(self.make_config(proxies)):
            return []
        ok = []
        lock = threading.Lock()

        def one(i, n):
            q = urllib.parse.quote("http://www.gstatic.com/generate_204")
            try:
                j = self._api_get(f"/proxies/t{i}/delay?url={q}&timeout=4000", timeout=7)
                d = int(j.get("delay", 0))
            except Exception:
                d = -1
            if d > 0:
                with lock:
                    n["_delay"] = d
                    ok.append(n)

        batch = []
        for i, n in enumerate(nodes):
            t = threading.Thread(target=one, args=(i, n), daemon=True)
            t.start()
            batch.append(t)
            if len(batch) >= 16:
                for x in batch:
                    x.join()
                batch = []
        for x in batch:
            x.join()
        self.stop_core()
        ok.sort(key=lambda x: x.get("_delay", 99999))
        return ok


# ------------------------------------------------------------------ GUI

class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.nodes = []
        self.engine = Engine(self.log)
        self.busy = False
        self.tool_lock = threading.Lock()
        self._build_ui()
        self.load_nodes()
        self.root.after(120, self._drain)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        if "--smoke" in sys.argv:
            self.root.after(800, self._smoke)
        if "--tab2" in sys.argv:
            self.switch_tab(1)
            for fn in (self.t_proxy, self.t_ports, self.t_tun, self.t_game):
                self.root.after(600, fn)

    def _build_ui(self):
        self.root.title(f"{APP_NAME} v{APP_VERSION}")
        ico = os.path.join(RES_DIR, "app.ico")
        if os.path.isfile(ico):
            try:
                self.root.iconbitmap(default=ico)
            except Exception:
                pass
        self.root.geometry("1000x660+170+20")
        self.root.configure(bg=W_BG)
        self.root.minsize(920, 600)

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Treeview", background=W_BG, fieldbackground=W_BG,
                        foreground=W_TEXT, rowheight=30, borderwidth=0,
                        font=("Microsoft YaHei UI", 9))
        style.configure("Treeview.Heading", background=W_BG, foreground=W_SUB,
                        relief="flat", borderwidth=0,
                        font=("Microsoft YaHei UI", 8, "bold"))
        style.map("Treeview.Heading", background=[("active", W_BG)])
        style.map("Treeview", background=[("selected", "#FFEEE4")],
                  foreground=[("selected", W_TEXT)])
        style.configure("Vertical.TScrollbar", background=W_LINE, troughcolor=W_BG,
                        borderwidth=0, arrowcolor=W_SUB)

        # ---------------- 顶部
        top = tk.Frame(self.root, bg=W_BG, height=92)
        top.pack(fill="x")
        top.pack_propagate(False)

        left = tk.Frame(top, bg=W_BG)
        left.pack(side="left", padx=24, pady=(20, 0))

        title_row = tk.Frame(left, bg=W_BG)
        title_row.pack(anchor="w")
        tk.Label(title_row, text="MYWHOOSH", bg=W_BG, fg=W_TEXT,
                 font=("Segoe UI", 19, "bold")).pack(side="left")
        tk.Label(title_row, text="加速客户端", bg=W_BG, fg=W_TEXT,
                 font=("Microsoft YaHei UI", 11)).pack(side="left", padx=(8, 0), pady=(6, 0))

        badge = tk.Frame(title_row, bg=W_ORANGE)
        badge.pack(side="left", padx=(10, 0), pady=(6, 0))
        tk.Label(badge, text=APP_BRAND, bg=W_ORANGE, fg="#FFFFFF",
                 font=("Microsoft YaHei UI", 8)).pack(padx=6, pady=1)

        meta_row = tk.Frame(left, bg=W_BG)
        meta_row.pack(anchor="w", pady=(4, 0))
        self.lamp = tk.Canvas(meta_row, width=8, height=8, bg=W_BG, highlightthickness=0)
        self.lamp.pack(side="left", padx=(2, 6))
        self.lamp_dot = self.lamp.create_oval(0, 0, 8, 8, fill="#C9C9C9", outline="")
        self.status_var = tk.StringVar(value="未连接")
        tk.Label(meta_row, textvariable=self.status_var, bg=W_BG, fg=W_SUB,
                 font=("Microsoft YaHei UI", 8)).pack(side="left")
        tk.Label(meta_row, text=f"   ·   v{APP_VERSION}", bg=W_BG, fg="#B4B4B4",
                 font=("Microsoft YaHei UI", 8)).pack(side="left")

        right = tk.Frame(top, bg=W_BG)
        right.pack(side="right", padx=24)
        self.btn_conn = tk.Button(right, text="连 接", command=self.toggle_connect,
                                  bg=W_ORANGE, fg="#FFFFFF", activebackground=W_ORANGE_DK,
                                  activeforeground="#FFFFFF", relief="flat", bd=0,
                                  highlightthickness=0, width=11, cursor="hand2",
                                  font=("Microsoft YaHei UI", 10, "bold"))
        self.btn_conn.pack(side="right", ipady=7)
        self.tun_var = tk.BooleanVar(value=is_admin())
        tk.Checkbutton(right, text="TUN 全局", variable=self.tun_var, bg=W_BG,
                       fg=W_SUB, activebackground=W_BG, activeforeground=W_TEXT,
                       selectcolor=W_BG, bd=0, highlightthickness=0,
                       font=("Microsoft YaHei UI", 9)).pack(side="right", padx=(0, 18))

        tk.Frame(self.root, bg=W_LINE, height=1).pack(fill="x")

        # ---------------- 自定义分页
        tabbar = tk.Frame(self.root, bg=W_BG, height=50)
        tabbar.pack(fill="x")
        tabbar.pack_propagate(False)

        self.tab_labels = []
        self.pages = []
        holder = tk.Frame(self.root, bg=W_BG)
        holder.pack(fill="both", expand=True)

        for i, (text, builder) in enumerate([("连接", self._build_tab1),
                                             ("诊断修复", self._build_tab2)]):
            cell = tk.Frame(tabbar, bg=W_BG)
            cell.pack(side="left", padx=(24 if i == 0 else 6, 0), pady=(14, 0))
            lbl = tk.Label(cell, text=text, bg=W_BG, fg=W_SUB, cursor="hand2",
                           font=("Microsoft YaHei UI", 10))
            lbl.pack()
            bar = tk.Frame(cell, bg=W_BG, height=2)
            bar.pack(fill="x", pady=(6, 0))
            lbl.bind("<Button-1>", lambda e, k=i: self.switch_tab(k))
            bar.bind("<Button-1>", lambda e, k=i: self.switch_tab(k))
            self.tab_labels.append((lbl, bar))

            page = tk.Frame(holder, bg=W_BG)
            builder(page)
            self.pages.append(page)

        self.switch_tab(0)

        if not is_admin():
            self.log("提示：当前非管理员权限，TUN 模式不可用；系统代理模式可满足登录与资源加载。")

    def switch_tab(self, idx):
        for i, page in enumerate(self.pages):
            if i == idx:
                page.pack(fill="both", expand=True)
            else:
                page.pack_forget()
        for i, (lbl, bar) in enumerate(self.tab_labels):
            on = (i == idx)
            lbl.configure(fg=W_TEXT if on else W_SUB,
                          font=("Microsoft YaHei UI", 10, "bold" if on else "normal"))
            bar.configure(bg=W_ORANGE if on else W_BG)

    def _build_tab1(self, parent):
        bar = tk.Frame(parent, bg=W_BG, height=62)
        bar.pack(fill="x", padx=24)
        bar.pack_propagate(False)

        inner = tk.Frame(bar, bg=W_BG)
        inner.place(x=0, rely=0.5, anchor="w")

        self.btn_mine = tk.Button(inner, text="挖掘节点", command=self.mine_nodes,
                                  bg=W_PANEL, fg=W_TEXT, activebackground="#EAEAE8",
                                  activeforeground=W_TEXT, relief="flat", bd=0,
                                  highlightthickness=0,
                                  padx=18, cursor="hand2",
                                  font=("Microsoft YaHei UI", 9))
        self.btn_mine.pack(side="left", ipady=5)
        self.btn_test = tk.Button(inner, text="测速", command=self.test_all,
                                  bg=W_PANEL, fg=W_TEXT, activebackground="#EAEAE8",
                                  activeforeground=W_TEXT, relief="flat", bd=0,
                                  highlightthickness=0,
                                  padx=18, cursor="hand2",
                                  font=("Microsoft YaHei UI", 9))
        self.btn_test.pack(side="left", padx=8, ipady=5)

        self.count_var = tk.StringVar(value="0 NODES")
        tk.Label(inner, textvariable=self.count_var, bg=W_BG, fg=W_SUB,
                 font=("Segoe UI", 9, "bold")).pack(side="left", padx=14)
        tk.Label(bar, text="双击节点即可连接", bg=W_BG, fg="#B4B4B4",
                 font=("Microsoft YaHei UI", 8)).place(relx=1.0, rely=0.5, anchor="e")

        tk.Frame(parent, bg=W_LINE, height=1).pack(fill="x", padx=24)

        wrap = tk.Frame(parent, bg=W_BG)
        wrap.pack(fill="both", expand=True, padx=24, pady=(0, 10))
        cols = ("idx", "type", "server", "port", "delay", "state")
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="browse")
        for c, w, t in [("idx", 48, "NO."), ("type", 82, "协议"), ("server", 340, "服务器"),
                        ("port", 84, "端口"), ("delay", 100, "延迟"), ("state", 120, "状态")]:
            anchor = "w" if c == "server" else "center"
            self.tree.heading(c, text=t, anchor=anchor)
            self.tree.column(c, width=w, anchor=anchor)
        self.tree.tag_configure("alt", background="#FCFCFC")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview,
                           style="Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", self.on_double)

        # 日志
        tk.Frame(parent, bg=W_LINE, height=1).pack(fill="x", padx=24)
        logwrap = tk.Frame(parent, bg=W_BG)
        logwrap.pack(fill="x", padx=24, pady=(8, 14))
        head = tk.Frame(logwrap, bg=W_BG)
        head.pack(fill="x")
        tk.Label(head, text="LOG", bg=W_BG, fg=W_SUB,
                 font=("Segoe UI", 8, "bold")).pack(side="left")

        body = tk.Frame(logwrap, bg=W_PANEL)
        body.pack(fill="x", pady=(4, 0))
        self.logbox = tk.Text(body, height=5, bg=W_PANEL, fg="#4A4A4A", relief="flat",
                              bd=0, font=("Consolas", 9), insertbackground=W_TEXT,
                              wrap="none", padx=10, pady=6)
        self.logbox.pack(side="left", fill="both", expand=True)
        lsb = ttk.Scrollbar(body, orient="vertical", command=self.logbox.yview,
                            style="Vertical.TScrollbar")
        self.logbox.configure(yscrollcommand=lsb.set)
        lsb.pack(side="right", fill="y")
        self.logbox.configure(state="disabled")

    def _build_tab2(self, parent):
        grid = tk.Frame(parent, bg=W_BG)
        grid.pack(fill="x", padx=24, pady=(18, 6))
        for c in range(3):
            grid.columnconfigure(c, weight=1, uniform="g")

        def mkbtn(text, cmd, row, col, accent=False):
            b = tk.Button(grid, text=text, command=cmd,
                          bg=W_ORANGE if accent else W_BG,
                          fg="#FFFFFF" if accent else W_TEXT,
                          activebackground=W_ORANGE_DK if accent else W_PANEL,
                          activeforeground="#FFFFFF" if accent else W_TEXT,
                          relief="flat", bd=0, highlightthickness=0 if accent else 1,
                          highlightbackground=W_LINE, anchor="w", padx=12, cursor="hand2",
                          font=("Microsoft YaHei UI", 9))
            b.grid(row=row, column=col, sticky="ew", padx=(0 if col == 0 else 6, 0), pady=3, ipady=6)
            base = W_ORANGE if accent else W_BG
            hover = W_ORANGE_DK if accent else "#F0F0EE"
            b.bind("<Enter>", lambda e, w=b, c=hover: w.configure(bg=c))
            b.bind("<Leave>", lambda e, w=b, c=base: w.configure(bg=c))
            return b

        def mkhead(text, col):
            tk.Label(grid, text=text, bg=W_BG, fg=W_SUB,
                     font=("Segoe UI", 8, "bold")).grid(
                row=0, column=col, sticky="w", padx=(0 if col == 0 else 6, 0), pady=(0, 6))

        mkhead("状态检查", 0)
        mkhead("一键修复", 1)
        mkhead("连通与报告", 2)

        mkbtn("01   系统代理状态", self.t_proxy, 1, 0)
        mkbtn("02   端口占用检查", self.t_ports, 2, 0)
        mkbtn("03   TUN 网卡检查", self.t_tun, 3, 0)
        mkbtn("04   游戏进程检查", self.t_game, 4, 0)

        mkbtn("05   关闭系统代理", self.t_fix_proxy, 1, 1)
        mkbtn("06   释放 7899/9099", self.t_free_ports, 2, 1)
        mkbtn("07   移除 TUN 残留", self.t_remove_tun, 3, 1)
        mkbtn("08   清理 Clash 残留", self.t_clean_clash, 4, 1)

        mkbtn("09   MyWhoosh 接口测试", self.t_api, 1, 2)
        mkbtn("10   DNS 解析检查", self.t_dns, 2, 2)
        mkbtn("11   启动 MyWhoosh", self.t_launch, 3, 2, accent=True)
        mkbtn("12   导出诊断报告", self.t_report, 4, 2)

        tk.Frame(parent, bg=W_LINE, height=1).pack(fill="x", padx=24, pady=(14, 0))

        head = tk.Frame(parent, bg=W_BG)
        head.pack(fill="x", padx=24, pady=(10, 0))
        tk.Label(head, text="OUTPUT", bg=W_BG, fg=W_SUB,
                 font=("Segoe UI", 8, "bold")).pack(side="left")

        out = tk.Frame(parent, bg=W_BG)
        out.pack(fill="both", expand=True, padx=24, pady=(4, 14))
        body = tk.Frame(out, bg=W_PANEL)
        body.pack(fill="both", expand=True)
        self.toolout = tk.Text(body, bg=W_PANEL, fg="#4A4A4A", relief="flat", bd=0,
                               font=("Consolas", 9), wrap="word", insertbackground=W_TEXT,
                               padx=10, pady=6)
        self.toolout.pack(side="left", fill="both", expand=True)
        tsb = ttk.Scrollbar(body, orient="vertical", command=self.toolout.yview,
                            style="Vertical.TScrollbar")
        self.toolout.configure(yscrollcommand=tsb.set)
        tsb.pack(side="right", fill="y")
        self.toolout.tag_configure("ok", foreground=W_GREEN)
        self.toolout.tag_configure("bad", foreground=W_RED)
        self.toolout.tag_configure("head", foreground=W_ORANGE,
                                   font=("Consolas", 9, "bold"))

    # ---------------- 输出
    def log(self, msg):
        self.q.put(("log", msg))

    def tout(self, msg, tag=None):
        self.q.put(("tool", (msg, tag)))

    def _drain(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self.logbox.configure(state="normal")
                    self.logbox.insert("end", f"{time.strftime('%H:%M:%S')}  {payload}\n")
                    self.logbox.see("end")
                    self.logbox.configure(state="disabled")
                elif kind == "tool":
                    msg, tag = payload
                    self.toolout.insert("end", msg + "\n", tag or ())
                    self.toolout.see("end")
                elif kind == "nodes":
                    self.render_nodes(payload)
                elif kind == "status":
                    self.status_var.set(payload)
                    if "已连接" in payload:
                        dot = W_GREEN
                    elif "中" in payload:
                        dot = W_ORANGE
                    else:
                        dot = "#C9C9C9"
                    self.lamp.itemconfig(self.lamp_dot, fill=dot)
                elif kind == "busy":
                    self.busy = payload
                    st = "disabled" if payload else "normal"
                    for b in (self.btn_mine, self.btn_test, self.btn_conn):
                        b.configure(state=st)
        except queue.Empty:
            pass
        self.root.after(120, self._drain)

    def render_nodes(self, nodes):
        self.tree.delete(*self.tree.get_children())
        for i, n in enumerate(nodes, 1):
            d = n.get("_delay") or n.get("_real_ms") or 0
            state = ""
            if self.engine.node and n.get("server") == self.engine.node.get("server") \
                    and n.get("port") == self.engine.node.get("port"):
                state = "● 已连接"
            self.tree.insert("", "end", iid=str(i - 1),
                             values=(f"{i:02d}", n["type"].upper(), n["server"], n["port"],
                                     f"{d} ms" if d else "—", state),
                             tags=("alt",) if i % 2 == 0 else ())
        self.count_var.set(f"{len(nodes)} NODES")

    def load_nodes(self):
        if os.path.isfile(NODES_FILE):
            try:
                self.nodes = json.load(open(NODES_FILE, encoding="utf-8"))
                self.nodes.sort(key=lambda x: x.get("_delay") or x.get("_real_ms") or 99999)
            except Exception:
                self.nodes = []
        self.render_nodes(self.nodes)

    def save_nodes(self):
        with open(NODES_FILE, "w", encoding="utf-8") as f:
            json.dump(self.nodes, f, ensure_ascii=False, indent=2)

    # ---------------- 连接
    def on_double(self, _):
        sel = self.tree.selection()
        if sel and not self.busy:
            idx = int(sel[0])
            if 0 <= idx < len(self.nodes):
                self.do_connect(self.nodes[idx])

    def toggle_connect(self):
        if self.engine.connected:
            self.engine.disconnect()
            self.q.put(("status", "未连接"))
            self.btn_conn.configure(text="连接")
            self.render_nodes(self.nodes)
            return
        sel = self.tree.selection()
        node = None
        if sel:
            idx = int(sel[0])
            node = self.nodes[idx] if 0 <= idx < len(self.nodes) else None
        node = node or (self.nodes[0] if self.nodes else None)
        if not node:
            messagebox.showwarning("没有节点", "请先点击「挖掘节点」获取可用节点")
            return
        self.do_connect(node)

    def do_connect(self, node):
        if self.busy:
            return
        tun = bool(self.tun_var.get())
        if tun and not is_admin():
            if messagebox.askyesno("需要管理员权限",
                                   "TUN 模式（含 UDP 骑行数据）需要管理员权限。\n\n是否以管理员身份重启本程序？"):
                self.restart_as_admin()
                return
            tun = False
            self.tun_var.set(False)

        def work():
            self.q.put(("busy", True))
            self.q.put(("status", "连接中…"))
            nonlocal tun
            ok = self.engine.connect(node, tun=tun)
            if not ok and tun:
                self.q.put(("log", "TUN 启动失败，自动降级为系统代理模式"))
                tun = False
                ok = self.engine.connect(node, tun=False)
            if ok:
                d = self.engine.delay("MW")
                self.q.put(("log", f"链路检测：{'%d ms' % d if d > 0 else '未通'}"))
                self.q.put(("status", f"已连接 · {node['server']}:{node['port']} · {'TUN' if tun else '系统代理'}"))
                self.root.after(0, lambda: self.btn_conn.configure(text="断开"))
            else:
                self.q.put(("status", "连接失败"))
            self.q.put(("busy", False))
            self.q.put(("nodes", self.nodes))

        threading.Thread(target=work, daemon=True).start()

    def restart_as_admin(self):
        """以管理员身份重新启动自己（单文件 exe 也能用）。"""
        try:
            if FROZEN:
                exe, params = sys.executable, ""
            else:
                exe, params = sys.executable, f'"{os.path.abspath(__file__)}"'
            r = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, DATA_DIR, 1)
            if r <= 32:
                raise RuntimeError(f"ShellExecute 返回 {r}")
            self.on_close()
        except Exception as e:
            messagebox.showerror("提权失败", f"无法以管理员身份重启：{e}\n请手动右键 exe → 以管理员身份运行。")

    def test_all(self):
        if self.busy or not self.nodes:
            return

        def work():
            self.q.put(("busy", True))
            self.q.put(("log", f"开始测速 {len(self.nodes)} 个节点…"))
            ok = self.engine.test_nodes(self.nodes)
            self.nodes = ok
            self.save_nodes()
            self.q.put(("nodes", ok))
            self.q.put(("log", f"测速完成，可用 {len(ok)} 个"))
            self.q.put(("busy", False))

        threading.Thread(target=work, daemon=True).start()

    def mine_nodes(self):
        if self.busy:
            return

        def work():
            self.q.put(("busy", True))
            self.q.put(("status", "挖掘中…"))
            self.q.put(("log", "开始抓取公开节点源…"))
            try:
                sys.path.insert(0, RES_DIR)
                import node_harvester as nh
                texts = nh.fetch_all(nh.SOURCES)
                if not texts:
                    self.q.put(("log", "所有节点源都抓取失败，请检查网络"))
                    self.q.put(("busy", False))
                    self.q.put(("status", "未连接"))
                    return
                cand = nh.extract(texts)
                self.q.put(("log", f"解析到 {len(cand)} 个去重节点，先用 TCP 粗筛…"))

                from concurrent.futures import ThreadPoolExecutor, as_completed
                alive = []
                with ThreadPoolExecutor(max_workers=64) as ex:
                    futs = [ex.submit(nh.check, n) for n in cand]
                    for f in as_completed(futs):
                        try:
                            n, ms, note = f.result()
                        except Exception:
                            continue
                        if ms > 0:
                            n["_real_ms"] = ms
                            alive.append(n)
                alive.sort(key=lambda x: x["_real_ms"])
                self.q.put(("log", f"TCP 可达 {len(alive)} 个，正在用内核做真实代理验证…"))

                alive = alive[:300]
                ok = self.engine.test_nodes(alive)
                self.nodes = ok
                self.save_nodes()
                self.q.put(("nodes", ok))
                self.q.put(("log", f"挖掘完成，真实可用 {len(ok)} 个"))
                self.q.put(("status", f"就绪 · 可用 {len(ok)} 个"))
            except Exception as e:
                self.q.put(("log", f"挖掘出错：{e}"))
            self.q.put(("busy", False))

        threading.Thread(target=work, daemon=True).start()

    # ---------------- 工具
    def _bg(self, fn):
        def run_():
            with self.tool_lock:
                try:
                    fn()
                except Exception as e:
                    self.tout(f"执行出错：{e}", "bad")
        threading.Thread(target=run_, daemon=True).start()

    def t_proxy(self):
        def f():
            self.tout("\n[系统代理]", "head")
            en, srv = proxy_status()
            self.tout(f"  状态：{'已开启' if en else '已关闭'}", "bad" if en else "ok")
            self.tout(f"  服务器：{srv or '（无）'}")
            if en and "7899" not in srv:
                self.tout("  提示：残留了其他代理设置，建议点「关闭系统代理」", "bad")
            if en and "7899" in srv and not self.engine.connected:
                self.tout("  提示：代理指向本程序但内核未运行，游戏会连不上", "bad")
        self._bg(f)

    def t_ports(self):
        def f():
            self.tout("\n[端口占用]", "head")
            for port in (LISTEN_PORT, API_PORT, 7897, 9097):
                owners = Tools.port_owner(port)
                self.tout(f"  {port} 被占用：{', '.join(owners)}" if owners else f"  {port} 空闲",
                          "bad" if owners else "ok")
        self._bg(f)

    def t_tun(self):
        def f():
            self.tout("\n[TUN 网卡]", "head")
            ads = Tools.tun_adapters()
            if not ads:
                self.tout("  没有发现 TUN 网卡（正常）", "ok")
            for name, st, desc in ads:
                self.tout(f"  {name}  {st}  {desc}", "bad" if st == "Up" else None)
            self.tout(f"  管理员权限：{'是' if is_admin() else '否（TUN 不可用）'}")
        self._bg(f)

    def t_game(self):
        def f():
            self.tout("\n[游戏进程]", "head")
            pids = Tools.mywhoosh_pids()
            self.tout(f"  正在运行 PID：{', '.join(pids)}" if pids else "  未运行", "ok" if pids else None)
            self.tout(f"  客户端状态：{'已连接 (' + str(self.engine.mode) + ')' if self.engine.connected else '未连接'}")
        self._bg(f)

    def t_fix_proxy(self):
        def f():
            self.tout("\n[关闭系统代理]", "head")
            set_system_proxy(False)
            en, _ = proxy_status()
            self.tout("  已关闭" if not en else "  关闭失败", "ok" if not en else "bad")
        self._bg(f)

    def t_free_ports(self):
        def f():
            self.tout("\n[释放端口]", "head")
            if self.engine.connected:
                self.tout("  请先断开连接", "bad")
                return
            for port in (LISTEN_PORT, API_PORT):
                owners = Tools.port_owner(port)
                if not owners:
                    self.tout(f"  {port} 本来就空闲", "ok")
                    continue
                killed = Tools.kill_port(port)
                self.tout(f"  {port}：结束进程 {', '.join(killed) if killed else '无'}",
                          "ok" if killed else "bad")
        self._bg(f)

    def t_remove_tun(self):
        def f():
            self.tout("\n[移除 TUN 网卡]", "head")
            ads = Tools.tun_adapters()
            if not ads:
                self.tout("  没有残留网卡", "ok")
                return
            if not is_admin():
                self.tout("  需要管理员权限，请用「启动-管理员.bat」运行", "bad")
                return
            for name, st, _ in ads:
                if st == "Up" and self.engine.connected and self.engine.mode == "tun":
                    self.tout(f"  {name} 正在使用中，跳过", "bad")
                    continue
                self.tout(f"  {name}：{Tools.remove_tun(name)}", "ok")
            left = Tools.tun_adapters()
            self.tout("  清理完成，已无残留" if not left else f"  仍剩 {len(left)} 个", "ok" if not left else "bad")
        self._bg(f)

    def t_clean_clash(self):
        def f():
            self.tout("\n[清理 Clash 残留]", "head")
            items, svc_on = Tools.clash_residue()
            self.tout(f"  残留文件：{len(items)} 个")
            for i in items:
                self.tout(f"    {i}")
            n = Tools.clean_clash()
            self.tout(f"  已删除 {n} 个", "ok" if n else None)
            self.tout(f"  clash_verge_service 服务：{'运行中' if svc_on else '未运行'}")
        self._bg(f)

    def t_api(self):
        def f():
            self.tout("\n[MyWhoosh 接口测试]", "head")
            if not self.engine.connected:
                self.tout("  请先连接节点", "bad")
                return
            for u in ("https://services.mywhoosh.com/", "https://coaching.mywhoosh.com/",
                      "https://prod-client-backend.mywhoosh.com/",
                      "https://prod-cdn-assets.mywhoosh.com/"):
                code, ms = Tools.proxy_request(u)
                host = u.split("/")[2]
                if code is None:
                    self.tout(f"  {host:<34} 失败({ms})", "bad")
                else:
                    self.tout(f"  {host:<34} HTTP {code}  {ms}ms", "ok")
        self._bg(f)

    def t_dns(self):
        def f():
            self.tout("\n[DNS 解析]", "head")
            hosts = ["services.mywhoosh.com", "prod-client-backend.mywhoosh.com",
                     "coaching.mywhoosh.com", "prod-cdn-assets.mywhoosh.com"]
            for h, ip, ms, ok in Tools.dns_resolve(hosts):
                self.tout(f"  {h:<34} {ip:<18} {ms}ms" if ok else f"  {h:<34} 解析失败 {ip}",
                          "ok" if ok else "bad")
        self._bg(f)

    def t_launch(self):
        def f():
            self.tout("\n[启动 MyWhoosh]", "head")
            pids = Tools.mywhoosh_pids()
            if pids:
                self.tout(f"  已在运行 PID {', '.join(pids)}", "ok")
                return
            Tools.launch_game()
            self.tout("  已发送启动指令", "ok")
        self._bg(f)

    def t_report(self):
        def f():
            self.tout("\n[导出诊断报告]", "head")
            lines = [f"MyWhoosh 加速客户端 诊断报告  {time.strftime('%Y-%m-%d %H:%M:%S')}",
                     f"管理员权限: {is_admin()}"]
            en, srv = proxy_status()
            lines.append(f"系统代理: {'开启' if en else '关闭'}  {srv}")
            lines.append(f"当前连接: {self.engine.connected}  模式: {self.engine.mode}")
            lines.append(f"当前节点: {self.engine.node}")
            for port in (LISTEN_PORT, API_PORT):
                lines.append(f"端口 {port}: {Tools.port_owner(port) or '空闲'}")
            lines.append(f"TUN 网卡: {Tools.tun_adapters() or '无'}")
            lines.append(f"MyWhoosh 进程: {Tools.mywhoosh_pids() or '未运行'}")
            items, svc = Tools.clash_residue()
            lines.append(f"Clash 残留文件: {items}")
            lines.append(f"clash_verge_service: {'运行中' if svc else '未运行'}")
            lines.append(f"节点池: {len(self.nodes)} 个")
            if self.engine.connected:
                for u in ("https://services.mywhoosh.com/", "https://coaching.mywhoosh.com/"):
                    lines.append(f"接口 {u}: {Tools.proxy_request(u)}")
            path = os.path.join(DATA_DIR, f"诊断报告_{time.strftime('%Y%m%d_%H%M%S')}.txt")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines))
            for ln in lines:
                self.tout("  " + ln)
            self.tout(f"  已保存：{path}", "ok")
        self._bg(f)

    # ---------------- 自检
    def _smoke(self):
        if not self.nodes:
            self.root.after(400, self.root.destroy)
            return
        self.tun_var.set("--tun" in sys.argv)
        self.do_connect(self.nodes[0])

        def finish():
            ok = self.engine.connected
            d = self.engine.delay("MW") if ok else -1
            with open(os.path.join(DATA_DIR, "smoke_result.txt"), "w", encoding="utf-8") as f:
                f.write(f"[SMOKE] connected={ok} delay={d}\n")
            self.engine.disconnect()
            self.root.after(500, self.root.destroy)

        self.root.after(20000, finish)

    def on_close(self):
        try:
            if self.engine.connected:
                self.engine.disconnect()
        finally:
            self.root.destroy()


def main():
    if not os.path.isfile(CORE):
        r = tk.Tk()
        r.withdraw()
        messagebox.showerror("缺少内核", f"找不到 {CORE}")
        return
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()