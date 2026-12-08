using Velopack;

namespace Cage.Windows;

internal static class UpdatePolicy
{
    public static string AppReference(string kind) => kind switch {
        "source" => ReleaseCatalog.Repository,
        "releases" => ReleaseCatalog.Repository + "/releases",
        "proxy-migration" => "https://github.com/Lee-xeo/Claude-Cage/blob/main/docs/guide/network.md#%E4%BB%8E%E6%9C%AC%E6%9C%BA%E4%BB%A3%E7%90%86%E8%BD%AF%E4%BB%B6%E5%AF%BC%E5%85%A5",
        _ => throw new InvalidDataException("未知的项目页面")
    };

    public static bool IsWorkbench(string? raw, int port) =>
        Uri.TryCreate(raw, UriKind.Absolute, out var url) && port > 0 &&
        url.Scheme == "http" && url.Host == "localhost" && url.Port == port &&
        url.UserInfo.Length == 0;

    public static bool AllowMicrophonePermission(string? raw, int port) => IsWorkbench(raw, port);

    public static Uri Entry(string raw)
    {
        if (!Uri.TryCreate(raw, UriKind.Absolute, out var url) ||
            !IsWorkbench(raw, url.Port) || url.Port <= 0 || url.Fragment.Length < 2)
            throw new InvalidDataException("后台返回了无效的工作台地址");
        return url;
    }

    public static bool IsNewer(string candidate, string current) =>
        SemanticVersion.TryParse(candidate, out var newer) && SemanticVersion.TryParse(current, out var installed) && newer > installed;
}
