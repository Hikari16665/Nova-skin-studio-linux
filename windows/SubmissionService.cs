using System.Buffers.Binary;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text.Json;

namespace NovaStudio;

// The endpoint is configured on the computer, never read from a downloaded theme.
internal sealed class SubmissionService : ISubmissionService
{
    private readonly Uri endpoint;
    private static readonly HttpClient Client = new(new HttpClientHandler { AllowAutoRedirect = false })
        { Timeout = TimeSpan.FromMinutes(4), MaxResponseContentBufferSize = 65536 };
    private SubmissionService(Uri endpoint) => this.endpoint = endpoint;
    public string Destination => endpoint.Authority;
    internal static SubmissionService? From(string? value) =>
        Uri.TryCreate(value, UriKind.Absolute, out var url) && url.UserInfo == "" &&
        url.Query == "" && url.Fragment == "" && url.AbsolutePath == "/v1/submissions" &&
        (url.Scheme == "https" || (url.Scheme == "http" && url.IsLoopback)) ? new(url) : null;

    // Length-prefixed JSON receipt followed by the community ZIP. No plugin entries.
    private sealed class Upload(byte[] receipt, FileStream archive) : HttpContent
    {
        protected override bool TryComputeLength(out long length)
        {
            length = 4 + receipt.Length + archive.Length;
            return true;
        }
        protected override Task SerializeToStreamAsync(Stream stream, TransportContext? context) =>
            SerializeToStreamAsync(stream, context, CancellationToken.None);
        protected override async Task SerializeToStreamAsync(Stream stream, TransportContext? context, CancellationToken token)
        {
            var size = new byte[4];
            BinaryPrimitives.WriteInt32BigEndian(size, receipt.Length);
            await stream.WriteAsync(size, token);
            await stream.WriteAsync(receipt, token);
            await archive.CopyToAsync(stream, token);
        }
    }

    public async Task<string> SubmitAsync(SubmissionBundle? bundle, string ticket, CancellationToken cancellation)
    {
        if (!Gallery.Hash(ticket)) throw new InvalidDataException("请输入维护者签发的 64 位投稿码。");
        using var request = new HttpRequestMessage(bundle == null ? HttpMethod.Get : HttpMethod.Post, endpoint);
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", ticket);
        using var archive = bundle == null ? null : File.OpenRead(bundle.Archive);
        if (bundle != null)
        {
            var receipt = bundle.Receipt();
            if (receipt.Length > 4 << 20 || archive!.Length > 128 << 20)
                throw new InvalidDataException("在线投稿限 128 MiB，投稿记录限 4 MiB。");
            request.Content = new Upload(receipt, archive);
            request.Content.Headers.ContentType = new("application/vnd.nova.submission");
        }
        using var response = await Client.SendAsync(request, cancellation);
        if (!response.IsSuccessStatusCode)
            throw new InvalidDataException(response.StatusCode switch
            {
                HttpStatusCode.Unauthorized => "投稿码无效或已过期。",
                HttpStatusCode.NotFound => "该投稿码尚无记录。",
                HttpStatusCode.Conflict => "投稿码已使用，请查询进度。修改内容后请领取新码。",
                _ => $"服务未确认收件（{(int)response.StatusCode}），请核对公开内容或联系维护者。"
            });
        using var result = JsonDocument.Parse(await response.Content.ReadAsByteArrayAsync(cancellation));
        var root = result.RootElement;
        var id = root.GetProperty("receipt").GetString();
        if (!Gallery.Hash(id, 32) || bundle != null && root.GetProperty("sha256").GetString() != bundle.Sha256)
            throw new InvalidDataException("回执不匹配，请查询进度。");
        var status = root.GetProperty("community").GetString() switch
        {
            "review" => "社区待审核", "accepted" => "社区已收录", "rejected" => "社区已退回",
            _ => throw new InvalidDataException("未知回执状态。")
        };
        var lines = new List<string> { $"{status}　回执 {id}" };
        var jobs = root.GetProperty("plugins");
        if (bundle != null && (jobs.GetArrayLength() != bundle.Official.Count ||
            !bundle.Official.Select(j => (j.Id, j.Version)).ToHashSet().SetEquals(jobs.EnumerateArray()
                .Select(j => (j.GetProperty("id").GetString() ?? "", j.GetProperty("version").GetString() ?? "")))))
            throw new InvalidDataException("回执中的投稿范围与预检不一致。");
        if (jobs.GetArrayLength() == 0) lines.Add("仅投稿社区");
        foreach (var job in jobs.EnumerateArray())
        {
            string state = job.GetProperty("state").GetString() switch
            {
                "waiting" => "等待社区审核", "queued" => "等待代投", "sending" => "正在送审",
                "review" => "官方审核中", "closed" => "已关闭", "merged" => "已合并，待市场确认",
                "listed" => "官方已上架", _ => "待核对"
            };
            if (job.GetProperty("pr") is { ValueKind: JsonValueKind.Number } number && number.TryGetInt32(out var pr)) state += $" PR #{pr}";
            lines.Add($"{job.GetProperty("id").GetString()}　{state}");
        }
        return string.Join("\n", lines);
    }
}
