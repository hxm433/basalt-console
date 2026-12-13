# -*- coding: utf-8 -*-
"""基座引擎（jesdga95/basalt）更新：查 Release → 下载 windows-x64.zip → 原地替换引擎目录。

只替换引擎自己的 bin/ serve/ tools/ data/ docs/，绝不碰：
  · 根目录的 basalt_config*.json（你的参数与模型配置）
  · console/ 目录（这个控制台自己）
  · memory.json（控制台记的启动参数）
所以升级完重启引擎，还是你原来那份配置、原来那套附加参数。

下载与镜像回退复用 netdl.Download（和自更新同一份实现）。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import urllib.error
import zipfile

import netdl

REPO = "jesdga95/basalt"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases"
UA = "BasaltConsole-EngineUpdater"
MIRRORS = netdl.MIRRORS

_HERE = os.path.dirname(os.path.abspath(__file__))
UPDATE_DIR = os.path.join(_HERE, "update", "engine")
_CACHE = {"at": 0.0, "data": None}

ver = netdl.ver


def check(current="", force=False):
    """最新版本 + 适配本机的资产；网络不通时 ok=False，不抛异常。"""
    now = time.time()
    if not force and _CACHE["data"] and now - _CACHE["at"] < 900:
        d = dict(_CACHE["data"])
        d["newer"] = ver(d.get("latest")) > ver(current)
        d["cached"] = True
        return d
    out = {"ok": False, "repo": REPO, "page": PAGE, "current": current, "latest": "",
           "tag": "", "newer": False, "notes": "", "published": "", "assets": [],
           "mirrors": MIRRORS, "error": ""}
    try:
        rel = json.loads(netdl.get_bytes(API_LATEST, timeout=15, ua=UA).decode("utf-8", "replace"))
        out["tag"] = rel.get("tag_name") or ""
        out["latest"] = str(out["tag"]).lstrip("vV")
        out["notes"] = (rel.get("body") or "")[:4000]
        out["published"] = rel.get("published_at") or ""
        for a in rel.get("assets") or []:
            n = a.get("name") or ""
            if n.lower().endswith("-windows-x64.zip"):
                out["assets"].append({"name": n, "url": a.get("browser_download_url"),
                                      "size": a.get("size") or 0})
        out["ok"] = True
    except urllib.error.HTTPError as e:
        out["error"] = "仓库还没有发布 Release" if e.code == 404 else f"GitHub 返回 HTTP {e.code}"
    except Exception as e:
        out["error"] = f"连不上 GitHub（{type(e).__name__}）"
    out["newer"] = ver(out.get("latest")) > ver(current)
    out["checked_at"] = time.strftime("%H:%M:%S")
    if out["ok"]:
        _CACHE.update({"at": now, "data": dict(out)})
    return out


def _is_zip(path):
    return "" if zipfile.is_zipfile(path) else "下来的不是 zip（可能被镜像拦了）"


_DL = netdl.Download(UPDATE_DIR, _is_zip, min_bytes=1024 * 1024, ua=UA)


def progress():
    return _DL.progress()


def start_download(asset, prefer="auto"):
    """后台下载 zip；prefer: auto|direct|mirror。"""
    return _DL.start(asset, prefer=prefer, fallback="basalt-windows-x64.zip")


def install(zip_path, root):
    """把 zip 里的引擎目录换进 root。只动引擎子目录，配置与 console 不碰。

    返回 {ok, replaced:[], backup: "", version: ""}；任何一步失败都会把已替换的目录回滚。
    """
    if not zip_path or not os.path.isfile(zip_path):
        return {"ok": False, "error": "引擎包不存在，先下载"}
    if not root or not os.path.isdir(root):
        return {"ok": False, "error": f"引擎目录不存在：{root}"}
    stamp = time.strftime("%Y%m%d-%H%M%S")
    staging = os.path.join(root, f".update-{stamp}")
    try:
        with zipfile.ZipFile(zip_path) as z:
            names = z.namelist()
            # 有的包会多一层 basalt-vX/ 前缀，自动剥掉
            prefix = ""
            probe = next((n for n in names if n.rstrip("/").endswith("bin/basalt.exe")), "")
            if probe:
                prefix = probe[:probe.rstrip("/").rfind("bin/")]
            missing = [n for n in ("bin/basalt.exe", "serve/server.py")
                       if not any(x.rstrip("/").endswith(n) for x in names)]
            if missing:
                return {"ok": False, "error": "包内容不对，缺 " + "、".join(missing)}
            os.makedirs(staging, exist_ok=True)
            for n in names:
                if prefix:
                    if not n.startswith(prefix):
                        continue
                    n = n[len(prefix):]
                if not n or n.startswith("/") or ".." in n.split("/"):
                    continue
                dest = os.path.join(staging, n.replace("/", os.sep))
                if n.endswith("/"):
                    os.makedirs(dest, exist_ok=True)
                else:
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    with z.open(n) as src, open(dest, "wb") as out:
                        shutil.copyfileobj(src, out)
    except Exception as e:
        shutil.rmtree(staging, ignore_errors=True)
        return {"ok": False, "error": f"解包失败：{e}"}

    replaced, backup_root = [], os.path.join(root, f".bak-{stamp}")
    try:
        for sub in ("bin", "serve", "tools", "data", "docs"):
            newp = os.path.join(staging, sub)
            if not os.path.isdir(newp):
                continue
            cur = os.path.join(root, sub)
            if os.path.isdir(cur):
                os.makedirs(backup_root, exist_ok=True)
                shutil.move(cur, os.path.join(backup_root, sub))
            shutil.move(newp, cur)
            replaced.append(sub)
        for f in ("requirements.txt", "LICENSE", "THIRD_PARTY_LICENSES"):
            np = os.path.join(staging, f)
            if os.path.isfile(np):
                cur = os.path.join(root, f)
                if os.path.isfile(cur):
                    os.makedirs(backup_root, exist_ok=True)
                    shutil.copy2(cur, os.path.join(backup_root, f))
                shutil.copy2(np, cur)
                replaced.append(f)
    except Exception as e:
        # 回滚：把备份搬回去，别留一半新一半旧
        for sub in replaced:
            try:
                cur = os.path.join(root, sub)
                bak = os.path.join(backup_root, sub)
                if os.path.isdir(bak):
                    shutil.rmtree(cur, ignore_errors=True)
                    shutil.move(bak, cur)
                elif os.path.isfile(bak):
                    shutil.copy2(bak, cur)
            except Exception:
                pass
        shutil.rmtree(staging, ignore_errors=True)
        return {"ok": False, "error": f"替换失败，已回滚：{e}"}
    shutil.rmtree(staging, ignore_errors=True)
    m = re.search(r"basalt-v?(\d+(?:\.\d+){1,3})", os.path.basename(zip_path), re.I)
    return {"ok": True, "replaced": replaced,
            "backup": backup_root if os.path.isdir(backup_root) else "",
            "version": m.group(1) if m else "",
            "note": "引擎文件已替换；配置与启动参数没有动，重启引擎即生效"}
