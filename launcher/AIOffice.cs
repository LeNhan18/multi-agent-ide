// "AI Office.exe": starts AI Office without a console window and stays beside the clock.
// run.bat builds it on the user's own computer with the C# 5 compiler that is part of Windows, so nothing newer than C# 5 here.
// The work is done by the Python half of run.bat; this program starts it, shows its trouble and tells it to stop.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

static class Program
{
    public static readonly string Exe = Application.ExecutablePath;
    public static readonly string Folder = Path.GetDirectoryName(Exe);
    public static readonly string Local = Path.Combine(Folder, ".ai-office");
    const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";

    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();

    [STAThread]
    static int Main(string[] args)
    {
        try { return Run(args); }
        catch (Exception e)
        {
            try { File.AppendAllText(Path.Combine(Local, "start.log"), e + Environment.NewLine); } catch (Exception) { }
            MessageBox.Show("AI Office.exe gặp lỗi: " + e.Message + "\n\nHãy mở run.bat thay thế.", "AI Office", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }

    static int Run(string[] args)
    {
        string what = args.Length > 0 ? args[0].ToLowerInvariant() : "";
        SetProcessDPIAware();
        Application.EnableVisualStyles();
        if (!File.Exists(Path.Combine(Folder, "run.bat")))
        {
            MessageBox.Show("Hãy để tệp này trong thư mục AI Office, cạnh run.bat. Muốn mở từ nơi khác thì tạo lối tắt (shortcut).", "AI Office");
            return 1;
        }
        Directory.SetCurrentDirectory(Folder);
        Directory.CreateDirectory(Local);
        if (what == "--register") { Register(); return 0; }

        string id;
        using (var sha = SHA256.Create())
            id = @"Local\AIOffice-" + BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(Folder.ToLowerInvariant())), 0, 8).Replace("-", "");
        bool first;
        using (var mine = new Mutex(true, id, out first))
        using (var open = new EventWaitHandle(false, EventResetMode.AutoReset, id + "-open"))
        using (var quit = new EventWaitHandle(false, EventResetMode.AutoReset, id + "-quit"))
        {
            // A web page can only ask for "ai-office:start". Whatever else it writes there is ignored.
            bool quiet = what == "--hidden" || what.StartsWith("ai-office:");
            if (what == "--quit") { if (!first) quit.Set(); return 0; }
            if (!first) { if (!quiet) open.Set(); return 0; }
            Register();
            Application.Run(new Office(quiet, open, quit));
            return 0;
        }
    }

    // The page of an installed AI Office starts this program through ai-office:start when nothing answers it.
    static void Register()
    {
        try
        {
            using (var key = Registry.CurrentUser.CreateSubKey(@"Software\Classes\ai-office"))
            {
                key.SetValue("", "URL:AI Office");
                key.SetValue("URL Protocol", "");
                using (var icon = key.CreateSubKey("DefaultIcon")) icon.SetValue("", "\"" + Exe + "\",0");
                using (var command = key.CreateSubKey(@"shell\open\command")) command.SetValue("", "\"" + Exe + "\" \"%1\"");
            }
            if (StartsWithWindows) StartsWithWindows = true; // the folder may have moved
        }
        catch (Exception) { } // a locked-down computer: only that button is lost
        string made = Path.Combine(Local, "shortcut-made"), link = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "AI Office.lnk");
        if (File.Exists(made)) return; // once, so a shortcut the user deleted stays deleted
        try
        {
            File.WriteAllText(made, "");
            if (File.Exists(link)) return;
            var shortcut = (IShellLinkW)new ShellLink(); // the scripting way fails on folders with Vietnamese letters
            shortcut.SetPath(Exe);
            shortcut.SetWorkingDirectory(Folder);
            shortcut.SetDescription("AI Office");
            ((System.Runtime.InteropServices.ComTypes.IPersistFile)shortcut).Save(link, true);
        }
        catch (Exception) { }
    }

    public static bool StartsWithWindows
    {
        get { using (var key = Registry.CurrentUser.OpenSubKey(RunKey)) return key != null && key.GetValue("AI Office") != null; }
        set
        {
            using (var key = Registry.CurrentUser.CreateSubKey(RunKey))
                if (value) key.SetValue("AI Office", "\"" + Exe + "\" --hidden"); else key.DeleteValue("AI Office", false);
        }
    }
}

[ComImport, Guid("00021401-0000-0000-C000-000000000046")]
class ShellLink { }

// Only the methods used here have their real shape; the others keep the order of the table.
[ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("000214F9-0000-0000-C000-000000000046")]
interface IShellLinkW
{
    void GetPath();
    void GetIDList();
    void SetIDList();
    void GetDescription();
    void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string text);
    void GetWorkingDirectory();
    void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string folder);
    void GetArguments();
    void SetArguments();
    void GetHotkey();
    void SetHotkey();
    void GetShowCmd();
    void SetShowCmd();
    void GetIconLocation();
    void SetIconLocation();
    void SetRelativePath();
    void Resolve();
    void SetPath([MarshalAs(UnmanagedType.LPWStr)] string file);
}

class Office : ApplicationContext
{
    const string Launch = "-c \"from pathlib import Path; source = Path('run.bat').read_text(encoding='utf-8'); "
        + "exec(compile(source.split('\\n# PYTHON_LAUNCHER\\n', 1)[1], 'run.bat launcher', 'exec'))\"";
    const int NeedsSetup = 3; // the launcher's answer when Node.js is missing
    readonly string python = Path.Combine(Program.Folder, @".venv\Scripts\python.exe"), logFile = Path.Combine(Program.Local, "start.log");
    readonly Control ui = new Control();
    readonly NotifyIcon tray = new NotifyIcon();
    readonly List<string> tail = new List<string>();
    readonly bool noWindow = Environment.GetEnvironmentVariable("AI_OFFICE_NO_BROWSER") == "1";
    Splash splash;
    Process server;
    bool quiet, ready, leaving, wasSetUp;
    string page = "";

    public Office(bool quiet, EventWaitHandle open, EventWaitHandle quit)
    {
        this.quiet = quiet;
        IntPtr made = ui.Handle; // lets other threads hand work to this one
        var icon = Icon.ExtractAssociatedIcon(Program.Exe);
        tray.Icon = icon;
        tray.Text = "AI Office đang khởi động";
        var menu = new ContextMenuStrip();
        var show = menu.Items.Add("Mở AI Office", null, delegate { Open(); });
        show.Font = new Font(show.Font, FontStyle.Bold);
        var auto = new ToolStripMenuItem("Khởi động cùng Windows");
        auto.Click += delegate { try { Program.StartsWithWindows = !Program.StartsWithWindows; } catch (Exception e) { MessageBox.Show(e.Message, "AI Office"); } };
        menu.Items.Add(auto);
        menu.Items.Add("Xem nhật ký", null, delegate { if (File.Exists(logFile)) Process.Start("notepad.exe", "\"" + logFile + "\""); });
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Tắt AI Office", null, delegate { Leave(); });
        menu.Opening += delegate { auto.Checked = Program.StartsWithWindows; };
        tray.ContextMenuStrip = menu;
        tray.MouseClick += delegate(object s, MouseEventArgs e) { if (e.Button == MouseButtons.Left) Open(); };
        tray.Visible = true;
        Listen(open, Open);
        Listen(quit, Leave);
        if (!quiet && !noWindow) { splash = new Splash(icon); splash.Show(); }
        if (SetUp()) Start(); else RunSetup();
    }

    void Listen(EventWaitHandle signal, Action act)
    {
        var thread = new Thread(delegate()
        {
            try { while (true) { signal.WaitOne(); Ui(act); } }
            catch (ObjectDisposedException) { }
        });
        thread.IsBackground = true;
        thread.Start();
    }

    void Ui(Action act)
    {
        try { ui.BeginInvoke(act); } catch (InvalidOperationException) { } // the program is closing
    }

    // The same check as run.bat: the libraries were installed for this version
    bool SetUp()
    {
        try
        {
            string done = Path.Combine(Program.Folder, @".venv\ai-office-deps.toml");
            return File.Exists(python) && File.Exists(done) && File.ReadAllText(done) == File.ReadAllText("pyproject.toml");
        }
        catch (IOException) { return false; }
    }

    // Installing takes minutes and asks questions, so it is done in a window that shows it
    void RunSetup()
    {
        wasSetUp = true;
        if (splash != null) splash.Hide();
        var info = new ProcessStartInfo(Path.Combine(Program.Folder, "run.bat")) { WorkingDirectory = Program.Folder, UseShellExecute = false };
        info.EnvironmentVariables["AI_OFFICE_SETUP_ONLY"] = "1";
        var setup = new Process { StartInfo = info, EnableRaisingEvents = true };
        setup.Exited += delegate { int code = setup.ExitCode; Ui(delegate { if (code != 0) { Close(); return; } if (splash != null) splash.Show(); Start(); }); };
        setup.Start();
    }

    void Start()
    {
        ready = false;
        lock (tail) tail.Clear();
        try { File.WriteAllText(logFile, ""); } catch (IOException) { }
        var info = new ProcessStartInfo(python, Launch)
        {
            WorkingDirectory = Program.Folder, UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true,
            RedirectStandardOutput = true, RedirectStandardError = true, StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        info.EnvironmentVariables["PYTHONUTF8"] = "1";
        info.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
        info.EnvironmentVariables["AI_OFFICE_HIDDEN"] = "1"; // stop when this program closes its end of the input
        info.EnvironmentVariables["AI_OFFICE_NO_BROWSER"] = "1";
        var started = server = new Process { StartInfo = info, EnableRaisingEvents = true };
        started.OutputDataReceived += Heard;
        started.ErrorDataReceived += Heard;
        started.Exited += delegate { started.WaitForExit(); int code = started.ExitCode; Ui(delegate { Ended(code); }); };
        started.Start();
        started.BeginOutputReadLine();
        started.BeginErrorReadLine();
    }

    void Heard(object sender, DataReceivedEventArgs e)
    {
        if (e.Data == null) return;
        lock (tail)
        {
            tail.Add(e.Data);
            if (tail.Count > 14) tail.RemoveAt(0);
            try { File.AppendAllText(logFile, e.Data + Environment.NewLine); } catch (IOException) { }
        }
        if (e.Data.StartsWith("AI Office đã sẵn sàng")) { page = e.Data.EndsWith("#accounts") ? "#accounts" : ""; Ui(Ready); }
    }

    void Ready()
    {
        ready = true;
        tray.Text = "AI Office đang chạy";
        HideSplash();
        string told = Path.Combine(Program.Local, "tray-told");
        if (!File.Exists(told))
        {
            try { File.WriteAllText(told, ""); } catch (IOException) { }
            tray.ShowBalloonTip(8000, "AI Office đang chạy ở đây", "Đóng cửa sổ thì nó vẫn chạy. Bấm biểu tượng này để mở lại, bấm chuột phải để tắt.", ToolTipIcon.Info);
        }
        if (!quiet) ShowWindow();
        quiet = false;
    }

    void Open()
    {
        if (ready) ShowWindow(); else quiet = false; // still starting: open when it is ready
    }

    // The launcher knows which browser and which installed app to use. Started again, it only opens the window.
    void ShowWindow()
    {
        if (noWindow) return;
        var info = new ProcessStartInfo(python, Launch) { WorkingDirectory = Program.Folder, UseShellExecute = false, CreateNoWindow = true };
        info.EnvironmentVariables["PYTHONUTF8"] = "1";
        info.EnvironmentVariables["AI_OFFICE_PAGE"] = page;
        info.EnvironmentVariables["AI_OFFICE_OPEN_ONLY"] = "1";
        page = "";
        Process.Start(info);
    }

    void Ended(int code)
    {
        if (leaving) return;
        if (code == NeedsSetup && !wasSetUp) { RunSetup(); return; }
        if (code == 0 && !ready) { if (!quiet) ShowWindow(); Close(); return; } // already running from a run.bat window
        HideSplash();
        tray.Text = "AI Office đã dừng";
        string said;
        lock (tail) said = string.Join("\n", tail.ToArray());
        if (said.Length > 1200) said = "…" + said.Substring(said.Length - 1200);
        var choice = MessageBox.Show((ready ? "AI Office đã dừng." : "AI Office chưa khởi động được.") + "\n\n" + said
            + "\n\nBấm Yes để thử lại trong cửa sổ cài đặt, No để đóng.", "AI Office", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
        if (choice == DialogResult.Yes) RunSetup(); else Close();
    }

    void HideSplash()
    {
        if (splash == null) return;
        splash.Close();
        splash = null;
    }

    void Leave()
    {
        if (leaving) return;
        leaving = true;
        tray.Text = "AI Office đang tắt";
        var running = server;
        var thread = new Thread(delegate()
        {
            try
            {
                if (running != null && !running.HasExited)
                {
                    running.StandardInput.Close(); // the launcher then stops both servers, and they stop their AI programs
                    if (!running.WaitForExit(15000))
                        Process.Start(new ProcessStartInfo("taskkill", "/PID " + running.Id + " /T /F") { UseShellExecute = false, CreateNoWindow = true }).WaitForExit(5000);
                }
            }
            catch (Exception) { }
            Ui(Close);
        });
        thread.IsBackground = true;
        thread.Start();
    }

    void Close()
    {
        leaving = true;
        tray.Visible = false;
        ExitThread();
    }
}

class Splash : Form
{
    public Splash(Icon icon)
    {
        float s;
        using (var screen = Graphics.FromHwnd(IntPtr.Zero)) s = screen.DpiX / 96;
        Text = "AI Office";
        Icon = icon;
        AutoScaleMode = AutoScaleMode.None;
        FormBorderStyle = FormBorderStyle.None;
        StartPosition = FormStartPosition.CenterScreen;
        TopMost = true;
        BackColor = Color.White;
        ClientSize = new Size((int)(360 * s), (int)(112 * s));
        Image picture = null;
        try { picture = Image.FromFile(Path.Combine(Program.Folder, @"frontend\public\workflow-lab\icon-192.png")); } catch (Exception) { } // the words are enough
        Controls.Add(new PictureBox { Image = picture, SizeMode = PictureBoxSizeMode.Zoom, Bounds = new Rectangle((int)(24 * s), (int)(28 * s), (int)(56 * s), (int)(56 * s)) });
        Controls.Add(new Label { Text = "AI Office", Font = new Font("Segoe UI", 14, FontStyle.Bold), ForeColor = Color.FromArgb(21, 28, 40), AutoSize = true, Location = new Point((int)(96 * s), (int)(24 * s)) });
        Controls.Add(new Label { Text = "Đang khởi động, chờ vài giây…", Font = new Font("Segoe UI", 10), ForeColor = Color.FromArgb(89, 100, 118), AutoSize = true, Location = new Point((int)(97 * s), (int)(56 * s)) });
        Paint += delegate(object o, PaintEventArgs e) { e.Graphics.DrawRectangle(Pens.LightGray, 0, 0, ClientSize.Width - 1, ClientSize.Height - 1); };
    }
}
