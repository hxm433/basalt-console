# -*- coding: utf-8 -*-
"""下载器：控制台自更新与引擎更新共用这一份。

原来 updater.py 与 engine_update.py 各写了一遍「直连 → 国内反代 → 校验大小」的
后台下载 worker（约 120 行几乎一样的代码），现在只留这里一份；两边只提供
"怎么判断这个文件是合法的"（validate）与最小体积。

进度是一个普通 dict，前端直接读 state/got/total/pct/speed/source/error。
state: idle | running | done | failed
"""
from __future__ import annotations

import os
import re
import threading
import time
import urllib.request

UA = "BasaltConsole-Updater"

# 国内直连 github.com 常常被掐，这几个是常用的发布文件反代前缀，按顺序试
MIRRORS = [
    "https://gh-proxy.com/",
    "https://ghfast.top/",
    "https://github.moeyy.xyz/",
    "https://ghproxy.net/",
    "https://gh.llkk.cc/",
]


def ver(s):
    """'v0.2.1' → (0, 2, 1)，用于比大小；非数字一律当 0。"""
    nums = re.findall(r"\d+", str(s or ""))
    return tuple(int(n) for n in nums[:3]) or (0,)


def get_bytes(url, timeout=15, ua=UA, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": accept})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def sources(url, prefer):
    """按用户选的源排顺序：auto=直连→镜像，direct=只直连，mirror=只镜像。"""
    if prefer == "direct":
        return [("直连 GitHub", url)]
    if prefer == "mirror":
        return [(m, m + url) for m in MIRRORS]
    return [("直连 GitHub", url)] + [(m, m + url) for m in MIRRORS]


class Download:
    """一个目录只跑一个下载任务；重复点会在 start() 里被拒掉。"""

    def __init__(self, folder, validate, min_bytes=1024, ua=UA, mirrors=None):
        self.folder = folder
        self.validate = validate            # (path) -> "" 表示合法，否则返回原因
        self.min_bytes = min_bytes
        self.ua = ua
        self.mirrors = mirrors or MIRRORS
        self.lock = threading.Lock()
        self.st = {"state": "idle", "got": 0, "total": 0, "url": "", "path": "",
                   "error": "", "source": "", "speed": 0.0, "at": 0.0}

    def progress(self):
        d = dict(self.st)
        if d.get("state") == "running" and d.get("total"):
            d["pct"] = round(d["got"] * 100.0 / d["total"], 1)
        else:
            d["pct"] = 100.0 if d.get("state") == "done" else 0.0
        return d

    def start(self, asset, prefer="auto", fallback="download.bin"):
        if not asset or not asset.get("url"):
            return {"ok": False, "error": "没有可下载的文件"}
        with self.lock:
            if self.st.get("state") == "running":
                return {"ok": False, "error": "已经在下载了", "progress": self.progress()}
            name = os.path.basename(asset.get("name") or fallback)
            name = re.sub(r"[^\w.\-+]", "_", name) or fallback
            os.makedirs(self.folder, exist_ok=True)
            prefer = (asset.get("prefer") or prefer or "auto").lower()
            self.st.update({"state": "running", "got": 0, "total": int(asset.get("size") or 0),
                            "url": asset["url"], "path": os.path.join(self.folder, name),
                            "error": "", "source": "直连 GitHub", "speed": 0.0, "at": time.time()})
            target = self.st["path"]
        threading.Thread(target=self._worker, args=(asset["url"], int(asset.get("size") or 0),
                                                    target, prefer), daemon=True).start()
        return {"ok": True, "path": target, "prefer": prefer, "progress": self.progress()}

    def _srcs(self, url, prefer):
        if prefer == "direct":
            return [("直连 GitHub", url)]
        if prefer == "mirror":
            return [(m, m + url) for m in self.mirrors]
        return [("直连 GitHub", url)] + [(m, m + url) for m in self.mirrors]

    def _worker(self, url, total, target, prefer):
        problems = []
        for src, real in self._srcs(url, prefer):
            tmp = target + ".part"
            try:
                self.st.update({"source": src, "got": 0})
                req = urllib.request.Request(real, headers={"User-Agent": self.ua})
                t0 = time.time()
                with urllib.request.urlopen(req, timeout=25) as r, open(tmp, "wb") as f:
                    if not total:
                        self.st["total"] = int(r.headers.get("Content-Length") or 0)
                    while True:
                        chunk = r.read(262144)
                        if not chunk:
                            break
                        f.write(chunk)
                        self.st["got"] += len(chunk)
                        self.st["speed"] = self.st["got"] / max(0.001, time.time() - t0)
                got = os.path.getsize(tmp)
                if got < self.min_bytes:
                    problems.append(f"{src}：只有 {got} 字节")
                    continue
                why = self.validate(tmp)
                if why:
                    problems.append(f"{src}：{why}")
                    continue
                if total and abs(got - total) > max(8192, total * 0.02):
                    problems.append(f"{src}：大小对不上（{got} / {total}）")
                    continue
                os.replace(tmp, target)
                self.st.update({"state": "done", "got": got, "total": got or total,
                                "path": target, "speed": self.st.get("speed") or 0.0,
                                "at": time.time()})
                return
            except Exception as e:
                problems.append(f"{src}：{type(e).__name__}")
            finally:
                try:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                except OSError:
                    pass
        self.st.update({"state": "failed", "error": "；".join(problems[-3:]) or "下载失败",
                        "at": time.time()})
