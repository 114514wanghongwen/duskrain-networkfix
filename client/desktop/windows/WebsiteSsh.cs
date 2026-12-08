using System.Diagnostics;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace Cage.Windows;

internal sealed record WebsiteProfile(string Host, string User, int Port);

internal static class WebsiteSsh
{
    private static string ProfileFile => Path.Combine(Backend.PersonalUiRoot, "website-ssh.json");
    private static WebsiteProfile Read()
    {
        try { return JsonSerializer.Deserialize<WebsiteProfile>(File.ReadAllText(ProfileFile)) ?? new("", "", 22); }
        catch (Exception e) when (e is IOException or JsonException or UnauthorizedAccessException) { return new("", "", 22); }
    }

    public static async Task<object> Choose(Form owner, CancellationToken token)
    {
        var saved = Read();
        using var dialog = new Form { Text = "DuskRain · 网站 SSH", FormBorderStyle = FormBorderStyle.FixedDialog,
            StartPosition = FormStartPosition.CenterParent, ClientSize = new Size(500, 300), AutoScaleMode = AutoScaleMode.Dpi,
            MinimizeBox = false, MaximizeBox = false, ShowInTaskbar = false };
        var host = new TextBox { Text = saved.Host, Width = 320 };
        var user = new TextBox { Text = saved.User, Width = 320 };
        var port = new NumericUpDown { Minimum = 1, Maximum = 65535, Value = Math.Clamp(saved.Port,1,65535), Width = 100 };
        var connection = new Button { Text = "打开 SSH 终端", AutoSize = true, DialogResult = DialogResult.OK };
        var publicKey = new Button { Text = "准备设备公钥", AutoSize = true, DialogResult = DialogResult.Yes };
        var cancel = new Button { Text = "取消", AutoSize = true, DialogResult = DialogResult.Cancel };
        var grid = new TableLayoutPanel { Dock = DockStyle.Fill, Padding = new Padding(18), ColumnCount = 2, RowCount = 5 };
        var info = new Label { Text = "使用 Windows 已信任的服务器指纹。私钥在隔离终端内生成，连接后由你输入命令。", AutoSize = true, MaximumSize = new Size(450,0) };
        grid.Controls.Add(info,0,0); grid.SetColumnSpan(info,2);
        foreach (var (row,label,input) in new (int,string,Control)[] { (1,"网站主机",host),(2,"SSH 用户",user),(3,"端口",port) }) {
            grid.Controls.Add(new Label { Text = label, AutoSize = true, Anchor = AnchorStyles.Left },0,row);
            grid.Controls.Add(input,1,row);
        }
        var buttons = new FlowLayoutPanel { Dock = DockStyle.Fill, AutoSize = true };
        buttons.Controls.AddRange([connection,publicKey,cancel]); grid.Controls.Add(buttons,0,4); grid.SetColumnSpan(buttons,2);
        dialog.Controls.Add(grid); dialog.AcceptButton = connection; dialog.CancelButton = cancel;
        var selected = dialog.ShowDialog(owner);
        if (selected is not (DialogResult.OK or DialogResult.Yes)) return new { canceled = true };
        var site = new WebsiteProfile(host.Text.Trim().ToLowerInvariant(),user.Text.Trim(),(int)port.Value);
        var prepared = await Prepare(site, token);
        Directory.CreateDirectory(Backend.PersonalUiRoot);
        var tmp = ProfileFile + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try { File.WriteAllText(tmp, JsonSerializer.Serialize(site)); File.Move(tmp, ProfileFile, true); }
        finally { File.Delete(tmp); }
        return new { mode = selected == DialogResult.Yes ? "publicKey" : "connect", profile = prepared };
    }

    public static async Task<string> Prepare(WebsiteProfile site, CancellationToken token)
    {
        if (site.Port is < 1 or > 65535 || site.Host.Length is 0 or > 253 ||
            !Regex.IsMatch(site.Host, @"\A[a-zA-Z0-9][a-zA-Z0-9.:\-]*\z") ||
            (Uri.CheckHostName(site.Host) == UriHostNameType.Unknown && !IPAddress.TryParse(site.Host, out _)) ||
            !Regex.IsMatch(site.User, @"\A[a-zA-Z_][a-zA-Z0-9._-]{0,63}\z"))
            throw new InvalidDataException("请填写有效的网站主机、端口和 SSH 用户。");
        var known = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".ssh", "known_hosts");
        if (!File.Exists(known)) throw new IOException("Windows 尚未保存这台服务器的指纹。请先对照服务商提供的主机指纹完成验证。");
        var keygen = Path.Combine(Environment.SystemDirectory, "OpenSSH", "ssh-keygen.exe");
        var lookup = site.Port == 22 ? site.Host : $"[{site.Host}]:{site.Port}";
        using var proc = Process.Start(Backend.StartInfo(keygen, "-F", lookup, "-f", known)) ?? throw new IOException("无法读取服务器指纹。");
        var errors = Backend.Drain(proc.StandardError,token);
        var text = await Backend.ReadLimited(proc.StandardOutput,64*1024,token);
        await proc.WaitForExitAsync(token); await errors;
        var pins = new List<string>();
        foreach (var line in text.Split('\n',StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)) {
            if (line.StartsWith('#')) continue;
            if (line.StartsWith('@')) throw new IOException("这台服务器有撤销或证书标记，请先核对 Windows 主机信任记录。");
            var parts = Regex.Split(line,@"\s+");
            if (parts.Length >= 3 && Regex.IsMatch(parts[1],@"\A(?:ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(?:256|384|521))\z") &&
                Regex.IsMatch(parts[2],@"\A[A-Za-z0-9+/]{32,8192}={0,2}\z")) pins.Add(parts[1]+" "+parts[2]);
        }
        if (proc.ExitCode != 0 || pins.Count == 0) throw new IOException("Windows 没有该地址与端口的可信主机指纹，请先与服务商核对。");
        var id = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes($"{site.Host}\n{site.Port}\n{site.User}")))[..24].ToLowerInvariant();
        var payload = Convert.ToBase64String(JsonSerializer.SerializeToUtf8Bytes(new {id,host=site.Host,user=site.User,port=site.Port,pins}));
        var code = Convert.ToBase64String(Encoding.UTF8.GetBytes(GuestSetup));
        var (exit,data) = await Backend.Json(["run","python3","-c",$"exec(__import__('base64').b64decode('{code}'))",payload],token,TimeSpan.FromSeconds(25));
        if (exit != 0 || data.Text("profile") != id) throw new IOException("隔离终端准备网站 SSH 配置失败。");
        return id;
    }

    private const string GuestSetup = """"
        import base64,json,os,pathlib,stat,sys,tempfile
        p=json.loads(base64.b64decode(sys.argv[1]))
        base=pathlib.Path.home()/'.ssh'
        d=base/'duskrain-sites'/p['id']
        for folder in (base,d.parent,d):
            folder.mkdir(mode=0o700,exist_ok=True)
            st=folder.lstat()
            if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o022:
                raise SystemExit('unsafe SSH directory')
        def write(name, data):
            fd,tmp=tempfile.mkstemp(dir=d)
            try:
                with os.fdopen(fd,'w') as stream: stream.write(data)
                os.replace(tmp,d/name)
            finally:
                if os.path.exists(tmp): os.unlink(tmp)
        # Pin files by content so concurrent readers see a consistent config on rotation.
        import hashlib
        keys=''.join('duskrain-site '+key+'\n' for key in sorted(set(p['pins'])))
        known='host-'+hashlib.sha256(keys.encode()).hexdigest()[:24]
        write(known,keys)
        conf=f"""Host website
          HostName {p['host']}
          User {p['user']}
          Port {p['port']}
          HostKeyAlias duskrain-site
          UserKnownHostsFile "{d/known}"
          GlobalKnownHostsFile /dev/null
          IdentityFile "{d/'id_ed25519'}"
          IdentitiesOnly yes
          IdentityAgent none
          StrictHostKeyChecking yes
          UpdateHostKeys no
          PreferredAuthentications publickey
          PasswordAuthentication no
          KbdInteractiveAuthentication no
          ForwardAgent no
          ForwardX11 no
          ClearAllForwardings yes
          ConnectTimeout 8
        """
        write('config',conf)
        print(json.dumps({'profile':p['id']}))
        """";
}
