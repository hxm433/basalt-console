# 把控制台源码与安装包推到 GitHub（一次性把剩下的大文件补齐）
#
# 为什么需要它：网页版前端的 index.html（约 130 KB）、后端 console.py（约 65 KB）、
# 参数目录 catalog.py（约 48 KB）体积超过"按文件逐个上传"的单次上限，
# 用 git 推最省事。先登录一次，之后重跑本脚本即可增量更新。
#
# 用法（两种，任选）：
#   A) 有令牌：到 https://github.com/settings/tokens 建一个 classic token（勾 repo），然后
#        $env:GH_TOKEN="ghp_xxx"; powershell -ExecutionPolicy Bypass -File dist\push-to-github.ps1
#   B) 已登录 gh（gh auth login 能走通时）：
#        powershell -ExecutionPolicy Bypass -File dist\push-to-github.ps1
#
# 做的事：克隆仓库 → 用本机文件覆盖 console/ 与 dist/ → 提交推送 → 建 Release 并挂上安装包。

$ErrorActionPreference = "Stop"
$repo  = Split-Path -Parent $PSScriptRoot          # 引擎目录下这一层
$owner = "hxm433"
$name  = "basalt-console"
$tag   = "v0.1"

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { throw "没装 GitHub CLI：winget install GitHub.cli" }
if (-not $env:GH_TOKEN) { $env:GH_TOKEN = $env:GITHUB_TOKEN }
if (-not $env:GH_TOKEN) {
  gh auth status 2>&1 | Out-Null
  if ($LASTEXITCODE -ne 0) { throw "既没有 GH_TOKEN 也没登录 gh。看本文件开头的用法 A。" }
}

$tmp = Join-Path $env:TEMP ("basalt-console-push-" + [guid]::NewGuid().ToString("n"))
gh repo clone "$owner/$name" $tmp -- --depth 1 | Out-Null

# 运行时要用的文件（其余如 logs/、memory.json、python.path 属于本机状态，不推）
$copy = @(
  "console/console.py", "console/catalog.py", "console/live.py", "console/updater.py", "console/engine_update.py",
  "console/web/index.html",
  "console/README.md", "console/PARAMETERS.md",
  "console/shell/basalt-console.ico",
  "console/shell/BasaltConsole.cs", "console/shell/app.manifest",
  "console/shell/BasaltConsole.exe.config", "console/shell/build-shell.ps1",
  "console/start-console.bat",
  "dist/build-installer.ps1", "dist/installer/Installer.cs", "dist/push-to-github.ps1",
  ".github/workflows/build.yml"
)
foreach ($rel in $copy) {
  $src = Join-Path $repo $rel
  if (-not (Test-Path -LiteralPath $src)) { Write-Warning "跳过（不存在）：$rel"; continue }
  $dst = Join-Path $tmp $rel
  New-Item -ItemType Directory -Path (Split-Path -Parent $dst) -Force | Out-Null
  Copy-Item -LiteralPath $src -Destination $dst -Force
}
# 仓库首页说明就用控制台自己那份 README
Copy-Item -LiteralPath (Join-Path $repo "console\README.md") -Destination (Join-Path $tmp "README.md") -Force

Push-Location $tmp
try {
  git add -A
  git -c user.name="$owner" -c user.email="$(git config --global user.email)" `
      commit -m "feat: 控制台后端、参数目录与单文件前端" 2>$null
  if ($LASTEXITCODE -ne 0) { Write-Host "没有需要提交的改动" }
  git push origin HEAD
} finally { Pop-Location }

$setup = Join-Path $PSScriptRoot "BasaltConsole-Setup-0.1.exe"
if (Test-Path -LiteralPath $setup) {
  gh release view $tag --repo "$owner/$name" 2>$null | Out-Null
  if ($LASTEXITCODE -eq 0) {
    gh release upload $tag $setup --repo "$owner/$name" --clobber
  } else {
    gh release create $tag $setup --repo "$owner/$name" `
      --title "Basalt 控制台 $tag" `
      --notes "控制台 v0.1：自动发现引擎、自动识别版本、按二进制真实能力适配参数；引擎升级后自动重新适配。下载 BasaltConsole-Setup-0.1.exe 双击安装。"
  }
}

Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
Write-Host "完成：https://github.com/$owner/$name"
