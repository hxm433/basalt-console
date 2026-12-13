# -*- coding: utf-8 -*-
"""把 catalog.py 导出成一份可读的参数清单 PARAMETERS.md。

用法：python make_docs.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import catalog  # noqa: E402
import live  # noqa: E402

WHERE = {
    "server": "server 块",
    "model": "模型条目 / engine 块",
    "entry": "模型条目",
    "engine": "引擎标志（engine 块或模型条目）",
    "cmdline": "仅命令行",
}


def main():
    out = []
    out.append("# Basalt 引擎可调参数清单\n")
    out.append("> 由 `make_docs.py` 从 `catalog.py` 生成；`catalog.py` 的来源是引擎自带的 "
               "`docs/configuration/*`、`serve/config.py` 与 `bin/basalt.exe --list-flags` / `--help`。\n")
    out.append(f"共 **{len(catalog.PARAMS)}** 个可调参数，分 **{len(catalog.GROUPS)}** 组；"
               f"其中 **{sum(1 for p in catalog.PARAMS if p['important'])}** 个标为重要参数，"
               f"**{sum(1 for p in catalog.PARAMS if p['runtime'])}** 个可运行时调整。\n")
    out.append("配置文件只有四个顶层键：`version`（必须是 2）、`server`、`engine`、`models`。"
               "键写错位置会被引擎拒绝——控制台按同一套规则校验。\n")
    out.append("## 运行时可调（不用重启）\n")
    out.append("| 参数 | 端点 | 说明 |\n|---|---|---|")
    for p in catalog.PARAMS:
        if p["runtime"]:
            out.append(f"| `{p['key']}` | `POST {p['runtime']['endpoint']}` | {p['runtime']['note']} |")
    out.append("\n其余参数改完要重启引擎才生效。\n")

    out.append("\n## 启用状态：哪些参数现在不能改\n")
    out.append("界面按引擎的**实时状态**判断，不是照抄目录：\n")
    out.append("| 参数 | 条件 | 当前机器上的实际情况 |\n|---|---|---|")
    for key, req in sorted(live.REQUIRES.items()):
        cond = []
        if req.get("min_gpus"):
            cond.append(f"需要至少 {req['min_gpus']} 张显卡")
        if req.get("engine_vision"):
            cond.append("需要当前模型支持视觉输入（/props modalities.vision）")
        if req.get("engine_video"):
            cond.append("需要当前模型支持视频输入（/props modalities.video）")
        if req.get("runtime_needs"):
            cond.append(f"运行时立即应用需要 {req['runtime_needs']}")
        out.append(f"| `{key}` | {'；'.join(cond)} | 界面会显示原因，并提供「仍要设置」 |")
    out.append("\n另外：只能走命令行的 4 项（`api-key`、`api-key-file`、`config`、`totals-reset`）在界面里恒为禁用；"
               "这份二进制不接受的引擎标志也会被禁用。\n")

    for gid, gname, gdesc in catalog.GROUPS:
        rows = [p for p in catalog.PARAMS if p["group"] == gid]
        if not rows:
            continue
        out.append(f"\n## {gname}\n")
        out.append(f"{gdesc}（{len(rows)} 项）\n")
        out.append("| 参数 | 写在哪 | 类型 | 取值范围 / 格式 | 结构化范围 | 默认 | 作用 | 重要 |")
        out.append("|---|---|---|---|---|---|---|---|")
        for p in rows:
            imp = "★ " + p["impact"] if p["important"] else ""
            desc = p["desc"].replace("|", "\\|")
            if p["models"]:
                desc += f"（适用：{p['models']}）"
            out.append(
                f"| `{p['key']}` | {WHERE[p['where']]} | {p['type']} | {p['spec']} | {live.describe(p)} | {p['default']} | {desc} | {imp} |"
            )
        notes = [p for p in rows if p["note"]]
        if notes:
            out.append("")
            for p in notes:
                out.append(f"- `{p['key']}`：{p['note']}")

    out.append("\n## 一次性 / 基准测试标志（不写进 serve 配置）\n")
    out.append("| 标志 | 作用 |\n|---|---|")
    for k, d in catalog.NON_SERVE_FLAGS:
        out.append(f"| `--{k}` | {d} |")

    out.append("\n## 环境变量\n")
    out.append("| 变量 | 作用 |\n|---|---|")
    for k, d in catalog.ENV_VARS:
        out.append(f"| `{k}` | {d} |")

    path = os.path.join(HERE, "PARAMETERS.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print(f"wrote {path} ({len(catalog.PARAMS)} params)")


if __name__ == "__main__":
    main()
