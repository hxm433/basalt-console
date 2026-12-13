// Basalt 控制台 · 安装程序
// 把 payload.zip（内嵌资源）解到 %LOCALAPPDATA%\BasaltConsole，
// 建桌面/开始菜单快捷方式，顺手把当前 python 路径记进 python.path。
// 升级安装时保留 python.path 与 memory.json（上次的启动参数、写过的配置）。
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Windows.Forms;
using System.Threading;

[assembly: AssemblyTitle("Basalt 控制台 安装程序")]
[assembly: AssemblyProduct("Basalt 控制台")]
[assembly: AssemblyVersion("0.1.0.0")]
[assembly: AssemblyFileVersion("0.1.0.0")]

static class Setup
{
    const string AppName = "Basalt 控制台";
    const string AppVersion = "0.1";
    const string PayloadRes = "payload.zip";
    // 升级时不要覆盖的用户数据
    static readonly string[] Keep = { "python.path", "memory.json" };

    [STAThread]
    static void Main(string[] args)
    {
        bool silent = Array.IndexOf(args, "/S") >= 0;
        bool noLaunch = Array.IndexOf(args, "/NOLAUNCH") >= 0;
        try
        {
            string root = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "BasaltConsole");
            var backup = new System.Collections.Generic.Dictionary<string, byte[]>();
            if (Directory.Exists(root))
                foreach (var name in Keep)
                {
                    var f = Path.Combine(root, name);
                    if (File.Exists(f)) backup[name] = File.ReadAllBytes(f);
                }

            if (!silent) ShowProgress("正在解压…");
            Directory.CreateDirectory(root);
            string zip = Path.Combine(Path.GetTempPath(), "basalt-console-" + Guid.NewGuid().ToString("n") + ".zip");
            using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream(PayloadRes))
            using (var f = File.Create(zip)) s.CopyTo(f);
            ExtractAll(zip, root);   // 覆盖安装：同名文件直接替换
            TryDelete(zip);

            foreach (var kv in backup) File.WriteAllBytes(Path.Combine(root, kv.Key), kv.Value);

            string exe = Path.Combine(root, "BasaltConsole.exe");
            if (!File.Exists(exe)) throw new Exception("解压后找不到 BasaltConsole.exe");

            if (!silent) ShowProgress("正在找 Python…");
            string py = FindPython();
            if (py != null && !backup.ContainsKey("python.path"))
                File.WriteAllText(Path.Combine(root, "python.path"), py + Environment.NewLine);

            if (!silent) ShowProgress("正在创建快捷方式…");
            string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            MakeShortcut(Path.Combine(desktop, AppName + ".lnk"), exe, root);
            string menu = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Basalt");
            Directory.CreateDirectory(menu);
            MakeShortcut(Path.Combine(menu, AppName + ".lnk"), exe, root);

            File.WriteAllText(Path.Combine(root, "卸载说明.txt"),
                AppName + " v" + AppVersion + "\r\n" +
                "卸载：删除整个文件夹即可。\r\n" + root + "\r\n" +
                "桌面快捷方式与开始菜单里的 Basalt 一起删掉。\r\n" +
                "引擎本身不在这里，删掉控制台不影响你的 basalt 引擎与模型。\r\n");

            if (!noLaunch)
            {
                if (!silent) ShowProgress("正在启动…");
                Process.Start(new ProcessStartInfo(exe) { WorkingDirectory = root, UseShellExecute = true });
            }
            if (!silent)
                MessageBox.Show("安装完成。\r\n\r\n程序目录：" + root +
                                "\r\n桌面快捷方式：Basalt 控制台\r\n" +
                                (py == null ? "\r\n提示：没找到 Python，控制台需要 Python 3.8+ 才能拉起后端。" : ""),
                                AppName + " · 安装", MessageBoxButtons.OK, MessageBoxIcon.Information);
            return;
        }
        catch (Exception e)
        {
            MessageBox.Show("安装失败：\r\n" + e.Message, AppName + " · 安装",
                MessageBoxButtons.OK, MessageBoxIcon.Error);
            Environment.Exit(1);
        }
    }

    static Form progressForm;
    static Label progressLabel;

    static void ShowProgress(string text)
    {
        if (progressForm == null)
        {
            progressForm = new Form();
            progressForm.Text = AppName + " · 安装";
            progressForm.FormBorderStyle = FormBorderStyle.FixedDialog;
            progressForm.StartPosition = FormStartPosition.CenterScreen;
            progressForm.ClientSize = new Size(380, 120);
            progressForm.MaximizeBox = false;
            progressForm.MinimizeBox = false;
            progressForm.BackColor = Color.FromArgb(23, 27, 34);
            progressLabel = new Label();
            progressLabel.Dock = DockStyle.Fill;
            progressLabel.TextAlign = ContentAlignment.MiddleCenter;
            progressLabel.ForeColor = Color.FromArgb(245, 247, 250);
            progressLabel.Font = new Font("Segoe UI", 10f);
            progressForm.Controls.Add(progressLabel);
            progressForm.Show();
            Application.DoEvents();
        }
        progressLabel.Text = text;
        Application.DoEvents();
        Thread.Sleep(120);
    }

    static void MakeShortcut(string lnkPath, string exe, string workdir)
    {
        try
        {
            var t = Type.GetTypeFromProgID("WScript.Shell");
            dynamic sh = Activator.CreateInstance(t);
            dynamic lnk = sh.CreateShortcut(lnkPath);
            lnk.TargetPath = exe;
            lnk.WorkingDirectory = workdir;
            lnk.IconLocation = exe + ",0";
            lnk.Description = AppName;
            lnk.Save();
        }
        catch { }
    }

    static string FindPython()
    {
        string[] names = { "pythonw.exe", "python.exe" };
        string path = Environment.GetEnvironmentVariable("PATH") ?? "";
        foreach (var name in names)
            foreach (var seg in path.Split(Path.PathSeparator))
            {
                try
                {
                    var cand = Path.Combine(seg.Trim(), name);
                    if (File.Exists(cand)) return cand;
                }
                catch { }
            }
        string local = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Python");
        if (Directory.Exists(local))
            foreach (var d in Directory.GetDirectories(local))
            {
                var cand = Path.Combine(d, "pythonw.exe");
                if (File.Exists(cand)) return cand;
            }
        return null;
    }

    static void ExtractAll(string zip, string dest)
    {
        using (var a = ZipFile.OpenRead(zip))
            foreach (var e in a.Entries)
            {
                var target = Path.Combine(dest, e.FullName.Replace('/', Path.DirectorySeparatorChar));
                if (e.FullName.EndsWith("/"))
                {
                    Directory.CreateDirectory(target);
                    continue;
                }
                var dir = Path.GetDirectoryName(target);
                if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
                e.ExtractToFile(target, true);
            }
    }

    static void TryDelete(string p)
    {
        try { File.Delete(p); } catch { }
    }
}
