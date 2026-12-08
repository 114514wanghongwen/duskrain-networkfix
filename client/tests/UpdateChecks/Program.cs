using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Cage.Windows;
using Velopack;

internal static class Program
{
    static async Task<int> Main(string[] args)
    {
        VelopackApp.Build().SetAutoApplyOnStartup(false).Run();
        if (args.SequenceEqual(["policy"])) { PolicyChecks(); return 0; }
        if (args.SequenceEqual(["catalog"])) { await CatalogChecks(); return 0; }
        string? dir = Environment.GetEnvironmentVariable("DUSKRAIN_TEST_FIXTURE");
        if (dir == null || !File.Exists(Path.Combine(dir,"fixture.marker"))) return 0;
        try { await RoundTrip(dir); return 0; }
        catch (Exception e) { File.WriteAllText(Path.Combine(dir,"failed.txt"),e.ToString()); return 1; }
    }

    private sealed class Handler(Func<HttpRequestMessage,HttpResponseMessage> handle) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request,CancellationToken cancellationToken)
            => Task.FromResult(handle(request));
    }
    private static void Check(bool value,string name) { if (!value) throw new Exception("Failed: " + name); }
    private static void PolicyChecks()
    {
        Check(UpdatePolicy.AppReference("source") == ReleaseCatalog.Repository,"Dusk source identity");
        Check(UpdatePolicy.AppReference("releases") == ReleaseCatalog.Repository + "/releases","Dusk update identity");
        Check(UpdatePolicy.AppReference("proxy-migration") == "https://github.com/Lee-xeo/Claude-Cage/blob/main/docs/guide/network.md#%E4%BB%8E%E6%9C%AC%E6%9C%BA%E4%BB%A3%E7%90%86%E8%BD%AF%E4%BB%B6%E5%AF%BC%E5%85%A5","fixed proxy migration guide");
        foreach (string kind in new[]{"", "https://example.com", "file:///C:/Windows", "proxy-migration?url=https://example.com"}) {
            try { UpdatePolicy.AppReference(kind); throw new Exception("accepted arbitrary reference"); }
            catch (InvalidDataException) { }
        }
        Check(UpdatePolicy.IsWorkbench("http://localhost:43123/#session",43123),"active local origin");
        foreach (string origin in new[]{"http://localhost:43124", "https://localhost:43123", "http://127.0.0.1:43123", "http://localhost.example.com:43123", "http://user@localhost:43123", "file:///C:/index.html"})
            Check(!UpdatePolicy.IsWorkbench(origin,43123),"reject untrusted origin " + origin);
        Check(!UpdatePolicy.IsWorkbench("http://localhost:43123",0),"no active backend");
        Console.WriteLine("Policy checks passed: fixed project references, Dusk update identity, unknown references rejected, trusted localhost origin unchanged.");
    }
    private static HttpResponseMessage Json(object body) => new(HttpStatusCode.OK) {
        Content = new StringContent(JsonSerializer.Serialize(body),Encoding.UTF8,"application/json") };
    private static object Row(string version, long size, string hash, bool draft = false, bool preview = false) =>
        new { tag_name = "v"+version, draft, prerelease = preview, assets = new[] {
            new { name = $"DuskRain-{version}-full.nupkg", state = "uploaded", digest = hash, size },
            new { name = "DuskRain-win-Setup.exe", state = "uploaded", digest = hash, size },
        }};
    private static async Task CatalogChecks()
    {
        byte[] bytes = [1,2,3,4];
        string hash = "sha256:" + Convert.ToHexString(SHA256.HashData(bytes));
        var page1 = Enumerable.Repeat(Row("0.1.0",4,hash,draft:true),100).ToList();
        object[] page2 = [Row("1.2.0",4,hash),Row("1.10.0",4,hash),Row("2.0.0-beta.1",4,hash,preview:true),
            Row("1.0.0",4,""),Row("../bad",4,hash),Row("3.0.0",4,hash,draft:true)];
        bool corrupt = false; int queries = 0;
        using var client = new HttpClient(new Handler(request => {
            Check(request.Headers.Authorization == null,"anonymous");
            var uri = request.RequestUri!;
            if (uri.Host == "api.github.com") {
                Check(uri.AbsolutePath == "/repos/ETO-ze/DuskRain/releases","fixed repository"); queries++;
                return uri.Query.EndsWith("page=1") ? Json(page1) : Json(page2);
            }
            Check(uri.AbsoluteUri == ReleaseCatalog.Repository + "/releases/download/v1.2.0/DuskRain-1.2.0-full.nupkg","exact selected tag and asset");
            return new(HttpStatusCode.OK) {Content = new ByteArrayContent(corrupt ? new byte[]{1,2,3,5} : bytes)};
        }));
        var catalog = new ReleaseCatalog(client);
        var list = await catalog.ListAsync(default);
        Check(queries == 2 && list.Count == 3 && list[0].Preview && list[1].Version == "1.10.0","pagination, filters and semantic sort");
        var target = list[2];
        string dest = Path.GetTempFileName();
        try {
            await catalog.DownloadAsync(target,target.Package,dest,_=>{},default);
            Check(File.ReadAllBytes(dest).SequenceEqual(bytes),"verified download");
            corrupt = true;
            try { await catalog.DownloadAsync(target,target.Package,dest,_=>{},default); throw new Exception("accepted corrupt file"); }
            catch (InvalidDataException) { Check(!File.Exists(dest),"rejected and removed corrupt file"); }
        } finally { File.Delete(dest); }
        using var offline = new HttpClient(new Handler(_=>new(HttpStatusCode.Forbidden)));
        try { await new ReleaseCatalog(offline).ListAsync(default); throw new Exception("unreported rate limit"); }
        catch (HttpRequestException e) { Check(e.Message.Contains("频率"),"rate limit"); }
        using var empty = new HttpClient(new Handler(_ => Json(Array.Empty<object>())));
        Check((await new ReleaseCatalog(empty).ListAsync(default)).Count == 0, "no published Releases");
        await LargeDownloadChecks();
        Console.WriteLine("Catalog checks passed: pagination, source, sorting, preview/draft, malformed tags, missing digest, exact version, SHA-256, rate limit, empty repository.");
    }

    private static async Task LargeDownloadChecks()
    {
        var bytes = new byte[9 * 1024 * 1024 + 23];
        new Random(17).NextBytes(bytes);
        var asset = new ReleaseAsset("DuskRain-1.1.0-full.nupkg",bytes.Length,Convert.ToHexString(SHA256.HashData(bytes)));
        var release = new WorkbenchRelease("v1.1.0","1.1.0",false,asset,null);
        var starts = new List<long>();
        using var http = new HttpClient(new Handler(request => {
            var range = request.Headers.Range!.Ranges.Single();
            long start = range.From!.Value, end = range.To!.Value;
            starts.Add(start);
            if (starts.Count == 1) return new(HttpStatusCode.ServiceUnavailable);
            int requested = (int)(end - start + 1);
            int delivered = starts.Count == 2 ? 1024 * 1024 : requested;
            var payload = new ByteArrayContent(bytes,(int)start,delivered);
            payload.Headers.ContentLength = requested;
            payload.Headers.ContentRange = new System.Net.Http.Headers.ContentRangeHeaderValue(start,end,bytes.Length);
            return new(HttpStatusCode.PartialContent) { Content = payload };
        }));
        string path = Path.GetTempFileName();
        try {
            var catalog = new ReleaseCatalog(http);
            await catalog.DownloadAsync(release,asset,path,_=>{},default);
            Check(starts.SequenceEqual(new long[]{0,0,1024*1024,9*1024*1024}),"retry, partial-response resume and final segment");
            using var saved = File.OpenRead(path);
            Check(Convert.ToHexString(SHA256.HashData(saved)) == asset.Hash,"complete multi-part SHA-256");
        } finally { File.Delete(path); }
    }

    private static async Task RoundTrip(string dir)
    {
        string marker = Path.Combine(dir,"versions.txt");
        var visited = File.Exists(marker) ? File.ReadAllLines(marker) : [];
        string version = ReleaseCatalog.Current;
        if (visited.Length > 2 || version != (visited.Length == 1 ? "1.0.1" : "1.0.0"))
            throw new InvalidDataException("Unexpected restart version: " + version);
        File.AppendAllText(marker,version + Environment.NewLine);
        if (visited.Length == 2) { File.WriteAllText(Path.Combine(dir,"done.txt"),"ok"); return; }
        string target = visited.Length == 0 ? "1.0.1" : "1.0.0";
        string path = Path.Combine(dir,target,"releases",$"DuskRain-{target}-full.nupkg");
        using var file = File.OpenRead(path);
        var row = Row(target,file.Length,"sha256:" + Convert.ToHexString(SHA256.HashData(file)));
        using var client = new HttpClient(new Handler(request => request.RequestUri!.Host == "api.github.com"
            ? Json(new[]{ row }) : request.RequestUri.AbsoluteUri == $"{ReleaseCatalog.Repository}/releases/download/v{target}/DuskRain-{target}-full.nupkg"
                ? new(HttpStatusCode.OK) { Content = new StreamContent(File.OpenRead(path)) } : new(HttpStatusCode.NotFound)));
        var catalog = new ReleaseCatalog(client);
        var release = (await catalog.ListAsync(default)).Single();
        var manager = new UpdateManager(new SelectedReleaseSource(catalog,release),new UpdateOptions { AllowVersionDowngrade = true });
        Check(manager.IsInstalled && manager.IsPortable && manager.AppId == "DuskRain","isolated portable install");
        var update = await manager.CheckForUpdatesAsync() ?? throw new Exception("No selected update");
        Check(update.TargetFullRelease.Version.ToNormalizedString() == target && update.IsDowngrade == (visited.Length == 1),"exact upgrade/downgrade");
        await manager.DownloadUpdatesAsync(update);
        manager.WaitExitThenApplyUpdates(update.TargetFullRelease,silent:true,restart:true);
    }
}
