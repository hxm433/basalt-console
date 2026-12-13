# -*- coding: utf-8 -*-
"""把 catalog 的文字说明变成界面能直接用的结构化约束 + 启用规则。

catalog.py 里每个参数只有一段人读的 `spec`（"1–65535"、"≥0；0 = 关闭"…）。
界面需要的是能真正约束输入、并且能按引擎实时状态判断"这一项现在能不能改"的东西，
所以这里做三件事：

  1. parse_range()   从 spec 里解析出 min / max / 开区间标记；解析不出来的用 RANGES 兜底
  2. REQUIRES        哪些参数需要前置条件（多卡、引擎支持视觉、vram-elastic…）
  3. LIVE_CHOICES    哪些参数的可选值应该问引擎要，而不是照抄目录

前端只用这些字段做控件约束和启用状态；值本身永远来自配置文件与引擎实时接口。
"""

import re

# ── 数值范围：spec 里写不清、或依赖模型/硬件的，在这里定 ──────────────────
RANGES = {
    "port": (1, 65535),
    "max-running": (1, 64),
    "video-max-tokens": (64, 262144),
    "penalty-last-n": (0, 4096),
    "max-payload-mib": (1, None),
    "vram-segment-mib": (64, None),
    "ple-inflight": (1, None),
    "trace-ring": (0, 60),
    "adapt-decay": (0.0, 1.0),
    "prefill-cpu-share": (0.0, 1.0),
    "min-p": (0.0, 1.0),
    "tfs": (0.0, 1.0),
    "typical": (0.0, 1.0),
    "top-a": (0.0, 1.0),
    "xtc-threshold": (0.0, 0.5),
    "xtc-probability": (0.0, 1.0),
    "top-p": (0.0, 1.0),
    "temperature": (0.0, None),
    "repetition-penalty": (0.0, None),
    "max-context": (1, None),
    "kv-resident": (0, None),
    "expert-cache": (0, None),
    "short-read": (0, None),
    "spec": (0, None),
    "suffix-draft": (0, None),
    "mtp-max-t": (0, None),
    "mtp-window": (0, None),
    "prompt-cache": (0, None),
    "checkpoint-pool-mib": (0, None),
    "prompt-cache-every": (0, None),
    "prompt-cache-root": (0, None),
    "conversation-cache-mib": (0, None),
    "conversation-cache-slots": (0, None),
    "ple-row-cache": (0, None),
    "ram-reserve-mib": (0, None),
    "vram-reserve-mib": (0, None),
    "peer-reserve-mib": (0, None),
    "min-free-vram-mib": (0, None),
    "expert-profile-save-every": (0, None),
    "adapt-every": (0, None),
    "adapt-swaps": (0, None),
    "peer-adapt-swaps": (0, None),
    "stall-seconds": (0, None),
    "pool-workers": (1, None),
    "idle-unload": (0.0, None),
    "idle-sleep": (0.0, None),
    "rope-scale": (0.0, None),
    "rope-freq-base": (0.0, None),
    "rope-freq-scale": (0.0, None),
    "yarn-orig-ctx": (0, None),
    "yarn-ext-factor": (-1.0, None),
    "yarn-beta-fast": (0.0, None),
    "yarn-beta-slow": (0.0, None),
    "top-k": (-1, None),
    "seed": (None, None),
    "reasoning-budget-tokens": (0, None),
    "thinking-loop-tokens": (0, None),
    "thinking-max-codeblocks": (0, None),
    "answer-room": (0, None),
    "trace-gap-ms": (0, None),
    "ple-delay-us": (0, None),
    "diag-tier-ram": (0, None),
    "diag-tier-vram": (0, None),
    "diag-gpu-cut": (0, None),
    "diag-drafter-gpu": (0, None),
    "image-pad-id": (0, None),
    "turn-token": (0, None),
    "tail-role-token": (-1, None),
    "model-cache-mib": (0, None),
    "resident-budget-gib": (0.0, None),
    "prefill": (0, None),
    "relaxed-drafting": (0.0, 1.0),
    "route-tail-skip": (1, 9),
    "route-prior": (0, 16),
    "conversation-cache-min-free-mib": (0, None),
    "conversation-cache-min-tokens": (0, None),
    "conversation-cache-disk-mib": (0, None),
    "conversation-cache-disk-queue-mib": (0, None),
    "conversation-cache-disk-min-tokens": (0, None),
    "conversation-cache-prefault-mib": (0, None),
}

# 这些参数的下限是开区间（">0" 而不是 "≥0"）
EXCLUSIVE_MIN = {"top-p", "repetition-penalty"}

# ── 前置条件：界面按引擎实时状态判断能不能改 ────────────────────────────────
#   min_gpus       需要至少几张显卡
#   engine_vision  需要引擎报告当前模型支持视觉输入
#   engine_video   需要引擎报告当前模型支持视频输入
#   runtime_needs  运行时立即应用需要的额外开关
REQUIRES = {
    "gpu-mode": {"min_gpus": 2},
    "gpu-share": {"min_gpus": 2},
    "peer-reserve-mib": {"min_gpus": 2},
    "peer-adapt-swaps": {"min_gpus": 2},
    "peer-exclusive": {"min_gpus": 2},
    "vision": {"engine_vision": True},
    "vision-exe": {"engine_vision": True},
    "vision-external": {"engine_vision": True},
    "video-max-tokens": {"engine_video": True},
    "vram-reserve-mib": {"runtime_needs": "vram-elastic"},
}

# ── 可选值问引擎要（路径支持数组下标）──────────────────────────────────────
LIVE_CHOICES = {
    "reasoning-effort": ["status", "models", 0, "reasoning", "supported_efforts"],
}

_NUM = r"-?\d+(?:\.\d+)?"
_RANGE = re.compile(r"^\s*(%s)\s*[–\-—]\s*(%s)\s*$" % (_NUM, _NUM))
_BETWEEN = re.compile(r"(%s)\s*<\s*值?\s*≤\s*(%s)" % (_NUM, _NUM))
_GE = re.compile(r"[≥]\s*(%s)|>=\s*(%s)" % (_NUM, _NUM))
_GT = re.compile(r"(?<![<≥=])>\s*(%s)" % (_NUM))
_LE = re.compile(r"[≤]\s*(%s)|<=\s*(%s)" % (_NUM, _NUM))


def _num(s):
    return float(s) if "." in s else int(s)


def parse_range(spec, type_):
    """从人读的 spec 里解析出 {min, max, min_exclusive}；解析不出来返回空 dict。"""
    if type_ not in ("int", "float", "auto-int", "tokens"):
        return {}
    s = spec or ""
    out = {}
    first = re.split(r"[；;，,（(]", s)[0].strip()
    m = _RANGE.match(first)
    if m:
        out["min"], out["max"] = _num(m.group(1)), _num(m.group(2))
        return out
    m = _BETWEEN.search(s)
    if m:
        out["min"], out["max"], out["min_exclusive"] = _num(m.group(1)), _num(m.group(2)), True
        return out
    m = _GE.search(s)
    if m:
        out["min"] = _num(m.group(1) or m.group(2))
    else:
        m = _GT.search(s)
        if m:
            out["min"], out["min_exclusive"] = _num(m.group(1)), True
    m = _LE.search(s)
    if m:
        out["max"] = _num(m.group(1) or m.group(2))
    return out


def constraints(p):
    """返回这个参数的结构化约束：范围 + 可选值。"""
    out = parse_range(p.get("spec", ""), p.get("type"))
    key = p["key"]
    if key in RANGES:
        # RANGES 是人工核过的，优先于从文字里解析出来的结果
        lo, hi = RANGES[key]
        out.pop("min", None)
        out.pop("max", None)
        if lo is not None:
            out["min"] = lo
        if hi is not None:
            out["max"] = hi
    if key in EXCLUSIVE_MIN:
        out["min_exclusive"] = True
    if p.get("type") == "int":
        out["step"] = 1
    elif p.get("type") == "float":
        out["step"] = "any"
    if p.get("values"):
        out["choices"] = list(p["values"])
    elif p.get("type") == "enum":
        # 目录里没列 values 的枚举，从 spec 里 "a / b / c" 这种写法里取
        first = re.split(r"[；;（(]", p.get("spec", ""))[0]
        cands = [x.strip() for x in re.split(r"[/、]", first) if x.strip()]
        cands = [x for x in cands if re.fullmatch(r"[A-Za-z0-9_.\-]+", x)]
        if len(cands) >= 2:
            out["choices"] = cands
    return out


def enrich(params, binary_flags=None):
    """给每个参数补上结构化约束与启用规则；不改动 catalog 本身。"""
    flags = set(binary_flags or [])
    have_flags = bool(flags)
    out = []
    for p in params:
        q = dict(p)
        q.update(constraints(p))
        q["requires"] = REQUIRES.get(p["key"], {})
        if p["key"] in LIVE_CHOICES:
            q["live_choices"] = LIVE_CHOICES[p["key"]]
        # 启用状态（静态部分；依赖实时状态的部分由前端按 requires 判断）
        if p["where"] == "cmdline":
            q["editable"] = False
            q["disabled_reason"] = "只能走命令行：写进配置文件会被引擎拒绝"
        elif p["where"] == "engine" and have_flags and p["key"] not in flags:
            q["editable"] = False
            q["disabled_reason"] = "这份二进制不接受 --%s" % p["key"]
        else:
            q["editable"] = True
            q["disabled_reason"] = ""
        out.append(q)
    return out


def describe(p):
    """给文档用的一行结构化范围描述。"""
    c = constraints(p)
    if c.get("choices"):
        return " / ".join(str(x) for x in c["choices"])
    lo, hi = c.get("min"), c.get("max")
    if lo is None and hi is None:
        return ""
    left = ("＞" if c.get("min_exclusive") else "") + (str(lo) if lo is not None else "−∞")
    right = str(hi) if hi is not None else "∞"
    return "%s – %s" % (left, right)
