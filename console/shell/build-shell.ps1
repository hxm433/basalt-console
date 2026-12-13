# 编译 Basalt 控制台桌面外壳（WebView2 版）
# 依赖：.NET Framework 4.x 的 csc.exe + WebView2 的托管 DLL（放在本目录）
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path -LiteralPath $csc)) { throw "找不到 csc.exe：$csc" }

foreach ($f in @("Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll")) {
  if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot $f))) {
    throw "缺少 $f；从 nuget 的 Microsoft.Web.WebView2 包里取（lib\net462 与 runtimes\win-x64\native）"
  }
}

& $csc /nologo /target:winexe /optimize+ /out:"$PSScriptRoot\..\BasaltConsole.exe" `
  /win32icon:"$PSScriptRoot\basalt-console.ico" /win32manifest:"$PSScriptRoot\app.manifest" `
  /r:System.dll /r:System.Core.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Management.dll `
  /r:"$PSScriptRoot\Microsoft.Web.WebView2.Core.dll" /r:"$PSScriptRoot\Microsoft.Web.WebView2.WinForms.dll" `
  "$PSScriptRoot\BasaltConsole.cs"

if ($LASTEXITCODE -ne 0) { throw "编译失败（exit $LASTEXITCODE）" }

# 运行时 DLL 必须和 exe 放一起
$dst = "$PSScriptRoot\.."
foreach ($f in @("Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll")) {
  Copy-Item -LiteralPath (Join-Path $PSScriptRoot $f) -Destination (Join-Path $dst $f) -Force
}
# WinForms 的 PerMonitorV2 开关走 exe.config，必须跟着 exe 一起放
Copy-Item -LiteralPath (Join-Path $PSScriptRoot "BasaltConsole.exe.config") -Destination (Join-Path $dst "BasaltConsole.exe.config") -Force
"已生成：$dst\BasaltConsole.exe"

