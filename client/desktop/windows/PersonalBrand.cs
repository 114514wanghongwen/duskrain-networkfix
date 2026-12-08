using System.Reflection;
using System.Text.Json;

namespace Cage.Windows;

internal static class PersonalBrand
{
    public const string Name = "恩情的claude";
    public const string Repository = ReleaseCatalog.Repository;
    public const string UpstreamRepository = "https://github.com/Lee-xeo/Claude-Cage";
    public static string WorkbenchScript { get; } = CreateWorkbenchScript();
    public static string TranslatorScript { get; } = ReadStyledScript("PersonalTranslator", "__DUSKRAIN_TRANSLATOR_STYLE__");

    private static string CreateWorkbenchScript()
    {
        return ReadStyledScript("PersonalWorkbench", "__DUSKRAIN_STYLE__")
            .Replace("__DUSKRAIN_VERSION__", JsonSerializer.Serialize(ReleaseCatalog.Current), StringComparison.Ordinal)
            .Replace("__DUSKRAIN_ARTWORK__", ImageUrl("Cage.PersonalBrand.png", "png"), StringComparison.Ordinal)
            .Replace("__DUSKRAIN_READY_STRING__", JsonSerializer.Serialize(InterfaceLanguage.Text("Cage 环境已就绪")), StringComparison.Ordinal)
            .Replace("__DUSKRAIN_PORTRAIT__", ImageUrl("DuskRain.WelcomePortrait.webp", "webp"), StringComparison.Ordinal)
            .Replace("__DUSKRAIN_STATE_EMBLEM__", ImageUrl("DuskRain.StateEmblem.webp", "webp"), StringComparison.Ordinal)
            .Replace("__DUSKRAIN_ASSEMBLY_HALL__", ImageUrl("DuskRain.AssemblyHall.webp", "webp"), StringComparison.Ordinal);
    }

    private static string ImageUrl(string resource, string subtype)
    {
        using var image = OpenResource(resource);
        using var data = new MemoryStream();
        image.CopyTo(data);
        return JsonSerializer.Serialize($"data:image/{subtype};base64,{Convert.ToBase64String(data.ToArray())}");
    }

    private static string ReadStyledScript(string basename, string styleMarker)
    {
        using var css = new StreamReader(OpenResource($"Cage.{basename}.css"));
        using var script = new StreamReader(OpenResource($"Cage.{basename}.js"));
        return script.ReadToEnd().Replace(styleMarker, JsonSerializer.Serialize(css.ReadToEnd()), StringComparison.Ordinal);
    }

    private static Stream OpenResource(string name) => Assembly.GetExecutingAssembly().GetManifestResourceStream(name)
        ?? throw new InvalidOperationException($"工作台资源未打包：{name}");
}
