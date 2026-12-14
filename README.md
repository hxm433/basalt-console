# Basalt 控制台 v0.1

Basalt 推理引擎（当前适配 v0.7.2）的独立桌面控制台：把引擎的全部可调参数摊开在界面上，
可以直接选模型文件、导入现成配置、看运行状态与日志/关键指标，并在运行过程中调参。

它有两条自我适配的原则：**自己找引擎**、**自己跟版本**。不需要配环境变量、不需要填路径，
引擎升级或换成另一份 `basalt.exe` 也不用改配置或重装。

- 后端只用 Python 标准库，不需要装任何依赖。
- 前端是单文件 HTML，零外部资源（不加载 CDN、字体或图片）。
- 只监听 `127.0.0.1`。

## 它自己找引擎

启动时按「正在运行的引擎 → 上次用过的 → PATH → 常见目录」打分选一份 `basalt.exe`，
跑 `--version` 认版本、跑 `--list-flags` 认这份二进制真正接受的标志，再按标志表决定
哪些参数能写、取值范围多少。适配结果在「引擎与版本」页可以看到：目录、发现方式、版本、标志数。

## 它自己跟版本

每次取状态都和已适配的版本比一次。引擎升级或换了另一份二进制，控制台会立刻重读标志表、
按新二进制重排参数表与取值范围，不需要重启控制台。引擎停着时只比对文件，不会乱动参数。

## 启动

双击桌面上的「Basalt 控制台」快捷方式，或运行 `console\BasaltConsole.exe`。它会做完三件事：
后端没在跑就悄悄拉起（`pythonw`，不弹黑框）→ 等本机端口真的能应答 → 用浏览器内核开一个
**独立窗口**（没有地址栏、没有标签页）。

| 附带参数 | 作用 |
|---|---|
| `--port=8790` | 换一个端口（默认 8787） |
| `--no-window` | 只拉起后端，不开窗口 |
| `--stop` | 停掉控制台后端（不动引擎） |

**只开一个窗口。** 已经有一个控制台窗口时，再双击不会再开第二个，而是把原窗口还原并叫到最前面
（前置失败就闪一下任务栏）。关窗会收掉自己拉起的后端，但**不会**碰引擎。

装好新版本之后再双击，外壳会先问对面后端是哪个版本：比自己旧就请它退出并换成随包的这份，
不会出现"装完还是旧界面"。更早的构建没有退出接口，外壳会按「`console.py` + 端口」收掉它再起新的。

不想用外壳时：`console\start-console.bat`，或手动 `python console.py --port 8787`，
然后打开 <http://127.0.0.1:8787/>。

## 它能做什么

| 能力 | 在哪 | 说明 |
|---|---|---|
| 全部可调参数 | 参数页 | 169 项，分 13 组；每项有名称、写在哪、类型、取值范围、默认值、作用说明 |
| 当前模型的实际参数 | 参数页顶部 | 取自引擎 `/props`、`/v1/status`、`/metrics`，与配置值逐行对照，不一致会变色 |
| 真实可选范围 | 参数行 | 数值给 `min/max/step` 并在提交时校验；枚举给下拉；`reasoning-effort` 这类直接问引擎要可选值 |
| 启用状态 | 参数行 | 只读项（仅命令行）、需要多卡、需要模型支持视觉/视频的参数会禁用并写明原因，可点「仍要设置」 |
| 选模型文件 | 模型文件页 | 扫描磁盘上的 `.basalt` 文件，一键写进当前配置；也可直接填路径、改别名、增删模型条目 |
| 导入现成配置 | 配置与导入页 | 列出发现的配置（含运行中那份）、粘贴 JSON 导入、逐条校验后再写入 |
| 运行状态与指标 | 右栏常驻 | 模型、上下文、KV、槽位、专家缓存、启动检查、吞吐曲线、GPU 显存/利用率/温度功耗、内存、累计请求与费用 |
| 日志 | 右栏尾部 + 日志页 | 引擎与服务日志，按级别与关键字筛选，可暂停 |
| 运行中调参 | 参数行内 + 右栏 | `POST /v1/vram`（需 vram-elastic）、`POST /api/pricing`、加载/卸载、休眠/唤醒、导出飞行记录、累计清零、清空监控 |
| 生效状态 | 每个参数行 | 当前值来源 / 已生效 / 已修改·未保存 / 已保存·待重启 / 运行时已生效 / 被引擎拒绝 |
| 接入其他 Agent | 总览 | 直接给出 `Base URL`、`API Key`、模型名与整段 JSON，每个都能一键复制 |
| 错误反馈 | 配置页 + 提示条 | 键写错位置、取值越界、模型文件不存在、标志不被这份二进制支持、引擎拒绝（带 HTTP 状态与原文） |

## 参数页：分 13 类，逐项都是当前值

首页只留「一键调优 + 常用 8 项 + 13 个分类入口 + 折叠的实测参数」，169 项不再铺开：

- 每个分类是独立页面，只显示这一类的参数，顶部有面包屑、分类切换条、上一类/下一类；
- 支持深链接 `#params/server`，刷新或收藏能直达某一类；
- 搜索与筛选独立成「筛选结果」页，清空后回到原来的分类；
- 分类卡上直接标「已修改 / 待重启」，不用点进去也知道哪一类动过。

参数行里不会出现空输入框、空下拉或「未设置」。控件显示的永远是当前具体值，取值顺序：

1. 配置里写了的值；
2. 引擎进程实际启动参数（从运行中进程的命令行解析，例如 `--gpu 0`、`--resident-budget-gib 14`）；
3. 引擎实测值（`/metrics`）；
4. 服务/模型默认（`/props` 的 `default_generation_settings`，如 temperature、top_p、top_k）；
5. 引擎自带默认值（从 `basalt.exe --help` 解析）；
6. 参数目录里的默认说明。

行内「当前值」会写明**值 + 来源**，并与配置值对照（不一致标黄）。没写进配置的项用虚线边框区分，
但仍显示当前值、可随时修改；右边的 × 才是「把这一项从配置里移除」。

## 拉起引擎

控制台按引擎真实的方式启动：`python -m serve.server --engine-bin bin\basalt.exe --config <配置>`
（工作目录＝引擎根目录），输出写到 `console/logs/engine-<时间戳>.log`。**Python 是挑出来的**：
候选来自 `python.path`、本机常见安装目录、当前解释器与 PATH，每个候选都真跑一次
`import serve.server` 验证，跑不通的跳过。

- 启动后 6 秒内进程就退出的话，接口直接返回真实报错（启动输出尾部），不是只说「已发出指令」；
- 引擎没在跑时顶栏按钮变成「启动引擎」；「重启」在引擎已停时会跳过停止直接启动；
- 附加启动参数（如 `--resident-budget-gib 14`）记在 `memory.json` 的 `last_args` 里，下次自动填上；
- `memory.json` 也记住跑过的配置路径，引擎停掉后它仍在配置列表里。

## 停止 / 暂停 / 加载与卸载

- **停止引擎**：顶栏「停止引擎」→ 二次确认 → 结束 `python -m serve.server` 与 `basalt.exe`
  两个进程（模型从显存和内存退出），控制台本身继续运行；停完立刻可以按记忆的配置拉回来。
- **暂停 / 继续运行**：按引擎的 `asleep` 状态变成一个按钮，暂停后参数页顶部出现横幅，一键显式唤醒。
- **引擎明说不支持的操作会自动禁用**：例如这份 `basalt.exe` 的 `can_sleep()` 为假，
  `POST /sleep` 返回 `501 {"status":"unsupported", ...}`，点一次后按钮变成「此引擎不支持暂停」
  并写明原因与替代做法（卸载模型 / 停止引擎），不会让人反复点、反复报错。
- **卸载 / 加载模型**：`POST /v1/unload` 释放显存但保留服务进程，按钮随即变成「加载模型」，
  点一下就地加载回来，全程不用重启引擎。

## 不会闪黑框

后端由 `pythonw` 拉起，本身没有控制台。它每轮都要看引擎进程在不在，早期做法是拉 `powershell`
枚举进程——Windows 会给每个这样的子进程配一个控制台窗口，屏幕上就时不时闪一下黑框。现在：

- **进程枚举走 ctypes**（Toolhelp 快照 + `NtQueryInformationProcess` 读命令行），在自己进程内完成，
  不起子进程，单次约 4 ms；PowerShell 只在 ctypes 走不通时兜底；
- **所有子进程都带 `CREATE_NO_WINDOW`**（`powershell`、`taskkill`、`basalt.exe --list-flags/--help`、
  `python -c import serve.server`、以及被拉起的引擎进程）。

## 数据从哪来

- **参数值**：配置文件（磁盘）+ 引擎进程实际启动参数 + 引擎实测值 + 服务/模型默认 + 引擎自带默认值；
- **任何写入之后**：保存配置会立即回读磁盘再重画；运行时控制会立即重取引擎状态；
- **外部修改**：每轮用配置文件的 `mtime` 比对；被别处改过且你没有未保存的修改时自动重新载入，
  否则给出提示条让你决定；
- **轮询只做增量更新**（徽章、实测值、启用状态、右栏），不重建参数列表、不动你正在输入的框。

刷新节拍是自适应的：

| 场景 | 后端快照 | 前端取数 |
|---|---|---|
| 引擎正在生成 | 1 s | 1.5 s |
| 在线空闲 | 2 s | 3 s |
| 离线 | 6 s | 5 s |
| 窗口不可见 / 60 s 没人看 | 20 s | 不轮询 |

## 生效规则（重要）

- **只有这些能立即生效**：`vram-reserve-mib`（引擎必须以 `--vram-elastic` 启动）、四个 `cost-*`
  （`POST /api/pricing`）。
- **其余全部要重启引擎**：与运行中配置不同的项会标成「已保存 · 待重启」，
  顶栏「重启引擎」会先停服务再按目标配置启动，并把启动输出回显出来。
- `api-key` / `api-key-file` / `config` / `totals-reset` 只能走命令行，界面里恒为禁用并写明原因。

## 一键调优

`POST /api/tune {path, profile, index, apply}`，`profile` 为 `conservative` / `balanced` / `aggressive`。

1. 不传 `apply` 时只算方案：读本机 CPU/内存/显存与当前可用资源，给出每项 `before → after` 与理由；
2. `apply:true` 才写文件，写前先过硬件闸门；本机做不到就整份拒绝并返回 `blocked:true` + 逐条错误，
   一个字节都不写；
3. 写入前自动留 `配置.json.bak`，写完重新读回来核对；
4. 只调占用与响应相关的项（`resident-budget-gib`、`ram/vram-reserve-mib`、`max-running`、`spec`、
   `adapt-*`、`checkpoint-pool-mib`）；`max-context` 与 `kv` 永远不动——调小那是砍能力；
5. 三档差别：保守给系统留 4 GiB 内存 / 12% 显存，均衡 2 GiB / 8%，激进 1 GiB / 5%（写前先做一次内存清理，
   清理会跳过引擎自身进程）。

所有改动都要重启引擎才生效。

## 设置页

左栏最下面的「设置」把分散的开关收成一页，每项都写清作用，改完立即写盘：

| 分组 | 项 | 作用 |
|---|---|---|
| 界面 | 界面语言 | 菜单/按钮/提示的语言，10 种 |
| 界面 | 左栏 / 右栏 | 展开或收起，收起后主区域变宽（等价于 Ctrl+B / Ctrl+J） |
| 启动与优化 | 拉起模型前自动清理内存 | 启动引擎前先清待机内存、交还其它程序工作集并复核 `resident-budget-gib`，不够就拦下 |
| 启动与优化 | 启动时检查更新 | 打开后静默查一次控制台新版，只查不装 |
| 启动与优化 | 下载源 | 自动 / 仅直连 / 仅镜像；自动＝先直连、失败再轮换反代 |
| 引擎 | 当前引擎 + 重新扫描 | 显示目录、发现方式、版本，可重扫 |
| 引擎 | 引擎自动更新 | 只在新版本出现时提示，不会自己装 |
| 关于 | 版本 / 配置文件 / 启动参数 | 只读展示，方便贴日志 |

对应接口 `POST /api/settings`，存在 `memory.json`。

## 右栏「实际范围」

实时状态下面一块只读的「实际范围」，一眼看出每个关键参数现在能到多少、现在是多少：

- 上下文 token：1 – 引擎 native 上下文，条上是当前生效值；
- 并发槽位：1 – 引擎 serving 槽位；
- 显存 MiB：0 – 本机显存总量；
- 常驻预算 GiB：1 –（内存总量 − 1）。

上限来自引擎自报（native / serving）与本机硬件。

## 更新

**控制台自更新**：「引擎与版本」页顶部读 `hxm433/basalt-console` 的最新 Release，和当前版本比。
检查 → 下载（自动 / 仅直连 / 仅镜像，带进度与体积校验）→ 装并重启（写延时批处理、关窗口与后端、
静默跑安装包 `/S`、重新打开）。升级保留 `python.path` 与 `memory.json`。

**引擎更新**：从 `github.com/jesdga95/basalt` 的 Release 拉 `basalt-vX.Y.Z-windows-x64.zip`，
校验后原地替换。会停引擎 → 解包 → 只替换 `bin` / `serve` / `tools` / `data` / `docs` 与
`requirements.txt` → 用原来的配置与附加参数重新拉起；不会动 `basalt_config*.json`、模型文件、
启动参数与控制台自身。替换前把旧目录 move 成 `.bak-时间戳`，任一步失败自动回滚。

## 界面语言

顶栏或设置页切换，选择记在 `localStorage`；也可以用 `?lang=en` 固定某种语言。

| 语言 | 覆盖 |
|---|---|
| 简体中文 / English | 完整（导航、标签、按钮、过滤、右栏指标、引擎页、更新页） |
| 日本語 / 한국어 / Español / Français / Deutsch / Português / Русский / العربية | 常用界面的核心词条 |

没翻译到的条目自动回落到英文，不会出现空白。参数名、说明与引擎日志保持引擎原文，避免误读。

## 布局与快捷键

- 左栏是唯一导航（总览 / 参数与调优 / 配置与导入 / 模型文件 / 运行日志 / 硬件与优化 / 引擎与版本 /
  完整清单 / 设置），窗口窄时点顶栏最左的按钮收成图标条（只剩图标，不带文字）；
- 右栏是实时状态，点顶栏最右的按钮可收起，把宽度全留给主区域；
- 快捷键：`Ctrl+B` 收/展左栏，`Ctrl+J` 收/展右栏，`/` 聚焦搜索，`Esc` 关弹窗；布局记在本地。

## 文件

| 文件 | 作用 |
|---|---|
| `BasaltConsole.exe` | 桌面外壳（.NET Framework 编译，Windows 自带，无需装运行时） |
| `python.path` | 外壳启动后端时用的 Python 路径 |
| `memory.json` | 控制台记忆：跑过的配置路径、上次用的附加启动参数、设置项 |
| `console.py` | 后端：静态资源、参数目录、配置读写与校验、模型扫描、引擎代理、进程启停 |
| `catalog.py` | 参数目录（唯一数据源） |
| `live.py` | 把目录变成结构化约束 + 启用规则 |
| `netdl.py` | 下载（直连 + 镜像回退、进度、体积校验），控制台与引擎更新共用 |
| `web/index.html` | 前端（单文件，无外部依赖） |
| `web/data/snapshot.json` | 离线快照：直接双击打开页面时显示，并标注「离线快照」 |
| `PARAMETERS.md` | 全部可调参数的文字清单 |
| `shell/` | 外壳源码 `BasaltConsole.cs` 与图标脚本 |
| `logs/` | 控制台自身日志与它启动的引擎输出 |

## 安全边界

- 只监听 `127.0.0.1`；写操作要求 `Content-Type: application/json`，且拒绝外站 Origin；
- 只读写 `.json` 配置文件；模型文件只读；
- 保存已有文件时自动留一份 `.bak`；不覆盖时直接拒绝并提示；
- 「重启引擎」「卸载模型」这类动作只在点击时执行，控制台自己不会主动做。

## 性能

这一版把「看一眼引擎」的固定开销单独抠出来量过，结论有点反直觉：**瓶颈不是 Python，是 Windows 上
给 socket 设了超时的 `connect()`**。

| 方式 | connect 中位 |
|---|---|
| 阻塞 connect | 0.05 ms |
| `connect_ex` + `select` | 0.10 ms |
| 带超时的 connect（`create_connection(timeout=)` / `settimeout()`） | **15.3 ms** |
| curl 请求整个 `/health` | 0.9 ms |

所以后端改成自己走 `setblocking(False)` → `connect_ex` → `select` → 恢复阻塞并设读写超时，
超时语义不变（端口没人时仍在 timeout 内失败，不会卡在 SYN 重传的 2 s），并绕开 urllib 那层
（同进程 A/B：urllib 每 40 次有 11 次莫名多 15 ms，纯 `http.client` 一条毛刺都没有）。

实测（引擎在线，客户端用同样的快连接，排除测量自身那 15 ms）：

| 项目 | 改前 | 现在 |
|---|---|---|
| `/api/logs` 整条代理链路 | 14.9 ms | 1.3 ms |
| `/api/state` 200 / 304 | 0.89 / 0.61 ms | 0.37 / 0.36 ms |
| `collect_state()`（4 个引擎接口并行） | 14.5 ms | ~3 ms |
| 界面看到的最新数字最坏延迟 | ~10 s | **~0.1 s**（推送） |
| 后端常驻 CPU | 0.26 % 单核 | 0.23–0.47 % 单核 |

快照按 `seq` 缓存序列化结果：同一份快照的 `json.dumps` / blake2b / gzip 各只做一次，
304 路径不再重复压。

界面上的活数字最后改成了推送，不再靠轮询去追：

- 后端订着引擎自己的 `/api/state/stream`（状态机一变就推一帧，平时 1 s 一帧，这一帧就是
  `/metrics` 的完整内容），再压成约 2 KB 转给界面（`/api/live`，一条长连，变了才发）；
- 引擎一开工 0.1 s 内界面就显示「生成中」和实时 tok/s。原来最快也要等下一轮轮询（1–2 s），
  一两秒就结束的请求整段看不见——这也是「总览页的数字像冻住了」的真正原因：那几张卡以前只在
  整页重画时更新；
- 轮询里那次 `/metrics` 省掉了（推来的就是同一份），每轮引擎请求从 4 降到 3；闲时界面这边
  一个字都不发，只有 8 s 一个心跳；
- 引擎要是没有这条路由（旧的二进制），自动退回原来的轮询，行为不变。

## 已验证

- 后端接口 40 条用例 0 失败（含错误分支、非法参数、404）；
- 前端 58 项断言：9 个视图渲染、参数分类页逐类校验、深链接、搜索返回、左右栏收起、语言切换、
  接入信息一键复制、20 秒轮询请求数，全程无 JS 异常；
- 多宽度与三态外观 20 项、多语言文案 22 项、下载源 9 项（直连失败回退镜像、重复点击被拒、
  内容不合法被拒、全源失败、仅直连不走镜像）全过；
- 真窗口装机实测：客户区 2111×1272，引擎在线、模型已加载；
- 实时推送实测（假引擎每 6 s 来一轮 1.6 s 的生成，不碰真模型）：页面 0.13 s 内把 tok/s 上屏、
  状态从「空闲」跳到「生成中」；同一时刻 3 s 一轮的轮询整段没看见这次生成。帧只在数字变化时发。

**未实测**：引擎下载 → 安装 → 重启的端到端流程（会真实停掉正在跑的引擎）；引擎在启动
超过 6 秒之后才退出的识别路径（本机没法稳定复现 OOM）。

---

# Basalt Console v0.1

A standalone desktop console for the **Basalt** inference engine (currently adapted to v0.7.2). It puts
every adjustable engine parameter on screen, lets you pick model files, import existing configs, watch
live status/logs/metrics, and change parameters while the engine is running.

Two things it does by itself: **find the engine** and **follow its version**. No environment variables,
no paths to fill in; upgrading the engine or swapping in another `basalt.exe` needs no reconfiguration.

- Backend uses the Python standard library only — no dependencies.
- Frontend is a single HTML file with zero external resources (no CDN, fonts or images).
- Listens on `127.0.0.1` only.

## Finding the engine

At startup it scores candidates in this order — running engine → last used → `PATH` → common
locations — then runs `--version` to learn the version and `--list-flags` to learn which flags that
binary actually accepts. That flag table decides which parameters are writable and what ranges are valid.
The result is visible on the **Engine & Version** page.

## Following the version

Every status refresh compares against the adapted version. When the engine is upgraded or replaced,
the console re-reads the flag table and re-sorts the parameter table and ranges immediately — no restart.
When the engine is stopped it only compares files and never touches your parameters.

## Launching

Double-click the **Basalt Console** desktop shortcut, or run `console\BasaltConsole.exe`. It starts the
backend silently with `pythonw` (no console window), waits until the local port actually answers, then
opens an **independent window** with the browser engine (no address bar, no tabs).

| Argument | Effect |
|---|---|
| `--port=8790` | Use another port (default 8787) |
| `--no-window` | Start the backend only, no window |
| `--stop` | Stop the console backend (the engine is untouched) |

**One window only.** Double-clicking again restores and focuses the existing window instead of opening
a second one. Closing the window stops the backend it started but never touches the engine.

After installing a new build, the shell asks the running backend for its version first: if it is older,
it asks it to quit and starts the bundled one, so an upgrade can never leave you looking at the old UI.

Without the shell: `console\start-console.bat`, or `python console.py --port 8787`, then open
<http://127.0.0.1:8787/>.

## What it does

| Capability | Where | Notes |
|---|---|---|
| All adjustable parameters | Parameters page | 169 items in 13 groups: name, where it lives, type, range, default, description |
| Actual values of the loaded model | Top of Parameters | Read from `/props`, `/v1/status`, `/metrics`, compared line by line with the config |
| Real value ranges | Each row | Numbers get `min/max/step` and are validated on submit; enums become dropdowns |
| Availability | Each row | Command-line-only, multi-GPU or vision/video-only parameters are disabled with the reason shown |
| Model files | Models page | Scans for `.basalt` files and writes one into the config in one click |
| Import configs | Config & Import | Lists discovered configs (including the running one), paste JSON, validate then write |
| Live status & metrics | Right rail | Model, context, KV, slots, expert cache, startup checks, throughput, GPU memory/util/temp/power, RAM, request and cost totals |
| Logs | Right rail + Logs page | Engine and service logs, filter by level/keyword, pausable |
| Runtime control | Parameter rows + rail | `POST /v1/vram` (needs vram-elastic), `POST /api/pricing`, load/unload, sleep/wake, trace export, totals reset, monitor clear |
| Effective state | Every row | Source of current value / applied / modified-unsaved / saved-pending-restart / applied at runtime / rejected by engine |
| Connect other agents | Overview | Base URL, API Key, model name and the whole JSON block, each with one-click copy |
| Error feedback | Config page + toasts | Wrong section, out of range, missing model file, unsupported flag, engine rejection (with HTTP status and raw body) |

## Parameters: 13 categories, every row shows a real value

The landing view keeps only *one-click tuning + 8 common parameters + 13 category cards + a collapsed
"measured values" block*; the 169 items are no longer dumped on one page.

- Each category is its own page showing only that category, with breadcrumb, category switcher and prev/next;
- Deep links work: `#params/server` takes you straight to a category;
- Search and filters live on a separate "results" page and return you to the category when cleared;
- Category cards are badge-marked "modified / pending restart" so you can see what changed without opening them.

No row ever shows an empty box or "not set". The value shown always resolves in this order: config value →
actual engine launch arguments (parsed from the running process, e.g. `--gpu 0`) → measured value from
`/metrics` → service/model default from `/props` → engine's built-in default from `--help` → catalog default.
Each row prints **value + source** and highlights a mismatch with the config. Items absent from the config
get a dashed border but still show a real value and remain editable; the × on the right removes the item.

## Starting the engine

The console launches the engine the same way the engine expects:
`python -m serve.server --engine-bin bin\basalt.exe --config <config>` (working directory = engine root),
with output in `console/logs/engine-<timestamp>.log`. **Python is chosen, not guessed**: candidates come
from `python.path`, common install directories, the current interpreter and `PATH`, and each one must pass a
real `import serve.server` check before it is used.

- If the process exits within 6 seconds, the API returns the real error (tail of the startup output);
- Extra launch arguments such as `--resident-budget-gib 14` are remembered in `memory.json` and re-used;
- Configs you have run are remembered too, so a stopped engine can be brought back with one click.

## Stop / pause / load & unload

- **Stop**: ends both `python -m serve.server` and `basalt.exe`; the console keeps running and can bring the
  engine back with the remembered config.
- **Pause / resume**: a single button that follows the engine's `asleep` state, with a banner and explicit wake-up.
- **Unsupported actions are disabled with a reason**: e.g. when `can_sleep()` is false, `POST /sleep` returns
  `501 {"status":"unsupported", ...}`; the button turns into "this engine cannot pause" and offers the
  alternatives (unload the model / stop the engine) instead of failing over and over.
- **Unload / load model**: `POST /v1/unload` frees VRAM while keeping the service process; one click loads it back.

## No console windows flashing

The backend runs under `pythonw`. Polling for the engine process used to spawn `powershell`, and Windows
gives every such child a console window — hence the black flashes. Now process enumeration is done in-process
with ctypes (Toolhelp snapshot + `NtQueryInformationProcess` for the command line, ~4 ms per pass), and every
child process is created with `CREATE_NO_WINDOW`.

## Where the data comes from

- **Parameter values**: config file on disk + actual launch arguments + measured values + service/model defaults + engine defaults.
- **After any write**: saving re-reads the file from disk before repainting; runtime control re-reads engine state.
- **External edits**: the config `mtime` is compared every cycle; if someone else changed it and you have no
  unsaved edits it reloads automatically, otherwise a banner lets you decide.
- **Polling only patches** badges, measured values, availability and the rail — it never rebuilds the parameter
  list or touches the field you are typing in.

Refresh cadence adapts to what the engine is doing:

| Situation | Backend snapshot | Frontend fetch |
|---|---|---|
| Engine generating | 1 s | 1.5 s |
| Online, idle | 2 s | 3 s |
| Offline | 6 s | 5 s |
| Window hidden / nobody watching for 60 s | 20 s | no polling |

## When a change takes effect

- **Immediate**: `vram-reserve-mib` (engine must run with `--vram-elastic`) and the four `cost-*` items via `POST /api/pricing`.
- **Everything else needs an engine restart**: rows that differ from the running config are marked
  "saved · pending restart"; the Restart button stops and restarts with the target config and shows the output.
- `api-key` / `api-key-file` / `config` / `totals-reset` are command-line only and stay disabled with the reason shown.

## One-click tuning

`POST /api/tune {path, profile, index, apply}`, `profile` ∈ `conservative` / `balanced` / `aggressive`.

1. Without `apply` it only computes a plan: reads CPU/RAM/VRAM and currently free resources, returns
   `before → after` with a reason for each item.
2. With `apply:true` it runs a hardware gate first; if the machine cannot take it, the whole plan is rejected
   with `blocked:true` and per-item errors — not a single byte is written.
3. A `.bak` is written next to the config and the file is read back for verification.
4. It only touches footprint/response items (`resident-budget-gib`, `ram/vram-reserve-mib`, `max-running`,
   `spec`, `adapt-*`, `checkpoint-pool-mib`); `max-context` and `kv` are never changed — lowering those cuts capability.
5. Presets: conservative keeps 4 GiB RAM / 12% VRAM for the system, balanced 2 GiB / 8%, aggressive 1 GiB / 5%
   (aggressive also clears memory first, skipping the engine's own processes).

Everything requires an engine restart to take effect.

## Settings page

One page for the scattered switches; changes are written immediately.

| Group | Item | Effect |
|---|---|---|
| Interface | Language | 10 languages for menus, buttons and hints |
| Interface | Left / right rail | Collapse or expand (same as Ctrl+B / Ctrl+J) |
| Startup | Clear memory before loading a model | Frees standby memory, returns other working sets, re-checks `resident-budget-gib` and blocks if short |
| Startup | Check for updates on launch | One silent check, never auto-installs |
| Startup | Download source | Auto / direct only / mirror only |
| Engine | Current engine + rescan | Shows directory, discovery method, version |
| Engine | Engine auto-update | Only notifies, never installs by itself |
| About | Version / config / launch args | Read-only, easy to paste into a bug report |

## Right rail: actual ranges

A read-only block shows, for each key parameter, what it can reach and what it currently is: context tokens
(1 – engine native context), concurrent slots (1 – serving slots), VRAM MiB (0 – total), resident budget GiB
(1 – RAM total − 1). Limits come from the engine and from the machine.

## Updates

**Console self-update** reads the latest release of `hxm433/basalt-console`, compares versions, then
check → download (auto / direct / mirror, with progress and size checks) → install and restart (deferred batch,
close window and backend, silent `/S` install, relaunch). `python.path` and `memory.json` are preserved.

**Engine update** pulls `basalt-vX.Y.Z-windows-x64.zip` from `github.com/jesdga95/basalt`, verifies it and
replaces in place: stop engine → unpack → replace only `bin` / `serve` / `tools` / `data` / `docs` and
`requirements.txt` → relaunch with the same config and extra arguments. Your configs, model files, launch
arguments and the console itself are untouched. The old directory is moved to `.bak-<timestamp>` and any
failure rolls back.

## Languages

Ten languages: 简体中文, English, 日本語, 한국어, Español, Français, Deutsch, Português, Русский, العربية.
Chinese and English are complete; the others cover the core interface vocabulary. Untranslated entries fall
back to English rather than showing blanks. Parameter names, descriptions and engine logs stay in the
engine's own wording on purpose.

## Layout and shortcuts

- The left rail is the only navigation (Overview / Parameters / Config & Import / Models / Logs / Hardware /
  Engine & Version / Full inventory / Settings). On narrow windows the top-left button collapses it to icons only.
- The right rail is live status; the top-right button collapses it to give the main area full width.
- `Ctrl+B` toggles the left rail, `Ctrl+J` the right rail, `/` focuses search, `Esc` closes dialogs. Layout is remembered.

## Files

| File | Purpose |
|---|---|
| `BasaltConsole.exe` | Desktop shell (.NET Framework, ships with Windows) |
| `python.path` | Interpreter used to start the backend |
| `memory.json` | Remembered configs, extra launch arguments, settings |
| `console.py` | Backend: static files, catalog, config read/write/validate, model scan, engine proxy, process control |
| `catalog.py` | Parameter catalog (single source of truth) |
| `live.py` | Turns the catalog into structured constraints and availability rules |
| `netdl.py` | Shared downloader (direct + mirror fallback, progress, size checks) |
| `web/index.html` | Frontend (single file, no external dependencies) |
| `web/data/snapshot.json` | Offline snapshot shown when the page is opened directly |
| `PARAMETERS.md` | Plain-text list of every parameter |
| `shell/` | Shell source `BasaltConsole.cs` and the icon script |
| `logs/` | Console logs and engine output |

## Security boundaries

- Binds to `127.0.0.1` only; writes require `Content-Type: application/json` and a same-origin request.
- Reads and writes only `.json` configs; model files are read-only.
- Saving an existing file always leaves a `.bak`; refusing to overwrite is a hard error.
- Restart / unload and similar actions only run when you click them.

## Performance

This version measured the fixed cost of "taking a look at the engine" separately, and the result was
counter-intuitive: **the bottleneck is not Python, it is Windows' `connect()` on a socket with a timeout**.

| Method | Median `connect` |
|---|---|
| Blocking connect | 0.05 ms |
| `connect_ex` + `select` | 0.10 ms |
| Connect with a timeout (`create_connection(timeout=)` / `settimeout()`) | **15.3 ms** |
| `curl` on the whole `/health` | 0.9 ms |

The backend now connects itself with `setblocking(False)` → `connect_ex` → `select` → blocking again with
read/write timeouts. Timeout semantics are unchanged (a dead port still fails within the timeout instead of
hanging on the 2 s SYN retransmit), and urllib is bypassed entirely (same-process A/B: urllib added a
mysterious 15 ms in 11 of 40 calls, plain `http.client` had not a single spike).

Measured with the engine online and the same fast client (so the measurement's own 15 ms is excluded):

| Item | Before | Now |
|---|---|---|
| `/api/logs` end to end | 14.9 ms | 1.3 ms |
| `/api/state` 200 / 304 | 0.89 / 0.61 ms | 0.37 / 0.36 ms |
| `collect_state()` (4 engine calls in parallel) | 14.5 ms | ~3 ms |
| Worst-case staleness of on-screen numbers | ~10 s | **~0.1 s** (push) |
| Backend CPU while idle | 0.26 % of one core | 0.23–0.47 % |

Snapshots are serialized once per `seq`: `json.dumps`, blake2b and gzip each run once per snapshot, and the
304 path never compresses.

Live numbers on screen are now pushed rather than polled:

- the backend subscribes to the engine's own `/api/state/stream` (a frame on every state change, at most
  one per second, and each frame *is* the `/metrics` payload). It is trimmed to ~2 KB and forwarded to the
  UI over `/api/live` — one long connection, silent unless a number changes;
- a generation shows up on screen within 0.1 s, with a live tok/s. Previously the fastest path waited for
  the next poll (1–2 s), so anything shorter than that was never seen at all — which is why the cards on
  the overview page looked frozen: they used to repaint only on a full redraw;
- the poll no longer asks for `/metrics` (the frame is the same data), so each cycle makes 3 engine calls
  instead of 4; while idle the UI connection carries nothing but an 8 s heartbeat;
- an engine without that route (an older binary) falls back to the old polling automatically.

## Verified

- 40 backend endpoint cases, zero failures (including error branches, invalid parameters and 404s).
- 58 frontend assertions: all nine views render, every parameter category matches its item list, deep links,
  search return, rail collapsing, language switching, one-click copy of connection info, 20-second polling
  budget — no JavaScript errors.
- 20 layout/theme cases, 22 localization cases and 9 download-source cases (mirror fallback, duplicate clicks
  rejected, invalid payload rejected, all sources failing, direct-only never using a mirror).
- Real installed window: 2111×1272 client area, engine online, model loaded.
- Live push, measured against a fake engine (a 1.6 s generation every 6 s, real model untouched): tok/s
  reached the screen within 0.13 s and the state went to "generating"; a 3-second poll never saw that
  generation at all. Frames go out only when a number changes.

**Not yet verified**: the full engine download → install → restart path (it stops the live engine), and the
path where the engine exits more than 6 seconds after start (OOM is not reproducible on demand here).
