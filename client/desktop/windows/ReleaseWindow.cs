using System.Diagnostics;
using System.Text.Json;
using Velopack;

namespace Cage.Windows;

internal sealed class ReleaseWindow : Form
{
    private readonly ReleaseCatalog catalog;
    private readonly Func<CancellationToken, Task> prepare;
    private readonly Action exitWorkbench;
    private readonly CancellationTokenSource lifetime = new();
    private readonly ComboBox versions = new() { DropDownStyle = ComboBoxStyle.DropDownList, Dock = DockStyle.Fill };
    private readonly CheckBox preview = new() { Text = "包括预发布版", AutoSize = true };
    private readonly Button refresh = new() { Text = "刷新列表", AutoSize = true };
    private readonly Button install = new() { Text = "下载所选版本", AutoSize = true, Enabled = false };
    private readonly LinkLabel notes = new() { Text = "查看此版本的发布说明", AutoSize = true, Enabled = false };
    private readonly Label status = new() { Dock = DockStyle.Fill, AutoEllipsis = true };
    private readonly ProgressBar bar = new() { Dock = DockStyle.Fill };
    private List<WorkbenchRelease> releases = [];
    private bool busy;
    private bool applying;

    public ReleaseWindow(ReleaseCatalog catalog, Func<CancellationToken, Task> prepare, Action exitWorkbench, WindowChrome theme)
    {
        this.catalog = catalog; this.prepare = prepare; this.exitWorkbench = exitWorkbench;
        Text = "DuskRain · 版本与更新";
        BackColor = theme.Background; ForeColor = theme.Foreground;
        Font = new Font("Segoe UI", 10F);
        HandleCreated += (_, _) => theme.Apply(Handle, null);
        StartPosition = FormStartPosition.CenterParent;
        AutoScaleMode = AutoScaleMode.Dpi; ClientSize = new Size(510, 275); MinimumSize = new Size(465, 310);
        MinimizeBox = false; MaximizeBox = false; ShowInTaskbar = false;
        var grid = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 7, Padding = new Padding(20) };
        grid.RowStyles.Add(new(SizeType.AutoSize)); grid.RowStyles.Add(new(SizeType.AutoSize));
        grid.RowStyles.Add(new(SizeType.AutoSize)); grid.RowStyles.Add(new(SizeType.AutoSize));
        grid.RowStyles.Add(new(SizeType.Percent, 100)); grid.RowStyles.Add(new(SizeType.Absolute, 18)); grid.RowStyles.Add(new(SizeType.AutoSize));
        var title = new Label { Text = $"当前版本  v{ReleaseCatalog.Current}", AutoSize = true, Margin = new Padding(3, 3, 3, 12) };
        title.Font = new Font(Font, FontStyle.Bold);
        versions.FlatStyle = FlatStyle.Flat; versions.BackColor = theme.Palette.MenuBackground; versions.ForeColor = ForeColor;
        versions.AccessibleName = "要下载的版本";
        notes.LinkColor = theme.Palette.MenuForeground; status.ForeColor = theme.Palette.IconMuted;
        status.Padding = new Padding(0, 8, 0, 0); bar.Visible = false;
        var pickerOptions = new FlowLayoutPanel { Dock = DockStyle.Fill, AutoSize = true };
        pickerOptions.Controls.Add(preview); pickerOptions.Controls.Add(refresh);
        var buttons = new FlowLayoutPanel { Dock = DockStyle.Fill, AutoSize = true, FlowDirection = FlowDirection.RightToLeft };
        var close = new Button { Text = "关闭", AutoSize = true };
        foreach (var button in new[] { close, refresh, install })
        {
            button.FlatStyle = FlatStyle.Flat; button.FlatAppearance.BorderColor = theme.Palette.Border;
            button.BackColor = button == install ? theme.Foreground : theme.Palette.MenuBackground;
            button.ForeColor = button == install ? theme.Background : theme.Foreground;
            button.Padding = new Padding(7, 2, 7, 2);
        }
        preview.Margin = new Padding(3, 8, 12, 4);
        buttons.Controls.Add(close); buttons.Controls.Add(install);
        grid.Controls.Add(title, 0, 0); grid.Controls.Add(pickerOptions, 0, 1); grid.Controls.Add(versions, 0, 2);
        grid.Controls.Add(notes, 0, 3); grid.Controls.Add(status, 0, 4); grid.Controls.Add(bar, 0, 5);
        grid.Controls.Add(buttons, 0, 6); Controls.Add(grid);
        close.Click += (_, _) => Close();
        preview.CheckedChanged += (_, _) => FillVersions();
        versions.SelectedIndexChanged += (_, _) => DisplaySelection();
        refresh.Click += async (_, _) => await RefreshList();
        install.Click += async (_, _) => await InstallSelected();
        notes.LinkClicked += (_, _) => {
            if (versions.SelectedItem is WorkbenchRelease r) Process.Start(new ProcessStartInfo(r.Page) { UseShellExecute = true });
        };
        Shown += async (_, _) => await RefreshList();
        FormClosing += (_, e) => {
            if (applying) { e.Cancel = true; return; }
            lifetime.Cancel();
        };
    }

    private void SetBusy(bool value)
    {
        busy = value;
        refresh.Enabled = preview.Enabled = !value;
        versions.Enabled = !value && versions.Items.Count > 0;
        notes.Enabled = !value && versions.SelectedIndex >= 0;
        install.Enabled = !value && versions.SelectedItem is WorkbenchRelease selected && selected.Version != ReleaseCatalog.Current;
    }

    private async Task RefreshList()
    {
        if (busy) return;
        SetBusy(true); status.Text = "正在向 GitHub 查询公开版本…";
        try
        {
            releases = await catalog.ListAsync(lifetime.Token);
            if (IsDisposed) return;
            FillVersions();
        }
        catch (Exception error) when (!IsDisposed) { status.Text = "读取版本失败。" + error.Message; }
        catch (Exception) when (IsDisposed) { }
        finally { if (!IsDisposed) SetBusy(false); }
    }

    private void FillVersions()
    {
        string? previous = (versions.SelectedItem as WorkbenchRelease)?.Tag;
        versions.Items.Clear();
        foreach (var r in releases.Where(r => preview.Checked || !r.Preview)) versions.Items.Add(r);
        if (versions.Items.Count > 0)
        {
            var restored = versions.Items.Cast<WorkbenchRelease>().ToList().FindIndex(r => r.Tag == previous);
            versions.SelectedIndex = Math.Max(0, restored);
        }
        DisplaySelection();
    }

    private void DisplaySelection()
    {
        var r = versions.SelectedItem as WorkbenchRelease;
        versions.Visible = notes.Visible = install.Visible = r != null;
        notes.Enabled = !busy && r != null;
        install.Enabled = !busy && r != null && r.Version != ReleaseCatalog.Current;
        if (r == null) { status.Text = "暂时没有可安装的版本。维护者发布含 Windows 更新包的 Release 后会显示在这里。"; return; }
        status.Text = r.Version == ReleaseCatalog.Current ? "已安装此版本。" :
            $"{(UpdatePolicy.IsNewer(r.Version, ReleaseCatalog.Current) ? "更新至" : "回到")} {r.Tag}　·　完整更新包 {r.Package.Size / 1048576d:F1} MB";
    }

    private async Task InstallSelected()
    {
        if (busy || versions.SelectedItem is not WorkbenchRelease r || r.Version == ReleaseCatalog.Current) return;
        var token = lifetime.Token;
        SetBusy(true); bar.Visible = true; bar.Value = 0; status.Text = "正在下载并校验 " + r.Tag + "…";
        string? tempDir = null;
        try
        {
            var managed = new UpdateManager(new SelectedReleaseSource(catalog, r), new UpdateOptions { AllowVersionDowngrade = true });
            var progress = new Progress<int>(v => { if (!IsDisposed) bar.Value = Math.Clamp(v, 0, 100); });
            Action<int> report = ((IProgress<int>)progress).Report;
            UpdateInfo? update = null;
            string? setupPath = null;
            if (managed.IsInstalled)
            {
                update = await managed.CheckForUpdatesAsync();
                if (update == null || update.TargetFullRelease.Version.ToNormalizedString() != r.Version)
                    throw new InvalidDataException("更新包版本与选择不一致。");
                await managed.DownloadUpdatesAsync(update, report, token);
            }
            else
            {
                var setup = r.Setup ?? throw new InvalidDataException("这一版没有上传安装程序，无法从源码运行版迁移。");
                tempDir = Directory.CreateTempSubdirectory("DuskRain-update-").FullName;
                setupPath = Path.Combine(tempDir, setup.Name);
                await catalog.DownloadAsync(r, setup, setupPath, report, token);
            }
            token.ThrowIfCancellationRequested();
            bool older = UpdatePolicy.IsNewer(ReleaseCatalog.Current, r.Version);
            string warning = older ? "\n旧版可能无法读取新版生成的数据，请先备份重要项目。" : "";
            if (MessageBox.Show(this, $"已校验 {r.Tag}。请保存工作并停止运行中的隔离环境。现在安装并重新打开工作台？{warning}",
                "安装所选版本", MessageBoxButtons.OKCancel, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) != DialogResult.OK)
            { status.Text = "已取消安装。"; return; }

            applying = true;
            await prepare(token);
            if (update != null) managed.WaitExitThenApplyUpdates(update.TargetFullRelease, silent: false, restart: true);
            else
            {
                Process.Start(new ProcessStartInfo(setupPath!) { UseShellExecute = true });
                tempDir = null; // The running bootstrapper owns this temporary file.
            }
            applying = false;
            Close();
            exitWorkbench();
        }
        catch (Exception error) when (!IsDisposed) { status.Text = "未安装。" + error.Message; }
        catch (Exception) when (IsDisposed) { }
        finally
        {
            applying = false;
            if (tempDir != null)
            {
                try { if (r.Setup != null) File.Delete(Path.Combine(tempDir, r.Setup.Name)); Directory.Delete(tempDir); }
                catch (IOException) { }
            }
            if (!IsDisposed) { bar.Visible = false; SetBusy(false); }
        }
    }
}

internal sealed class ReleaseReminder(ReleaseCatalog catalog)
{
    private sealed record State(DateTimeOffset Checked, string? Notified);
    private readonly string path = Path.Combine(Backend.PersonalUiRoot, "release-check.json");
    private bool busy;
    private DateTimeOffset retry;
    public async Task<string?> Check(CancellationToken token)
    {
        if (busy || DateTimeOffset.UtcNow < retry) return null;
        busy = true;
        try
        {
            State? state = null;
            try { state = JsonSerializer.Deserialize<State>(File.ReadAllText(path)); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException) { }
            var now = DateTimeOffset.UtcNow;
            if (state != null && state.Checked <= now && now - state.Checked < TimeSpan.FromDays(1)) return null;
            var latest = (await catalog.ListAsync(token)).FirstOrDefault(r => !r.Preview && UpdatePolicy.IsNewer(r.Version, ReleaseCatalog.Current))?.Tag;
            string? notification = latest != null && latest != state?.Notified ? latest : null;
            Directory.CreateDirectory(Backend.PersonalUiRoot);
            string tmp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try { File.WriteAllText(tmp, JsonSerializer.Serialize(new State(now, latest))); File.Move(tmp, path, true); }
            finally { File.Delete(tmp); }
            return notification;
        }
        catch (Exception) when (!token.IsCancellationRequested) { retry = DateTimeOffset.UtcNow.AddHours(1); return null; }
        catch (OperationCanceledException) { return null; }
        finally { busy = false; }
    }
}
