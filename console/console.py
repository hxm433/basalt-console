# -*- coding: utf-8 -*-
"""Basalt 控制台后端（仅用 Python 标准库）。

职责
  1. 静态资源：把 web/index.html 交给浏览器
  2. 参数目录：把 catalog.py 整理好的全部可调参数交给前端
  3. 配置：发现 / 读取 / 校验 / 保存配置文件（含备份），并给出逐条错误
  4. 模型文件：扫描磁盘上的 .basalt 文件
  5. 运行观察：代理引擎的 /v1/status、/props、/slots、/metrics、/api/logs
  6. 运行时控制：代理 POST /v1/vram、/api/pricing、/v1/load、/v1/unload、/sleep、/wake、
     /v1/trace、/api/totals-reset、/api/monitor/clear、/v1/answer_now
  7. 进程：显式启动 / 停止 / 重启引擎，并把启动输出回显给界面

安全
  · 只监听 127.0.0.1
  · 写操作要求 Content-Type: application/json，且不允许带外站 Origin
  · 只读写 *.json 配置文件；模型文件只读

用法
  python console.py [--port 8787] [--engine-url http://127.0.0.1:8080] [--api-key KEY]
"""
from __future__ import annotations

import argparse
import errno
import hashlib
import http.client
import json
import gzip
import os
import platform
import re
import select
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
# 只是"起点"：真正的引擎目录由 discover_engine() 自己找（正在跑的进程 → 记忆 → PATH → 常见位置）。
ENGINE_ROOT = os.path.dirname(HERE)
WEB_DIR = os.path.join(HERE, "web")
LOG_DIR = os.path.join(HERE, "logs")
sys.path.insert(0, HERE)

import catalog  # noqa: E402
import engine_update  # noqa: E402
import live  # noqa: E402
import updater  # noqa: E402

APP_VERSION = "0.1"          # 控制台自己的版本号，与引擎版本（bin --version）无关
DEFAULT_ENGINE_URL = "http://127.0.0.1:8080"
MEMORY_PATH = os.path.join(HERE, "memory.json")

# 当前认定的引擎（对接的是哪一份 basalt.exe）。engine_scan() 会重算这一块。
_ENGINE = {
    "root": ENGINE_ROOT,
    "bin": os.path.join(ENGINE_ROOT, "bin", "basalt.exe"),
    "version": "",
    "source": "同目录",
    "at": 0.0,
}
_VERSION_CACHE = {"version": "", "bin": "", "at": 0.0}

STATE = {
    "engine_url": DEFAULT_ENGINE_URL,
    "api_key": os.environ.get("BASALT_API_KEY", ""),
    "console_port": 8787,
}
_FLAGS_CACHE = {"flags": None, "at": 0.0}
_PROC_CACHE = {"data": None, "at": 0.0}
_PROC_LOCK = threading.Lock()

# 这个后端是由 pythonw（没有控制台）拉起来的。它再去启动 powershell、taskkill、
# basalt.exe 这些控制台程序时，如果不显式要 CREATE_NO_WINDOW，Windows 会给每个
# 子进程配一个新的控制台窗口——表现就是屏幕上时不时闪一下黑框。轮询每几秒就要
# 取一次进程列表，所以闪得很规律。
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
NO_WIN = CREATE_NO_WINDOW if os.name == "nt" else 0
NOWIN_KW = {"creationflags": NO_WIN} if NO_WIN else {}


# ───────────────────────────── 小工具 ─────────────────────────────
def jdump(obj):
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


def is_bool(v):
    return isinstance(v, bool)


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def qs_int(qs, key, default=0, lo=None, hi=None):
    """查询串里的整数：非法值退回默认值，不抛 500。"""
    raw = (qs.get(key) or [""])[0]
    try:
        v = int(str(raw).strip())
    except (TypeError, ValueError):
        v = default
    if lo is not None and v < lo:
        v = lo
    if hi is not None and v > hi:
        v = hi
    return v


def load_memory():
    """控制台自己的记忆：曾经跑过的配置路径。引擎停掉以后它仍然要在列表里，
    否则就再也拉不起来（这正是之前"重启后起不来"的根因）。"""
    try:
        with open(MEMORY_PATH, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_memory(d):
    try:
        with open(MEMORY_PATH, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def mem_launch_args():
    """把 memory.json 里上次的附加参数解析成 {key: value}，右栏才能显示真实生效值。"""
    out = {}
    la = load_memory().get("last_args") or []
    i = 0
    while i < len(la):
        a = str(la[i])
        if a.startswith("--"):
            k = a[2:]
            v = ""
            if "=" in k:
                k, v = k.split("=", 1)
            elif i + 1 < len(la) and not str(la[i + 1]).startswith("--"):
                v = str(la[i + 1]); i += 1
            out[k] = v
        i += 1
    return out


def remember_config(path):
    if not path:
        return
    full = os.path.abspath(path)
    d = load_memory()
    cfgs = [p for p in d.get("configs", []) if isinstance(p, str) and p]
    if full not in cfgs:
        cfgs.append(full)
    d["configs"] = cfgs[-20:]
    d["last"] = full
    save_memory(d)


def remember_args(args):
    """记住上次启动用过的附加参数（比如 --resident-budget-gib 14），下次启动接着用。

    args 为 None 表示"这次没提参数"——那就不该把上次的抹掉。以前无论有没有参数
    都写一遍，结果任何一次不带参数的启动都会把 --resident-budget-gib 14 忘掉。
    """
    if args is None:
        return
    d = load_memory()
    d["last_args"] = [str(a) for a in args]
    save_memory(d)


def resolve_config(asked=None):
    """这次启动到底用哪个配置文件：显式给的 → 记住的上次用的 → 唯一候选。

    返回 (path, error)。拿不准（多个候选且没记过）就报错让人指定，
    不猜——猜错等于拿另一份模型配置拉起引擎。
    """
    shown = (asked or "").strip()
    if shown:
        if os.path.isfile(shown):
            return os.path.abspath(shown), None
        return None, f"配置文件不存在：{shown}"
    last = (load_memory().get("last") or "").strip()
    if last and os.path.isfile(last):
        return last, None
    found = [c["path"] for c in discover_configs() if os.path.isfile(c["path"])]
    if len(found) == 1:
        return found[0], None
    if found:
        return None, ("这次没有指定配置文件，也记不住上次用的（记忆文件被清过）。"
                      "请填一个，候选：" + "、".join(found[:4]))
    return None, "找不到任何配置文件：请在引擎目录里放一份 basalt_config.json，或指定路径"


def python_ok(py):
    """这个 python 能不能真的把引擎服务跑起来（serve.server 依赖 jinja2 等）。"""
    try:
        r = subprocess.run([py, "-c", "import serve.server"], cwd=engine_root() or ENGINE_ROOT,
                           capture_output=True, text=True, timeout=60,
                           encoding="utf-8", errors="replace", **NOWIN_KW)
        return r.returncode == 0
    except Exception:
        return False


_PY_CACHE = {"py": None, "checked": False}


def find_python():
    """找一个能跑 serve.server 的 python.exe。

    顺序：console/python.path（外壳写的那份）→ 本机常见安装位置 → 当前解释器 → PATH。
    每个候选都真跑一次 `import serve.server`，跑不通的跳过——之前就是没做这一步，
    用了一个没有 jinja2 的解释器，引擎起不来还只留下一个报错。
    """
    if _PY_CACHE["checked"]:
        return _PY_CACHE["py"]
    cands = []
    try:
        with open(os.path.join(HERE, "python.path"), "r", encoding="utf-8") as f:
            for line in f:
                p = line.strip()
                if not p:
                    continue
                if p.lower().endswith("pythonw.exe"):
                    alt = p[:-len("pythonw.exe")] + "python.exe"
                    if os.path.isfile(alt):
                        cands.append(alt)
                if os.path.isfile(p):
                    cands.append(p)
    except Exception:
        pass
    local = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python")
    if os.path.isdir(local):
        for d in sorted(os.listdir(local), reverse=True):
            c = os.path.join(local, d, "python.exe")
            if os.path.isfile(c):
                cands.append(c)
    if sys.executable:
        cands.append(sys.executable)
    for name in ("python.exe", "pythonw.exe"):
        found = shutil.which(name)
        if found:
            cands.append(found)
    ordered = []
    for c in cands:
        if c.lower().endswith("pythonw.exe") or c in ordered:
            continue
        ordered.append(c)
    chosen = None
    verified = False
    for c in ordered:
        if python_ok(c):
            chosen = c
            verified = True
            break
    if chosen is None and ordered:
        chosen = ordered[0]
    _PY_CACHE["py"] = chosen
    _PY_CACHE["checked"] = True
    _PY_CACHE["verified"] = verified
    _PY_CACHE["tried"] = ordered
    return chosen


def parse_cli_args(cmdline):
    """把进程命令行里的 --key value / --key=value / --no-key 解析成 {键: 值}。"""
    out = {}
    if not cmdline:
        return out
    try:
        toks = shlex.split(cmdline, posix=False)
    except Exception:
        toks = cmdline.split()
    toks = [t.strip('"').strip("'") for t in toks]
    i = 0
    while i < len(toks):
        t = toks[i]
        if not t.startswith("--"):
            i += 1
            continue
        k = t[2:]
        if "=" in k:
            k, v = k.split("=", 1)
            out[k] = v
            i += 1
            continue
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if nxt is not None and not nxt.startswith("--"):
            out[k] = nxt
            i += 2
            continue
        out[k] = True
        i += 1
    for k in list(out):
        if k.startswith("no-"):
            out[k[3:]] = False
    return out


def run_ps(script, timeout=20):
    """在 Windows 上用 PowerShell 取进程信息（返回解析后的 JSON）。

    这是**兜底路径**：现在进程枚举走 ctypes，不再需要每次拉一个 PowerShell。
    """
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
             "-Command", script],
            capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace", **NOWIN_KW,
        )
        txt = (out.stdout or "").strip()
        if not txt:
            return None
        return json.loads(txt)
    except Exception:
        return None


def _proc_list_win():
    """直接问 Windows 要进程名和命令行（ctypes，纯本进程内）。

    以前每几秒拉一个 PowerShell 来枚举进程：每次都要起一个新进程、给它配一个控制台，
    屏幕上就会时不时闪一下黑框，而且 CPU 开销也不小。这里用 Toolhelp 快照 +
    NtQueryInformationProcess 读命令行，不起任何子进程，几百微秒就回来了。
    """
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")

    TH32CS_SNAPPROCESS = 0x00000002
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    ProcessCommandLineInformation = 60

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_void_p),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    class UNICODE_STRING(ctypes.Structure):
        _fields_ = [("Length", ctypes.c_ushort),
                    ("MaximumLength", ctypes.c_ushort),
                    ("Buffer", ctypes.c_void_p)]

    class FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD),
                    ("dwHighDateTime", wintypes.DWORD)]

    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    ntdll.NtQueryInformationProcess.argtypes = [wintypes.HANDLE, wintypes.ULONG, ctypes.c_void_p,
                                               wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
    k32.GetProcessTimes.argtypes = [wintypes.HANDLE, ctypes.POINTER(FILETIME),
                                    ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME),
                                    ctypes.POINTER(FILETIME)]

    def created_of(handle):
        """进程创建时间（unix 秒）。界面要显示"进程起了多久"，引擎自报的 uptime
        其实是累计统计起点（会跨重启延续），不能当运行时长用。"""
        try:
            c, e, k, u = FILETIME(), FILETIME(), FILETIME(), FILETIME()
            if not k32.GetProcessTimes(handle, ctypes.byref(c), ctypes.byref(e),
                                       ctypes.byref(k), ctypes.byref(u)):
                return None
            v = (c.dwHighDateTime << 32) | c.dwLowDateTime
            return int(v / 1e7 - 11644473600) if v else None
        except Exception:
            return None

    def cmdline_of(pid):
        h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return "", None
        try:
            created = created_of(h)
            need = wintypes.ULONG(0)
            ntdll.NtQueryInformationProcess(h, ProcessCommandLineInformation, None, 0,
                                            ctypes.byref(need))
            if need.value <= 0:
                return "", created
            buf = ctypes.create_string_buffer(need.value)
            if ntdll.NtQueryInformationProcess(h, ProcessCommandLineInformation, buf,
                                               need.value, ctypes.byref(need)) != 0:
                return "", created
            us = ctypes.cast(buf, ctypes.POINTER(UNICODE_STRING)).contents
            if not us.Buffer or not us.Length:
                return "", created
            return ctypes.wstring_at(us.Buffer, us.Length // 2), created
        except Exception:
            return "", None
        finally:
            k32.CloseHandle(h)

    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == ctypes.c_void_p(-1).value:
        return None
    out = []
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            name = e.szExeFile or ""
            if name.lower().startswith(("python", "basalt")):
                cmd, created = cmdline_of(e.th32ProcessID)
                out.append({"ProcessId": e.th32ProcessID,
                            "ParentProcessId": e.th32ParentProcessID,
                            "Name": name,
                            "CommandLine": cmd,
                            "CreatedUnix": created})
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return out


def detect_processes(force=False):
    """找出正在跑的 basalt 服务进程（python -m serve.server 与 basalt.exe）。"""
    now = time.time()
    with _PROC_LOCK:
        if not force and _PROC_CACHE["data"] is not None and now - _PROC_CACHE["at"] < 3:
            return _PROC_CACHE["data"]
    data = None
    if os.name == "nt":
        try:
            data = _proc_list_win()
        except Exception:
            data = None
    if data is None:      # 兜底：ctypes 走不通时才请 PowerShell（它已经不会再弹窗了）
        script = (
            "Get-CimInstance Win32_Process | "
            "Where-Object { $_.Name -match '^(python|pythonw|basalt)' } | "
            "Select-Object ProcessId,ParentProcessId,Name,CommandLine,CreationDate | "
            "ConvertTo-Json -Compress"
        )
        raw = run_ps(script)
        if raw is None:
            data = []
        elif isinstance(raw, dict):
            data = [raw]
        else:
            data = raw
    procs = []
    for p in data:
        cmd = p.get("CommandLine") or ""
        name = (p.get("Name") or "").lower()
        is_server = ("serve.server" in cmd) or (name.startswith("basalt") and " serve" in cmd)
        is_engine = name.startswith("basalt") and "--serve" in cmd
        if not (is_server or is_engine):
            continue
        cfg = None
        m = re.search(r"--config\s+\"?([^\"\s]+)\"?", cmd)
        if m:
            cfg = m.group(1)
        port = None
        m = re.search(r"--port\s+(\d+)", cmd)
        if m:
            port = int(m.group(1))
        procs.append({
            "pid": p.get("ProcessId"),
            "ppid": p.get("ParentProcessId"),
            "name": p.get("Name"),
            "role": "engine" if is_engine else "server",
            "cmdline": cmd,
            "args": parse_cli_args(cmd),
            "config": cfg,
            "port": port,
            "created_unix": p.get("CreatedUnix"),
            "started": str(p.get("CreationDate") or "")[:14],
        })
    with _PROC_LOCK:
        _PROC_CACHE["data"] = procs
        _PROC_CACHE["at"] = now
    return procs


# ───────────────────────────── 自动找引擎 / 认版本 ─────────────────────────────
def _bin_in(root):
    """这个目录下有没有 basalt 可执行文件（支持 bin\\ 子目录与直接放根上的）。"""
    if not root:
        return None
    for rel in (os.path.join("bin", "basalt.exe"), "basalt.exe",
                os.path.join("bin", "basalt"), "basalt"):
        p = os.path.join(root, rel)
        if os.path.isfile(p):
            return p
    return None


def _root_of_bin(bin_path):
    """bin\basalt.exe → 引擎根目录。"""
    d = os.path.dirname(os.path.abspath(bin_path))
    if os.path.basename(d).lower() == "bin":
        return os.path.dirname(d)
    return d


def _engine_from_procs(procs):
    """正在跑的服务进程最可信：--engine-bin 就是它用的那份。"""
    for p in procs or []:
        if p.get("role") != "server":
            continue
        args = p.get("args") or {}
        b = args.get("engine-bin")
        if b and os.path.isfile(str(b)):
            return str(b)
    for p in procs or []:
        if p.get("role") == "engine":
            cmd = (p.get("cmdline") or "").strip()
            if cmd:
                b = cmd.split()[0].strip('"')
                if os.path.isfile(b):
                    return b
    return None


def _scan_dirs():
    """常见安装位置（只扫一层，够用且快）。"""
    out = []
    for key in ("USERPROFILE", "PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        v = os.environ.get(key)
        if not v:
            continue
        out.append(os.path.join(v, "AI"))
        out.append(os.path.join(v, "Programs"))
        out.append(v)
    out.append(os.path.dirname(HERE))
    for drive in ("D:\\", "E:\\", "C:\\AI"):
        if not os.path.isdir(drive):
            continue
        out.append(drive)
        try:
            for name in os.listdir(drive):
                p = os.path.join(drive, name)
                if os.path.isdir(p):
                    out.append(p)
        except OSError:
            pass
    return out


def engine_scan(force=False):
    """自动找出这台机器上的 Basalt 引擎，并认出它的版本。

    优先顺序：正在运行的引擎 > 上次用过的 > PATH > 常见目录里扫到的。
    返回 {"root","bin","version","source","found":[...],"at":...}
    """
    now = time.time()
    if not force and _ENGINE.get("at") and now - _ENGINE["at"] < 30 and _ENGINE.get("root"):
        return dict(_ENGINE, found=_ENGINE.get("found") or [])
    found = []
    seen = set()

    def add(bin_path, source, score):
        if not bin_path or not os.path.isfile(bin_path):
            return
        root = _root_of_bin(bin_path)
        key = os.path.normcase(root)
        if key in seen:
            return
        seen.add(key)
        s = score + (5 if os.path.isfile(os.path.join(root, "serve", "server.py")) else 0)
        found.append({"root": root, "bin": bin_path, "source": source, "score": s})

    procs = detect_processes()
    b = _engine_from_procs(procs)
    if b:
        add(b, "运行中的引擎", 100)
    mem = load_memory()
    if mem.get("engine_root"):
        add(_bin_in(mem["engine_root"]), "上次用过的引擎", 90)
    for seg in (os.environ.get("PATH") or "").split(os.pathsep):
        seg = seg.strip()
        if seg:
            cand = os.path.join(seg, "basalt.exe")
            if os.path.isfile(cand):
                add(cand, "PATH", 50)
    for d in _scan_dirs():
        add(_bin_in(d), "扫描到的目录", 10)
        try:
            for name in os.listdir(d):
                sub = os.path.join(d, name)
                if os.path.isdir(sub):
                    add(_bin_in(sub), "扫描到的目录", 10)
        except OSError:
            pass

    found.sort(key=lambda x: -x["score"])
    chosen = found[0] if found else None
    if chosen:
        _ENGINE.update({"root": chosen["root"], "bin": chosen["bin"],
                        "source": chosen["source"], "at": now, "found": found})
        _ENGINE["version"] = engine_version(force=force)
    else:
        _ENGINE.update({"root": "", "bin": "", "version": "", "source": "没找到",
                        "at": now, "found": []})
    return dict(_ENGINE)


def engine_bin():
    """当前认定的 basalt 可执行文件（找不到就返回空串）。"""
    if not _ENGINE.get("bin") or not os.path.isfile(_ENGINE["bin"]):
        scan = engine_scan()
        return scan.get("bin") or ""
    return _ENGINE["bin"]


def engine_root():
    """当前引擎根目录。"""
    bin_path = engine_bin()
    return _root_of_bin(bin_path) if bin_path else ""


def engine_version(force=False):
    """跑一次 basalt --version 认版本，结果缓存 10 分钟。"""
    bin_path = engine_bin()
    if not bin_path:
        return ""
    now = time.time()
    if (not force and _VERSION_CACHE["version"]
            and _VERSION_CACHE["bin"] == bin_path and now - _VERSION_CACHE["at"] < 600):
        return _VERSION_CACHE["version"]
    ver = ""
    try:
        out = subprocess.run([bin_path, "--version"], capture_output=True, text=True,
                             timeout=20, encoding="utf-8", errors="replace", **NOWIN_KW)
        txt = ((out.stdout or "") + (out.stderr or "")).strip().splitlines()
        if txt:
            ver = txt[0].strip().lstrip("vV").strip()
    except Exception:
        ver = ""
    _VERSION_CACHE.update({"version": ver, "bin": bin_path, "at": now})
    return ver


def pick_engine(root):
    """手工指定引擎目录：验证、记住、清缓存，然后立刻按这份二进制重新适配。"""
    root = (root or "").strip().strip('"')
    if not root:
        return {"ok": False, "error": "没有给目录"}
    if os.path.isfile(root):
        bin_path = root
        root = _root_of_bin(root)
    else:
        bin_path = _bin_in(root)
    if not bin_path:
        return {"ok": False, "error": f"{root} 下找不到 bin\\basalt.exe"}
    _ENGINE.update({"root": _root_of_bin(bin_path), "bin": bin_path,
                    "source": "手动指定", "at": time.time()})
    _ENGINE["version"] = engine_version(force=True)
    _FLAGS_CACHE.update({"flags": None, "at": 0.0})       # 换引擎 → 标志表必须重读
    _DEFAULTS_CACHE.update({"map": None, "at": 0})
    mem = load_memory()
    mem["engine_root"] = _ENGINE["root"]
    save_memory(mem)
    flags = engine_flags(force=True)
    return {"ok": True, "engine": dict(_ENGINE), "flags": len(flags or []),
            "params": len(catalog.PARAMS)}


def engine_flags(force=False):
    """这份二进制实际接受的引擎标志（--list-flags），带缓存。"""
    now = time.time()
    if not force and _FLAGS_CACHE["flags"] is not None and now - _FLAGS_CACHE["at"] < 600:
        return _FLAGS_CACHE["flags"]
    flags = None
    bin_path = engine_bin()
    if os.path.isfile(bin_path):
        try:
            out = subprocess.run([bin_path, "--list-flags"], capture_output=True, text=True,
                                 timeout=60, encoding="utf-8", errors="replace", **NOWIN_KW)
            txt = (out.stdout or "") + (out.stderr or "")
            flags = set()
            for line in txt.splitlines():
                for m in re.finditer(r"--([a-z0-9][a-z0-9\-]*)", line):
                    flags.add(m.group(1))
            flags = sorted(flags)
        except Exception:
            flags = None
    _FLAGS_CACHE["flags"] = flags
    _FLAGS_CACHE["at"] = now
    return flags


_DEFAULTS_CACHE = {"map": None, "at": 0}


def flag_defaults(force=False):
    """从引擎自带的 --help 里把每个标志的默认值抠出来：{标志: 默认值}。

    界面要"每个参数都显示当前具体值"，其中一层就是引擎自己声明的默认值。
    只取能确定解析的（数字 / true|false / on|off / 枚举词），其余不收录，
    交给目录里的默认说明兜底。
    """
    now = time.time()
    if not force and _DEFAULTS_CACHE["map"] is not None and now - _DEFAULTS_CACHE["at"] < 900:
        return _DEFAULTS_CACHE["map"]
    result = {}
    bin_path = engine_bin()
    if os.path.isfile(bin_path):
        try:
            out = subprocess.run([bin_path, "--help"], capture_output=True, text=True,
                                 timeout=60, encoding="utf-8", errors="replace", **NOWIN_KW)
            txt = (out.stdout or "") + (out.stderr or "")
        except Exception:
            txt = ""
        blocks = {}
        cur = None
        for line in txt.splitlines():
            m = re.match(r"^\s{2,}--([a-z0-9][a-z0-9\-]*)\b", line)
            if m:
                cur = m.group(1)
                blocks.setdefault(cur, [])
            if cur:
                blocks[cur].append(line.strip())
        pats = [
            r"\(\s*default[:\s]+([^);,]+)",
            r"\bdefault[:\s]+([^);,]+)",
            r"([0-9][0-9_.]*)\s*\(default\)",
            r"default\s*=\s*([^);,\s]+)",
        ]
        for flag, lines in blocks.items():
            text = " ".join(lines)
            val = None
            for p in pats:
                m = re.search(p, text, re.I)
                if m:
                    val = m.group(1).strip().strip(".;")
                    break
            if val is None:
                continue
            low = val.lower()
            if low in ("true", "false"):
                result[flag] = low == "true"
            elif low in ("on", "off"):
                result[flag] = low == "on"
            elif re.fullmatch(r"-?[0-9]+", val):
                result[flag] = int(val)
            elif re.fullmatch(r"-?[0-9]*\.[0-9]+", val):
                result[flag] = float(val)
            elif re.fullmatch(r"[A-Za-z0-9_\-]{1,24}", val) and not val.isdigit():
                result[flag] = val
    _DEFAULTS_CACHE["map"] = result
    _DEFAULTS_CACHE["at"] = now
    return result


def _fast_socket(host, port, timeout):
    """非阻塞 connect + select：Windows 上带超时的 connect 每次固定多花 15 ms。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setblocking(False)
        rc = sock.connect_ex((host, port))
        pending = getattr(errno, "WSAEWOULDBLOCK", errno.EINPROGRESS)
        if rc not in (0, pending, errno.EINPROGRESS, errno.EALREADY):
            raise OSError(rc, os.strerror(rc))
        if rc != 0:
            try:
                _, writable, failed = select.select([], [sock], [sock], timeout)
            except (OSError, ValueError):
                raise socket.timeout("connect timed out")
            if failed or not writable:
                raise socket.timeout("connect timed out")
            code = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
            if code:
                raise OSError(code, os.strerror(code))
        sock.setblocking(True)
        if timeout is not None:
            sock.settimeout(timeout)
        return sock
    except Exception:
        sock.close()
        raise


class _FastConnection(http.client.HTTPConnection):
    """连本机引擎用的连接：自己走非阻塞 connect + select。

    为什么不用 socket.create_connection：Windows 上只要给 socket 设了超时，
    CPython 的 connect 会走 select 等可写，实测每次多花 15 ms（本机端口，两次
    实测：阻塞 connect 0.05 ms、带超时 15.3 ms）。而手动 connect_ex + select
    只要 0.1 ms。轮询每 2 s 要打 4 个接口，这一下就是 60 ms/次 的固定损耗。
    """

    def connect(self):
        self.sock = _fast_socket(self.host, self.port, self.timeout)


_ENGINE_ADDR = {"url": "", "host": "", "port": 0}


def _engine_addr():
    """把 engine_url 拆成 host/port；url 变了才重新拆。"""
    url = STATE["engine_url"].rstrip("/")
    a = _ENGINE_ADDR
    if a["url"] != url:
        u = urllib.parse.urlsplit(url)
        a.update({"url": url, "host": u.hostname or "127.0.0.1", "port": u.port or 80})
    return a["host"], a["port"]


def engine_request(path, method="GET", body=None, timeout=20):
    """向引擎发请求；返回 (ok, status, payload)。

    直接用 http.client + _FastConnection：urllib 那层在同进程 A/B 里每 40 次
    仍有 11 次莫名多出 15 ms，纯 client 一条毛刺都没有。
    """
    host, port = _engine_addr()
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = jdump(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if STATE["api_key"]:
        headers["Authorization"] = "Bearer " + STATE["api_key"]
    conn = _FastConnection(host, port, timeout=timeout)
    try:
        conn.request(method, path, body=data, headers=headers)
        r = conn.getresponse()
        raw = r.read()
        status = r.status
        try:
            payload = json.loads(raw.decode("utf-8", "replace"))
        except Exception:
            payload = {"_raw": raw.decode("utf-8", "replace")[:20000]}
        return 200 <= status < 400, status, payload
    except Exception as e:  # 连不上 / 超时 / 半截响应
        return False, 0, {"error": str(e)}
    finally:
        try:
            conn.close()
        except Exception:
            pass


# ───────────────────────────── 配置校验 ─────────────────────────────
NUMERIC_BOUNDS = {
    "max-running": (1, 64),
    "video-max-tokens": (64, 262144),
    "penalty-last-n": (0, 4096),
    "vram-segment-mib": (64, None),
    "ple-inflight": (1, None),
    "max-payload-mib": (1, None),
    "port": (1, 65535),
    "max-context": (1, None),
    "kv-resident": (0, None),
    "spec": (0, None),
    "prompt-cache": (0, None),
    "checkpoint-pool-mib": (0, None),
    "conversation-cache-mib": (0, None),
    "conversation-cache-slots": (0, None),
    "vram-reserve-mib": (0, None),
    "ram-reserve-mib": (0, None),
    "resident-budget-gib": (0, None),
    "adapt-every": (0, None),
    "adapt-swaps": (0, None),
    "peer-adapt-swaps": (0, None),
    "model-cache-mib": (0, None),
    "trace-ring": (0, 60),
    "thinking-loop-tokens": (0, None),
    "thinking-max-codeblocks": (0, None),
    "reasoning-budget-tokens": (0, None),
    "suffix-draft": (0, None),
    "mtp-max-t": (0, None),
    "mtp-window": (0, None),
    "ple-row-cache": (0, None),
    "ple-delay-us": (0, None),
    "conversation-cache-disk-mib": (0, None),
    "conversation-cache-disk-queue-mib": (0, None),
    "conversation-cache-min-tokens": (0, None),
    "conversation-cache-min-free-mib": (0, None),
    "conversation-cache-prefault-mib": (0, None),
    "short-read": (0, None),
    "pool-workers": (0, None),
    "stall-seconds": (0, None),
    "prompt-cache-every": (0, None),
    "prompt-cache-root": (0, None),
    "expert-profile-save-every": (0, None),
    "peer-reserve-mib": (0, None),
    "min-free-vram-mib": (0, None),
    "diag-tier-ram": (0, None),
    "diag-tier-vram": (0, None),
    "diag-gpu-cut": (0, None),
    "diag-drafter-gpu": (0, None),
}

FLOAT_BOUNDS = {
    "prefill-cpu-share": (0.0, 1.0),
    "adapt-decay": (0.0, 1.0),
    "idle-unload": (0.0, None),
    "idle-sleep": (0.0, None),
    "rope-scale": (0.0, None),
    "yarn-beta-fast": (0.0, None),
    "yarn-beta-slow": (0.0, None),
    "yarn-attn-factor": (0.0, None),
    "cost-in": (0.0, None),
    "cost-out": (0.0, None),
    "cost-cache-write": (0.0, None),
    "cost-cache-hit": (0.0, None),
}


def _issue(level, path, message, fix=""):
    return {"level": level, "path": path, "message": message, "fix": fix}


def _check_value(key, val, path, issues):
    """按目录里的类型与范围检查单个值。"""
    p = catalog.BY_KEY.get(key)
    t = p["type"] if p else None
    if t is None:
        return
    if t == "switch":
        if not is_bool(val):
            issues.append(_issue("error", path, f"{key} 需要 true / false，当前是 {val!r}", "写成布尔值"))
    elif t == "int":
        if not is_int(val):
            issues.append(_issue("error", path, f"{key} 需要整数，当前是 {val!r}", "去掉引号或小数点"))
        else:
            lo, hi = NUMERIC_BOUNDS.get(key, (None, None))
            if lo is not None and val < lo:
                issues.append(_issue("error", path, f"{key} 不能小于 {lo}（当前 {val}）", f"改成 ≥ {lo}"))
            if hi is not None and val > hi:
                issues.append(_issue("error", path, f"{key} 不能大于 {hi}（当前 {val}）", f"改成 ≤ {hi}"))
    elif t == "float":
        if not is_num(val):
            issues.append(_issue("error", path, f"{key} 需要数字，当前是 {val!r}", "去掉引号"))
        else:
            lo, hi = FLOAT_BOUNDS.get(key, (None, None))
            if lo is not None and val < lo:
                issues.append(_issue("error", path, f"{key} 不能小于 {lo}（当前 {val}）"))
            if hi is not None and val > hi:
                issues.append(_issue("error", path, f"{key} 不能大于 {hi}（当前 {val}）"))
    elif t == "enum":
        vals = p.get("values")
        if vals and val not in vals:
            extra = ""
            if key == "vision":
                extra = "（也可以填 GPU 编号，如 0 或 1）"
                if is_int(val) and 0 <= val <= 15:
                    return
            if key == "kv":
                extra = "（具体取值随模型而定，写错会在启动检查时被引擎拒绝）"
                if vals and str(val) not in vals:
                    issues.append(_issue("warn", path,
                                         f"{key} 的取值 {val!r} 不在这份引擎已知的集合里（{' / '.join(vals)}）",
                                         "确认模型是否支持这个精度"))
                return
            issues.append(_issue("error", path, f"{key} 只能是 {' / '.join(vals)}，当前是 {val!r}{extra}",
                                 "从下拉里选一个"))
    elif t == "auto-int":
        if isinstance(val, bool):
            return
        if is_int(val) and val >= 0:
            return
        if isinstance(val, str) and re.fullmatch(r"auto(:\d+)?|true|false", val.strip()):
            return
        issues.append(_issue("error", path, f"{key} 需要 auto / auto:N / true / 非负整数，当前是 {val!r}",
                             "例如 auto:8192 或 16384"))
    elif t in ("text", "path", "list"):
        if isinstance(val, list):
            if not all(isinstance(x, (str, int, float)) for x in val):
                issues.append(_issue("error", path, f"{key} 的列表元素只能是字符串或数字"))
        elif not isinstance(val, (str, int, float)):
            issues.append(_issue("error", path, f"{key} 需要字符串（列表用数组表示），当前是 {type(val).__name__}"))


def _check_block(block_name, obj, path, issues, flags, allow_server, allow_model):
    """检查一个块里的键该写在哪、值是否合法。"""
    for key, val in obj.items():
        kpath = f"{path}.{key}"
        if key in ("api-key", "api-key-file"):
            issues.append(_issue("error", kpath, f"{key} 不能写进配置文件（会留在进程列表里）",
                                 "改用命令行 --api-key 或 --api-key-file"))
            continue
        if key in catalog.CMDLINE_ONLY:
            issues.append(_issue("error", kpath, f"{key} 只能走命令行", "从配置文件里删掉"))
            continue
        in_server = key in catalog.SERVER_ONLY
        in_model = key in catalog.MODEL_OPTIONS
        in_entry = key in catalog.ENTRY_OPTIONS
        if in_server and not allow_server:
            issues.append(_issue("error", kpath,
                                 f"{key} 是服务选项，只能写在 \"server\" 块，不能写在 {block_name}",
                                 "移到 server 块"))
            continue
        if (in_model or in_entry) and not allow_model:
            issues.append(_issue("error", kpath,
                                 f"{key} 是模型选项，只能写在模型条目或 \"engine\" 块，不能写在 {block_name}",
                                 "移到 models[]. 或 engine 块"))
            continue
        if not (in_server or in_model or in_entry):
            # 引擎标志：必须被这份二进制接受
            if flags is not None and key not in flags:
                issues.append(_issue("error", kpath, f"{key} 不是这份引擎认识的标志",
                                     "核对 bin\\basalt.exe --list-flags"))
                continue
            if flags is None and key not in catalog.BY_KEY:
                issues.append(_issue("warn", kpath, f"{key} 未收录在参数目录里，也无法确认二进制是否支持",
                                     "确认拼写后再用"))
        _check_value(key, val, kpath, issues)


def validate_config(cfg, base_dir, flags):
    """按 serve/config.py 的规则校验一份配置。返回 issues 列表。"""
    issues = []
    if not isinstance(cfg, dict):
        return [_issue("error", "$", "配置顶层必须是一个 JSON 对象")]
    extra = [k for k in cfg if k not in catalog.BLOCKS]
    for k in extra:
        issues.append(_issue("error", k, f"顶层不认识 \"{k}\" 这一个键", "顶层只能是 version / server / engine / models"))
    ver = cfg.get("version", 2)
    if ver != 2:
        issues.append(_issue("error", "version", f"version 必须是 2（当前 {ver!r}）", "这是 v2 格式；v1 的扁平格式已不再支持"))
    for blk in ("server", "engine"):
        if blk in cfg and not isinstance(cfg[blk], dict):
            issues.append(_issue("error", blk, f"\"{blk}\" 必须是一个对象"))
    models = cfg.get("models")
    if models is None:
        issues.append(_issue("error", "models", "缺少 \"models\" 数组（v2 格式必须至少有一个模型条目）",
                             "加上 models: [{ \"model\": \"…\", \"alias\": \"…\" }]"))
    elif not isinstance(models, list) or not models:
        issues.append(_issue("error", "models", "\"models\" 必须是非空数组"))
    else:
        seen_alias = {}
        for i, entry in enumerate(models):
            epath = f"models[{i}]"
            if not isinstance(entry, dict):
                issues.append(_issue("error", epath, "模型条目必须是对象"))
                continue
            if "model" not in entry:
                issues.append(_issue("error", epath, "模型条目缺少 \"model\"（模型文件路径）"))
            else:
                mp = entry["model"]
                if not isinstance(mp, str):
                    issues.append(_issue("error", f"{epath}.model", "model 必须是文件路径字符串"))
                else:
                    full = mp if os.path.isabs(mp) else os.path.join(base_dir, mp)
                    if not os.path.isfile(full):
                        issues.append(_issue("error", f"{epath}.model", f"找不到模型文件：{full}",
                                             "在控制台里重新选择模型文件"))
            alias = entry.get("alias")
            if alias is not None:
                if not isinstance(alias, str) or not alias.strip():
                    issues.append(_issue("error", f"{epath}.alias", "alias 必须是非空字符串"))
                elif alias in seen_alias:
                    issues.append(_issue("error", f"{epath}.alias",
                                         f"别名 \"{alias}\" 与 models[{seen_alias[alias]}] 重复",
                                         "两个条目的别名不能相同"))
                else:
                    seen_alias[alias] = i
            _check_block("模型条目", entry, epath, issues, flags, allow_server=False, allow_model=True)
            # 多卡分工必须真的有多张卡
            if "gpu-mode" in entry and "gpu" in entry:
                gpus = [g for g in str(entry["gpu"]).replace("all", "0,1").split(",") if g.strip() != ""]
                if len(gpus) < 2:
                    issues.append(_issue("error", f"{epath}.gpu-mode",
                                         "gpu-mode 需要两张及以上显卡，但 gpu 只列出了 " + str(entry["gpu"]),
                                         "补上第二张卡，或删掉 gpu-mode"))
    if isinstance(cfg.get("server"), dict):
        _check_block("server 块", cfg["server"], "server", issues, flags, allow_server=True, allow_model=False)
    if isinstance(cfg.get("engine"), dict):
        _check_block("engine 块", cfg["engine"], "engine", issues, flags, allow_server=False, allow_model=True)
    return issues


def load_config_file(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        raw = f.read()
    try:
        return raw, json.loads(raw), None
    except Exception as e:
        return raw, None, f"JSON 解析失败：{e}"


def atomic_write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")
    if os.path.exists(path):
        shutil.copy2(path, path + ".bak")
    os.replace(tmp, path)


# ───────────────────────────── 模型文件扫描 ─────────────────────────────
def scan_models(dirs):
    out = []
    seen = set()
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        try:
            for name in sorted(os.listdir(d)):
                if not name.lower().endswith(".basalt"):
                    continue
                full = os.path.join(d, name)
                if full in seen or not os.path.isfile(full):
                    continue
                seen.add(full)
                try:
                    st = os.stat(full)
                    out.append({"path": full, "name": name, "dir": d,
                                "size_gib": round(st.st_size / (1024 ** 3), 2),
                                "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))})
                except OSError:
                    continue
        except OSError:
            continue
    return out


def default_model_dirs(config_path=None):
    dirs = []
    if config_path:
        dirs.append(os.path.dirname(os.path.abspath(config_path)))
    dirs += [
        os.path.join(engine_root() or ENGINE_ROOT, "models"),
        os.path.join(os.path.dirname(engine_root() or ENGINE_ROOT), "models"),
        r"D:\AI\models",
        (engine_root() or ENGINE_ROOT),
    ]
    out, seen = [], set()
    for d in dirs:
        if d and d not in seen:
            seen.add(d)
            out.append(d)
    return out


# ───────────────────────────── 配置发现 ─────────────────────────────
def discover_configs():
    """列出候选配置文件：运行中进程用的、引擎目录里的、已知的其它目录。"""
    found = []
    seen = set()

    def add(path, origin):
        if not path:
            return
        full = os.path.abspath(path)
        if full in seen or not os.path.isfile(full):
            return
        if full.lower().endswith(".totals.json") or full.lower().endswith(".bak"):
            return  # 计数文件与备份不是配置
        seen.add(full)
        try:
            st = os.stat(full)
            mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))
        except OSError:
            mtime = ""
        found.append({"path": full, "name": os.path.basename(full), "dir": os.path.dirname(full),
                      "origin": origin, "mtime": mtime})

    for p in detect_processes():
        if p.get("config"):
            add(p["config"], "运行中")
            remember_config(p["config"])
    for path in load_memory().get("configs", []):
        add(path, "上次运行")
    for name in sorted(os.listdir(engine_root() or ENGINE_ROOT)) if os.path.isdir(engine_root() or ENGINE_ROOT) else []:
        if name.lower().endswith(".json") and "config" in name.lower():
            add(os.path.join(engine_root() or ENGINE_ROOT, name), "引擎目录")
    for d in (r"D:\AI\basalt-v0.7.2-windows-x64", os.path.dirname(engine_root() or ENGINE_ROOT)):
        try:
            for name in sorted(os.listdir(d)):
                if name.lower().endswith(".json") and "config" in name.lower():
                    add(os.path.join(d, name), "同级目录")
        except OSError:
            pass
    return found


# ───────────────────────────── 运行状态聚合 ─────────────────────────────
# ───────────────────────────── 硬件体检与优化 ─────────────────────────────
# 控制台只允许改"引擎"的东西。硬件（功耗墙、风扇、频率、ECC、MIG…）一概不改，
# 每次写配置前先按本机真实硬件体检一遍：不满足就不写文件，并把界面的改动退回去。
_HW_CACHE = {"at": 0.0, "data": None}
HARDWARE_KEYS = ("power-limit", "power_limit", "fan", "fan-speed", "clocks", "clock",
                 "pstate", "persistence", "ecc", "mig", "undervolt", "overclock", "vram-oc")


def _win_mem():
    try:
        import ctypes

        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MS()
        m.dwLength = ctypes.sizeof(MS)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return {"total_mib": m.ullTotalPhys // 1048576, "avail_mib": m.ullAvailPhys // 1048576,
                    "load_pct": m.dwMemoryLoad}
    except Exception:
        pass
    return {}


def _nvidia():
    exe = shutil.which("nvidia-smi") or r"C:\Windows\System32\nvidia-smi.exe"
    if not os.path.isfile(exe):
        return []
    try:
        out = subprocess.run(
            [exe, "--query-gpu=index,name,memory.total,memory.used,utilization.gpu,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=8, creationflags=CREATE_NO_WINDOW).stdout
    except Exception:
        return []
    gpus = []
    for line in (out or "").splitlines():
        p = [x.strip() for x in line.split(",")]
        if len(p) < 4:
            continue
        try:
            gpus.append({"index": int(p[0]), "name": p[1],
                         "total_mib": int(float(p[2])), "used_mib": int(float(p[3])),
                         "util": int(float(p[4])) if len(p) > 4 and p[4] else None,
                         "temp": int(float(p[5])) if len(p) > 5 and p[5] else None})
        except ValueError:
            continue
    return gpus


def hardware(force=False):
    """本机硬件（只读）。nvidia-smi 是唯一可信的显存来源，取不到就如实报 0 张卡。"""
    now = time.time()
    if not force and _HW_CACHE["data"] and now - _HW_CACHE["at"] < 10:
        return _HW_CACHE["data"]
    disk = []
    for root in {engine_root() or ENGINE_ROOT}:
        try:
            u = shutil.disk_usage(root)
            disk.append({"root": root, "total_gib": round(u.total / 2 ** 30, 1),
                         "free_gib": round(u.free / 2 ** 30, 1)})
        except OSError:
            pass
    data = {"cpu_count": os.cpu_count(), "cpu": platform.processor() or platform.machine(),
            "ram": _win_mem(), "gpus": _nvidia(), "disk": disk,
            "checked_at": time.strftime("%H:%M:%S")}
    data["gpu_count"] = len(data["gpus"])
    data["vram_total_mib"] = sum(g["total_mib"] for g in data["gpus"])
    _HW_CACHE.update({"at": now, "data": data})
    return data


def _issue(level, path, msg, hint=""):
    return {"level": level, "path": path, "message": msg, "hint": hint}


def hardware_gate(cfg, base_dir):
    """写配置之前的硬性体检：返回 (issues, blocked)。

    只有"本机做不到"的才算 error 并拦住写入；估算类一律 warn，不假装精确。
    """
    hw = hardware()
    issues = []
    n = hw["gpu_count"]
    total_ram = (hw.get("ram") or {}).get("total_mib") or 0
    for i, entry in enumerate((cfg or {}).get("models") or []):
        p = f"models[{i}]"
        g = entry.get("gpu")
        if g not in (None, "", "all"):
            idxs = []
            for part in str(g).split(","):
                part = part.strip()
                if part.isdigit():
                    idxs.append(int(part))
            if not n:
                issues.append(_issue("error", p + ".gpu",
                                     "本机没有检测到 GPU（nvidia-smi 没有输出），这份配置跑不起来",
                                     "装好驱动，或换一份不带 GPU 要求的配置"))
            elif idxs and max(idxs) >= n:
                issues.append(_issue("error", p + ".gpu",
                                     f"gpu 里写了 {max(idxs)} 号卡，本机只有 {n} 张（0-{n - 1}）",
                                     "改成实际存在的卡号"))
        if entry.get("gpu-mode") and n < 2:
            issues.append(_issue("error", p + ".gpu-mode",
                                 f"gpu-mode 至少要两张卡，本机只有 {n} 张", "去掉 gpu-mode"))
        rsv = entry.get("vram-reserve-mib")
        if isinstance(rsv, (int, float)) and hw["gpus"]:
            small = min(g["total_mib"] for g in hw["gpus"])
            if rsv >= small:
                issues.append(_issue("error", p + ".vram-reserve-mib",
                                     f"显存保留 {rsv} MiB 已经不小于最小一张卡的显存 {small} MiB",
                                     "调小 vram-reserve-mib"))
        rr = entry.get("ram-reserve-mib")
        if isinstance(rr, (int, float)) and total_ram and rr >= total_ram:
            issues.append(_issue("error", p + ".ram-reserve-mib",
                                 f"内存保留 {rr} MiB 超过本机总内存 {total_ram} MiB", "调小"))
        model = entry.get("model")
        if model:
            mpath = str(model) if os.path.isabs(str(model)) else os.path.join(base_dir, str(model))
            if not os.path.isfile(mpath):
                issues.append(_issue("warn", p + ".model", f"模型文件不存在：{mpath}", "确认路径"))
            else:
                need = os.path.getsize(mpath) / 2 ** 30
                for d in hw.get("disk") or []:
                    if mpath.lower().startswith(str(d["root"]).lower()[:2]) and d["free_gib"] < need:
                        issues.append(_issue("error", p + ".model",
                                             f"模型 {need:.1f} GiB，所在盘只剩 {d['free_gib']} GiB",
                                             "腾出空间或换盘"))
    srv = (cfg or {}).get("server") or {}
    for k in list((cfg or {}).keys()) + list(srv.keys()):
        if any(h in str(k).lower() for h in HARDWARE_KEYS):
            issues.append(_issue("error", str(k),
                                 "这是硬件设置，控制台只改引擎参数，不动硬件", "用显卡驱动/厂商工具去改"))
    blocked = any(i["level"] == "error" for i in issues)
    return issues, blocked


def _trim_self():
    """把控制台自己的工作集还给系统；只影响这个 Python 进程，不碰引擎。"""
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.GetCurrentProcess()
        try:
            ps = ctypes.windll.psapi
            if hasattr(ps, "EmptyWorkingSet") and ps.EmptyWorkingSet(h):
                return {"ok": True, "step": "控制台工作集已交还系统"}
        except Exception:
            pass
        k32.SetProcessWorkingSetSize(h, ctypes.c_size_t(-1), ctypes.c_size_t(-1))
        return {"ok": True, "step": "已收缩控制台工作集"}
    except Exception as e:
        return {"ok": False, "step": "收缩工作集失败", "error": str(e)}


def _vram_now():
    ok, _, payload = engine_request("/metrics", timeout=8)
    if not ok or not isinstance(payload, dict):
        return None
    for k in ("vram_used_mib", "vramUsedMiB", "gpu_vram_used_mib"):
        if isinstance(payload.get(k), (int, float)):
            return int(payload[k])
    return None


def _enable_priv(name):
    """开启一个令牌特权（失败就返回 False，绝不假装成功）。"""
    try:
        import ctypes
        from ctypes import wintypes

        class LUID(ctypes.Structure):
            _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]

        class LAA(ctypes.Structure):
            _fields_ = [("Luid", LUID), ("Attributes", wintypes.DWORD)]

        class TP(ctypes.Structure):
            _fields_ = [("PrivilegeCount", wintypes.DWORD), ("Privileges", LAA * 1)]

        adv, k32 = ctypes.windll.advapi32, ctypes.windll.kernel32
        tok = wintypes.HANDLE()
        if not adv.OpenProcessToken(k32.GetCurrentProcess(), 0x28, ctypes.byref(tok)):
            return False
        luid = LUID()
        if not adv.LookupPrivilegeValueW(None, name, ctypes.byref(luid)):
            return False
        tp = TP()
        tp.PrivilegeCount = 1
        tp.Privileges[0].Luid = luid
        tp.Privileges[0].Attributes = 0x2          # SE_PRIVILEGE_ENABLED
        ctypes.set_last_error(0)
        ok = adv.AdjustTokenPrivileges(tok, False, ctypes.byref(tp), 0, None, None)
        return bool(ok) and ctypes.get_last_error() == 0
    except Exception:
        return False


def _purge_standby():
    """清 Windows 待机内存列表（就是"优化内存"真正见效的那一步）。要 SeProfileSingleProcess 特权。"""
    try:
        import ctypes
        _enable_priv("SeProfileSingleProcessPrivilege")
        cmd = ctypes.c_int(4)                      # MemoryPurgeStandbyList
        st = ctypes.windll.ntdll.NtSetSystemInformation(80, ctypes.byref(cmd), ctypes.sizeof(cmd))
        return {"ok": st == 0, "status": int(st)}
    except Exception as e:
        return {"ok": False, "status": -1, "error": str(e)}


SKIP_TRIM = {"system", "system idle process", "registry", "memory compression", "csrss.exe",
             "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe", "smss.exe", "dwm.exe",
             "fontdrvhost.exe", "sihost.exe", "ctfmon.exe"}


def _trim_others():
    """把其它程序的工作集交还系统，但绝不碰 basalt 引擎（碰了它必然卡模型）。"""
    try:
        import ctypes
        from ctypes import wintypes

        psapi, k32 = ctypes.windll.psapi, ctypes.windll.kernel32
        _enable_priv("SeDebugPrivilege")
        arr = (wintypes.DWORD * 8192)()
        need = wintypes.DWORD()
        if not psapi.EnumProcesses(ctypes.byref(arr), ctypes.sizeof(arr), ctypes.byref(need)):
            return {"ok": False, "error": "枚举进程失败"}
        me = k32.GetCurrentProcessId()
        count = 0
        skipped_engine = 0
        total = need.value // ctypes.sizeof(wintypes.DWORD)
        for pid in arr[:total]:
            if pid in (0, 4, me):
                continue
            h = k32.OpenProcess(0x0500, False, pid)       # QUERY_INFORMATION|SET_QUOTA
            if not h:
                continue
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = wintypes.DWORD(1024)
                name = ""
                if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                    name = buf.value.rsplit("\\", 1)[-1].lower()
                if name in SKIP_TRIM or "basalt" in name:
                    skipped_engine += 1 if "basalt" in name else 0
                    continue
                if psapi.EmptyWorkingSet(h):
                    count += 1
            except Exception:
                pass
            finally:
                k32.CloseHandle(h)
        return {"ok": True, "trimmed": count, "engine_skipped": skipped_engine}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def optimize(kind="memory", auto=False):
    """内存 / 显存优化。每一步都单独记结果；做不到就如实说，不假装成功、不乱改。"""
    steps = []
    hw = hardware(force=True)
    if kind == "memory":
        before = (hw.get("ram") or {}).get("avail_mib")
        steps.append(_trim_self())
        trim = _trim_others()
        if trim.get("ok"):
            steps.append({"ok": True,
                          "step": f"已交还 {trim.get('trimmed', 0)} 个程序的工作集"
                                  f"（跳过 basalt 引擎 {trim.get('engine_skipped', 0)} 个）"})
        else:
            steps.append({"ok": False, "step": "收缩其它程序工作集失败", "error": trim.get("error")})
        purge = _purge_standby()
        if purge.get("ok"):
            steps.append({"ok": True, "step": "已清空 Windows 待机内存列表"})
        else:
            steps.append({"ok": False, "step": "清待机内存需要管理员权限（当前不是）",
                          "error": f"NTSTATUS 0x{purge.get('status', -1) & 0xFFFFFFFF:08X}", "skip": True})
        ram = (hardware(force=True).get("ram") or {})
        after = ram.get("avail_mib")
        freed = (after - before) if (before is not None and after is not None) else None
        steps.append({"ok": True, "step": f"可用内存 {after or 0} MiB / 共 {ram.get('total_mib', 0)} MiB"
                                          f"（占用 {ram.get('load_pct', 0)}%）",
                      "freed_mib": freed})
        steps.append({"ok": True, "step": "引擎的内存没有动，避免抢它的页导致解码变慢"})
    else:
        before = _vram_now()
        ok, status, payload = engine_request("/sleep", timeout=15, method="POST")
        if not ok:
            steps.append({"ok": False, "step": "引擎不支持休眠释放显存（或当前不可用）",
                          "error": f"HTTP {status}", "skip": True})
        else:
            after = _vram_now()
            freed = (before - after) if (before is not None and after is not None) else None
            steps.append({"ok": True, "step": "已让引擎休眠释放显存（模型退出显存，需要再点继续运行加载回来）",
                          "freed_mib": freed, "before_mib": before, "after_mib": after})
    bad = [s for s in steps if not s.get("ok") and not s.get("skip")]
    return {"ok": not bad, "kind": kind, "auto": bool(auto), "steps": steps,
            "at": time.strftime("%H:%M:%S"),
            "error": "；".join(s.get("error") or s.get("step") for s in bad) if bad else ""}


# ───────────────────────────── 一键调优 ─────────────────────────────
# 只调"影响占用与响应"的引擎参数，绝不碰上下文上限和 KV 精度（那两项掉的是能力）。
# 三档差别只在"给系统留多少"和"多激进地换速度"：
TUNE_PROFILES = {
    "conservative": {"label": "保守", "keep_ram_gib": 4.0, "vram_ratio": 0.12,
                     "ram_reserve": 2048, "spec": 4, "adapt_every": 4, "adapt_swaps": 8,
                     "ckpt": 384, "slots": 1,
                     "risks": ["给系统和日常软件留 4 GiB 内存、12% 显存，基本不影响你同时开浏览器/IDE",
                               "速度提升最小，只改明显不合适的项"]},
    "balanced": {"label": "均衡", "keep_ram_gib": 2.0, "vram_ratio": 0.08,
                 "ram_reserve": 1536, "spec": 6, "adapt_every": 2, "adapt_swaps": 12,
                 "ckpt": 256, "slots": 2,
                 "risks": ["给系统和后台留 2 GiB 内存、8% 显存，长时间跑大模型时其它软件可能开始吃页",
                           "并发槽位最多 2 个；两个请求同时跑会分摊解码速度"]},
    "aggressive": {"label": "激进", "keep_ram_gib": 1.0, "vram_ratio": 0.05,
                   "ram_reserve": 1024, "spec": 8, "adapt_every": 1, "adapt_swaps": 16,
                   "ckpt": 192, "slots": 3,
                   "risks": ["只给系统留 1 GiB 内存、5% 显存：长时间满载时系统可能变卡、甚至触发换页",
                             "会先清理其它程序的工作集与 Windows 待机内存（跳过引擎自身），后台软件会短暂变慢",
                             "并发槽位最多 3 个，显存吃紧时容易被引擎拒绝或降速"]},
}


def _r64(v):
    return int(round(float(v) / 64.0)) * 64


def tune(path, profile="balanced", index=0, apply=False):
    """按本机硬件 + 当前可用资源算一套参数；先给计划，确认后才写文件。

    写之前一定要过 hardware_gate：本机做不到就直接拒绝，一个字都不写。
    """
    prof = TUNE_PROFILES.get(profile)
    if not prof:
        return {"ok": False, "error": f"未知档位：{profile}"}
    if not path or not os.path.isfile(path):
        return {"ok": False, "error": f"找不到配置文件：{path}"}
    try:
        with open(path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception as e:
        return {"ok": False, "error": f"读配置失败：{e}"}
    models = cfg.get("models") or []
    if not models:
        return {"ok": False, "error": "这份配置里没有 models，没法调优"}
    index = max(0, min(int(index or 0), len(models) - 1))
    m = models[index]

    hw = hardware(force=True)
    ram = hw.get("ram") or {}
    total_ram = int(ram.get("total_mib") or 0)
    avail_ram = int(ram.get("avail_mib") or 0)
    gpus = hw.get("gpus") or []
    vram_total = int(hw.get("vram_total_mib") or 0)
    vram_free = sum(max(0, int(g["total_mib"]) - int(g["used_mib"])) for g in gpus)

    items, kept, skipped = [], [], []

    def put(key, want, unit, why):
        before = m.get(key)
        try:
            a = int(want) if unit == "int" else (round(float(want), 2) if unit == "float" else want)
        except Exception:
            a = want
        if before == a or (isinstance(before, (int, float)) and isinstance(a, (int, float))
                           and abs(float(before) - float(a)) < 1e-9):
            kept.append({"key": key, "value": before, "why": "当前值已经是这个档位的合适值"})
            return
        m[key] = a
        items.append({"key": key, "before": before, "after": a, "why": why})

    keep_gib = prof["keep_ram_gib"]
    if avail_ram:
        budget = (avail_ram / 1024.0) - keep_gib
        budget = max(1.0, min(budget, (total_ram / 1024.0) - keep_gib if total_ram else budget))
        put("resident-budget-gib", round(budget * 2) / 2, "float",
            f"现在可用 {avail_ram/1024:.1f} GiB，给系统留 {keep_gib:.0f} GiB，常驻预算取 {round(budget*2)/2:.1f} GiB")
    else:
        skipped.append({"key": "resident-budget-gib", "why": "读不到本机内存，不敢猜"})

    put("ram-reserve-mib", prof["ram_reserve"], "int",
        f"{prof['label']}档给系统留 {prof['ram_reserve']} MiB 内存保留")
    if vram_total:
        put("vram-reserve-mib", max(256, _r64(vram_total * prof["vram_ratio"])), "int",
            f"{prof['label']}档按总显存 {vram_total} MiB 的 {int(prof['vram_ratio']*100)}% 留余量")

    slots = prof["slots"]
    if slots > 1:
        need = 2560 * (slots - 1)
        if vram_free < need:
            slots = max(1, 1 + vram_free // 2560)
            skipped.append({"key": "max-running",
                            "why": f"显存只剩 {vram_free} MiB，撑不起更多槽位，压到 {slots}"})
    put("max-running", max(1, int(slots)), "int",
        f"{prof['label']}档并发槽位 {slots}（显存空闲 {vram_free} MiB）")

    spec = prof["spec"]
    if vram_free < 768:
        spec = 4
        skipped.append({"key": "spec", "why": f"显存只剩 {vram_free} MiB，投机窗口压到 4 免得挤爆"})
    cur_spec = m.get("spec")
    if isinstance(cur_spec, int) and cur_spec > spec:
        kept.append({"key": "spec", "value": cur_spec, "why": "你现在的投机窗口更大，不往下调（那是降速）"})
    else:
        put("spec", spec, "int", f"{prof['label']}档投机解码窗口 {spec} 个 token")

    put("adapt-every", prof["adapt_every"], "int",
        f"{prof['label']}档每 {prof['adapt_every']} 步适配一次专家驻留")
    put("adapt-swaps", prof["adapt_swaps"], "int",
        f"{prof['label']}档每次最多换 {prof['adapt_swaps']} 个专家")
    put("checkpoint-pool-mib", prof["ckpt"], "int",
        f"{prof['label']}档检查点池 {prof['ckpt']} MiB")

    kept.append({"key": "max-context", "value": m.get("max-context"),
                 "why": "上下文上限不动：调小等于砍能力，你的要求是不降质量"})
    kept.append({"key": "kv", "value": m.get("kv"),
                 "why": "KV 精度不动：换更低精度省显存但会掉质量"})

    gate, blocked = hardware_gate(cfg, os.path.dirname(os.path.abspath(path)))
    plan = {"ok": True, "profile": profile, "label": prof["label"], "path": os.path.abspath(path),
            "index": index, "items": items, "kept": kept, "skipped": skipped,
            "risks": prof["risks"], "gates": gate, "blocked": blocked,
            "hardware": {"ram_total_mib": total_ram, "ram_avail_mib": avail_ram,
                         "vram_total_mib": vram_total, "vram_free_mib": vram_free,
                         "gpu_count": len(gpus), "cpu_count": hw.get("cpu_count")},
            "requires_restart": True}
    if blocked:
        return {**plan, "ok": False, "applied": False,
                "error": "这套参数在你机器上做不到，已拒绝（一个字都没写）"}
    if not items:
        return {**plan, "applied": False, "error": "", "note": "当前已经是这个档位的最优值，没有要改的项"}
    if not apply:
        return {**plan, "applied": False, "note": "这是计划，确认后才会写入并需要重启引擎生效"}

    pre = None
    if profile == "aggressive":
        pre = optimize("memory", auto=True)       # 先把内存腾出来，再按腾出来的数写预算
        hw2 = hardware(force=True)
        avail2 = int((hw2.get("ram") or {}).get("avail_mib") or 0)
        if avail2:
            budget = (avail2 / 1024.0) - keep_gib
            budget = max(1.0, min(budget, (total_ram / 1024.0) - keep_gib if total_ram else budget))
            nb = round(budget * 2) / 2
            if m.get("resident-budget-gib") != nb:
                items.append({"key": "resident-budget-gib", "before": m.get("resident-budget-gib"),
                              "after": nb, "why": f"清理后可用 {avail2/1024:.1f} GiB，预算跟着提到 {nb:.1f} GiB"})
                m["resident-budget-gib"] = nb
    try:
        backup = path + ".bak"
        if os.path.exists(path):
            shutil.copy2(path, backup)
        atomic_write_json(path, cfg)
    except Exception as e:
        return {**plan, "ok": False, "applied": False, "error": f"写入失败，配置没改：{e}"}
    try:
        with open(path, "r", encoding="utf-8") as f:
            after_cfg = json.load(f)
    except Exception:
        after_cfg = cfg
    return {**plan, "ok": True, "applied": True, "pre": pre,
            "backup": path + ".bak" if os.path.exists(path + ".bak") else None,
            "verified": bool(after_cfg.get("models") and after_cfg["models"][index].get("max-running") == m.get("max-running")),
            "note": "已写入并核对；重启引擎后生效"}


_PROPS_CACHE = {"data": None, "at": 0.0}


def _POOL():
    """每次轮询临时开 4 个线程；用完即关，不占常驻线程。"""
    from concurrent.futures import ThreadPoolExecutor
    return ThreadPoolExecutor(max_workers=4)


_STATE_MEMO = {"at": 0.0, "data": None}


def state_cached(ttl=1.2):
    """同一毫秒级的重复轮询（多窗口、刷新）只算一次，省引擎请求与 GIL 抢占。"""
    now = time.time()
    m = _STATE_MEMO
    if m["data"] is not None and now - m["at"] < ttl:
        return m["data"]
    st = collect_state()
    m["data"], m["at"] = st, now
    return st


# ── 状态快照：请求永远不等引擎 ────────────────────────────────────────
# 引擎真在跑时 collect_state() 十几毫秒；但引擎没起时，本机 8080 是"丢包"而不是
# "拒绝"（实测 TCP 建连要等满 0.4 s 才超时），这一下就顶在每次刷新/轮询的最前面：
# 界面点刷新要愣 400 ms，后端线程也被占着。
# 所以改成后台线程每隔一会儿刷一张快照，HTTP 请求只读快照：
#   引擎离线   ~400 ms → ~0.2 ms
#   引擎在线   ~15 ms  → ~0.2 ms
# 离线时放宽到 4 s 探一次（反正没人应答），一旦有动作（启动/停止/保存）立刻戳醒它。
_STATE_SNAP = {"data": None, "at": 0.0, "seq": 0, "offline": False}
_STATE_BODY = {"seq": -1, "path": None, "mt": None, "live": -1, "body": b"", "etag": '""', "gz": b""}
_STATE_LOCK = threading.Lock()
_STATE_WAKE = threading.Event()
_LAST_HIT = [0.0]          # 最近一次有界面来取数的时刻：没人看就不用刷

# ── 实时：跟着引擎自己的状态流走 ─────────────────────────────────────
# 引擎有个 /api/state/stream（SSE）：状态机一变就推一帧，平时最多 1 s 一帧，
# 而且这一帧就是 /metrics 的完整内容。控制台连上它，等于：
#   · 引擎一开工 0.1 s 内就知道（原来最快 2 s 才轮到下一轮轮询，短请求整段看不见）
#   · 省掉轮询里的那次 /metrics（推来的就是同一份数据）
# 旧的二进制没有这条路由（404/405/501）就退回轮询，行为与从前一致。
_LIVE = {"data": None, "at": 0.0, "seq": 0, "ok": False, "unsupported": False, "err": ""}
_LIVE_LOCK = threading.Lock()
_LIVE_CV = threading.Condition()
_LIVE_VER = [0]            # 只有"界面上的数字"变了才 +1：界面靠它决定要不要重画
_LIVE_PAINT = [b""]
_LIVE_SIG = [None]
_LIVE_CLIENTS = threading.BoundedSemaphore(6)


def _live_sig(live):
    """一帧里真正会变的那几个数；GPU 温度这类慢慢爬的不算，免得闲着也一直重画。"""
    s = live.get("slots") or {}
    return (live.get("state"), live.get("phase"), live.get("tok_s"), live.get("generated"),
            live.get("prompt_tokens"), live.get("elapsed_s"), live.get("queued"),
            s.get("active"), s.get("total"), s.get("queue_depth"), live.get("prefill_tok_s_mean"))


def _live_paint(frame):
    """把引擎整帧压成界面要用的那点东西：整帧几十 KB，这一帧约 1 KB。"""
    live = frame.get("live") or {}
    hw = frame.get("hardware") or {}
    gs = hw.get("gpus") or []
    g0 = gs[0] if gs and isinstance(gs[0], dict) else {}
    eng = frame.get("engine") or {}
    hist = frame.get("history") or {}
    gh = hist.get("gpus") or []
    spark = {"tok": (hist.get("tok_s") or [])[-60:],
             "util": ((gh[0] if gh and isinstance(gh[0], dict) else {}).get("util") or [])[-60:]}
    return {
        "seq": _LIVE["seq"], "at": round(_LIVE["at"], 3),
        "live": live,
        "totals": frame.get("totals") or {},
        "hardware": {"ram_used": hw.get("ram_used"), "ram_total": hw.get("ram_total"),
                     "gpus": [{k: g0.get(k) for k in ("index", "mem_used", "mem_total", "util",
                                                       "temp", "power", "vram_parts")}] if g0 else []},
        "engine": {k: eng.get(k) for k in ("model", "max_context", "kv", "kv_resident", "spec",
                                           "expert_slots", "expert_cache_mib", "ram_experts_mib",
                                           "vram_elastic")},
        "spark": spark,
    }


def _live_offer(frame):
    """引擎推来一帧：记下来；数字变了就顺手给浏览器编一帧。"""
    live = frame.get("live") or {}
    sig = _live_sig(live)
    with _LIVE_LOCK:
        _LIVE.update({"data": frame, "at": time.time(), "seq": _LIVE["seq"] + 1, "ok": True})
        changed = sig != _LIVE_SIG[0]
        _LIVE_SIG[0] = sig
        if changed:
            _LIVE_PAINT[0] = jdump(_live_paint(frame))
            _LIVE_VER[0] += 1
    if changed:
        with _LIVE_CV:
            _LIVE_CV.notify_all()


def _live_gone():
    """流断了：先别当"引擎离线"，只是这一帧不再更新；界面要立刻看到的是"流断了"。"""
    with _LIVE_LOCK:
        was = _LIVE["ok"]
        _LIVE["ok"] = False
        if was:
            _LIVE_PAINT[0] = jdump({"seq": _LIVE["seq"], "at": round(time.time(), 3),
                                    "offline": 1})
            _LIVE_VER[0] += 1
    if was:
        with _LIVE_CV:
            _LIVE_CV.notify_all()


def live_recent(max_age=4.0):
    """最近这一帧还新鲜吗？不新鲜就当没有（引擎卡住 / 流断了都落在这里）。"""
    with _LIVE_LOCK:
        return _LIVE["data"] if (_LIVE["ok"] and time.time() - _LIVE["at"] <= max_age) else None


class _LineReader:
    """从裸 socket 按行读：SSE 是一条长连接，走 http.client 会被它自己关掉。

    空行是 SSE 的分帧符，不是结束：读到连接真的断开才返回 None。
    """

    def __init__(self, sock):
        self.sock, self.buf = sock, b""

    def line(self):
        while b"\n" not in self.buf:
            chunk = self.sock.recv(65536)
            if not chunk:
                if self.buf:
                    out, self.buf = self.buf, b""
                    return out.rstrip(b"\r")
                return None
            self.buf += chunk
        ln, _, self.buf = self.buf.partition(b"\n")
        return ln.rstrip(b"\r")


def live_watch():
    """常驻：连引擎的状态流，读到一帧就交给 _live_offer；断了就退一步重连。"""
    wait = 0.5
    while True:
        if _LIVE["unsupported"]:
            time.sleep(5)
            continue
        sock = None
        try:
            host, port = _engine_addr()
            sock = _fast_socket(host, port, 3.0)
            req = ["GET /api/state/stream HTTP/1.0", "Host: %s:%d" % (host, port),
                   "Accept: text/event-stream", "Cache-Control: no-cache"]
            if STATE["api_key"]:
                req.append("Authorization: Bearer " + STATE["api_key"])
            sock.sendall(("\r\n".join(req) + "\r\n\r\n").encode("ascii"))
            sock.settimeout(25)
            rd = _LineReader(sock)
            code = 0
            while True:                              # 响应头：状态行 + 若干头 + 空行
                line = rd.line()
                if line is None:
                    break
                if not line:
                    break                            # 空行：头结束
                if line.startswith(b"HTTP/"):
                    parts = line.split(b" ")
                    code = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
            if code != 200:
                if code in (400, 403, 404, 405, 501):
                    _LIVE["unsupported"] = True      # 这份二进制没有这条路由：别再试，退回轮询
                raise OSError("state stream: HTTP %d" % code)
            wait = 0.5
            _LIVE["err"] = ""
            while True:
                line = rd.line()
                if line is None:
                    break
                if line.startswith(b"data:"):
                    try:
                        frame = json.loads(line[5:].strip().decode("utf-8", "replace"))
                    except Exception:
                        continue
                    if isinstance(frame, dict) and frame.get("live"):
                        _live_offer(frame)
        except Exception as e:
            _LIVE["err"] = "%s: %s" % (type(e).__name__, e)
        finally:
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass
        _live_gone()
        time.sleep(wait)
        wait = min(5.0, wait * 2)


def start_live_watch():
    t = threading.Thread(target=live_watch, name="engine-live", daemon=True)
    t.start()
    return t


def poke_state():
    """有写操作或用户主动刷新时戳一下：下一轮立刻重取，不等定时。"""
    _STATE_WAKE.set()


def _state_with_live(st):
    """把推来的那一帧里最新的活数盖到快照上：轮询间隔期间界面也能看到当下。"""
    frame = live_recent()
    if not st or not frame:
        return st
    m = dict(st.get("metrics") or {})
    for k in ("live", "totals", "hardware", "history"):
        if frame.get(k) is not None:
            m[k] = frame[k]
    out = dict(st)
    out["metrics"] = m
    out["live_at"] = round(frame.get("at") or 0.0, 3)
    return out


def state_snapshot():
    _LAST_HIT[0] = time.time()
    with _STATE_LOCK:
        data = _STATE_SNAP["data"]
    if data is None:                      # 首帧：还没有快照，就地算一次
        poke_state()
        return state_cached()
    return _state_with_live(data)


def _state_busy(st):
    """引擎正在生成 / 有排队，就值得刷快一点；闲着就没必要。"""
    m = st.get("metrics") or {}
    live = m.get("live") or {}
    if live.get("queued") or (live.get("slots") or {}).get("active"):
        return True
    return bool((m.get("engine") or {}).get("running"))


def state_worker():
    while True:
        # 正在生成：1 s 一刷（界面上看到的就是 1 s 前的数字）；
        # 在线空闲：2 s；离线：6 s；60 s 没人来取就退到 20 s（别为没人看的数字耗 CPU）。
        idle = time.time() - _LAST_HIT[0]
        if idle > 60:
            wait = 20.0
        else:
            offline = _STATE_SNAP["offline"]
            wait = 6.0 if offline else 2.0
        if idle <= 60:
            try:
                st = collect_state()
                offline = not st.get("online")
                if not offline and _state_busy(st):
                    wait = 1.0
                with _STATE_LOCK:
                    _STATE_SNAP.update({"data": st, "at": time.time(),
                                        "seq": _STATE_SNAP["seq"] + 1, "offline": offline})
            except Exception:                 # 一轮失败不影响下一轮
                offline = True
        _STATE_WAKE.wait(wait)
        _STATE_WAKE.clear()


def start_state_worker():
    t = threading.Thread(target=state_worker, name="state-snap", daemon=True)
    t.start()
    return t


# ── 首页：读一次、压一次留一份 ────────────────────────────────────────
# 单文件前端约 320 KB，每次请求重压要 3–5 ms；打开窗口才读一次，没必要反复做。
_WEB_CACHE = {"mtime": 0.0, "raw": b"", "gz": b"", "etag": '""'}


def web_index():
    p = os.path.join(WEB_DIR, "index.html")
    try:
        mt = os.stat(p).st_mtime
    except OSError:
        return b"", b"", '""'
    c = _WEB_CACHE
    if c["mtime"] != mt or not c["raw"]:
        with open(p, "rb") as f:
            raw = f.read()
        c.update({"mtime": mt, "raw": raw, "gz": gzip.compress(raw, 9),
                  "etag": '"%s"' % hashlib.blake2b(raw, digest_size=9).hexdigest()})
    return c["raw"], c["gz"], c["etag"]


def collect_state():
    procs = detect_processes()
    server = next((p for p in procs if p["role"] == "server"), None)
    engines = [p for p in procs if p["role"] == "engine"]
    out = {
        "online": False,
        "app_version": APP_VERSION,
        "engine_url": STATE["engine_url"],
        "engine_version": _ENGINE.get("version") or engine_version(),
        "engine_root": _ENGINE.get("root") or "",
        "proc": {"server": server, "engines": engines},
        "fetched_at": time.strftime("%H:%M:%S"),
        "live_stream": {"ok": _LIVE["ok"], "err": _LIVE["err"],
                        "unsupported": _LIVE["unsupported"]},
    }
    args = {}
    for p in procs:
        if p["role"] == "server":
            for k, v in (p.get("args") or {}).items():
                if k not in ("engine-bin", "config", "port", "python"):
                    args[k] = v
    for p in engines:
        args.update(p.get("args") or {})
    out["engine_args"] = args
    out["flag_defaults"] = flag_defaults()
    ok, status, health = engine_request("/health", timeout=0.4)   # 引擎没起时不要挂住整页轮询
    if not ok:
        out["error"] = health.get("error") if isinstance(health, dict) else str(health)
        out["http_status"] = status
        return out
    out["online"] = True
    out["health"] = health
    # 四个接口互不依赖，并行取（引擎侧各自 ~15ms，串起来就是 60ms；并行后取最慢的那一个）
    # metrics 有实时流推着就不用再打接口：推来的那一帧就是它
    live_frame = live_recent()
    want = [("status", "/v1/status"), ("props", "/props"), ("slots", "/slots")]
    if live_frame is None:
        want.append(("metrics", "/metrics"))
    cached = {}
    jobs = []
    for name, path in want:
        if name == "props" and _PROPS_CACHE.get("data") and (time.time() - _PROPS_CACHE.get("at", 0) < 20):
            cached[name] = _PROPS_CACHE["data"]
        else:
            jobs.append((name, path))
    got = {}
    if jobs:
        with _POOL() as ex:
            futs = {ex.submit(engine_request, path, "GET", None, 12): name for name, path in jobs}
            for fut, name in futs.items():
                try:
                    ok2, st2, payload = fut.result()
                except Exception as e:               # pragma: no cover
                    ok2, st2, payload = False, 0, {"error": str(e)}
                got[name] = (ok2, payload, st2)
    for name, _path in want:
        if name in cached:
            out[name] = cached[name]
            continue
        ok2, payload, st2 = got.get(name, (False, {}, 0))
        out[name] = payload if ok2 else {"_error": payload, "_status": st2}
        if name == "props" and ok2:
            _PROPS_CACHE.update({"data": payload, "at": time.time()})
    if "metrics" not in out:
        out["metrics"] = live_frame
        out["live_at"] = round(_LIVE["at"], 3)

    # 跟随引擎升级：引擎自己报的版本才作数。它和缓存里的版本不一样，说明二进制换过了
    # （升级、切目录都可能），这里立刻把版本、标志表、默认值全部作废，下一轮重读，
    # 避免界面继续显示旧版本、也避免按旧标志表放行参数。
    reported = ""
    st_payload = out.get("status")
    if isinstance(st_payload, dict):
        reported = str(st_payload.get("engine") or "").strip().lstrip("vV")
    if re.fullmatch(r"\d+(\.\d+){0,3}", reported or ""):
        out["engine_version"] = reported
        if reported != (_ENGINE.get("version") or ""):
            _ENGINE["version"] = reported
            _ENGINE["at"] = 0.0                       # 逼下一轮 engine_scan 重新认目录
            _VERSION_CACHE.update({"version": reported, "bin": _ENGINE.get("bin") or "", "at": time.time()})
            _FLAGS_CACHE.update({"flags": None, "at": 0.0})
            _DEFAULTS_CACHE.update({"map": None, "at": 0})
            _PROPS_CACHE.update({"data": None, "at": 0.0})
            out["engine_rebound"] = True
    return out


def collect_logs(after=0, limit=200, stream="all"):
    q = urllib.parse.urlencode({"after": after, "limit": limit, "stream": stream})
    ok, status, payload = engine_request("/api/logs?" + q, timeout=12)
    return {"ok": ok, "status": status, "data": payload}


# ───────────────────────────── 进程启停 ─────────────────────────────
def start_engine(config_path, extra_args=None):
    """按引擎真实的启动方式拉起服务。

    这套引擎的服务是 `python -m serve.server --engine-bin <bin> --config <配置>`，
    它自己再去拉起 basalt.exe；直接跑 `basalt.exe serve --config` 拉不起 8080 端口。
    引擎目录里没有 serve/server.py 时才退回后者。输出写到 console/logs/。
    """
    bin_path = engine_bin()
    if not bin_path:
        return {"ok": False, "error": f"找不到引擎可执行文件（自动发现失败，请到「引擎与版本」里指定目录）"}
    config_path, why = resolve_config(config_path)
    if not config_path:
        return {"ok": False, "error": why,
                "candidates": [c["path"] for c in discover_configs()]}
    os.makedirs(LOG_DIR, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log_path = os.path.join(LOG_DIR, f"engine-{stamp}.log")
    py = find_python()
    use_server = py and os.path.isfile(os.path.join(engine_root() or ENGINE_ROOT, "serve", "server.py"))
    if use_server and not _PY_CACHE.get("verified"):
        tried = _PY_CACHE.get("tried") or []
        return {"ok": False,
                "error": "没有找到能运行引擎服务的 Python（serve.server 需要 jinja2 等依赖，见引擎目录 requirements.txt）",
                "tried": tried,
                "hint": "把一个能 `import serve.server` 的 python.exe 路径写进 console/python.path 即可"}
    if use_server:
        cmd = [py, "-m", "serve.server", "--engine-bin", bin_path, "--config", config_path]
    else:
        cmd = [bin_path, "serve", "--config", config_path]
    if extra_args:
        cmd += [str(a) for a in extra_args]
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    # 每次拉起模型前先做一遍内存体检 + 自检优化（可在「硬件」页关掉）。
    # 内存不够就当场拦下来，省得引擎加载到一半自己退出、界面还显示"已启动"。
    pre = {"applied": [], "blocked": False}
    try:
        mem = load_memory()
        if mem.get("auto_optimize", True):
            opt = optimize("memory", auto=True)
            pre["applied"] = opt.get("steps") or []
        need_gib = 0
        for a in (extra_args or []):
            m = re.match(r"--resident-budget-gib[=\s]+(\d+)", str(a))
            if m:
                need_gib = int(m.group(1))
        ram = hardware(force=True).get("ram") or {}
        avail_gib = (ram.get("avail_mib") or 0) / 1024.0
        if need_gib and avail_gib and avail_gib < need_gib:
            pre["blocked"] = True
            return {"ok": False, "blocked": True, "pre": pre,
                    "error": f"内存不够：要 {need_gib} GiB 常驻，现在只剩 {avail_gib:.1f} GiB",
                    "hint": "关掉占内存的程序，或把 --resident-budget-gib 调小；没启动任何进程，配置也没动"}
    except Exception as e:
        pre["error"] = str(e)
    try:
        lf = open(log_path, "w", encoding="utf-8")
        proc = subprocess.Popen(cmd, cwd=engine_root() or ENGINE_ROOT, stdout=lf, stderr=subprocess.STDOUT,
                                env=env,
                                creationflags=CREATE_NEW_PROCESS_GROUP | NO_WIN)
    except Exception as e:
        return {"ok": False, "error": f"启动失败：{e}", "cmd": " ".join(cmd)}
    remember_config(config_path)
    remember_args(extra_args)
    # 早期失败检测：进程要是几秒内就退了，把真实报错带回去，别让界面只看到一个"已发出指令"
    deadline = time.time() + 6
    while time.time() < deadline:
        if proc.poll() is not None:
            tail = read_launch_log(log_path, 8000).strip().splitlines()[-6:]
            return {"ok": False,
                    "error": "引擎启动后立即退出：" + (" / ".join(tail) if tail else "（无输出）"),
                    "pid": proc.pid, "exit_code": proc.returncode, "log": log_path,
                    "cmd": " ".join(cmd)}
        time.sleep(0.5)
    return {"ok": True, "pid": proc.pid, "log": log_path, "cmd": " ".join(cmd), "pre": pre,
            "note": "已发出启动指令；模型加载要几十秒到几分钟，进度看启动输出"}


def read_launch_log(path, max_bytes=60000):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            return f.read()
    except Exception as e:
        return f"（读不到启动日志：{e}）"


def stop_engine(pid=None):
    """停止服务进程及其子进程（先温和后强制）。只杀 basalt 服务相关进程。"""
    procs = detect_processes(force=True)
    targets = []
    for p in procs:
        if pid is not None and int(p["pid"]) != int(pid):
            continue
        targets.append(p)
    if not targets:
        return {"ok": False, "error": "没有找到正在运行的 basalt 服务进程"}
    server_pids = [p["pid"] for p in targets if p["role"] == "server"] or [p["pid"] for p in targets]
    results = []
    for spid in server_pids:
        try:
            subprocess.run(["taskkill", "/PID", str(spid), "/T"], capture_output=True,
                           text=True, timeout=15, **NOWIN_KW)
        except Exception as e:
            results.append({"pid": spid, "error": str(e)})
            continue
        time.sleep(2.5)
        still = [p for p in detect_processes(force=True) if p["pid"] == spid]
        forced = False
        if still:
            try:
                subprocess.run(["taskkill", "/PID", str(spid), "/T", "/F"], capture_output=True,
                               text=True, timeout=15, **NOWIN_KW)
                forced = True
            except Exception as e:
                results.append({"pid": spid, "error": str(e)})
                continue
        results.append({"pid": spid, "forced": forced})
    _PROC_CACHE["data"] = None
    return {"ok": True, "stopped": results}


# ───────────────────────────── HTTP 处理 ─────────────────────────────
class Handler(BaseHTTPRequestHandler):
    server_version = "BasaltConsole/1.0"

    def handle_error(self, request, client_address):
        """客户端提前断开（刷新页面、关窗口）不该在日志里刷一屏栈。"""
        import sys as _sys
        et = _sys.exc_info()[0]
        if et and issubclass(et, (ConnectionError, TimeoutError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)

    def log_message(self, fmt, *args):  # 静音
        pass

    # —— 响应助手 ——
    def _send(self, code, payload, ctype="application/json; charset=utf-8", etag=None, gz_bytes=None,
              cache="no-store"):
        body = payload if isinstance(payload, (bytes, bytearray)) else jdump(payload)
        gz = False
        # 首页那份已经压好了（web_index 的缓存），别再压第二遍
        if gz_bytes and "gzip" in (self.headers.get("Accept-Encoding") or ""):
            body, gz = gz_bytes, True
        # 轮询一次几十 KB 的 JSON，压缩后只占一成；HTML 也一起压
        elif len(body) > 1024 and "gzip" in (self.headers.get("Accept-Encoding") or ""):
            try:
                body = gzip.compress(body, 6)
                gz = True
            except Exception:
                gz = False
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if etag:
            self.send_header("ETag", etag)
        if gz:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Cache-Control", cache)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _same_origin(self):
        origin = self.headers.get("Origin")
        if not origin:
            return True
        host = self.headers.get("Host", "")
        return origin.rstrip("/").endswith(host)

    def _read_json(self):
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            self._send(415, {"ok": False, "error": "写操作需要 Content-Type: application/json"})
            return None
        n = int(self.headers.get("Content-Length") or 0)
        if n > 8 * 1024 * 1024:
            self._send(413, {"ok": False, "error": "请求体超过 8 MiB"})
            return None
        raw = self.rfile.read(n) if n else b"{}"
        try:
            return json.loads(raw.decode("utf-8", "replace"))
        except Exception as e:
            self._send(400, {"ok": False, "error": f"请求体不是合法 JSON：{e}"})
            return None

    # —— 路由 ——
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        path = u.path
        qs = urllib.parse.parse_qs(u.query)
        if path.startswith("/api/"):
            _LAST_HIT[0] = time.time()
        try:
            if path in ("/", "/index.html"):
                raw, gz, et = web_index()
                # 首页允许浏览器留副本、每次带 ETag 来问：没改就 304，省掉 106 KB 的重传
                if (self.headers.get("If-None-Match") or "").strip() == et:
                    return self._send(304, b"", etag=et, cache="no-cache")
                return self._send(200, raw, "text/html; charset=utf-8", etag=et, gz_bytes=gz, cache="no-cache")
            if path == "/api/bootstrap":
                return self._send(200, self.api_bootstrap())
            if path == "/api/state":
                # 只读快照，不等引擎；内容没变就回 304，前端连解析都省了。
                # 快照是按 seq 编好的：同一个 seq 的序列化 / 哈希 / 压缩各只做一次。
                cfgp = (qs.get("path") or [""])[0]
                mt = None
                if cfgp:
                    try:
                        mt = os.stat(cfgp).st_mtime
                    except OSError:
                        pass
                seq = _STATE_SNAP["seq"]
                lv = _LIVE_VER[0]
                c = _STATE_BODY
                if c["seq"] != seq or c["live"] != lv or c["path"] != cfgp or c["mt"] != mt or not c["body"]:
                    st = dict(state_snapshot())
                    if cfgp and mt is not None:
                        st["config_mtime"] = mt
                    body = jdump(st)
                    c.update({"seq": seq, "live": lv, "path": cfgp, "mt": mt, "body": body,
                              "etag": '"%s"' % hashlib.blake2b(body, digest_size=9).hexdigest(),
                              "gz": gzip.compress(body, 6)})
                et = c["etag"]
                if (self.headers.get("If-None-Match") or "").strip() == et:
                    return self._send(304, b"", etag=et)
                return self._send(200, c["body"], etag=et, gz_bytes=c["gz"])
            if path == "/api/logs":
                after = qs_int(qs, "after", 0, lo=0)
                limit = qs_int(qs, "limit", 200, lo=1, hi=500)
                stream = (qs.get("stream") or ["all"])[0]
                return self._send(200, collect_logs(after, limit, stream))
            if path == "/api/config":
                return self._send(200, self.api_config_read((qs.get("path") or [""])[0]))
            if path == "/api/mtime":
                return self._send(200, self.api_mtime((qs.get("path") or [""])[0]))
            if path == "/api/configs":
                mem = load_memory()
                return self._send(200, {"ok": True, "configs": discover_configs(),
                                        "last": mem.get("last"),
                                        "last_args": mem.get("last_args") or []})
            if path == "/api/models":
                dirs = qs.get("dir") or []
                if dirs:
                    dirs = dirs[0].split("|")
                else:
                    dirs = default_model_dirs((qs.get("config") or [""])[0] or None)
                return self._send(200, {"ok": True, "dirs": dirs, "models": scan_models(dirs)})
            if path == "/api/flags":
                return self._send(200, {"ok": True, "flags": engine_flags(force=True)})
            if path == "/api/engine":
                # 重新自动探测一遍（?root= 指定目录时直接用那个目录）
                want = (qs.get("root") or [""])[0]
                if want:
                    return self._send(200, pick_engine(want))
                return self._send(200, {"ok": True, "engine": engine_scan(force=True)})
            if path == "/api/launchlog":
                return self._send(200, {"ok": True, "text": read_launch_log((qs.get("path") or [""])[0])})
            if path == "/api/snapshot":
                return self._send(200, self.api_snapshot())
            if path == "/api/update/check":
                force = (qs.get("force") or ["0"])[0] in ("1", "true", "yes")
                return self._send(200, updater.check(APP_VERSION, force=force))
            if path == "/api/engine/update/check":
                force = (qs.get("force") or ["0"])[0] in ("1", "true", "yes")
                return self._send(200, engine_update.check(engine_version() or "", force=force))
            if path == "/api/engine/update/progress":
                return self._send(200, {"ok": True, "progress": engine_update.progress(),
                                        "current": engine_version() or "",
                                        "root": engine_root() or ENGINE_ROOT})
            if path == "/api/hardware":
                cfgp = (qs.get("config") or [""])[0]
                gates, blocked = [], False
                if cfgp and os.path.isfile(cfgp):
                    _raw, _cfg, _err = load_config_file(cfgp)
                    if not _err and _cfg:
                        gates, blocked = hardware_gate(_cfg, os.path.dirname(os.path.abspath(cfgp)))
                return self._send(200, {"ok": True, "hardware": hardware(force=True),
                                        "gates": gates, "blocked": blocked,
                                        "auto_optimize": load_memory().get("auto_optimize", True)})
            if path == "/api/update/progress":
                return self._send(200, {"ok": True, "progress": updater.progress(),
                                        "current": APP_VERSION,
                                        "assets_dir": updater.UPDATE_DIR})
            if path == "/api/live":
                return self.stream_live()
            self._send(404, {"ok": False, "error": "no route"})
        except Exception as e:
            self._send(500, {"ok": False, "error": f"{type(e).__name__}: {e}"})

    def stream_live(self):
        """把引擎推来的那点活数转给界面：一条长连，变了就发，闲着只发心跳。

        比让界面每 200 ms 来问一趟省得多：没人变就一个字都不写。
        """
        if not _LIVE_CLIENTS.acquire(blocking=False):
            return self._send(503, {"ok": False, "error": "实时连接太多（最多 6 条）"})
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            ver = -1
            beat = 0.0
            while True:
                with _LIVE_CV:
                    if _LIVE_VER[0] == ver:
                        _LIVE_CV.wait(8)
                    changed = _LIVE_VER[0] != ver
                    frame, ver = _LIVE_PAINT[0], _LIVE_VER[0]
                if changed and frame:
                    self.wfile.write(b"data: " + frame + b"\n\n")
                    beat = time.time()
                elif time.time() - beat >= 8:
                    self.wfile.write(b": beat\n\n")
                    beat = time.time()
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError, ValueError):
            pass
        finally:
            _LIVE_CLIENTS.release()

    def do_POST(self):
        if not self._same_origin():
            return self._send(403, {"ok": False, "error": "拒绝跨站请求"})
        u = urllib.parse.urlparse(self.path)
        path = u.path
        body = self._read_json()
        if body is None:
            return
        if path.startswith(("/api/engine/", "/api/config/")) or path in ("/api/settings", "/api/optimize", "/api/tune"):
            poke_state()              # 改了就立刻重取快照，别等下一轮定时
        try:
            if path == "/api/quit":
                # 外壳升级后要换掉旧后端：旧的那份自己退出，新的再占端口。
                # 只监听 127.0.0.1、只认同源 POST，别的站点点不到这里。
                self._send(200, {"ok": True, "app_version": APP_VERSION})
                threading.Timer(0.25, lambda: os._exit(0)).start()
                return
            if path == "/api/config/validate":
                cfg = body.get("config")
                base = body.get("base_dir") or ENGINE_ROOT
                issues = validate_config(cfg, base, engine_flags())
                return self._send(200, {"ok": True, "issues": issues,
                                        "errors": sum(1 for i in issues if i["level"] == "error"),
                                        "warnings": sum(1 for i in issues if i["level"] == "warn")})
            if path == "/api/config/save":
                return self._send(200, self.api_config_save(body))
            if path == "/api/engine/control":
                return self._send(200, self.api_engine_control(body))
            if path == "/api/engine/pick":
                return self._send(200, pick_engine((body or {}).get("root")))
            if path == "/api/optimize":
                kind = (body or {}).get("kind") or "memory"
                if kind not in ("memory", "vram"):
                    return self._send(200, {"ok": False, "error": "只支持 memory / vram"})
                return self._send(200, optimize(kind, auto=False))
            if path == "/api/tune":
                b = body or {}
                return self._send(200, tune(b.get("path") or (load_memory() or {}).get("last"),
                                             b.get("profile") or "balanced",
                                             b.get("index") or 0,
                                             bool(b.get("apply"))))
            if path == "/api/settings":
                mem = load_memory()
                b = body or {}
                changed = {}
                for k in ("auto_optimize", "auto_check", "engine_auto_update"):
                    if k in b:
                        mem[k] = bool(b[k]); changed[k] = mem[k]
                if "update_prefer" in b:
                    v = str(b["update_prefer"] or "auto")
                    if v in ("auto", "direct", "mirror"):
                        mem["update_prefer"] = v; changed["update_prefer"] = v
                if changed:
                    save_memory(mem)
                return self._send(200, {"ok": True, **{
                    "auto_optimize": mem.get("auto_optimize", True),
                    "auto_check": mem.get("auto_check", True),
                    "engine_auto_update": mem.get("engine_auto_update", False),
                    "update_prefer": mem.get("update_prefer", "auto"),
                }})
            if path == "/api/update/download":
                asset = (body or {}).get("asset") or {}
                return self._send(200, updater.start_download(asset))
            if path == "/api/update/apply":
                p = (body or {}).get("path") or updater.progress().get("path")
                exe = os.path.join(HERE, "BasaltConsole.exe")
                return self._send(200, updater.apply(p, os.getpid(), exe))
            if path == "/api/engine/update/download":
                b = body or {}
                return self._send(200, engine_update.start_download(b.get("asset"),
                                                                    b.get("prefer") or "auto"))
            if path == "/api/engine/update/apply":
                b = body or {}
                zp = b.get("path") or engine_update.progress().get("path")
                root = engine_root() or ENGINE_ROOT
                procs = detect_processes()
                srv = next((x for x in procs if x["role"] == "server"), None)
                stopped = None
                if srv:
                    stopped = stop_engine(srv.get("pid"))
                    time.sleep(2.5)
                res = engine_update.install(zp, root)
                restart = None
                if res.get("ok"):
                    mem = load_memory()
                    cfg = b.get("config") or mem.get("last")
                    args = b.get("args")
                    if args is None:
                        args = mem.get("last_args") or []
                    restart = start_engine(cfg, args) if cfg else {
                        "ok": False, "error": "控制台没有记住配置路径，请在「重启引擎」里手动启动"}
                return self._send(200, {**res, "stopped": stopped, "restart": restart})
            if path == "/api/engine/start":
                return self._send(200, start_engine(body.get("config") or body.get("path"), body.get("args")))
            if path == "/api/engine/stop":
                return self._send(200, stop_engine(body.get("pid")))
            if path == "/api/engine/restart":
                st = stop_engine(body.get("pid"))
                already_down = (not st.get("ok")) and "没有找到" in (st.get("error") or "")
                if not st.get("ok") and not already_down:
                    return self._send(200, st)
                if st.get("ok"):
                    time.sleep(1.5)
                started = start_engine(body.get("config") or body.get("path"), body.get("args"))
                return self._send(200, {"ok": bool(started.get("ok")), "stopped": st if st.get("ok") else None,
                                        "already_down": already_down, "started": started,
                                        "error": started.get("error")})
            self._send(404, {"ok": False, "error": "no route"})
        except Exception as e:
            self._send(500, {"ok": False, "error": f"{type(e).__name__}: {e}"})

    # —— 具体接口 ——
    def api_bootstrap(self):
        scan = engine_scan()
        flags = engine_flags()
        catalog_keys = set(catalog.BY_KEY)
        non_serve = {k for k, _ in catalog.NON_SERVE_FLAGS}
        uncatalogued = [f for f in (flags or []) if f not in catalog_keys and f not in non_serve] if flags else []
        return {
            "ok": True,
            "app_version": APP_VERSION,
            "engine_root": scan.get("root") or "",
            "binary": scan.get("bin") or "",
            "binary_exists": os.path.isfile(scan.get("bin") or ""),
            "engine_version": scan.get("version") or engine_version(),
            "engine_source": scan.get("source") or "没找到",
            "engine_candidates": scan.get("found") or [],
            "engine_url": STATE["engine_url"],
            "api_key": STATE.get("api_key") or "",
            "groups": [{"id": g[0], "name": g[1], "desc": g[2]} for g in catalog.GROUPS],
            "params": live.enrich(catalog.PARAMS, flags),
            "non_serve_flags": [{"key": k, "desc": d} for k, d in catalog.NON_SERVE_FLAGS],
            "env_vars": [{"name": k, "desc": d} for k, d in catalog.ENV_VARS],
            "binary_flags": flags,
            "uncatalogued_flags": uncatalogued,
            "blocks": list(catalog.BLOCKS),
            "configs": discover_configs(),
            "procs": detect_processes(),
            "model_dirs": default_model_dirs(),
            "launch_args": mem_launch_args(),
            "settings": {
                "auto_optimize": load_memory().get("auto_optimize", True),
                "auto_check": load_memory().get("auto_check", True),
                "engine_auto_update": load_memory().get("engine_auto_update", False),
                "update_prefer": load_memory().get("update_prefer", "auto"),
            },
        }

    def api_config_read(self, path):
        if not path or not os.path.isfile(path):
            return {"ok": False, "error": f"找不到配置文件：{path}"}
        raw, cfg, err = load_config_file(path)
        if err:
            return {"ok": False, "path": path, "error": err, "raw": raw}
        base = os.path.dirname(os.path.abspath(path))
        issues = validate_config(cfg, base, engine_flags())
        return {"ok": True, "path": os.path.abspath(path), "base_dir": base, "config": cfg,
                "mtime": os.path.getmtime(path), "size": os.path.getsize(path),
                "issues": issues,
                "errors": sum(1 for i in issues if i["level"] == "error"),
                "warnings": sum(1 for i in issues if i["level"] == "warn")}

    def api_mtime(self, path):
        """只回文件时间戳与大小：界面用它发现"配置被别处改过"，不做任何解析。"""
        if not path or not os.path.isfile(path):
            return {"ok": False, "error": f"找不到文件：{path}"}
        st = os.stat(path)
        return {"ok": True, "path": os.path.abspath(path), "mtime": st.st_mtime, "size": st.st_size}

    def api_config_save(self, body):
        path = body.get("path")
        cfg = body.get("config")
        if not path:
            return {"ok": False, "error": "缺少目标路径"}
        if not str(path).lower().endswith(".json"):
            return {"ok": False, "error": "只允许保存 .json 配置文件"}
        base = os.path.dirname(os.path.abspath(path))
        if not os.path.isdir(base):
            return {"ok": False, "error": f"目标目录不存在：{base}"}
        issues = validate_config(cfg, base, engine_flags())
        # 硬件体检：不满足就不写文件（前端会据此把改动退回去），只改引擎、不改硬件
        gate, blocked = hardware_gate(cfg, base)
        issues = issues + gate
        errors = [i for i in issues if i["level"] == "error"]
        if errors:
            return {"ok": False, "path": path, "issues": issues, "errors": len(errors),
                    "hardware": any(i.get("path") in ("gpu",) or "gpu" in str(i.get("path"))
                                    or "vram" in str(i.get("path")) or "ram" in str(i.get("path"))
                                    for i in gate),
                    "error": f"有 {len(errors)} 处错误，未写入文件"
                             + ("（其中含硬性硬件校验）" if blocked else "")}
        if os.path.exists(path) and not body.get("overwrite"):
            return {"ok": False, "path": path, "issues": issues,
                    "error": "目标文件已存在；确认覆盖请再提交一次（会自动留 .bak 备份）",
                    "need_overwrite": True}
        try:
            atomic_write_json(path, cfg)
        except Exception as e:
            return {"ok": False, "path": path, "issues": issues, "error": f"写入失败：{e}"}
        return {"ok": True, "path": os.path.abspath(path), "issues": issues,
                "warnings": sum(1 for i in issues if i["level"] == "warn"),
                "backup": path + ".bak" if os.path.exists(path + ".bak") else None,
                "note": "已写入文件；除 vram-reserve-mib（需 vram-elastic）与四个 cost-* 之外，其余参数要重启引擎才生效"}

    def api_engine_control(self, body):
        action = body.get("action")
        payload = body.get("payload") or {}
        routes = {
            "vram": ("POST", "/v1/vram"),
            "pricing": ("POST", "/api/pricing"),
            "load": ("POST", "/v1/load"),
            "unload": ("POST", "/v1/unload"),
            "sleep": ("POST", "/sleep"),
            "wake": ("POST", "/wake"),
            "trace": ("POST", "/v1/trace"),
            "totals-reset": ("POST", "/api/totals-reset"),
            "monitor-clear": ("POST", "/api/monitor/clear"),
            "answer-now": ("POST", "/v1/answer_now"),
        }
        if action not in routes:
            return {"ok": False, "error": f"未知控制动作：{action}"}
        method, path = routes[action]
        ok, status, resp = engine_request(path, method=method, body=payload, timeout=30)
        msg = ""
        if not ok and status == 0:
            msg = "引擎没有响应（可能没在运行）"
        elif not ok:
            detail = resp.get("error") if isinstance(resp, dict) else None
            detail = detail or (resp.get("message") if isinstance(resp, dict) else None) or json.dumps(resp, ensure_ascii=False)[:300]
            msg = f"引擎拒绝（HTTP {status}）：{detail}"
        else:
            msg = "已生效"
            if isinstance(resp, dict) and resp.get("pending"):
                msg = "已受理，正在执行（返回 202）"
        return {"ok": ok, "status": status, "response": resp, "message": msg,
                "action": action, "path": path}

    def api_snapshot(self):
        """导出一次完整快照，供离线预览用。"""
        return {"ok": True, "bootstrap": self.api_bootstrap(), "state": collect_state(),
                "logs": collect_logs(0, 200)}


def main():
    ap = argparse.ArgumentParser(description="Basalt 控制台")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--engine-url", default=os.environ.get("BASALT_URL", DEFAULT_ENGINE_URL))
    ap.add_argument("--api-key", default=os.environ.get("BASALT_API_KEY", ""))
    args = ap.parse_args()
    STATE["engine_url"] = args.engine_url
    STATE["api_key"] = args.api_key
    STATE["console_port"] = args.port
    os.makedirs(LOG_DIR, exist_ok=True)
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    start_state_worker()          # 后台刷快照，请求路径上不再有 0.4 s 的探活
    start_live_watch()            # 跟着引擎的状态流走：它一变这边就知道
    print(f"Basalt 控制台：http://{args.host}:{args.port}/")
    print(f"引擎地址：{STATE['engine_url']}")
    print(f"引擎目录：{ENGINE_ROOT}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

