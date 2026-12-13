# Basalt 引擎可调参数清单

> 由 `make_docs.py` 从 `catalog.py` 生成；`catalog.py` 的来源是引擎自带的 `docs/configuration/*`、`serve/config.py` 与 `bin/basalt.exe --list-flags` / `--help`。

共 **169** 个可调参数，分 **13** 组；其中 **44** 个标为重要参数，**5** 个可运行时调整。

配置文件只有四个顶层键：`version`（必须是 2）、`server`、`engine`、`models`。键写错位置会被引擎拒绝——控制台按同一套规则校验。

## 运行时可调（不用重启）

| 参数 | 端点 | 说明 |
|---|---|---|
| `cost-in` | `POST /api/pricing` | POST /api/pricing 立即生效并写入 totals 文件 |
| `cost-out` | `POST /api/pricing` | POST /api/pricing 立即生效 |
| `cost-cache-write` | `POST /api/pricing` | POST /api/pricing 立即生效 |
| `cost-cache-hit` | `POST /api/pricing` | POST /api/pricing 立即生效 |
| `vram-reserve-mib` | `POST /v1/vram` | 仅在开启 vram-elastic 时可运行时调整；否则需重启 |

其余参数改完要重启引擎才生效。


## 启用状态：哪些参数现在不能改

界面按引擎的**实时状态**判断，不是照抄目录：

| 参数 | 条件 | 当前机器上的实际情况 |
|---|---|---|
| `gpu-mode` | 需要至少 2 张显卡 | 界面会显示原因，并提供「仍要设置」 |
| `gpu-share` | 需要至少 2 张显卡 | 界面会显示原因，并提供「仍要设置」 |
| `peer-adapt-swaps` | 需要至少 2 张显卡 | 界面会显示原因，并提供「仍要设置」 |
| `peer-exclusive` | 需要至少 2 张显卡 | 界面会显示原因，并提供「仍要设置」 |
| `peer-reserve-mib` | 需要至少 2 张显卡 | 界面会显示原因，并提供「仍要设置」 |
| `video-max-tokens` | 需要当前模型支持视频输入（/props modalities.video） | 界面会显示原因，并提供「仍要设置」 |
| `vision` | 需要当前模型支持视觉输入（/props modalities.vision） | 界面会显示原因，并提供「仍要设置」 |
| `vision-exe` | 需要当前模型支持视觉输入（/props modalities.vision） | 界面会显示原因，并提供「仍要设置」 |
| `vision-external` | 需要当前模型支持视觉输入（/props modalities.vision） | 界面会显示原因，并提供「仍要设置」 |
| `vram-reserve-mib` | 运行时立即应用需要 vram-elastic | 界面会显示原因，并提供「仍要设置」 |

另外：只能走命令行的 4 项（`api-key`、`api-key-file`、`config`、`totals-reset`）在界面里恒为禁用；这份二进制不接受的引擎标志也会被禁用。


## 服务与网络

监听地址、端口、鉴权、日志、计价、请求体上限（29 项）

| 参数 | 写在哪 | 类型 | 取值范围 / 格式 | 结构化范围 | 默认 | 作用 | 重要 |
|---|---|---|---|---|---|---|---|
| `host` | server 块 | text | IP 地址；127.0.0.1 只本机，0.0.0.0 对局域网 |  | 127.0.0.1 | 服务监听地址。 | ★ 0.0.0.0 会把推理服务暴露给同网段所有设备；没有 api-key 时任何人都能调用并占用显存。 |
| `port` | server 块 | int | 1–65535 | 1 – 65535 | 8080 | TCP 端口。 | ★ 端口被占用时服务直接启动失败；改端口后所有客户端的 base URL 都要跟着改。 |
| `api-key` | 仅命令行 | text | 任意字符串；仅命令行 |  | 无 | 要求 /v1/* 携带该密钥（Authorization: Bearer 或 x-api-key）。 | ★ 配置文件里写 api-key 会被拒绝（会留在进程列表里）。开放到网络时必须设置。 |
| `api-key-file` | 仅命令行 | path | 密钥文件路径；仅命令行 |  | 无 | 从文件第一行读取密钥，避免密钥出现在进程列表里。 |  |
| `allowed-host` | server 块 | list | 可重复；"*" 关闭 Host 检查 |  | 无 | 除监听地址外，还应答这些 Host 名字。 |  |
| `cors-origin` | server 块 | list | 可重复；形如 http://example.com |  | 无 | 允许这些来源的网页调用 /v1/*。 |  |
| `image-url-host` | server 块 | list | 可重复；HOST 或 HOST:PORT |  | 无 | 允许其他机器的请求引用该主机上的 http(s) 图片。 |  |
| `image-dir` | server 块 | list | 可重复；目录路径 |  | 无 | 允许其他机器的请求引用该目录下的图片文件。 |  |
| `image-remote-only` | server 块 | switch | true / false |  | false | 把本机请求也当作远程请求处理（只允许 data: URL 与上面两项白名单）。 |  |
| `max-payload-mib` | server 块 | int | MiB，≥1 | 1 – ∞ | 256 | 服务读取的最大请求体；超过返回 413。 |  |
| `model-cache-mib` | server 块 | int | MiB；0 = 关闭 | 0 – ∞ | 0 | 把路由器切走的模型停放在 RAM 里（所有停放模型合计上限），切回时是内存拷贝而不是重新读盘。（适用：需要两个及以上模型；仅 Linux） | ★ Windows 上会被拒绝启动。停放的模型占用 RAM，预算不足时按最近最少使用先结束。 |
| `lazy` | server 块 | switch | true / false |  | false | 启动时不加载模型，第一个请求到来时再加载；会丢掉 sidecar 图像编码器。 |  |
| `open` | server 块 | switch | true / false |  | false | 模型就绪后自动打开自带网页。 |  |
| `debug` | server 块 | switch | true / false |  | false | 每个请求一行日志并打印模型原始文本；同时打开引擎的解码间隙告警与飞行记录仪。 | ★ 会显著增加日志量与磁盘写入；排查问题时再开。 |
| `request-lines` | server 块 | switch | true / false |  | false | 把每个请求的摘要回显到 stdout（给只看得见输出的守护进程用）。 |  |
| `session-headers` | server 块 | text | 逗号分隔的 HTTP 头名 |  | 无 | 优先从这些请求头读取会话 id（决定请求落在哪个保持对话的槽位）。 |  |
| `force-call-on-reopen` | server 块 | switch | true / false |  | false | 对分块思考的模型：提供了工具却在说话/调用前开了第二个思考块时，关闭它并强制调用工具。 |  |
| `gbnf-grammar` | server 块 | enum | on / off | on / off | off | on：任何生成接口的请求都可以自带 GBNF 语法或 JSON schema 约束；off：这类请求返回 400。 |  |
| `more-samplers` | server 块 | enum | on / off | on / off | off | on：请求可以设置 tfs / typical / top_a / xtc / dynatemp / smoothing（需要 top_k 1–64）；off：返回 400。 |  |
| `totals-file` | server 块 | path | 文件路径；none / off = 不保存 |  | <配置>.totals.json | 跨重启保存请求数与 token 计数的位置。 |  |
| `cost-in` | server 块 | float | 美元/百万输入 token，≥0 | 0 – ∞ | 0 | 输入 token 单价，用于 totals 里的美元估算。 |  |
| `cost-out` | server 块 | float | 美元/百万输出 token，≥0 | 0 – ∞ | 0 | 输出 token 单价。 |  |
| `cost-cache-write` | server 块 | float | 美元/百万新写入 token，≥0 | 0 – ∞ | 同 cost-in | 新写入（cache write）输入 token 单价。 |  |
| `cost-cache-hit` | server 块 | float | 美元/百万复用 token，≥0 | 0 – ∞ | 同 cost-in | 复用（cache hit）输入 token 单价。 |  |
| `mock-engine` | server 块 | switch | true / false |  | false | 用脚本引擎代替真实模型（客户端联调与测试用），不需要 model。 |  |
| `script` | server 块 | list | 可重复；mock 引擎的回答 |  | 一句问候 | mock 引擎按顺序给出的回答，最后一条重复。 |  |
| `tokenizer` | server 块 | path | 目录 |  | pack/full/tokenizer | mock 引擎使用的分词器目录。 |  |
| `config` | 仅命令行 | path | 配置文件路径；仅命令行 |  | 无 | 指定配置文件。命令行优先于配置文件。 |  |
| `totals-reset` | 仅命令行 | switch | 仅命令行 |  | false | 启动时把累计计数清零（旧文件改名为 .prev.json）。 |  |

- `api-key`：只能通过命令行 --api-key 传入，控制台不代为写入配置文件。
- `api-key-file`：与 api-key 二选一。

## 模型与 GPU

模型文件、别名、显卡与多卡分工、加载/卸载策略（12 项）

| 参数 | 写在哪 | 类型 | 取值范围 / 格式 | 结构化范围 | 默认 | 作用 | 重要 |
|---|---|---|---|---|---|---|---|
| `model` | 模型条目 | path | .basalt 文件路径（相对配置文件或绝对） |  | 必填 | 模型文件：权重、分词器、对话模板、草稿器、视觉投影与默认采样都来自它。 | ★ 换模型文件 = 换整套权重与默认采样；路径不存在会在启动检查阶段直接失败。 |
| `alias` | 模型条目 | text | 任意字符串；两个条目不能相同 |  | 模型文件里的名字 | API 对外报告的模型名。 | ★ 客户端按这个名字选模型；重复的别名会让启动失败。 |
| `gpu` | 模型条目 / engine 块 | text | "0" / "0,1" / "all" |  | GPU 0 | 使用的显卡（按 nvidia-smi 编号），第一张是主卡。 | ★ 多卡可见却未指定时会打印一次告警；选错卡会直接改变显存预算与速度。 |
| `gpu-mode` | 模型条目 / engine 块 | enum | peer / split / tensor / pool（pool 仅服务模式） | peer / split / tensor / pool | 无 | 多卡如何协作：peer 主卡跑所有层、其余卡帮忙；split 按层切分；tensor 张量并行；pool 每卡一个副本。 | ★ 两张及以上卡时必填，只有一张卡时写了会报错；split 会改变自适应档位的默认值。 |
| `gpu-share` | 模型条目 / engine 块 | text | 如 "3,1"，每卡一个正数，顺序同 gpu |  | 按模式 | 各卡的相对份额。 |  |
| `peer-reserve-mib` | 引擎标志（engine 块或模型条目） | int | MiB | 0 – ∞ | 600 | 第二张卡在专家与提示缓冲之外保留的显存。（适用：多卡 peer） |  |
| `peer-exclusive` | 引擎标志（engine 块或模型条目） | switch | true / false / 留空自动 |  | 自动 | peer 卡上的专家只在它上面，不在 RAM 里再存一份（省 RAM）。（适用：Flash-Next 多卡） |  |
| `min-free-vram-mib` | 模型条目 / engine 块 | int | MiB | 0 – ∞ | 无 | 只有空闲显存达到这么多时才加载未加载的模型，否则返回 503。 |  |
| `idle-unload` | 模型条目 / engine 块 | float | 秒；不填 = 不卸载 | 0.0 – ∞ | 无 | 空闲这么久后卸载模型进程，把显存让给别的程序；下一个请求重新加载。 | ★ 卸载会结束进程，RAM 里的对话与专家副本都会丢；下一个请求要重新读盘加载。 |
| `idle-sleep` | 模型条目 / engine 块 | float | 秒；不填 = 不休眠 | 0.0 – ∞ | 无 | 空闲这么久后休眠：显存释放、RAM 保留，几秒内可唤醒。（适用：仅 Linux） |  |
| `fit-max-tokens` | 模型条目 / engine 块 | switch | true / false |  | false | 把 max_tokens 截到剩余上下文，而不是返回 400。 |  |
| `grammar` | 模型条目 / engine 块 | switch | true / false（--no-grammar） |  | true | 在引擎内部用语法约束工具调用与 JSON 格式（json_object / json_schema）。 | ★ 关掉后，其他 JSON 格式的请求会被直接拒绝（400）。 |

## 槽位与并发

同时在跑的请求数、KV 池、槽位内存（2 项）

| 参数 | 写在哪 | 类型 | 取值范围 / 格式 | 结构化范围 | 默认 | 作用 | 重要 |
|---|---|---|---|---|---|---|---|
| `max-running` | 模型条目 / engine 块 | int | 1–64 | 1 – 64 | 1 | 同时在跑的请求数上限（vLLM 的 max_num_seqs），其余排队。 | ★ 批处理窗口与槽位共享缓冲在启动时按它定尺寸，槽位越多预留内存越多；显存不够时实际槽位会更少（启动日志会说明），但上下文不会被缩小。 |
| `kv-pool` | 模型条目 / engine 块 | switch | true / false（--no-kv-pool） |  | true | 所有槽位从一个 KV 池按对话增长取用；关掉则每个槽位各自持有整个 max-context 的 KV。 | ★ 关闭需要 max-running ≥ 2，且 DeepSeek 不支持；N 个槽位就是 N 倍 KV 显存。 |

## 上下文与 KV

上下文长度、KV 精度与流式驻留、RoPE/YaRN 扩展（12 项）

| 参数 | 写在哪 | 类型 | 取值范围 / 格式 | 结构化范围 | 默认 | 作用 | 重要 |
|---|---|---|---|---|---|---|---|
| `max-context` | 引擎标志（engine 块或模型条目） | int | token 数；上限按模型（262144 / 1048576） | 1 – ∞ | 8192 | 最长上下文。每个槽位都能达到它，KV 缓存随它增长。 | ★ 显存与 RAM 占用随它线性增长；超过模型上限会在启动检查时被引擎拒绝。 |
| `kv` | 引擎标志（engine 块或模型条目） | enum | 按模型：fp16 / int8 / nvfp4 / q4_0 / k8v4 / k8v5 / fp8 | fp16 / int8 / nvfp4 / q4_0 / k8v4 / k8v5 / fp8 | 多数模型 fp16 | KV 存储精度。 | ★ 直接决定 KV 显存：int8 约为 fp16 的一半，nvfp4 约四分之一；每个模型只接受自己的取值，写错会启动失败。 |
| `kv-resident` | 引擎标志（engine 块或模型条目） | int | cell 数；0 = 全部常驻显存（部分模型最小 20480） | 0 – ∞ | 0 | 把 N 个 cell 的 KV 留在显存，其余放在锁页 RAM。 | ★ 省下的显存会变成专家槽位；流式读取会让解码变慢，输出不变。 |
| `rope-scaling` | 引擎标志（engine 块或模型条目） | enum | none / linear / yarn | none / linear / yarn | 模型自带，否则 none | 把上下文扩展到训练长度之外。（适用：Flash-Next、Qwen3.8-27B） |  |
| `rope-scale` | 引擎标志（engine 块或模型条目） | float | 倍数 | 0.0 – ∞ | 模型自带，否则 1 | linear / yarn 的扩展倍数。（适用：Flash-Next、Qwen3.8-27B） |  |
| `rope-freq-base` | 引擎标志（engine 块或模型条目） | float | 0 = 用模型自带 | 0.0 – ∞ | 0 | RoPE 原始频率基数；除非清楚否则保持 0。（适用：Flash-Next、Qwen3.8-27B） |  |
| `rope-freq-scale` | 引擎标志（engine 块或模型条目） | float | 0 = 1/rope-scale | 0.0 – ∞ | 0 | RoPE 角度缩放；除非清楚否则保持 0。（适用：Flash-Next、Qwen3.8-27B） |  |
| `yarn-orig-ctx` | 引擎标志（engine 块或模型条目） | int | 0 = 模型自带的 262144 | 0 – ∞ | 0 | YaRN 校正所针对的原始训练上下文。（适用：Flash-Next、Qwen3.8-27B） |  |
| `yarn-ext-factor` | 引擎标志（engine 块或模型条目） | float | -1 = 自动 | -1.0 – ∞ | -1 | YaRN 外推因子。（适用：Flash-Next、Qwen3.8-27B） |  |
| `yarn-attn-factor` | 引擎标志（engine 块或模型条目） | float | 数字 |  | 1 | YaRN 注意力缩放因子。（适用：Flash-Next、Qwen3.8-27B） |  |
| `yarn-beta-fast` | 引擎标志（engine 块或模型条目） | float | 数字 | 0.0 – ∞ | 32 | YaRN 高频 beta。（适用：Flash-Next、Qwen3.8-27B） |  |
| `yarn-beta-slow` | 引擎标志（engine 块或模型条目） | float | 数字 | 0.0 – ∞ | 1 | YaRN 低频 beta。（适用：Flash-Next、Qwen3.8-27B） |  |

## 专家缓存与内存

显存保留、RAM 常驻、专家档位、自适应轮换、n-gram 表（23 项）

| 参数 | 写在哪 | 类型 | 取值范围 / 格式 | 结构化范围 | 默认 | 作用 | 重要 |
|---|---|---|---|---|---|---|---|
| `vram-reserve-mib` | 引擎标志（engine 块或模型条目） | int | MiB；0 也有效，低于模型下限会被抬到下限 | 0 – ∞ | 各模型自带余量 | 主卡为计算图、临时缓冲与输出头保留的显存。 | ★ 调大 → 专家缓存变小、更慢但更稳；调小 → 可能 OOM 或启动失败。Windows 下限 256 MiB。 |
| `resident-experts` | 引擎标志（engine 块或模型条目） | switch | true / false |  | 有专家档位时为 true | 把 GPU 放不下的专家留在锁页 RAM 里；RAM 不够时退回文件映射。（适用：Flash-Next / Qwen4-35B-A3B） | ★ 决定专家是走 RAM 还是走 SSD：直接决定提示读取与解码速度，也决定 RAM 占用。 |
| `resident-budget-gib` | 引擎标志（engine 块或模型条目） | float | GiB；留空 = 自动 | 0.0 – ∞ | 自动 | RAM 里最多放多少 GiB 专家（最热的优先）。 | ★ 预算低于 RAM 下限会被拒绝并给出最大安全值。 |
| `mmap-experts` | 引擎标志（engine 块或模型条目） | switch | true / false |  | false | 用文件映射代替 RAM 副本。（适用：Flash-Next） |  |
| `shared-expert-arena` | 引擎标志（engine 块或模型条目） | path | 文件路径（放 /dev/shm） |  | 关闭 | 跨进程共享的常驻竞技场文件。（适用：Flash-Next） |  |
| `expert-profile` | 引擎标志（engine 块或模型条目） | path | data/profiles/<架构>-<层>x<专家>.prof |  | 引擎自带 | 启动时哪些专家在显存里。 | ★ 档位与模型不匹配会放置错专家，表现为启动后命中率低、速度慢。 |
| `expert-profile-save` | 引擎标志（engine 块或模型条目） | path | 文件路径 |  | 关闭 | 退出时与定期保存学到的专家布局，下次启动按它放置。（适用：Flash-Next） |  |
| `expert-profile-save-every` | 引擎标志（engine 块或模型条目） | int | 分钟；0 = 仅退出时 | 0 – ∞ | 10 | 专家布局保存周期。（适用：Flash-Next） |  |
| `resident-cpu-experts` | 引擎标志（engine 块或模型条目） | switch | true / false |  | 由 resident-experts 隐含 | 配合 mmap：把 GPU 缓存没持有的专家留在普通 RAM 里。（适用：Flash-Next） |  |
| `vram-elastic` | 引擎标志（engine 块或模型条目） | switch | true / false |  | false | 把专家缓存分段持有，使 POST /v1/vram 可以在请求之间把显存借出再收回。 | ★ 这是运行时调显存的前提；不开的话 vram-reserve-mib 只能重启生效。 |
| `vram-segment-mib` | 引擎标志（engine 块或模型条目） | int | MiB，≥64 | 64 – ∞ | 512 | vram-elastic 的分段大小。（适用：Flash-Next） |  |
| `ple-io` | 引擎标志（engine 块或模型条目） | enum | direct / ram | direct / ram | direct | n-gram 表的读取方式：direct 走 SSD 4 KiB 读、不占 RAM；ram 启动时整表锁进 RAM。（适用：Qwen4-35B-A3B、DeepSeek、Hy4-flash） | ★ 机械硬盘必须用 ram；ram 读得更快但吃掉对应 RAM。 |
| `ple-row-cache` | 引擎标志（engine 块或模型条目） | int | 行数；0 = 关闭 | 0 – ∞ | 1048576 | 已取回的 n-gram 行的有界缓存（每行 90 字节）。（适用：Qwen4-35B-A3B） |  |
| `ple-inflight` | 引擎标志（engine 块或模型条目） | int | ≥1 | 1 – ∞ | 256 | ple-io direct 时未完成的 SSD 读数量。（适用：Qwen4-35B-A3B） |  |
| `expert-cache` | 引擎标志（engine 块或模型条目） | auto-int | auto 或具体数量 | 0 – ∞ | auto | 常驻显存的专家数量。auto 取权重、会话与保留显存之后放得下的量。 | ★ 写死数量时，放不下就拒绝启动（给出放得下多少、空闲显存、保留值），不会被悄悄裁剪。 |
| `ram-reserve-mib` | 引擎标志（engine 块或模型条目） | int | MiB；0 = 不保留并关闭守卫 | 0 – ∞ | 2048 | 给系统其余部分留出的 RAM。 | ★ 专家各层只能用它之上的部分；设 0 会关掉 RAM 守卫，可能把系统挤到换页。 |
| `adapt-every` | 引擎标志（engine 块或模型条目） | int | 窗口数；0 = 关闭自适应 | 0 – ∞ | 服务 1，split 4 | 每 N 个解码窗口做一轮自适应专家换入。（适用：Flash-Next） | ★ 轮次越少越省链路带宽，但话题切换或新引擎要等更久；不同的值会改变专家放置，从而改变输出。 |
| `adapt-swaps` | 引擎标志（engine 块或模型条目） | int | 专家数；0 = 关闭 | 0 – ∞ | 96 | 一轮最多换入主卡的专家数。（适用：Flash-Next） | ★ 大轮次追得快但搬运更多字节（约 2.6 MiB/NVFP4 专家每向）；RAM 副本要留 4 倍 N 的空位。 |
| `peer-adapt-swaps` | 引擎标志（engine 块或模型条目） | int | 专家数；0 = 冻结 peer 层 | 0 – ∞ | 同 adapt-swaps | 一轮换入 peer 卡的专家数。（适用：Flash-Next 多卡） |  |
| `adapt-decay` | 引擎标志（engine 块或模型条目） | float | 0–1 | 0.0 – 1.0 | 0.85（split 0.7） | 每轮之后路由计数的衰减因子。（适用：Flash-Next） | ★ 越低越快跟随话题变化，越高越保持长期布局。 |
| `pool-workers` | 引擎标志（engine 块或模型条目） | int | 线程数；留空自动 | 1 – ∞ | 物理核减一 | CPU 专家池的工作线程数。 |  |
| `pool-affinity` | 引擎标志（engine 块或模型条目） | enum | all / auto / p-cores | all / auto / p-cores | auto | 按哪些核心来定工作池大小（线程不绑核）。 |  |
| `stall-seconds` | 引擎标志（engine 块或模型条目） | int | 秒；0 = 永不 | 0 – ∞ | 60 | 被服务的请求心跳停止这么久就结束引擎进程，让服务重启它。 | ★ 设太小会在读取 SSD 专家的慢层上误杀正在工作的引擎；设太大则卡死的内核会一直占着显卡。 |

## 提示处理

预填充分块、CPU 分担、短读（4 项）

| 参数 | 写在哪 | 类型 | 取值范围 / 格式 | 结构化范围 | 默认 | 作用 | 重要 |
|---|---|---|---|---|---|---|---|
| `prefill` | 引擎标志（engine 块或模型条目） | auto-int | auto / auto:8192 / auto:16384 / auto:32768 / 具体 token 数 | 0 – ∞ | auto | 提示分块大小。（适用：Flash-Next） | ★ 分块越大吞吐越高但占更多专家缓存；受专家缓存能借出的槽位限制。 |
| `prefill-cpu-share` | 引擎标志（engine 块或模型条目） | float | 0–1 | 0.0 – 1.0 | 0.6 | 流式读取的提示专家里由 CPU 计算的比例（固定值，输出可复现）。（适用：Flash-Next） | ★ 0 = 全部由 GPU 流式读取；弱 CPU 适合调低。 |
| `short-read` | 引擎标志（engine 块或模型条目） | int | token 数；0 = 关闭 | 0 – ∞ | 64 | 至多 N 个新 token 的片段走解码窗口读取。（适用：Flash-Next） |  |
| `no-prompt-skip` | 引擎标志（engine 块或模型条目） | switch | true / false |  | false | 每一行都跑完每一层（更慢，数学结果相同）。（适用：DeepSeek） |  |

## 草稿与推测解码

推测窗口、草稿器、有损加速开关、脚本过滤（11 项）

| 参数 | 写在哪 | 类型 | 取值范围 / 格式 | 结构化范围 | 默认 | 作用 | 重要 |
|---|---|---|---|---|---|---|---|
| `spec` | 引擎标志（engine 块或模型条目） | int | 窗口 token 数；0 或 1 关闭 | 0 – ∞ | 按草稿器（MTP 8 / DSpark 6 / 27B 16） | 推测解码的验证窗口大小。 | ★ 窗口越大潜在越快，但每窗口验证成本更高；关闭后输出与开启时完全一致（除非开了有损开关）。 |
| `drafter` | 引擎标志（engine 块或模型条目） | enum | dflash2 / mtp / dmtp | dflash2 / mtp / dmtp | 单卡 dflash2，多卡 mtp | 同时带 MTP 与 DFlash 2 的模型包用哪个草稿器。（适用：Qwen4-35B-A3B） |  |
| `draft-vocab` | 引擎标志（engine 块或模型条目） | path | 词表文件或 none |  | data/draft-vocab/inkling2-dflash2.txt | DFlash 2 草稿器打分的 token 列表；none = 整个词表。（适用：Inkling 2 Mini） |  |
| `draft-experts` | 引擎标志（engine 块或模型条目） | enum | 32 / 64 / 96 / 128 / 0（全部） | 32 / 64 / 96 / 128 / 0 | 32 | DSpark 草稿器每个阶段保留的专家数。（适用：DeepSeek） |  |
| `suffix-draft` | 引擎标志（engine 块或模型条目） | int | token 数；0 = 只用草稿器 | 0 – ∞ | 3 | 提示查找：从上下文中更早出现的、至少 N 个 token 的重复片段填充窗口。（适用：Flash-Next、Qwen3.8-27B） |  |
| `mtp-max-t` | 引擎标志（engine 块或模型条目） | int | 0 = 同 spec | 0 – ∞ | 0 | 限制 MTP 自己的窗口长度。（适用：Flash-Next） |  |
| `mtp-window` | 引擎标志（engine 块或模型条目） | int | cell 数；0 = 全部 | 0 – ∞ | 32768 | MTP 草稿器只看最近 N 个 cell。（适用：Qwen3.8-Flash-Next、Qwen4-35B-A3B） |  |
| `relaxed-drafting` | 引擎标志（engine 块或模型条目） | auto-int | true 或 0–1 的概率阈值 | 0.0 – 1.0 | 关闭 | 【会改变输出】采样时保留目标模型给到概率 P 及以上的草稿。（适用：Flash-Next） | ★ 更快，但不再是精确采样分布；贪心、logit_bias、JSON 与工具调用仍然精确。 |
| `route-tail-skip` | 引擎标志（engine 块或模型条目） | auto-int | true 或 1–9 的排名 R | 1 – 9 | 关闭 | 【会改变输出】当某个专家在每个窗口条目里排名都不高于 R 且没有 GPU 持有它时跳过。（适用：Flash-Next） | ★ 更快但精度低于原模型；需要设备侧 MoE 尾部。 |
| `route-prior` | 引擎标志（engine 块或模型条目） | auto-int | true 或 0–16 的 LAMBDA | 0 – 16 | 关闭 | 【会改变输出】给被持有的专家的路由 logits 加 LAMBDA。（适用：Flash-Next） | ★ 更快但精度低于原模型；需要设备侧 MoE 尾部。 |
| `script-filter` | 引擎标志（engine 块或模型条目） | enum | off / auto / ban-cjk | off / auto / ban-cjk | off | 抑制跨语言脚本泄漏（CJK、谚文、假名、西里尔、泰、阿拉伯、希伯来、天城文）。 | ★ auto 会对提示里没有的脚本施加 -10 logit 惩罚并自适应解锁；ban-cjk 连中文提示也硬禁 CJK/谚文。命中时多一次掩码重绘。 |

## 会话缓存

检查点、RAM 停放、磁盘层（16 项）

| 参数 | 写在哪 | 类型 | 取值范围 / 格式 | 结构化范围 | 默认 | 作用 | 重要 |
|---|---|---|---|---|---|---|---|
| `prompt-cache` | 引擎标志（engine 块或模型条目） | int | 检查点个数；0 = 每次从头读提示 | 0 – ∞ | 6 | 每个对话保留的检查点数量（Flash-Next 上每个约 118 MB RAM）。 | ★ 越多越省重复读取，但直接吃 RAM。 |
| `checkpoint-pool-mib` | 引擎标志（engine 块或模型条目） | int | MiB；低于两个检查点会拒绝启动 | 0 – ∞ | 4096 | 所有槽位的检查点共享的锁页 RAM。 | ★ 启动时就持有；被 RAM 上限压到两个以下时会被关闭并告警。 |
| `prompt-cache-every` | 引擎标志（engine 块或模型条目） | int | token 数；0 = 关闭 | 0 – ∞ | 16384 | 每读 N 个新 token 也做一次检查点（仅 RAM）。（适用：Flash-Next） |  |
| `prompt-cache-root` | 引擎标志（engine 块或模型条目） | int | token 数；0 = 从不 | 0 – ∞ | 2048 | 系统提示至少这么长时，在它结尾做检查点。 |  |
| `turn-token` | 引擎标志（engine 块或模型条目） | int | token id | 0 – ∞ | 248045 | 开启对话轮的那个 token；检查点落在最后一个上。 |  |
| `tail-role-token` | 引擎标志（engine 块或模型条目） | int | token id；-1 = 关闭 | -1 – ∞ | -1 | 以该 token 开头的短尾轮会让检查点保持在它前面。 |  |
| `conversation-cache-mib` | 引擎标志（engine 块或模型条目） | int | MiB；0 = 关闭 | 0 – ∞ | 0 | 停放对话的 RAM 预算（不含空闲槽位自己的）。 | ★ 停放总量 = 该预算 + max(预算, 每槽一张镜像)；预算不足时按淘汰策略丢对话。 |
| `conversation-cache-prefault-mib` | 引擎标志（engine 块或模型条目） | int | MiB；0 = 关闭 | 0 – ∞ | 0 | 为对话停放预热主机缓冲的后台预算。 |  |
| `conversation-cache-slots` | 引擎标志（engine 块或模型条目） | int | 个数 | 0 – ∞ | 4 | 最多停放多少个对话（不含空闲槽位自己的）。 |  |
| `conversation-cache-min-free-mib` | 引擎标志（engine 块或模型条目） | int | MiB | 0 – ∞ | 2560 | 停放时保持空闲的物理 RAM。 |  |
| `conversation-cache-min-tokens` | 引擎标志（engine 块或模型条目） | int | token 数 | 0 – ∞ | 0 | 只停放至少这么长的对话。 |  |
| `conversation-cache-eviction` | 引擎标志（engine 块或模型条目） | enum | lru / value | lru / value | lru | RAM 吃紧时先淘汰谁：最久未用，或每 MiB 节省最少提示读取的那个。 |  |
| `conversation-cache-disk-mib` | 引擎标志（engine 块或模型条目） | int | MiB；0 = 关闭 | 0 – ∞ | 0 | 把对话停放到磁盘的预算。 | ★ 开启后重启也能读回对话；写入时磁盘至少留 4 GiB 空闲，预算按最近最少使用淘汰。 |
| `conversation-cache-disk-queue-mib` | 引擎标志（engine 块或模型条目） | int | MiB | 0 – ∞ | 4096 | 正在写盘的对话同时最多占多少 RAM；超过这个大小的对话不写盘。 |  |
| `conversation-cache-disk-min-tokens` | 引擎标志（engine 块或模型条目） | int | token 数 | 0 – ∞ | 模型下限（多数 8192） | 只把至少这么长的对话写盘（RAM 停放不受影响）。 |  |
| `conversation-cache-dir` | 引擎标志（engine 块或模型条目） | path | 目录 |  | 模型缓存目录 | 磁盘层的存放目录。 |  |

## 视觉与视频

图像输入、编码器位置、视频 token 预算（4 项）

| 参数 | 写在哪 | 类型 | 取值范围 / 格式 | 结构化范围 | 默认 | 作用 | 重要 |
|---|---|---|---|---|---|---|---|
| `vision` | 模型条目 / engine 块 | enum | off / dynamic / cpu / GPU 编号 | off / dynamic / cpu | off | 图像输入。dynamic 在引擎内借用专家缓存槽位；GPU 编号在对应卡上跑 sidecar 编码器；cpu 很慢。 | ★ 需要模型带视觉投影；每张图上限 32 MiB / 64 百万像素；GPU 编号会常驻占用那张卡的显存。 |
| `vision-exe` | 模型条目 / engine 块 | path | 可执行文件路径 |  | 引擎同目录的 basalt-vision | sidecar 图像编码器可执行文件。 |  |
| `media-cache` | 模型条目 / engine 块 | switch | true / false |  | false | vision dynamic 时复用内存中的图像嵌入。 |  |
| `video-max-tokens` | 模型条目 / engine 块 | int | 64–262144 | 64 – 262144 | 模型自带预算，否则 8192 | 一个视频在所有帧上最多占用的图像 token。 |  |

## 采样默认值

请求未指定时生效的采样默认值（19 项）

| 参数 | 写在哪 | 类型 | 取值范围 / 格式 | 结构化范围 | 默认 | 作用 | 重要 |
|---|---|---|---|---|---|---|---|
| `temperature` | 模型条目 / engine 块 | float | ≥0；0 = 贪心 | 0.0 – ∞ | 模型文件，否则引擎默认 | 请求未指定时的默认温度。 | ★ 0 是贪心；贪心请求在任何其他设置下都保持精确。 |
| `top-p` | 模型条目 / engine 块 | float | 0 < 值 ≤ 1；1 = 关闭 | ＞0.0 – 1.0 | 模型文件 | 核采样截断。 |  |
| `top-k` | 模型条目 / engine 块 | int | ≥0；0 或 -1 = 关闭 | -1 – ∞ | 模型文件 | 保留最可能的 K 个 token。 |  |
| `min-p` | 模型条目 / engine 块 | float | 0–1；0 = 关闭 | 0.0 – 1.0 | 模型文件 | 丢弃概率低于 min_p × 最高概率的 token。 |  |
| `presence-penalty` | 模型条目 / engine 块 | float | 任意数字；0 = 关闭 |  | 模型文件 | 对窗口内出现过的 token 施加固定惩罚。 |  |
| `frequency-penalty` | 模型条目 / engine 块 | float | 任意数字；0 = 关闭 |  | 模型文件 | 按出现次数增长的惩罚。 |  |
| `repetition-penalty` | 模型条目 / engine 块 | float | >0；1 = 关闭 | ＞0.0 – ∞ | 模型文件 | 对出现过的 token 的乘法惩罚。 |  |
| `penalty-last-n` | 模型条目 / engine 块 | int | 0–4096 | 0 – 4096 | 64 | 惩罚回看的窗口长度（引擎上限 4096）。 |  |
| `seed` | 模型条目 / engine 块 | int | 整数 |  | 模型文件 | 固定随机抽取，让采样回复可复现。 |  |
| `tfs` | server 块 | float | 0–1；0 或 1 = 关闭 | 0.0 – 1.0 | 关闭 | 尾自由采样；需要 top_k 1–64 与 more-samplers on。 |  |
| `typical` | server 块 | float | 0–1；0 或 1 = 关闭 | 0.0 – 1.0 | 关闭 | 局部典型采样；需要 top_k 1–64 与 more-samplers on。 |  |
| `top-a` | server 块 | float | 0–1；0 = 关闭 | 0.0 – 1.0 | 关闭 | 保留 p ≥ top_a × p_max² 的 token；需要 top_k 1–64 与 more-samplers on。 |  |
| `xtc-threshold` | server 块 | float | 0–0.5 | 0.0 – 0.5 | 0 | XTC 的丢弃阈值；需要 more-samplers on。 |  |
| `xtc-probability` | server 块 | float | 0–1；0 = 关闭 | 0.0 – 1.0 | 0 | XTC 的丢弃概率；需要 more-samplers on。 |  |
| `dynatemp-min` | server 块 | float | ≥0 | 0 – ∞ | 关闭 | 动态温度下限（与 max 相等时关闭）；需要 more-samplers on。 |  |
| `dynatemp-max` | server 块 | float | ≥0 | 0 – ∞ | 关闭 | 动态温度上限；需要 more-samplers on。 |  |
| `dynatemp-exponent` | server 块 | float | ≥0 | 0 – ∞ | 关闭 | 动态温度的熵指数；需要 more-samplers on。 |  |
| `smoothing-factor` | server 块 | float | ≥0；0 = 关闭 | 0 – ∞ | 0 | koboldcpp 平滑强度；需要 top_k 1–64 与 more-samplers on。 |  |
| `smoothing-curve` | server 块 | float | 任意数字 |  | 关闭 | koboldcpp 平滑曲线；需要 more-samplers on。 |  |

## 思考与推理

推理强度、思考预算、思考循环与答案预留（5 项）

| 参数 | 写在哪 | 类型 | 取值范围 / 格式 | 结构化范围 | 默认 | 作用 | 重要 |
|---|---|---|---|---|---|---|---|
| `reasoning-effort` | 模型条目 / engine 块 | enum | none / low / medium / high / xhigh / max | none / low / medium / high / xhigh / max | 不设置（用模板默认） | 请求未指定时的默认推理强度。 | ★ 直接决定思考长度与 token 成本；DeepSeek 会把 medium 渲染成 high。 |
| `reasoning-budget-tokens` | 模型条目 / engine 块 | int | ≥0；0 = 不限 | 0 – ∞ | 0 | 请求未指定时的默认思考预算（到预算就收尾并开始回答）。 |  |
| `thinking-loop-tokens` | 模型条目 / engine 块 | int | ≥0；0 = 关闭 | 0 – ∞ | 256 | 思考里同一个 token 连续重复这么多次就结束思考、开始回答。 |  |
| `thinking-max-codeblocks` | 模型条目 / engine 块 | int | ≥0；0 = 关闭 | 0 – ∞ | 0 | 思考里完成这么多个围栏代码块后结束思考（6–8 可止住反复改写草稿的循环）。 |  |
| `answer-room` | 模型条目 / engine 块 | auto-int | auto 或整数（0 = 不预留） | 0 – ∞ | auto | 为收尾思考与答案预留的输出 token。 | ★ auto = min(max(512, 上限/4), 上限/2)；设得太小会让答案被截断。 |

## 控制向量

残差流上的 GGUF 控制向量（5 项）

| 参数 | 写在哪 | 类型 | 取值范围 / 格式 | 结构化范围 | 默认 | 作用 | 重要 |
|---|---|---|---|---|---|---|---|
| `control-vector` | 引擎标志（engine 块或模型条目） | path | GGUF 文件路径 |  | 关闭 | 加到残差流上的控制向量（缩放 1）。（适用：Flash-Next） |  |
| `control-vector-scaled` | 引擎标志（engine 块或模型条目） | text | FILE:SCALE[,...] |  | 关闭 | 带缩放的控制向量列表。（适用：Flash-Next） |  |
| `control-vector-layer-range` | 引擎标志（engine 块或模型条目） | list | 两个整数 A B（含端点） |  | 1 到最后一层 | 控制向量作用的层范围。（适用：Flash-Next） |  |
| `cvec-mode` | 引擎标志（engine 块或模型条目） | enum | add / project | add / project | add | add：h += s·v；project：h -= s(h·v)v。（适用：Flash-Next） |  |
| `cvec-dir` | 引擎标志（engine 块或模型条目） | text | per-layer 或 single:L |  | per-layer | 每层用自己的方向，或所有层都用第 L 层的方向。（适用：Flash-Next） |  |

## 诊断与测量

默认关闭的测量/调试/复现开关（27 项）

| 参数 | 写在哪 | 类型 | 取值范围 / 格式 | 结构化范围 | 默认 | 作用 | 重要 |
|---|---|---|---|---|---|---|---|
| `profile` | 引擎标志（engine 块或模型条目） | switch | true / false |  | 关闭 | 打印每个请求的 GPU 阶段耗时（不能用于 A/B 计时）。 |  |
| `wait-stats` | 引擎标志（engine 块或模型条目） | switch | true / false |  | 关闭 | 打印解码循环里主机等待时间。 |  |
| `gap-warnings` | 引擎标志（engine 块或模型条目） | text | N 毫秒 或 all |  | 关闭（debug 时 50） | 解码间隙超过 N 毫秒就打印一行告警并说明原因（每小时最多 1000 行）。 |  |
| `trace-ring` | 引擎标志（engine 块或模型条目） | int | 秒；最多 60 | 0 – 60 | 关闭（debug 时 10） | 飞行记录仪：在 RAM 里保留最近 N 秒的跟踪事件，POST /v1/trace 导出。 |  |
| `trace-dir` | 引擎标志（engine 块或模型条目） | path | 目录 |  | basalt-traces | 跟踪导出文件的目录。 |  |
| `trace-gap-ms` | 引擎标志（engine 块或模型条目） | int | 毫秒 | 0 – ∞ | 关闭 | 解码间隙达到该值时自动导出一次飞行记录（每分钟最多一次）。 |  |
| `decode-timing` | 引擎标志（engine 块或模型条目） | switch | true / false |  | 关闭 | 打印解码窗口、主机阶段与自适应换入字节数。（适用：Qwen4） |  |
| `draft-log` | 引擎标志（engine 块或模型条目） | path | 文件路径 |  | 关闭 | 每个验证窗口写一行（宽度、接受数、耗时）。 |  |
| `reproducible` | 引擎标志（engine 块或模型条目） | switch | true / false |  | 关闭 | 用固定成本代替实测时间来决策，让贪心请求可逐字复现（基准测试用）。 | ★ 会改变专家走 GPU 还是 CPU 的路径（不改算术），因此比默认慢。 |
| `ppl-base` | 引擎标志（engine 块或模型条目） | path | 文件路径 |  | 关闭 | ppl= 请求用的 llama.cpp KL 基准文件。 |  |
| `ppl-out` | 引擎标志（engine 块或模型条目） | path | 文件路径 |  | 关闭 | ppl= 与 score= 请求写出的逐行结果文件。 |  |
| `ple-delay-us` | 引擎标志（engine 块或模型条目） | int | 微秒 | 0 – ∞ | 0 | 故障注入：每次 n-gram 行读取至少耗时 U 微秒。 |  |
| `exp` | 引擎标志（engine 块或模型条目） | text | NAME=VALUE[,...] |  | 无 | 实验开关（如 concur9_logit_hash=1、spec_log=1、host_ev=1），不保证稳定。 |  |
| `diag-tier-frozen` | 引擎标志（engine 块或模型条目） | switch | true / false |  | 关闭 | 专家档位不做总线取回与提升，加载后不再变化（复现/二分用）。 |  |
| `diag-tier-ram` | 引擎标志（engine 块或模型条目） | int | 每层专家数 | 0 – ∞ | 关闭 | RAM 层每层固定持有 N 个专家。 |  |
| `diag-tier-vram` | 引擎标志（engine 块或模型条目） | int | 每层专家数 | 0 – ∞ | 关闭 | 显存层每层最多持有 N 个专家。 |  |
| `diag-main-card-bits` | 引擎标志（engine 块或模型条目） | switch | true / false |  | 关闭 | 让其他卡的阶段用主卡的 cuBLAS 算法与 SM 数规划（逐位对齐主卡，牺牲一点预填充速度）。 |  |
| `diag-fixed-experts` | 引擎标志（engine 块或模型条目） | switch | true / false |  | 关闭 | 提示的专家全部在 GPU 上跑、窗口验证器看不到显存里的专家（用于比对两种放置）。 |  |
| `diag-gpu-cut` | 引擎标志（engine 块或模型条目） | int | 层号 | 0 – ∞ | 按份额 | split 模式下第二张卡的起始层。 |  |
| `diag-gpu-same` | 引擎标志（engine 块或模型条目） | switch | true / false |  | 关闭 | split 的两个阶段都跑在 GPU 0（参考实现）。 |  |
| `diag-drafter-gpu` | 引擎标志（engine 块或模型条目） | int | GPU 编号 | 0 – ∞ | 主卡 | DeepSeek 草稿器跑在哪张卡。 |  |
| `force-zero-doorbell` | 引擎标志（engine 块或模型条目） | switch | true / false |  | 关闭 | 调度测试：每个解码窗口走零门铃图，输出按设计是错的。 |  |
| `no-pool` | 引擎标志（engine 块或模型条目） | switch | true / false |  | 关闭 | 跳过 CPU 专家池（GPU-only 下限）。 |  |
| `vision-external` | 引擎标志（engine 块或模型条目） | switch | true / false |  | 关闭 | 服务接受来自 basalt-vision 的图像嵌入（GENI 请求）。 |  |
| `image-pad-id` | 引擎标志（engine 块或模型条目） | int | token id | 0 – ∞ | 模型自带 | 提示里代表图像行的 token。 |  |
| `eos-ids` | 引擎标志（engine 块或模型条目） | text | 逗号分隔 token id |  | 模型自带 | 结束轮次的 token id 列表。 |  |
| `dmtp-weights` | 引擎标志（engine 块或模型条目） | path | 文件路径 |  | 关闭 | dmtp 草稿器权重文件。 |  |

## 一次性 / 基准测试标志（不写进 serve 配置）

| 标志 | 作用 |
|---|---|
| `--tokens` | 一次性生成的提示 token id 列表 |
| `--tokens-file` | 预分词的提示文件 |
| `--max-new` | 一次性生成的 token 数（默认 16） |
| `--greedy` | 一次性生成用 argmax |
| `--stop-eos` | 遇到结束轮次 token 就停 |
| `--image` | 一次性提示里的图片 |
| `--image-at` | 图片嵌入插在提示的哪个位置 |
| `--list-flags` | 打印这份二进制接受的标志并退出 |
| `--gpu-plan` | 打印 GPU 选择（JSON）并退出 |
| `--serve` | 引擎常驻并从 stdin 接请求（服务模式） |
| `--help` | 打印帮助 |
| `--version` | 打印引擎版本 |
| `--no-capture` | 直接跑层而不是重放图 |
| `--stage-timing` | 按 kernel 数统计各阶段占比 |
| `--graph-only` | 只重放每层的 pre 图（不是 GPU 下限） |
| `--gpu-only-full` | 重放全部图与输出头（真正的每 token GPU 下限） |
| `--gpu-stages` | 分三段计时并打印后退出 |
| `--stats` | 打印每 token 墙钟时间与各阶段细分 |
| `--dump-residual` | 写出最终残差 R（f32） |
| `--dump-mixed` | 写出注意力后的残差 |
| `--dump-final-r` | 写出头部输入 |
| `--dump-routing` | 写出每层每位置的路由专家与权重 |
| `--spec-oracle` | 从期望续写生成草稿（验证精确性测试） |
| `--spec-corrupt` | 每 N 个草稿替换成错误 token |
| `--prefill-until` | 前 P 个提示位置批处理，其余教师强制 |
| `--diag-batch-check` | 多会话批处理逐位比对 |
| `--diag-gpu-check` | 多卡逐步 logits 记录与比对 |
| `--diag-gpu-ref` | 参考运行的 logits 文件 |
| `--diag-gpu-trace` | 记录每步 logits 的文件 |
| `--diag-dump` | 写出草稿器块转储 |
| `--diag-logits` | 写出每行 logits（f32） |
| `--diag-serial-prompt` | 提示按每 token 一步走解码路径 |
| `--diag-rows` | 按固定行数窗口读提示 |
| `--diag-tree-verify` | 把链式窗口也跑成树形窗口并比对 |
| `--diag-teacher` | 教师强制并统计不同选择 |
| `--gpu-only-full` | 重放全部图与输出头 |
| `--pack` | 把模型打包成 .basalt 文件（一次性工具） |

## 环境变量

| 变量 | 作用 |
|---|---|
| `CUDA_VISIBLE_DEVICES` | 收窄引擎可见的显卡；gpu 编号在这个列表里计 |
| `CUBLAS_WORKSPACE_CONFIG` | 未设置时 qwen4exp 适配器自设 :16:8 |
| `NO_COLOR` | 关闭服务控制台的彩色错误与告警行 |
| `BASALT_I8_RASTER` | int8 提示 GEMM 的光栅分组 |
| `BASALT_QSA_UNION_CAP` | 稀疏注意力 union kernel 的块上限（扫参用） |
| `BASALT_QSA_DUMP` | 把每个提示块的稀疏注意力选择追加到该文件 |
| `BASALT_EXP_DRAFT_COST` | 1：批处理轮次按草稿成本模型计价（实验开关） |
