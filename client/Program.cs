// Client PC di SwipeReel: trova il server (il PC che genera i video) e apre la pagina /client in una finestra a se'.
// Se ci sono più browser, prima di aprire chiede quale usare (l'ultimo scelto è già selezionato).
// Uso: SwipeReel [indirizzo[:porta]] [--reset] [--print] [--browser=NOME]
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
var wanted = args.FirstOrDefault(a => a.StartsWith("--browser="))?[10..];   // salta la domanda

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
if (printOnly) return 0;

var browsers = Browsers();
var browserFile = Path.Combine(cfgDir, "browser.txt");
var last = File.Exists(browserFile) ? File.ReadAllText(browserFile).Trim() : "";
var chosen = browsers.Count == 1 ? browsers[0] : null;
if (wanted != null)
{
    chosen = browsers.FirstOrDefault(b => b.Name.Contains(wanted, StringComparison.OrdinalIgnoreCase));
    if (chosen == null) return Fail($"Non trovo il browser «{wanted}». Ci sono: {string.Join(", ", browsers.Select(b => b.Name))}.");
}
else if (browsers.Count > 1)
{
    var name = Ask(browsers.Select(b => b.Name).ToArray(), last);
    if (name == null) return 0;                      // finestra chiusa senza scegliere: non apro niente
    chosen = browsers.First(b => b.Name == name);
    File.WriteAllText(browserFile, name);
}
Open(url, chosen);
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

// I browser installati tra quelli conosciuti.
static List<Browser> Browsers()
{
    var found = new List<Browser>();
    void Add(string name, string kind, IEnumerable<string> paths)
    {
        var exe = paths.FirstOrDefault(File.Exists);
        if (exe != null) found.Add(new Browser(name, exe, kind));
    }

    if (OperatingSystem.IsWindows())
    {
        var roots = new[] { Environment.SpecialFolder.ProgramFilesX86, Environment.SpecialFolder.ProgramFiles,
                            Environment.SpecialFolder.LocalApplicationData }.Select(Environment.GetFolderPath).ToArray();
        IEnumerable<string> In(params string[] files) => roots.SelectMany(r => files.Select(f => Path.Combine(r, f)));
        Add("Microsoft Edge", "chromium", In(@"Microsoft\Edge\Application\msedge.exe"));
        Add("Google Chrome", "chromium", In(@"Google\Chrome\Application\chrome.exe"));
        Add("Brave", "chromium", In(@"BraveSoftware\Brave-Browser\Application\brave.exe"));
        Add("Vivaldi", "chromium", In(@"Vivaldi\Application\vivaldi.exe"));
        Add("Firefox", "firefox", In(@"Mozilla Firefox\firefox.exe"));
    }
    else
    {
        var path = (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator);
        IEnumerable<string> In(params string[] names) => names.SelectMany(n => path.Select(p => Path.Combine(p, n)));
        Add("Google Chrome", "chromium", In("google-chrome-stable", "google-chrome"));
        Add("Chromium", "chromium", In("chromium", "chromium-browser"));
        Add("Brave", "chromium", In("brave", "brave-browser"));
        Add("Microsoft Edge", "chromium", In("microsoft-edge-stable"));
        Add("Vivaldi", "chromium", In("vivaldi-stable", "vivaldi"));
        Add("Firefox", "firefox", In("firefox"));
        Add("Zen", "firefox", In("zen-browser"));
        Add("LibreWolf", "firefox", In("librewolf"));
        Add("GNOME Web", "other", In("epiphany"));
    }
    return found;
}

// Chiede quale browser: ritorna il nome, null se si chiude senza scegliere.
static string? Ask(string[] names, string last)
{
    const string question = "Con quale browser apro SwipeReel?";
    if (!OperatingSystem.IsWindows() && (Environment.GetEnvironmentVariable("WAYLAND_DISPLAY") ??
                                         Environment.GetEnvironmentVariable("DISPLAY")) != null)
    {
        const string gjsChooser = """
            imports.gi.versions.Gtk = '4.0';
            const {Gtk, GLib} = imports.gi;
            Gtk.init();
            const [last, ...names] = ARGV;
            const loop = new GLib.MainLoop(null, false);
            let picked = null;
            const box = new Gtk.Box({orientation: Gtk.Orientation.VERTICAL, spacing: 8,
                margin_top: 16, margin_bottom: 16, margin_start: 16, margin_end: 16});
            const win = new Gtk.Window({title: 'SwipeReel', default_width: 340, resizable: false, child: box});
            box.append(new Gtk.Label({label: 'Con quale browser apro SwipeReel?'}));
            let preferred = null;
            for (const name of names) {
                const button = new Gtk.Button({label: name});
                button.connect('clicked', () => { picked = name; win.close(); });
                box.append(button);
                if (name === last || !preferred) preferred = button;
                if (name === last) button.add_css_class('suggested-action');
            }
            win.connect('close-request', () => { loop.quit(); return false; });
            const keys = new Gtk.EventControllerKey();
            keys.connect('key-pressed', (_, key) => { if (key === 0xff1b) win.close(); return false; });   // Esc
            win.add_controller(keys);
            win.present();
            preferred.grab_focus();
            loop.run();
            if (picked) print(picked);
            """;
        // Dal menu delle applicazioni non c'è un terminale: serve una finestra (quella che il desktop offre).
        var kde = (Environment.GetEnvironmentVariable("XDG_CURRENT_DESKTOP") ?? "").Contains("KDE");
        var kdialog = ("kdialog", 1, new[] { "--title", "SwipeReel", "--default", last, "--combobox", question }.Concat(names));
        var zenity = ("zenity", 1, new[] { "--list", "--radiolist", "--title=SwipeReel", $"--text={question}", "--height=320",
                                        "--column=", "--column=Browser" }
            .Concat(names.SelectMany(n => new[] { n == last ? "TRUE" : "FALSE", n })));
        var gjs = ("gjs", 0, new[] { "-c", gjsChooser, last }.Concat(names));
        foreach (var (program, cancelCode, arguments) in kde ? new[] { kdialog, zenity, gjs } : new[] { zenity, gjs, kdialog })
        {
            var start = new ProcessStartInfo(program) { RedirectStandardOutput = true };
            foreach (var a in arguments) start.ArgumentList.Add(a);
            try
            {
                using var p = Process.Start(start)!;
                var picked = p.StandardOutput.ReadToEnd().Trim();
                p.WaitForExit();
                if (names.Contains(picked)) return picked;
                if (p.ExitCode == cancelCode) return null;  // chiusa o annullata
            }
            catch (System.ComponentModel.Win32Exception) { }   // programma non installato: provo il prossimo
        }
    }

    var preferred = names.Contains(last) ? last : names[0];
    if (Console.IsInputRedirected) return preferred;
    Console.WriteLine(question);
    for (var i = 0; i < names.Length; i++) Console.WriteLine($"  {i + 1}) {names[i]}");
    Console.Write($"Numero (Invio = {preferred}): ");
    return int.TryParse(Console.ReadLine(), out var n) && n >= 1 && n <= names.Length ? names[n - 1] : preferred;
}

// Chromium, Chrome, Edge… aprono una finestra senza barra degli indirizzi; gli altri una finestra normale.
static void Open(string url, Browser? browser)
{
    if (browser == null)
    {
        Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
        return;
    }
    var start = new ProcessStartInfo(browser.Path) { RedirectStandardOutput = true, RedirectStandardError = true };
    if (browser.Kind == "chromium")
    {
        start.ArgumentList.Add($"--app={url}");
        start.ArgumentList.Add("--window-size=520,960");
    }
    else
    {
        if (browser.Kind == "firefox") start.ArgumentList.Add("--new-window");
        start.ArgumentList.Add(url);
    }
    Process.Start(start);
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
record Browser(string Name, string Path, string Kind);
