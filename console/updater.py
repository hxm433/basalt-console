# -*- coding: utf-8 -*-
"""控制台自更新：对比 GitHub Release → 下载（直连 / 国内镜像）→ 静默安装并重启。

下载那套「直连→镜像→校验」的活交给 netdl.Download（与引擎更新共用一份），
这里只负责找 release、挑安装包、写安装脚本。
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error

import netdl

REPO = "hxm433/basalt-console"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
UA = netdl.UA
MIRRORS = netdl.MIRRORS

_HERE = os.path.dirname(os.path.abspath(__file__))
UPDATE_DIR = os.path.join(_HERE, "update")
_CACHE = {"at": 0.0, "data": None}

ver = netdl.ver
_get = netdl.get_bytes


def _is_exe(path):
    """安装包必须是 Windows 程序：MZ 头。"""
    try:
        with open(path, "rb") as f:
            return "" if f.read(2) == b"MZ" else "下来的不是 Windows 程序（可能被镜像拦了）"
    except OSError as e:
        return f"读不了文件（{type(e).__name__}）"


_DL = netdl.Download(UPDATE_DIR, _is_exe, min_bytes=100 * 1024)


def check(current, force=False):
    """返回最新版本信息；网络不通时 ok=False 并带上原因，不抛异常。"""
    now = time.time()
    if not force and _CACHE["data"] and now - _CACHE["at"] < 600:
        data = dict(_CACHE["data"])
        data["newer"] = ver(data.get("latest")) > ver(current)
        data["cached"] = True
        return data
    out = {"ok": False, "current": current, "latest": "", "tag": "", "newer": False,
           "notes": "", "published": "", "assets": [], "mirrors": MIRRORS,
           "page": f"https://github.com/{REPO}/releases", "error": ""}
    try:
        rel = json.loads(_get(API_LATEST, timeout=12).decode("utf-8", "replace"))
        out.update({"tag": rel.get("tag_name") or "",
                    "notes": (rel.get("body") or "")[:4000],
                    "published": rel.get("published_at") or "",
                    "page": rel.get("html_url") or out["page"]})
        out["latest"] = (out["tag"] or "").lstrip("vV")
        for a in rel.get("assets") or []:
            out["assets"].append({
                "name": a.get("name") or "",
                "size": a.get("size") or 0,
                "url": a.get("browser_download_url") or "",
                "sha256": (a.get("digest") or "").replace("sha256:", ""),
            })
        out["ok"] = True
    except urllib.error.HTTPError as e:
        if e.code == 404:
            out.update({"ok": True, "error": "仓库还没有发布任何 Release"})
        else:
            out["error"] = f"GitHub 返回 HTTP {e.code}"
    except Exception as e:
        out["error"] = f"连不上 GitHub（{type(e).__name__}）"
    out["newer"] = ver(out.get("latest")) > ver(current)
    out["checked_at"] = time.strftime("%H:%M:%S")
    if out["ok"]:
        _CACHE.update({"at": now, "data": dict(out)})
    return out


def pick_asset(info):
    """挑出安装包：优先 Setup-*.exe，其次任意 .exe。"""
    cands = [a for a in ((info or {}).get("assets") or []) if (a.get("name") or "").lower().endswith(".exe")]
    cands.sort(key=lambda a: 0 if (a.get("name") or "").lower().startswith("basaltconsole-setup") else 1)
    return cands[0] if cands else None


def progress():
    return _DL.progress()


def start_download(asset):
    """后台下载；asset 可带 prefer=auto|direct|mirror。"""
    return _DL.start(asset, fallback="BasaltConsole-Setup.exe")


def _bat_quote(p):
    return '"' + str(p).replace('"', "") + '"'


def apply(setup_path, backend_pid, exe_hint=""):
    """静默安装并重启外壳。安装目录沿用安装包的约定（%LOCALAPPDATA%\\BasaltConsole）。"""
    if not setup_path or not os.path.isfile(setup_path):
        return {"ok": False, "error": f"找不到安装包：{setup_path or '（空）'}"}
    with open(setup_path, "rb") as f:
        if f.read(2) != b"MZ":
            return {"ok": False, "error": "这个文件不是 Windows 安装包，不敢执行"}
    local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    exe = os.path.join(local, "BasaltConsole", "BasaltConsole.exe")
    if exe_hint and os.path.isfile(exe_hint):
        exe = exe_hint
    log = os.path.join(UPDATE_DIR, "apply.log")
    bat = os.path.join(UPDATE_DIR, "apply.bat")
    os.makedirs(UPDATE_DIR, exist_ok=True)
    lines = [
        "@echo off",
        "chcp 65001 >nul",
        "timeout /t 2 /nobreak >nul",
        "taskkill /f /im BasaltConsole.exe >nul 2>&1",
        "timeout /t 1 /nobreak >nul",
        f"taskkill /f /pid {int(backend_pid)} >nul 2>&1",
        "timeout /t 1 /nobreak >nul",
        f"{_bat_quote(setup_path)} /S /NOLAUNCH >> {_bat_quote(log)} 2>&1",
        "timeout /t 1 /nobreak >nul",
        f"if exist {_bat_quote(exe)} start \"\" {_bat_quote(exe)}",
    ]
    with open(bat, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\r\n".join(lines) + "\r\n")
    flags = 0
    for name in ("DETACHED_PROCESS", "CREATE_NEW_PROCESS_GROUP", "CREATE_NO_WINDOW"):
        flags |= getattr(subprocess, name, 0)
    subprocess.Popen(["cmd", "/c", bat], close_fds=True, creationflags=flags)
    return {"ok": True, "restart_in": 2, "exe": exe, "log": log,
            "hint": "2 秒后自动关闭并安装，装完会自己重新打开控制台"}
