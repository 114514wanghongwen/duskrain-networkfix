using System.Net.Http;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.RegularExpressions;
using Velopack;
using Velopack.Logging;
using Velopack.Sources;

namespace Cage.Windows;

internal sealed record ReleaseAsset(string Name, long Size, string Hash);
internal sealed record WorkbenchRelease(string Tag, string Version, bool Preview, ReleaseAsset Package, ReleaseAsset? Setup)
{
    public override string ToString() => Tag + (Preview ? "  ·  预发布" : "");
    public string Page => ReleaseCatalog.Repository + "/releases/tag/" + Tag;
}

internal sealed partial class ReleaseCatalog(HttpClient http)
{
    public const string Repository = "https://github.com/ETO-ze/DuskRain";
    public const string Api = "https://api.github.com/repos/ETO-ze/DuskRain/releases";
    internal static string Current => typeof(ReleaseCatalog).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()!
        .InformationalVersion.Split('+')[0];
    internal static HttpClient CreateClient()
    {
        var client = new HttpClient { Timeout = TimeSpan.FromSeconds(45) };
        client.DefaultRequestHeaders.UserAgent.ParseAdd("DuskRain-Workbench/" + Current);
        return client;
    }

    [GeneratedRegex(@"^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9a-z-]+(?:\.[0-9a-z-]+)*)?\z", RegexOptions.CultureInvariant)]
    private static partial Regex TagSyntax();

    public async Task<List<WorkbenchRelease>> ListAsync(CancellationToken token)
    {
        var releases = new Dictionary<string, WorkbenchRelease>(StringComparer.OrdinalIgnoreCase);
        for (int page = 1; ; page++)
        {
            using var response = await http.GetAsync($"{Api}?per_page=100&page={page}", token);
            if ((int)response.StatusCode is 403 or 429)
                throw new HttpRequestException("GitHub 暂时限制了查询频率，请稍后刷新。");
            response.EnsureSuccessStatusCode();
            using var data = JsonDocument.Parse(await response.Content.ReadAsStreamAsync(token));
            int count = 0;
            foreach (var row in data.RootElement.EnumerateArray())
            {
                count++;
                if (Parse(row) is { } release) releases.TryAdd(release.Tag, release);
            }
            if (count < 100) break;
        }
        return releases.Values.OrderByDescending(r => SemanticVersion.Parse(r.Version)).ToList();
    }

    internal static WorkbenchRelease? Parse(JsonElement row)
    {
        if (row.GetProperty("draft").GetBoolean()) return null;
        var tag = row.GetProperty("tag_name").GetString() ?? "";
        if (tag.Length > 70 || !TagSyntax().IsMatch(tag) || !SemanticVersion.TryParse(tag[1..], out var version) ||
            !string.Equals(version.ToNormalizedString(), tag[1..], StringComparison.Ordinal)) return null;
        ReleaseAsset? package = null, setup = null;
        foreach (var item in row.GetProperty("assets").EnumerateArray())
        {
            string? name = item.GetProperty("name").GetString();
            if (item.GetProperty("state").GetString() != "uploaded" ||
                !item.TryGetProperty("digest", out var digest) || digest.ValueKind != JsonValueKind.String) continue;
            var hash = digest.GetString()!;
            if (!hash.StartsWith("sha256:", StringComparison.Ordinal) || hash.Length != 71 || !hash[7..].All(char.IsAsciiHexDigit)) continue;
            var size = item.GetProperty("size").GetInt64();
            if (size <= 0 || size > int.MaxValue || name == null) continue;
            var asset = new ReleaseAsset(name, size, hash[7..].ToUpperInvariant());
            if (name == $"DuskRain-{tag[1..]}-full.nupkg") package = asset;
            if (name is "DuskRain-win-Setup.exe" or "DuskRain-Setup.exe") setup = asset;
        }
        return package == null ? null : new(tag, tag[1..], row.GetProperty("prerelease").GetBoolean() || version.IsPrerelease, package, setup);
    }

    private static bool Retryable(Exception e) => e switch {
        HttpRequestException { StatusCode: null } => true,
        HttpRequestException { StatusCode: { } code } => (int)code is 408 or 429 or >= 500,
        InvalidDataException => false,
        OperationCanceledException or IOException => true,
        _ => false
    };

    internal async Task DownloadAsync(WorkbenchRelease release, ReleaseAsset asset, string destination, Action<int> progress, CancellationToken token)
    {
        // Only the catalog supplies these two names. Never accept a URL or path from the renderer.
        if (asset != release.Package && asset != release.Setup) throw new InvalidDataException("附件与所选版本不匹配。");
        var url = $"{Repository}/releases/download/{release.Tag}/{asset.Name}";
        const int segment = 8 * 1024 * 1024;
        try
        {
            await using var file = new FileStream(destination, FileMode.Create, FileAccess.ReadWrite, FileShare.None, 131072, true);
            var block = new byte[131072];
            int last = -1;
            while (file.Position < asset.Size)
            {
                long start = file.Position;
                long end = Math.Min(start + segment, asset.Size) - 1;
                bool range = asset.Size > segment || start != 0;
                for (int attempt = 0; ; attempt++)
                {
                    try
                    {
                        using var request = new HttpRequestMessage(HttpMethod.Get, range ? $"{url}?range={start}-{end}" : url);
                        if (range) request.Headers.Range = new System.Net.Http.Headers.RangeHeaderValue(start, end);
                        using var response = await http.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, token);
                        response.EnsureSuccessStatusCode();
                        long stop = asset.Size;
                        if (response.StatusCode == System.Net.HttpStatusCode.PartialContent)
                        {
                            var part = response.Content.Headers.ContentRange;
                            if (!range || part?.From != start || part.To != end || part.Length != asset.Size)
                                throw new InvalidDataException("服务器返回的文件范围与所选附件不符。");
                            stop = end + 1;
                        }
                        else if (start != 0) throw new InvalidDataException("服务器未能按请求续传，请重新下载。");
                        if (response.Content.Headers.ContentLength is long length && length != stop - start)
                            throw new InvalidDataException("附件大小与 GitHub 记录不符。");
                        await using var stream = await response.Content.ReadAsStreamAsync(token);
                        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(token);
                        while (true)
                        {
                            deadline.CancelAfter(TimeSpan.FromMinutes(2));
                            int read = await stream.ReadAsync(block, deadline.Token);
                            if (read == 0) break;
                            if (file.Position + read > stop) throw new InvalidDataException("下载超出所选文件范围。");
                            await file.WriteAsync(block.AsMemory(0, read), token);
                            int percent = (int)Math.Min(99, 100 * file.Position / asset.Size);
                            if (percent > last) { progress(percent); last = percent; }
                        }
                        if (file.Position != stop) throw new EndOfStreamException("下载中途断开。");
                        break;
                    }
                    catch (Exception e) when (!token.IsCancellationRequested && attempt < 2 && Retryable(e))
                    {
                        // A validated range header and counted writes let the next request resume a partial response.
                        // The complete file is still hashed before installation.
                        if (file.Position > start && file.Position < asset.Size) break;
                        file.SetLength(start); file.Position = start;
                        await Task.Delay(TimeSpan.FromSeconds(attempt + 1), token);
                    }
                }
            }
            file.Position = 0;
            var hash = await SHA256.HashDataAsync(file, token);
            if (!CryptographicOperations.FixedTimeEquals(hash, Convert.FromHexString(asset.Hash)))
                throw new InvalidDataException("下载校验失败，请重新下载。");
            progress(100);
        }
        catch { File.Delete(destination); throw; }
    }
}

// Each release is its own single-package feed. Selection of an older release cannot resolve to 'latest'.
internal sealed class SelectedReleaseSource(ReleaseCatalog catalog, WorkbenchRelease release) : IUpdateSource
{
    public Task<VelopackAssetFeed> GetReleaseFeed(IVelopackLogger logger, string? appId, string channel, Guid? stagingId, VelopackAsset? latestLocalRelease)
    {
        if (appId != "DuskRain") throw new InvalidDataException("软件标识不匹配。");
        return Task.FromResult(new VelopackAssetFeed { Assets = [new VelopackAsset {
            PackageId = "DuskRain", Version = SemanticVersion.Parse(release.Version), Type = VelopackAssetType.Full,
            FileName = release.Package.Name, SHA256 = release.Package.Hash, Size = release.Package.Size
        }] });
    }

    public Task DownloadReleaseEntry(IVelopackLogger logger, VelopackAsset asset, string localFile, Action<int> progress, CancellationToken token)
    {
        if (asset.FileName != release.Package.Name || asset.SHA256 != release.Package.Hash) throw new InvalidDataException("更新包与所选版本不匹配。");
        return catalog.DownloadAsync(release, release.Package, localFile, progress, token);
    }
}
