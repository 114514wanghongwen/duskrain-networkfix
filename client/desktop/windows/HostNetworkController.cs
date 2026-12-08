using System.ComponentModel;
using System.Diagnostics;
using System.Net;
using System.Net.NetworkInformation;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace Cage.Windows;

internal sealed class HostNetworkController : IDisposable
{
    internal sealed record Settings(int Port = 7890, string Tunnel = "");
    public sealed record Snapshot([property: JsonPropertyName("mode")] string Mode,
        [property: JsonPropertyName("busy")] bool Busy = false, [property: JsonPropertyName("state")] string State = "ready",
        [property: JsonPropertyName("target")] string? Target = null, [property: JsonPropertyName("vpnEnabled")] bool? VpnEnabled = null);
    private const string Internet = @"Software\Microsoft\Windows\CurrentVersion\Internet Settings";
    private readonly string path = Path.Combine(Backend.PersonalUiRoot, "host-network.json");
    private readonly System.Windows.Forms.Timer timer = new() { Interval = 5000 };
    private Settings settings = new();
    private bool invalidSettings, disposed;
    private string beforeVpn = "direct";
    public Snapshot Status { get; private set; } = new("unknown");
    public event Action<Snapshot>? StateChanged;
    private static bool Valid(Settings s) => s.Port is >= 1 and <= 65535 && s.Tunnel != null &&
        (s.Tunnel == "" || Regex.IsMatch(s.Tunnel, @"\A[A-Za-z0-9_=+.-]{1,32}\z"));
    public HostNetworkController()
    {
        try {
            if (File.Exists(path)) {
                var stored = JsonSerializer.Deserialize<Settings>(File.ReadAllText(path));
                if (stored != null && Valid(stored)) settings = stored; else invalidSettings = true;
            }
        } catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException) { invalidSettings = true; }
        timer.Tick += (_, _) => { if (!Status.Busy) Set(Read()); };
    }
    public void Start() { timer.Start(); Set(Read()); }
    public void Dispose() { disposed = true; timer.Dispose(); }
    private Snapshot Set(Snapshot value)
    {
        if (!disposed && Status != value) { Status = value; StateChanged?.Invoke(value); }
        return value;
    }
    public void Configure(Form owner)
    {
        if (Status.Busy) return;
        using var form = new Form { Text = "Windows 网络连接设置", AutoScaleMode = AutoScaleMode.Dpi, ClientSize = new(450,205),
            FormBorderStyle = FormBorderStyle.FixedDialog, StartPosition = FormStartPosition.CenterParent, MinimizeBox = false, MaximizeBox = false };
        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, RowCount = 4, Padding = new Padding(15) };
        var port = new NumericUpDown { Minimum = 1, Maximum = 65535, Value = settings.Port };
        var tunnel = new TextBox { Text = settings.Tunnel, Width = 170 };
        var note = new Label { Text = "Clash 需先启动本机 HTTP 或 mixed 监听。隧道名称可留空。", AutoSize = true };
        var save = new Button { Text = "保存", AutoSize = true, DialogResult = DialogResult.OK };
        layout.Controls.Add(new Label { Text = "Clash 回环端口", AutoSize = true },0,0); layout.Controls.Add(port,1,0);
        layout.Controls.Add(new Label { Text = "已安装的 WireGuard 隧道名称", AutoSize = true },0,1); layout.Controls.Add(tunnel,1,1);
        layout.Controls.Add(note,0,2); layout.SetColumnSpan(note,2); layout.Controls.Add(save,1,3);
        form.Controls.Add(layout); form.AcceptButton = save;
        if (form.ShowDialog(owner) != DialogResult.OK) return;
        var edited = new Settings((int)port.Value, tunnel.Text.Trim());
        if (!Valid(edited)) { MessageBox.Show(owner,"请填写有效的 WireGuard 隧道名称。"); return; }
        if (Status.Mode is "clash" or "wireguard" && edited != settings)
        { MessageBox.Show(owner,"请先关闭当前代理或隧道，再修改连接设置。"); return; }
        try {
            Directory.CreateDirectory(Backend.PersonalUiRoot);
            var tmp = path + "." + Guid.NewGuid().ToString("N");
            try { File.WriteAllText(tmp,JsonSerializer.Serialize(edited)); File.Move(tmp,path,true); } finally { File.Delete(tmp); }
            settings = edited; invalidSettings = false; Set(Read());
        } catch (Exception e) when (e is IOException or UnauthorizedAccessException) { MessageBox.Show(owner,"无法保存本机连接设置。"); }
    }

    private string Proxy => "127.0.0.1:" + settings.Port;
    private bool IsListening() => IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners()
        .Any(ep => ep.Port == settings.Port && (ep.Address.Equals(IPAddress.Loopback) || ep.Address.Equals(IPAddress.Any)));
    private bool? Vpn()
    {
        if (settings.Tunnel.Length == 0) return false;
        var manager = OpenSCManager(null,null,1);
        if (manager == IntPtr.Zero) return null;
        try {
            var service = OpenService(manager,"WireGuardTunnel$" + settings.Tunnel,4);
            if (service == IntPtr.Zero) return null;
            try { return QueryServiceStatus(service,out var s) ? s.State switch { 1 => false, 4 => true, _ => null } : null; }
            finally { CloseServiceHandle(service); }
        } finally { CloseServiceHandle(manager); }
    }
    private Snapshot Read()
    {
        if (invalidSettings) return new("unknown");
        try {
            using var key = Registry.CurrentUser.OpenSubKey(Internet);
            using var con = key?.OpenSubKey("Connections");
            bool? vpn = Vpn();
            bool? visible = settings.Tunnel.Length == 0 ? null : vpn;
            bool auto = Equals(key?.GetValue("AutoDetect"),1) || !string.IsNullOrWhiteSpace(key?.GetValue("AutoConfigURL") as string) ||
                (con?.GetValue("DefaultConnectionSettings") is byte[] { Length: >= 12 } d && (BitConverter.ToUInt32(d,8) & 12u) != 0);
            if (key == null || auto || !vpn.HasValue) return new("unknown", VpnEnabled:visible);
            bool enabled = Equals(key.GetValue("ProxyEnable"),1);
            if (!enabled) return new(vpn.Value ? "wireguard" : "direct", VpnEnabled:visible);
            bool own = string.Equals(key.GetValue("ProxyServer") as string,Proxy,StringComparison.OrdinalIgnoreCase);
            return new(!vpn.Value && own && IsListening() ? "clash" : "unknown", VpnEnabled:visible);
        } catch (Exception e) when (e is IOException or UnauthorizedAccessException or System.Security.SecurityException or NetworkInformationException) { return new("unknown"); }
    }

    public Task<Snapshot> SetVpn(bool enabled, Func<string,bool> confirm) => Switch(enabled ? "wireguard" : beforeVpn,confirm);
    public async Task<Snapshot> Switch(string target, Func<string,bool> confirm)
    {
        if (Status.Busy || disposed) return Status;
        var old = Read();
        if (old.Mode == target) return Set(old);
        if (old.Mode == "unknown" || target is not ("clash" or "wireguard" or "direct") ||
            (target == "wireguard" && settings.Tunnel.Length == 0))
            return Set(old with { State = "error", Target = target });
        Set(old with { Busy = true, Target = target });
        try {
            await Task.Yield();
            if (disposed || !confirm(target)) return Set(Read() with { State = "canceled", Target = target });
            await Task.Run(() => Change(old,target));
            if (target == "wireguard") beforeVpn = old.Mode;
            return Set(Read() with { State = "success", Target = target });
        } catch (Exception e) when (e is IOException or UnauthorizedAccessException or Win32Exception or InvalidOperationException or NetworkInformationException or System.Security.SecurityException) {
            return Set(Read() with { State = "error", Target = target });
        }
    }
    private void Change(Snapshot old, string target)
    {
        if (Read().Mode != old.Mode) throw new IOException("网络状态已经改变。");
        if (target == "clash" && !IsListening()) throw new IOException("请先启动 Clash。");
        using var key = Registry.CurrentUser.OpenSubKey(Internet, writable: true) ?? throw new IOException("无法访问系统代理。");
        var oldProxy = key.GetValue("ProxyServer") as string;
        var oldFlag = key.GetValue("ProxyEnable");
        bool proxyChanged = false, serviceAttempted = false;
        bool wantedVpn = target == "wireguard";
        try {
            if (old.Mode == "clash" || target == "clash") {
                proxyChanged = true;
                if (target == "clash") key.SetValue("ProxyServer",Proxy,RegistryValueKind.String);
                key.SetValue("ProxyEnable",target == "clash" ? 1 : 0,RegistryValueKind.DWord); NotifyProxy();
            }
            if (wantedVpn != (old.VpnEnabled == true)) {
                serviceAttempted = true; SetTunnel(wantedVpn);
            }
            if (Read().Mode != target) throw new IOException("无法确认网络切换。");
        } catch {
            try {
                if (serviceAttempted && Vpn() != (old.VpnEnabled == true)) SetTunnel(old.VpnEnabled == true);
            } finally {
                if (proxyChanged) {
                    if (oldProxy == null) key.DeleteValue("ProxyServer",false); else key.SetValue("ProxyServer",oldProxy);
                    if (oldFlag == null) key.DeleteValue("ProxyEnable",false); else key.SetValue("ProxyEnable",oldFlag,RegistryValueKind.DWord);
                    NotifyProxy();
                }
            }
            throw;
        }
    }
    private void SetTunnel(bool enabled)
    {
        var start = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"sc.exe")) {
            UseShellExecute = true, Verb = "runas", WindowStyle = ProcessWindowStyle.Hidden };
        start.ArgumentList.Add(enabled ? "start" : "stop"); start.ArgumentList.Add("WireGuardTunnel$" + settings.Tunnel);
        using var process = Process.Start(start) ?? throw new IOException("无法请求服务控制。");
        if (!process.WaitForExit(30000) || process.ExitCode != 0) throw new IOException("服务控制请求失败。");
        if (!SpinWait.SpinUntil(() => Vpn() == enabled,TimeSpan.FromSeconds(15))) throw new IOException("WireGuard 状态尚未就绪。");
    }
    private static void NotifyProxy() { InternetSetOption(IntPtr.Zero,39,IntPtr.Zero,0); InternetSetOption(IntPtr.Zero,37,IntPtr.Zero,0); }
    [StructLayout(LayoutKind.Sequential)] private struct ServiceStatus { public uint Type,State,Accepted,Exit,Specific,Checkpoint,WaitHint; }
    [DllImport("advapi32",CharSet=CharSet.Unicode)] private static extern IntPtr OpenSCManager(string? machine,string? database,uint access);
    [DllImport("advapi32",CharSet=CharSet.Unicode)] private static extern IntPtr OpenService(IntPtr manager,string name,uint access);
    [DllImport("advapi32")] private static extern bool QueryServiceStatus(IntPtr service,out ServiceStatus status);
    [DllImport("advapi32")] private static extern bool CloseServiceHandle(IntPtr handle);
    [DllImport("wininet", CharSet=CharSet.Unicode)] private static extern bool InternetSetOption(IntPtr handle,int option,IntPtr buffer,int size);
}
