using System.Buffers.Binary;
using System.ComponentModel;
using System.Diagnostics;
using System.Text;

namespace Cage.Windows;

internal static class LocalKoreanOcr
{
    private const int MaxPngBytes = 6 * 1024 * 1024;
    private const uint MaxSide = 2400;
    private const uint MaxPixels = 3_000_000;
    private static readonly SemaphoreSlim OcrSlot = new(1, 1);
    private static readonly byte[] PngSignature = [137, 80, 78, 71, 13, 10, 26, 10];

    public static async Task<string> RecognizeAsync(string pngBase64, CancellationToken token)
    {
        if (!await OcrSlot.WaitAsync(0, token))
            throw new InvalidOperationException("上一张选区还在识别，请稍后再试。");
        try { return await RunAsync(DecodePng(pngBase64), token); }
        finally { OcrSlot.Release(); }
    }

    private static byte[] DecodePng(string pngBase64)
    {
        if (string.IsNullOrEmpty(pngBase64) || pngBase64.Length > ((MaxPngBytes + 2) / 3) * 4)
            throw new InvalidDataException("选区图片过大或为空。");

        byte[] png;
        try { png = Convert.FromBase64String(pngBase64); }
        catch (FormatException) { throw new InvalidDataException("选区图片格式无效。"); }

        if (png.Length < 33 || png.Length > MaxPngBytes || !png.AsSpan(0, 8).SequenceEqual(PngSignature) ||
            BinaryPrimitives.ReadUInt32BigEndian(png.AsSpan(8, 4)) != 13 || !png.AsSpan(12, 4).SequenceEqual("IHDR"u8))
            throw new InvalidDataException("选区图片格式无效。");

        var width = BinaryPrimitives.ReadUInt32BigEndian(png.AsSpan(16, 4));
        var height = BinaryPrimitives.ReadUInt32BigEndian(png.AsSpan(20, 4));
        if (width is 0 or > MaxSide || height is 0 or > MaxSide || width * height > MaxPixels)
            throw new InvalidDataException("选区尺寸超出限制，请缩小范围。");
        return png;
    }

    private static async Task<string> RunAsync(byte[] png, CancellationToken token)
    {
        var executable = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Tesseract-OCR", "tesseract.exe");
        var models = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "DuskRain", "translation", "ocr");
        if (!File.Exists(executable) || !File.Exists(Path.Combine(models, "kor.traineddata")))
            throw new InvalidOperationException("本机韩文识别组件尚未就绪。");
        var languages = File.Exists(Path.Combine(models, "eng.traineddata")) ? "kor+eng" : "kor";
        var start = new ProcessStartInfo(executable)
        {
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
        };
        foreach (var arg in new[] { "stdin", "stdout", "--tessdata-dir", models, "-l", languages, "--psm", "6" })
            start.ArgumentList.Add(arg);
        start.Environment["OMP_THREAD_LIMIT"] = "2";

        token.ThrowIfCancellationRequested();
        using var process = new Process { StartInfo = start };
        try { if (!process.Start()) throw new InvalidOperationException("无法启动本机韩文识别。"); }
        catch (Win32Exception) { throw new InvalidOperationException("无法启动本机韩文识别。"); }

        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(token);
        deadline.CancelAfter(TimeSpan.FromSeconds(15));
        using var terminateOnCancellation = deadline.Token.Register(() => Terminate(process));
        try
        {
            var output = process.StandardOutput.ReadToEndAsync(deadline.Token);
            var diagnostics = process.StandardError.BaseStream.CopyToAsync(Stream.Null, deadline.Token);
            await process.StandardInput.BaseStream.WriteAsync(png, deadline.Token);
            process.StandardInput.Close();
            await Task.WhenAll(process.WaitForExitAsync(deadline.Token), diagnostics, output);
            deadline.Token.ThrowIfCancellationRequested();
            var recognized = (await output).Trim();
            if (process.ExitCode != 0) throw new InvalidOperationException("选区识别失败，请缩小范围后重试。");
            if (recognized.Length > 12000) throw new InvalidDataException("选区文字过多，请分段识别。");
            return recognized;
        }
        catch (OperationCanceledException) when (!token.IsCancellationRequested)
        {
            throw new TimeoutException("选区识别超时，请缩小范围后重试。");
        }
        catch (IOException)
        {
            token.ThrowIfCancellationRequested();
            if (deadline.IsCancellationRequested) throw new TimeoutException("选区识别超时，请缩小范围后重试。");
            throw new InvalidOperationException("无法读取选区识别结果，请重试。");
        }
        finally { Terminate(process); }
    }

    private static void Terminate(Process process)
    {
        try { if (!process.HasExited) process.Kill(entireProcessTree: true); }
        catch (Exception error) when (error is InvalidOperationException or Win32Exception) { }
    }
}
