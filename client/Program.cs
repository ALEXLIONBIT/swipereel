// Client PC di SwipeReel: trova il server (il PC che genera i video) e apre la pagina /client in una finestra a se'.
// Uso: SwipeReel [indirizzo[:porta]] [--reset] [--print]
using System.Diagnostics;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;

const int Port = 8787, DiscoveryPort = 8788;

var reset = args.Contains("--reset");              // dimentica l'indirizzo salvato
var printOnly = args.Contains("--print");          // stampa l'indirizzo senza aprire il browser
var typed = args.FirstOrDefault(a => !a.StartsWith("--"));

var cfgDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData,
    Environment.SpecialFolderOption.Create), "SwipeReel");
var cfg = Path.Combine(cfgDir, "server.txt");
using var http = new HttpClient { Timeout = TimeSpan.FromSeconds(2.5) };

string? address = null;
string[] remember = [];

if (typed != null)
{
    address = await Reachable(Normalize(typed)) ? Normalize(typed) : null;
    if (address == null) return Fail($"Nessun SwipeReel su {typed}.");
}
else
{
    var saved = !reset && File.Exists(cfg) ? File.ReadAllLines(cfg).Where(l => l.Length > 0).ToArray() : [];
    foreach (var a in saved.Append($"127.0.0.1:{Port}"))
        if (await Reachable(a)) { address = a; remember = saved; break; }

    if (address == null)
    {
        Console.WriteLine("Cerco SwipeReel sulla rete...");
        var found = await Discover();
        var pick = found.Count == 1 ? found[0] : null;
        if (found.Count > 1)
        {
            for (var i = 0; i < found.Count; i++) Console.WriteLine($"  {i + 1}) {found[i].Name}  {found[i].Address}");
            Console.Write("Quale? ");
            if (int.TryParse(Console.ReadLine(), out var n) && n >= 1 && n <= found.Count) pick = found[n - 1];
        }
        if (pick != null && await Reachable(pick.Address))
        {
            address = pick.Address;
            remember = pick.Alt.Length > 0 ? [pick.Address, pick.Alt] : [pick.Address];   // Alt = Tailscale, per fuori casa
        }
    }

    if (address == null)
    {
        Console.Write("Indirizzo del PC con SwipeReel (es. 192.168.1.20:8787): ");
        var line = Console.ReadLine()?.Trim();
        if (string.IsNullOrEmpty(line) || !await Reachable(Normalize(line)))
            return Fail("Non raggiungo SwipeReel: controlla che il PC sia acceso e sulla stessa rete (o su Tailscale).");
        address = Normalize(line);
    }
}

Directory.CreateDirectory(cfgDir);
File.WriteAllLines(cfg, remember.Contains(address) ? remember : [address]);

var url = $"http://{address}/client";
Console.WriteLine(url);
if (!printOnly) Open(url);
return 0;

static string Normalize(string a)
{
    a = a.Trim();
    if (a.StartsWith("http://", StringComparison.OrdinalIgnoreCase)) a = a[7..];
    a = a.Split('/')[0];
    return a.Contains(':') ? a : $"{a}:{Port}";
}

async Task<bool> Reachable(string a)
{
    try { return (await http.GetStringAsync($"http://{a}/client")).Contains("SwipeReel"); }
    catch { return false; }
}

// Broadcast UDP, lo stesso usato dall'app Android.
static async Task<List<Server>> Discover()
{
    var found = new List<Server>();
    using var udp = new UdpClient(0) { EnableBroadcast = true };
    var probe = Encoding.ASCII.GetBytes("SWIPEREEL_DISCOVER");
    var targets = new HashSet<IPAddress> { IPAddress.Broadcast };
    foreach (var nic in NetworkInterface.GetAllNetworkInterfaces().Where(n => n.OperationalStatus == OperationalStatus.Up))
        foreach (var u in nic.GetIPProperties().UnicastAddresses.Where(u => u.Address.AddressFamily == AddressFamily.InterNetwork))
        {
            var ip = u.Address.GetAddressBytes();
            var mask = u.IPv4Mask.GetAddressBytes();
            targets.Add(new IPAddress(ip.Select((b, i) => (byte)(b | ~mask[i])).ToArray()));
        }
    foreach (var t in targets)
        try { await udp.SendAsync(probe, new IPEndPoint(t, DiscoveryPort)); } catch (SocketException) { }

    using var stop = new CancellationTokenSource(TimeSpan.FromSeconds(2));
    try
    {
        while (true)
        {
            var r = await udp.ReceiveAsync(stop.Token);
            try
            {
                using var doc = JsonDocument.Parse(r.Buffer);
                var j = doc.RootElement;
                if (j.GetProperty("app").GetString() != "swipereel") continue;
                var address = $"{r.RemoteEndPoint.Address}:{j.GetProperty("port").GetInt32()}";
                if (found.All(f => f.Address != address))
                    found.Add(new Server(j.GetProperty("name").GetString() ?? "PC", address,
                        j.TryGetProperty("alt", out var alt) ? alt.GetString() ?? "" : ""));
            }
            catch (Exception e) when (e is JsonException or KeyNotFoundException or InvalidOperationException) { }
        }
    }
    catch (OperationCanceledException) { }
    // Lo stesso PC risponde da piu' indirizzi (rete di casa, Tailscale, se stesso): ne basta uno. localhost si prova gia' prima.
    return found.Where(f => !f.Address.StartsWith("127."))
        .GroupBy(f => f.Alt.Length > 0 ? f.Alt : f.Address)
        .Select(g => g.OrderBy(f => f.Address == f.Alt ? 1 : 0).First()).ToList();
}

// Finestra senza barra degli indirizzi con Edge/Chrome/Chromium; se non ci sono, il browser predefinito.
static void Open(string url)
{
    var candidates = new List<string>();
    if (OperatingSystem.IsWindows())
    {
        foreach (var root in new[] { Environment.SpecialFolder.ProgramFilesX86, Environment.SpecialFolder.ProgramFiles,
                                     Environment.SpecialFolder.LocalApplicationData })
        {
            var dir = Environment.GetFolderPath(root);
            candidates.Add(Path.Combine(dir, @"Microsoft\Edge\Application\msedge.exe"));
            candidates.Add(Path.Combine(dir, @"Google\Chrome\Application\chrome.exe"));
        }
    }
    else
    {
        var path = (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator);
        foreach (var name in new[] { "google-chrome-stable", "google-chrome", "chromium", "chromium-browser", "brave",
                                     "brave-browser", "microsoft-edge-stable" })
            candidates.AddRange(path.Select(p => Path.Combine(p, name)));
    }

    var browser = candidates.FirstOrDefault(File.Exists);
    if (browser != null)
    {
        var start = new ProcessStartInfo(browser) { RedirectStandardOutput = true, RedirectStandardError = true };
        start.ArgumentList.Add($"--app={url}");
        start.ArgumentList.Add("--window-size=520,960");
        Process.Start(start);
    }
    else Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
}

static int Fail(string message)
{
    Console.Error.WriteLine(message);
    if (!Console.IsInputRedirected)                 // con il doppio clic la finestra non deve sparire subito
    {
        Console.Error.WriteLine("Premi Invio per chiudere.");
        Console.ReadLine();
    }
    return 1;
}

record Server(string Name, string Address, string Alt);
