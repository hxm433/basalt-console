// Basalt 控制台 · 独立桌面外壳（WebView2 版，不再是"浏览器开网页"）
//
// 它自己做四件事：
//   1. 后端没在跑就悄悄拉起 console.py（pythonw，无黑框）
//   2. 等 8787 真的能应答
//   3. 用 WebView2 在自己的窗口里渲染界面：没有地址栏、没有标签页、没有第二个进程的浏览器窗口
//   4. 已经有窗口时只把它提到前台（反复双击不会叠出两个控制台）
//
// 兜底：这台机器没有 WebView2 运行时就退回 Edge/Chrome 的 --app 窗口，功能不受影响。
// 参数：--port=8787 指定端口；--stop 停掉后端；--no-window 只拉起后端
// 编译（见 build-shell.ps1）：
//   csc /target:winexe /out:..\BasaltConsole.exe /win32icon:basalt-console.ico
//       /r:System.Windows.Forms.dll /r:System.Management.dll /r:System.Drawing.dll
//       /r:Microsoft.Web.WebView2.Core.dll /r:Microsoft.Web.WebView2.WinForms.dll BasaltConsole.cs
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Management;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: System.Reflection.AssemblyTitle("Basalt 控制台")]
[assembly: System.Reflection.AssemblyProduct("Basalt 控制台")]
[assembly: System.Reflection.AssemblyDescription("Basalt 引擎控制台（自动发现引擎、自动识别版本）")]
[assembly: System.Reflection.AssemblyVersion("0.1.0.0")]
[assembly: System.Reflection.AssemblyFileVersion("0.1.0.0")]

static class Program
{
    internal static string Dir;
    internal const string Version = "0.1";
    internal const string WindowTitle = "Basalt 控制台 v" + Version;
    internal const string WindowTitlePrefix = "Basalt 控制台";   // 认已有窗口时只比前缀（版本号会变）

    [DllImport("user32.dll")]
    static extern bool SetProcessDpiAwarenessContext(IntPtr value);

    [STAThread]
    static int Main(string[] args)
    {
        Dir = AppDomain.CurrentDomain.BaseDirectory;
        int port = 8787;
        bool noWindow = false, stop = false;
        foreach (var a in args)
        {
            if (a.StartsWith("--port=")) int.TryParse(a.Substring(7), out port);
            else if (a == "--no-window") noWindow = true;
            else if (a == "--stop") stop = true;
        }
        string url = "http://127.0.0.1:" + port + "/";
        try { SetProcessDpiAwarenessContext(new IntPtr(-4)); } catch { }   // 每显示器 DPI 感知，字不糊

        if (stop)
        {
            int n = Backend.Stop(port);
            Show(n > 0 ? "已停止控制台后端（" + n + " 个进程）。" : "没有找到正在运行的控制台后端。");
            return 0;
        }

        ShellForm.Log("main: dir=" + Dir + " port=" + port);
        bool started = false;
        bool portOpen = Backend.PortOpen(port);
        if (portOpen)
        {
            // 端口上有人，但可能不是随包的这份：外壳和后端必须同版本，不然界面跑的是旧代码，
            // 升级看起来"什么都没变"。版本对不上就请它退出，换成随包的这份。
            string cur = Backend.AppVersion(url);
            ShellForm.Log("main: 已有后端版本=" + (cur == null ? "未知" : cur));
            if (cur != null && cur != Program.Version)
            {
                ShellForm.Log("main: 旧后端 " + cur + " -> 换成本机 " + Program.Version);
                Backend.Quit(url);
                portOpen = !Backend.WaitClosed(port, 3000);
                if (portOpen)
                {
                    // 更早的构建没有 /api/quit：老进程不认这条，只能按"console.py + 端口"收掉它
                    int n = Backend.Stop(port);
                    ShellForm.Log("main: 旧后端不认 quit，停掉 " + n + " 个进程");
                    portOpen = !Backend.WaitClosed(port, 5000);
                }
                if (portOpen) ShellForm.Log("main: 旧后端没退出，只能继续用它");
            }
        }
        if (!portOpen)
        {
            var pythons = Backend.PythonCandidates();
            if (pythons.Count == 0)
            {
                Show("找不到 Python。\n\n请安装 Python 3.8 及以上，或直接运行：\n" + Path.Combine(Dir, "start-console.bat"));
                return 1;
            }
            foreach (var py in pythons)
            {
                if (!Backend.Usable(py)) { ShellForm.Log("main: skip python=" + py); continue; }
                ShellForm.Log("main: try python=" + py);
                if (!Backend.Start(py, port)) continue;
                if (Backend.WaitReady(url, 9000)) { started = true; break; }
                Backend.KillChild();      // 这个解释器起不来（缺库/被清掉），换下一个再试
            }
            if (!started)
            {
                Show("后端没有就绪。\n\n已试过这些解释器：\n" + string.Join("\n", pythons) +
                     "\n\n请查看日志：\n" + Path.Combine(Dir, "logs"));
                return 1;
            }
        }
        if (noWindow) return 0;

        // 已有窗口就把它叫到前台；找不到窗口但还有同名进程活着（关窗没退干净的残留），
        // 必须照样开自己的窗口——以前这里只认互斥量，残留进程一占锁，之后每次双击
        // 都"什么都没发生"，也就是用户说的"打不开"。
        if (Win.FocusExisting(started)) return 0;

        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);

        // 先把"没有窗口的残留"清掉，它占着单实例锁、占着内存，还叫不出来。
        int stale = Win.KillWindowless();
        if (stale > 0) ShellForm.Log("main: 清掉 " + stale + " 个没有窗口的残留进程");

        using (var mutex = new Mutex(false, "BasaltConsole.WebView2.SingleInstance"))
        {
            bool first;
            try { first = mutex.WaitOne(1500, false); }
            catch (AbandonedMutexException) { first = true; }
            if (!first && Win.FocusExisting(started)) return 0;   // 等的这会儿别人把窗口开出来了
            if (!first) ShellForm.Log("main: 互斥量仍被占，直接开窗口");
            Application.Run(new ShellForm(url, port));
        }
        ShellForm.Log("main: 窗口已关闭");
        return 0;
    }

    internal static void Show(string text)
    {
        MessageBox.Show(text, WindowTitle, MessageBoxButtons.OK, MessageBoxIcon.Information);
    }

    /// <summary>关窗后的唯一出口：先落盘再强制退出，别留没有窗口的僵尸进程。</summary>
    internal static void Quit()
    {
        ShellForm.Log("main: exit");
        Backend.ReapChild();
        Environment.Exit(0);
    }
}

sealed class ShellForm : Form
{
    readonly string url;
    readonly int port;
    WebView2 view;
    Label loading;
    bool restored;

    public ShellForm(string url, int port)
    {
        this.url = url;
        this.port = port;
        Text = Program.WindowTitle;
        AutoScaleMode = AutoScaleMode.None;   // 不做字体自动缩放：尺寸按 DIP 直给，避免 150% 下被缩成 2/3
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.FromArgb(17, 20, 25);
        MinimumSize = new Size(960, 580);
        RestoreBoundsFromDisk();

        loading = new Label();
        loading.Text = "正在启动控制台…";
        loading.Dock = DockStyle.Fill;
        loading.ForeColor = Color.FromArgb(198, 206, 219);
        loading.BackColor = Color.FromArgb(17, 20, 25);
        loading.TextAlign = ContentAlignment.MiddleCenter;
        loading.Font = new Font("Segoe UI", 10f);
        Controls.Add(loading);

        Load += (s, e) => { FitToScreen(); ShellForm.Log("Load size=" + Size + " dpi=" + DeviceDpi); InitAsync(); };

        // 缩放/最大化后重画一次：WebView2 在 DPI 缩放屏上偶尔留下上一帧的残影
        ResizeEnd += (s, e) => Repaint();
        Resize += (s, e) => { if (view != null && WindowState != FormWindowState.Minimized) Repaint(); };

        // 空闲回收：最小化或失焦满 45 秒才动手，避免正用着的时候把页面翻出去导致卡顿
        var trim = new System.Windows.Forms.Timer { Interval = 45000 };
        DateTime lastTrim = DateTime.MinValue;
        trim.Tick += (s, e) =>
        {
            bool idle = WindowState == FormWindowState.Minimized || !Focused || ActiveForm != this;
            if (!idle) return;
            if ((DateTime.Now - lastTrim).TotalSeconds < 120) return;   // 别把刚热起来的页面又翻出去
            long saved;
            lastTrim = DateTime.Now;
            int n = Trim.Run(out saved);
            ShellForm.Log("trim " + n + " 个进程，回收工作集约 " + (saved / 1048576) + " MB");
        };
        trim.Start();
        // 关窗就走人。WebView2 会留下前台线程，光让 Application.Run 返回不够：
        // 进程会变成"没有窗口、还占着内存和单实例锁"的僵尸，下次双击就开不出窗口。
        FormClosed += (s, e) => { SaveBoundsToDisk(); Program.Quit(); };
        KeyPreview = true;
        KeyDown += (s, e) =>
        {
            if (e.Control && e.Shift && e.KeyCode == Keys.D) { try { view.CoreWebView2.OpenDevToolsWindow(); } catch { } }
            else if (e.KeyCode == Keys.F5 && view != null) { try { view.CoreWebView2.Reload(); } catch { } }
            else if (e.Control && e.KeyCode == Keys.Q) Close();
        };
    }

    void Repaint()
    {
        if (view == null) return;
        try
        {
            var r = ClientRectangle;
            if (r.Width > 0 && r.Height > 0 && view.Bounds != r) view.Bounds = r;
            view.Invalidate();
            view.Update();
        }
        catch { }
    }

    async void InitAsync()
    {
        try
        {
            string udf = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "BasaltConsole", "WebView2");
            Directory.CreateDirectory(udf);
            // 精简参数：不开扩展、后台网络、组件更新、同步与崩溃上报；渲染进程限 1 个
            string leanArgs = "--disable-extensions --disable-background-networking --disable-component-update "
                + "--disable-sync --disable-breakpad --no-pings --renderer-process-limit=1 "
                + "--disk-cache-size=1 --media-cache-size=1 --disable-gpu-shader-disk-cache "
                + "--disable-domain-reliability --disable-client-side-phishing-detection --no-default-browser-check "
                + "--disable-features=msWebOOUI,msPdfOOUI,msSmartScreenProtection,CalculateNativeWinOcclusion,"
                + "AudioServiceOutOfProcess,SpareRendererForSitePerProcess,TranslateUI,MediaRouter,OptimizationHints";
            var env = await CoreWebView2Environment.CreateAsync(null, udf, new CoreWebView2EnvironmentOptions(leanArgs));
            view = new WebView2();
            view.Dock = DockStyle.Fill;
            view.DefaultBackgroundColor = Color.FromArgb(17, 20, 25);   // 页面首帧前先用深色垫底，避免白闪
            Controls.Add(view);
            view.BringToFront();
            await view.EnsureCoreWebView2Async(env);
            Backend.ArmKillOnClose();     // 界面起来了：关掉控制台就把自己拉起来的后端一起收走

            var core = view.CoreWebView2;
            core.Settings.AreDevToolsEnabled = Array.IndexOf(Environment.GetCommandLineArgs(), "--devtools") >= 0;
            core.Settings.AreDefaultContextMenusEnabled = true;
            core.Settings.IsStatusBarEnabled = false;
            core.Settings.IsZoomControlEnabled = true;
            core.NewWindowRequested += (s, e) =>          // 外链交给系统浏览器，别在控制台里开新窗
            {
                e.Handled = true;
                try { Process.Start(new ProcessStartInfo(e.Uri) { UseShellExecute = true }); } catch { }
            };
            core.ProcessFailed += (s, e) => Reload();
            view.NavigationCompleted += (s, e) =>
            {
                if (loading != null) { loading.Visible = false; }
                Text = Program.WindowTitle;   // 页面自己的 <title> 也叫这个名，别叠成两遍
            };
            core.Navigate(url);
        }
        catch (Exception ex)
        {
            // 没有 WebView2 运行时 / 初始化失败：退回 --app 窗口，功能一样，只是多一层浏览器壳
            Trace.WriteLine(ex);
            string fallback = Path.Combine(Program.Dir, "BasaltConsole.edge-fallback");
            try { File.WriteAllText(fallback, DateTime.Now + " " + ex.GetType().Name + ": " + ex.Message); } catch { }
            if (Win.LaunchAppWindow(url)) { Close(); return; }
            if (loading != null)
                loading.Text = "界面内核（WebView2）启动失败：\n" + ex.Message
                             + "\n\n可直接用浏览器打开 " + url;
        }
    }

    void Reload()
    {
        try { view.CoreWebView2.Reload(); } catch { }
    }

    // 按真实可用区域定尺寸：界面按 1440×900 的 CSS 尺寸排最舒服，
    // 窗口像素 = CSS 尺寸 × 系统缩放（比如 150% 就是 2160×1350），再夹到屏幕工作区内
    [DllImport("user32.dll")]
    static extern uint GetDpiForWindow(IntPtr hwnd);

    void FitToScreen()
    {
        var wa = Screen.FromControl(this).WorkingArea;
        float ratio = 1f;
        try { ratio = Math.Max(1f, GetDpiForWindow(Handle) / 96f); } catch { }
        if (!restored)
        {
            int wantW = (int)(1440 * ratio), wantH = (int)(900 * ratio);
            int w = Math.Min(wantW, wa.Width - 24), h = Math.Min(wantH, wa.Height - 24);
            Size = new Size(Math.Max(720, w), Math.Max(480, h));
            Location = new Point(wa.Left + (wa.Width - Width) / 2, wa.Top + Math.Max(0, (wa.Height - Height) / 2));
        }
        Log("FitToScreen wa=" + wa + " ratio=" + ratio + " size=" + Size);
    }

    internal static void Log(string line)
    {
        try
        {
            var dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "BasaltConsole");
            Directory.CreateDirectory(dir);
            File.AppendAllText(Path.Combine(dir, "shell.log"),
                DateTime.Now.ToString("HH:mm:ss") + " " + line + Environment.NewLine);
        }
        catch { }
    }

    // 窗口大小记在本机，下次打开还是这个样子
    string BoundsFile
    {
        get
        {
            return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "BasaltConsole", "window.txt");
        }
    }

    void RestoreBoundsFromDisk()
    {
        Size = new Size(1440, 900);
        try
        {
            if (!File.Exists(BoundsFile)) return;
            var p = File.ReadAllText(BoundsFile).Split(',');
            if (p.Length < 4) return;
            int x, y, w, h;
            if (!int.TryParse(p[0], out x) || !int.TryParse(p[1], out y) ||
                !int.TryParse(p[2], out w) || !int.TryParse(p[3], out h)) return;
            if (w < MinimumSize.Width || h < MinimumSize.Height) return;   // 存下来的太小就按默认尺寸开
            var screen = Screen.FromPoint(new Point(x, y)).WorkingArea;
            w = Math.Min(w, screen.Width);
            h = Math.Min(h, screen.Height);
            if (!screen.IntersectsWith(new Rectangle(x, y, w, h)))
            {
                Size = new Size(w, h);
                restored = true;
                return;
            }
            StartPosition = FormStartPosition.Manual;
            Bounds = new Rectangle(x, y, w, h);
            restored = true;
        }
        catch { }
    }

    void SaveBoundsToDisk()
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(BoundsFile));
            var b = WindowState == FormWindowState.Normal ? Bounds : RestoreBounds;
            File.WriteAllText(BoundsFile, b.X + "," + b.Y + "," + b.Width + "," + b.Height);
        }
        catch { }
    }
}

/// <summary>空闲时把工作集还回系统：控制台自己的进程 + 它拉起来的 WebView2 子进程。
/// 只动这一套控制台的进程（按 user-data-dir 认人），不碰别的 Edge、也不碰引擎。</summary>
static class Trim
{
    [DllImport("kernel32.dll")]
    static extern IntPtr OpenProcess(int access, bool inherit, int pid);
    [DllImport("kernel32.dll")]
    static extern bool CloseHandle(IntPtr h);
    [DllImport("psapi.dll")]
    static extern bool EmptyWorkingSet(IntPtr h);
    [DllImport("kernel32.dll")]
    static extern bool SetProcessWorkingSetSize(IntPtr h, IntPtr min, IntPtr max);

    const int QUERY_LIMITED = 0x1000, SET_QUOTA = 0x0100;
    static readonly IntPtr MINUS_ONE = new IntPtr(-1);

    static int TrimOne(IntPtr h)
    {
        if (h == IntPtr.Zero || h == MINUS_ONE) return 0;
        bool ok = EmptyWorkingSet(h);
        SetProcessWorkingSetSize(h, MINUS_ONE, MINUS_ONE);
        return ok ? 1 : 0;
    }

    /// <summary>返回本次被回收的进程数；顺手返回省下的字节数（估算，供日志用）。</summary>
    public static int Run(out long saved)
    {
        saved = 0;
        int n = 0;
        var self = Process.GetCurrentProcess();
        long before = self.WorkingSet64;
        n += TrimOne(self.Handle);
        self.Refresh();
        saved += Math.Max(0, before - self.WorkingSet64);

        string marker = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "BasaltConsole", "WebView2");
        try
        {
            using (var q = new ManagementObjectSearcher(
                "SELECT ProcessId, CommandLine FROM Win32_Process WHERE Name='msedgewebview2.exe'"))
            {
                foreach (ManagementObject o in q.Get())
                {
                    string cmd = o["CommandLine"] as string;
                    if (cmd == null || cmd.IndexOf(marker, StringComparison.OrdinalIgnoreCase) < 0) continue;
                    int pid = Convert.ToInt32(o["ProcessId"]);
                    IntPtr h = OpenProcess(QUERY_LIMITED | SET_QUOTA, false, pid);
                    if (h == IntPtr.Zero) continue;
                    try { n += TrimOne(h); } finally { CloseHandle(h); }
                }
            }
        }
        catch { }
        return n;
    }
}

static class Win
{
    [DllImport("user32.dll")]
    static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lParam);
    delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int max);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetWindowTextLength(IntPtr hWnd);
    [DllImport("user32.dll")]
    static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")]
    static extern bool IsIconic(IntPtr hWnd);
    [DllImport("user32.dll")]
    static extern bool ShowWindow(IntPtr hWnd, int cmd);
    [DllImport("user32.dll")]
    static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")]
    static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")]
    static extern bool FlashWindowEx(ref FLASHWINFO info);
    [DllImport("user32.dll")]
    static extern bool ShowWindowAsync(IntPtr h, int cmd);
    [DllImport("user32.dll")]
    static extern bool BringWindowToTop(IntPtr h);
    [DllImport("user32.dll")]
    static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")]
    static extern bool AttachThreadInput(uint attach, uint attachTo, bool on);
    [DllImport("kernel32.dll")]
    static extern uint GetCurrentThreadId();
    [StructLayout(LayoutKind.Sequential)]
    struct FLASHWINFO
    {
        public uint cbSize; public IntPtr hwnd; public uint dwFlags;
        public uint uCount; public uint dwTimeout;
    }

    /// <summary>把窗口叫到前台。Windows 只允许"当前前台进程"抢前台，所以先把自己的输入
    /// 队列挂到目标线程上，再 SetForegroundWindow；都不成就闪任务栏按钮。</summary>
    static void Activate(IntPtr h)
    {
        if (IsIconic(h)) ShowWindowAsync(h, 9);       // SW_RESTORE
        else ShowWindowAsync(h, 5);                   // SW_SHOW
        uint pid;
        uint tid = GetWindowThreadProcessId(h, out pid);
        uint fgPid;
        uint fgTid = GetWindowThreadProcessId(GetForegroundWindow(), out fgPid);
        bool ok = false;
        try
        {
            if (tid != 0 && tid != fgTid)
            {
                if (AttachThreadInput(GetCurrentThreadId(), tid, true))
                {
                    ok = SetForegroundWindow(h);
                    BringWindowToTop(h);
                    AttachThreadInput(GetCurrentThreadId(), tid, false);
                }
            }
        }
        catch { }
        if (!ok) { try { BringWindowToTop(h); } catch { } ok = SetForegroundWindow(h); }
        if (!ok)
        {
            var f = new FLASHWINFO();
            f.cbSize = (uint)Marshal.SizeOf(typeof(FLASHWINFO));
            f.hwnd = h; f.dwFlags = 0x3; f.uCount = 3; f.dwTimeout = 0;
            FlashWindowEx(ref f);
        }
        Log("activate hwnd=" + h + " pid=" + pid + " ok=" + ok);
    }

    static void Log(string line) { ShellForm.Log(line); }

    static IntPtr FindConsoleWindow()
    {
        IntPtr found = IntPtr.Zero;
        EnumWindows(delegate(IntPtr h, IntPtr l)
        {
            if (!IsWindowVisible(h)) return true;
            int len = GetWindowTextLength(h);
            if (len <= 0 || len > 300) return true;
            var sb = new StringBuilder(len + 2);
            GetWindowText(h, sb, sb.Capacity);
            if (!sb.ToString().StartsWith(Program.WindowTitlePrefix)) return true;
            uint pid;
            GetWindowThreadProcessId(h, out pid);
            try
            {
                string exe = Process.GetProcessById((int)pid).ProcessName.ToLowerInvariant();
                if (exe != "msedge" && exe != "chrome" && exe != "msedgewebview2" && exe != "basaltconsole") return true;
            }
            catch { return true; }
            found = h;
            return false;
        }, IntPtr.Zero);
        return found;
    }

    internal static bool FocusExisting(bool backendJustStarted)
    {
        IntPtr h = FindConsoleWindow();
        if (h == IntPtr.Zero) return false;
        Activate(h);
        if (backendJustStarted)
        {
            try { SendKeys.SendWait("{F5}"); } catch { }
        }
        return true;
    }

    /// <summary>清掉"没有可见窗口"的同名残留进程：它们占着内存、占着单实例锁，
    /// 又没法再被叫出来，留着只会让控制台打不开。</summary>
    internal static int KillWindowless()
    {
        int n = 0;
        int self = Process.GetCurrentProcess().Id;
        try
        {
            foreach (var p in Process.GetProcessesByName("BasaltConsole"))
            {
                if (p.Id == self) continue;
                try
                {
                    if (p.MainWindowHandle != IntPtr.Zero) continue;   // 有窗口的不动
                    if ((DateTime.Now - p.StartTime).TotalSeconds < 20) continue;   // 还在初始化，别误杀
                    p.Kill();
                    n++;
                }
                catch { }
            }
        }
        catch { }
        return n;
    }

    internal static bool LaunchAppWindow(string url)
    {
        string[] browsers =
        {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), "Microsoft", "Edge", "Application", "msedge.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Microsoft", "Edge", "Application", "msedge.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Google", "Chrome", "Application", "chrome.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), "Google", "Chrome", "Application", "chrome.exe"),
        };
        foreach (var b in browsers)
        {
            if (!File.Exists(b)) continue;
            try
            {
                Process.Start(new ProcessStartInfo(b, "--app=" + url + " --window-size=1480,940") { UseShellExecute = true });
                return true;
            }
            catch { }
        }
        return false;
    }
}

static class Backend
{
    // 关窗时只收掉"自己拉起来的 console.py"，引擎（basalt.exe / serve.server）留着继续服务。
    // 以前用 Job 对象一锅端：引擎是后端的子进程，会跟着 Job 一起被杀——关个监控窗口
    // 把 19.6 GiB 的模型也带走了，重新加载要十几分钟。
    static Process child;
    static bool reapOnClose;

    internal static void ArmKillOnClose() { reapOnClose = true; }

    internal static void ReapChild()
    {
        if (!reapOnClose) return;                  // 退回 --app 浏览器窗时后端必须继续活着
        try { if (child != null && !child.HasExited) child.Kill(); } catch { }
        child = null;
    }

    internal static bool PortOpen(int port)
    {
        try
        {
            using (var c = new TcpClient())
            {
                var ar = c.BeginConnect(IPAddress.Loopback, port, null, null);
                if (!ar.AsyncWaitHandle.WaitOne(600)) return false;
                c.EndConnect(ar);
                return true;
            }
        }
        catch { return false; }
    }

    internal static bool WaitClosed(int port, int ms)
    {
        for (int i = 0; i < ms / 200; i++)
        {
            Thread.Sleep(200);
            if (!PortOpen(port)) return true;
        }
        return !PortOpen(port);
    }

    /// <summary>问一下对面那份后端是哪个版本。装过新版本之后，旧后端还占着 8787 时
    /// 必须能看出来——不然界面还是旧代码，用户以为"升级没生效"。</summary>
    internal static string AppVersion(string url)
    {
        try
        {
            var req = (HttpWebRequest)WebRequest.Create(url + "api/state");
            req.Timeout = 2000;
            req.Proxy = null;
            using (var resp = (HttpWebResponse)req.GetResponse())
            using (var sr = new StreamReader(resp.GetResponseStream()))
            {
                var m = Regex.Match(sr.ReadToEnd(), "\"app_version\"\\s*:\\s*\"([^\"]+)\"");
                return m.Success ? m.Groups[1].Value : null;
            }
        }
        catch { return null; }
    }

    /// <summary>让对面那份后端自己退出（升级换代码用）。</summary>
    internal static bool Quit(string url)
    {
        try
        {
            var req = (HttpWebRequest)WebRequest.Create(url + "api/quit");
            req.Method = "POST";
            req.ContentType = "application/json";
            req.Proxy = null;
            req.Timeout = 2000;
            var body = Encoding.UTF8.GetBytes("{}");
            req.ContentLength = body.Length;
            using (var s = req.GetRequestStream()) s.Write(body, 0, body.Length);
            using (var resp = (HttpWebResponse)req.GetResponse()) return (int)resp.StatusCode < 400;
        }
        catch { return false; }
    }

    static bool HttpOk(string url)
    {
        try
        {
            var req = (HttpWebRequest)WebRequest.Create(url + "api/state");
            req.Timeout = 1500;
            req.Proxy = null;
            using (var resp = (HttpWebResponse)req.GetResponse())
                return (int)resp.StatusCode < 400;
        }
        catch { return false; }
    }

    internal static bool WaitReady(string url, int ms)
    {
        for (int i = 0; i < ms / 250; i++)
        {
            Thread.Sleep(250);
            if (HttpOk(url)) return true;
        }
        return false;
    }

    internal static bool Start(string python, int port)
    {
        try
        {
            var psi = new ProcessStartInfo(python, "console.py --port " + port);
            psi.WorkingDirectory = Program.Dir;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.WindowStyle = ProcessWindowStyle.Hidden;
            child = Process.Start(psi);
            return true;
        }
        catch { return false; }
    }

    /// <summary>按优先级列出可用的解释器：用户自己的 Python 在前，Doubao 沙箱里的垫底
    /// （沙箱目录可能被清掉，不能当成唯一依赖）。</summary>
    internal static System.Collections.Generic.List<string> PythonCandidates()
    {
        var list = new System.Collections.Generic.List<string>();
        var seen = new System.Collections.Generic.HashSet<string>(StringComparer.OrdinalIgnoreCase);
        Action<string> add = p =>
        {
            if (string.IsNullOrWhiteSpace(p)) return;
            p = p.Trim();
            if (!File.Exists(p) || !seen.Add(p)) return;
            list.Add(p);
        };

        string stamp = Path.Combine(Program.Dir, "python.path");
        if (File.Exists(stamp))
            foreach (var line in File.ReadAllLines(stamp)) add(line);

        string local = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Python");
        if (Directory.Exists(local))
            foreach (var d in Directory.GetDirectories(local))
            {
                add(Path.Combine(d, "pythonw.exe"));
                add(Path.Combine(d, "python.exe"));
            }

        foreach (var name in new[] { "pythonw.exe", "python.exe" })
            foreach (var seg in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator))
            {
                try { add(Path.Combine(seg.Trim(), name)); } catch { }
            }

        // 沙箱解释器放最后：能用就用，不能用也不至于让控制台打不开
        list.Sort((a, b) =>
        {
            bool sa = a.IndexOf("sandbox_runtime", StringComparison.OrdinalIgnoreCase) >= 0;
            bool sb = b.IndexOf("sandbox_runtime", StringComparison.OrdinalIgnoreCase) >= 0;
            return sa == sb ? 0 : (sa ? 1 : -1);
        });
        return list;
    }

    /// <summary>真的能跑起来才算数：Windows 应用商店那个 python.exe 只是个别名，
    /// 双击会弹商店、命令行什么都不输出，必须排除掉，否则每次启动都白等 9 秒。</summary>
    internal static bool Usable(string python)
    {
        if (string.IsNullOrEmpty(python)) return false;
        if (python.IndexOf(@"\WindowsApps\", StringComparison.OrdinalIgnoreCase) >= 0) return false;
        try
        {
            var psi = new ProcessStartInfo(python, "-c \"print(1)\"")
            {
                UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardOutput = true, RedirectStandardError = true,
                WorkingDirectory = Program.Dir
            };
            using (var p = Process.Start(psi))
            {
                if (p == null) return false;
                if (!p.WaitForExit(2500)) { try { p.Kill(); } catch { } return false; }
                return p.ExitCode == 0;
            }
        }
        catch { return false; }
    }

    internal static void KillChild()
    {
        try { if (child != null && !child.HasExited) child.Kill(); } catch { }
        child = null;
    }

    internal static int Stop(int port)
    {
        int killed = 0;
        try
        {
            var q = new System.Management.ManagementObjectSearcher(
                "SELECT ProcessId, CommandLine FROM Win32_Process WHERE Name='python.exe' OR Name='pythonw.exe'");
            foreach (System.Management.ManagementObject mo in q.Get())
            {
                string cmd = Convert.ToString(mo["CommandLine"]) ?? "";
                if (!cmd.Contains("console.py")) continue;
                if (!cmd.Contains("--port " + port)) continue;
                try { Process.GetProcessById(Convert.ToInt32(mo["ProcessId"])).Kill(); killed++; }
                catch { }
            }
        }
        catch { }
        return killed;
    }
}


