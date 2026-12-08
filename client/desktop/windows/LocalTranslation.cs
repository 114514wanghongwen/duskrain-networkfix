using System.Diagnostics;
using System.Text;
using System.Text.Json;

namespace Cage.Windows;

internal sealed class LocalTranslation : IDisposable
{
    internal const int MaxTextLength = 600;
    private static readonly TimeSpan IdleLimit = TimeSpan.FromMinutes(3);
    private static readonly TimeSpan RequestLimit = TimeSpan.FromSeconds(70);
    private static readonly Encoding Utf8 = new UTF8Encoding(false);
    private static readonly string Root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "DuskRain", "translation");
    private static readonly string Python = Path.Combine(Root, "venv", "Scripts", "python.exe");
    private static readonly string Script = Path.Combine(Root, "duskrain_translate.py");
    private readonly SemaphoreSlim requests = new(1);
    private readonly object lifecycle = new();
    private readonly System.Threading.Timer idle;
    private Process? worker;
    private long lastRequest;
    private bool disposed;

    public LocalTranslation() => idle = new System.Threading.Timer(RetireIdleWorker);

    public async Task<string> TranslateAsync(string text, string direction, CancellationToken cancellationToken)
    {
        if (direction is not ("zh-ko" or "ko-zh") || text.Length > MaxTextLength)
            throw new ArgumentException("翻译仅支持 600 字以内的中文或韩文。", nameof(text));
        if (string.IsNullOrWhiteSpace(text)) return string.Empty;

        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        timeout.CancelAfter(RequestLimit);
        var entered = false;
        try
        {
            await requests.WaitAsync(timeout.Token).ConfigureAwait(false);
            entered = true;
            var process = GetWorker();
            // The text stays inside this process and the worker's redirected pipes.
            var request = JsonSerializer.Serialize(new { text, direction });
            await process.StandardInput.WriteLineAsync(request.AsMemory(), timeout.Token).ConfigureAwait(false);
            await process.StandardInput.FlushAsync(timeout.Token).ConfigureAwait(false);
            var response = await process.StandardOutput.ReadLineAsync(timeout.Token).ConfigureAwait(false);
            if (response is null) throw new IOException("本地翻译引擎未能完成请求，请重试。");
            using var document = JsonDocument.Parse(response);
            if (!document.RootElement.TryGetProperty("text", out var output) || output.ValueKind != JsonValueKind.String)
                throw new IOException("本地翻译未生成译文，请缩短文字后重试。");
            return output.GetString()!;
        }
        catch (OperationCanceledException) when (!cancellationToken.IsCancellationRequested)
        {
            if (entered) ResetWorker();
            throw new IOException("本地翻译超时，请缩短文字后重试。");
        }
        catch (OperationCanceledException)
        {
            if (entered) ResetWorker();
            throw;
        }
        catch (Exception error) when (error is System.ComponentModel.Win32Exception or InvalidOperationException or JsonException)
        {
            if (entered) ResetWorker();
            throw new IOException("本地翻译引擎暂不可用，请重试。");
        }
        finally
        {
            if (entered)
            {
                lock (lifecycle)
                {
                    lastRequest = Environment.TickCount64;
                    if (!disposed && worker is not null) idle.Change(IdleLimit, Timeout.InfiniteTimeSpan);
                }
                requests.Release();
            }
        }
    }

    private Process GetWorker()
    {
        lock (lifecycle)
        {
            ObjectDisposedException.ThrowIf(disposed, this);
            if (worker is { HasExited: false }) return worker;
            StopWorker();
            if (!File.Exists(Python) || !File.Exists(Script) || !File.Exists(Path.Combine(Root, "model", "model.bin")))
                throw new IOException("本地中韩翻译模型尚未安装。");
            var start = new ProcessStartInfo(Python)
            {
                WorkingDirectory = Root,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardInput = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardInputEncoding = Utf8,
                StandardOutputEncoding = Utf8,
                StandardErrorEncoding = Utf8,
            };
            start.ArgumentList.Add("-I");
            start.ArgumentList.Add("-u");
            start.ArgumentList.Add(Script);
            worker = Process.Start(start) ?? throw new IOException("本地翻译引擎未能启动。");
            worker.BeginErrorReadLine();
            return worker;
        }
    }

    private void RetireIdleWorker(object? state)
    {
        if (!requests.Wait(0)) return;
        try
        {
            lock (lifecycle)
            {
                if (Environment.TickCount64 - lastRequest >= IdleLimit.TotalMilliseconds) StopWorker();
            }
        }
        finally { requests.Release(); }
    }

    private void ResetWorker()
    {
        lock (lifecycle) StopWorker();
    }

    private void StopWorker()
    {
        if (worker is not { } process) return;
        worker = null;
        try { if (!process.HasExited) process.Kill(); }
        catch (InvalidOperationException) { }
        catch (System.ComponentModel.Win32Exception) { }
        finally { process.Dispose(); }
    }

    public void Dispose()
    {
        lock (lifecycle)
        {
            if (disposed) return;
            disposed = true;
            idle.Dispose();
            StopWorker();
        }
    }
}
