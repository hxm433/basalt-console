# 打安装包：把 console 目录打成 payload.zip 内嵌进 Setup.exe
# 产物：dist\BasaltConsole-Setup-<版本>.exe
$ErrorActionPreference = "Stop"
$root = "D:\AI\basalt-v0.7.2-windows-x64"
$console = Join-Path $root "console"
$dist = Join-Path $root "dist"
$stage = Join-Path $dist "payload"
$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"

$files = @(
  "BasaltConsole.exe", "BasaltConsole.exe.config",
  "Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll",
  "console.py", "catalog.py", "live.py", "updater.py", "engine_update.py", "netdl.py",
  "README.md", "PARAMETERS.md", "start-console.bat"
)
$ico = Join-Path $console "shell\basalt-console.ico"

if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
New-Item -ItemType Directory -Path $stage -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $stage "web") -Force | Out-Null

foreach ($f in $files) {
  $src = Join-Path $console $f
  if (Test-Path -LiteralPath $src) { Copy-Item -LiteralPath $src -Destination $stage -Force }
  else { Write-Warning "跳过（不存在）：$f" }
}
Copy-Item -LiteralPath (Join-Path $console "web\index.html") -Destination (Join-Path $stage "web\index.html") -Force

$zip = Join-Path $dist "payload.zip"
if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
Compress-Archive -Path (Join-Path $stage "*") -DestinationPath $zip -CompressionLevel Optimal
Write-Output ("payload.zip = {0:N0} 字节" -f (Get-Item $zip).Length)

$ver = "0.1"
$setup = Join-Path $dist "BasaltConsole-Setup-$ver.exe"
& $csc /nologo /target:winexe /optimize+ "/out:$setup" `
  "/win32icon:$ico" `
  /r:System.dll /r:System.Core.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll `
  /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll /r:Microsoft.CSharp.dll `
  "/resource:$zip,payload.zip" `
  (Join-Path $dist "installer\Installer.cs")
if ($LASTEXITCODE -ne 0) { throw "安装包编译失败（exit $LASTEXITCODE）" }
Write-Output ("已生成：$setup（{0:N0} 字节）" -f (Get-Item $setup).Length)

