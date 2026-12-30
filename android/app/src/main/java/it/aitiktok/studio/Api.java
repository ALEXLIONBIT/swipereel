package it.aitiktok.studio;

import android.os.Handler;
import android.os.Looper;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Chiamate HTTP verso il server sul PC. Tutto in background, risultati sul thread UI. */
final class Api {
    static String base = "";    // http://IP:PORTA
    static String token = "";
    static String home = "", alt = "";   // indirizzo di casa e indirizzo Tailscale (per quando sei fuori)
    private static long checked = 0;

    /** Imposta gli indirizzi: usa quello di casa, se non risponde passa da solo a Tailscale. */
    static void configure(String host, String host2, String tok) {
        home = host == null ? "" : host; alt = host2 == null ? "" : host2; token = tok == null ? "" : tok;
        base = "http://" + home; checked = 0;
    }

    private static boolean reach(String hp) {
        try {
            int i = hp.lastIndexOf(':');
            java.net.Socket s = new java.net.Socket();
            s.connect(new java.net.InetSocketAddress(hp.substring(0, i), Integer.parseInt(hp.substring(i + 1))), 1500);
            s.close();
            return true;
        } catch (Exception e) { return false; }
    }

    private static synchronized void pick() {
        if (alt.isEmpty() || home.isEmpty()) return;
        long now = System.currentTimeMillis();
        if (now - checked < 20000) return;
        checked = now;
        if (reach(home)) base = "http://" + home;
        else if (reach(alt)) base = "http://" + alt;
    }

    static final ExecutorService IO = Executors.newFixedThreadPool(4);
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    interface Done<T> { void run(T value, Exception error); }

    static <T> void async(Callable<T> job, Done<T> done) {
        IO.execute(() -> {
            T v = null; Exception err = null;
            try { v = job.call(); } catch (Exception e) { err = e; }
            final T fv = v; final Exception fe = err;
            if (done != null) MAIN.post(() -> done.run(fv, fe));
        });
    }

    private static HttpURLConnection open(String path, String method, int readTimeoutMs) throws IOException {
        pick();
        HttpURLConnection c = (HttpURLConnection) new URL(base + path).openConnection();
        c.setRequestMethod(method);
        c.setConnectTimeout(6000);
        c.setReadTimeout(readTimeoutMs);
        c.setRequestProperty("X-Token", token);
        return c;
    }

    private static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream bo = new ByteArrayOutputStream();
        byte[] b = new byte[16384]; int n;
        while ((n = in.read(b)) > 0) bo.write(b, 0, n);
        return bo.toByteArray();
    }

    private static String finish(HttpURLConnection c) throws IOException {
        int code = c.getResponseCode();
        InputStream in = code < 400 ? c.getInputStream() : c.getErrorStream();
        String s = in == null ? "" : new String(readAll(in), StandardCharsets.UTF_8);
        c.disconnect();
        if (code == 401) throw new IOException("Codice non valido");
        if (code >= 400) throw new IOException("Errore " + code + ": " + s);
        return s;
    }

    static String get(String path) throws IOException {
        return finish(open(path, "GET", 20000));
    }

    private static String social = "";      // servizio di pubblicazione sul PC, solo via Tailscale (li' si fanno gli accessi)

    /** Indirizzo del servizio di pubblicazione, es. http://100.x.y.z:8789 */
    static String socialBase() throws Exception {
        if (social.isEmpty()) {
            String ts = new org.json.JSONObject(get("/api/status")).optString("ts");
            if (ts.isEmpty()) throw new IOException("Serve Tailscale acceso sul PC");
            social = "http://" + ts.substring(0, ts.lastIndexOf(':')) + ":8789";
        }
        return social;
    }

    /** Chiamata al servizio di pubblicazione: json null = lettura. Gli errori hanno gia' il testo da mostrare. */
    static String social(String path, String json) throws Exception {
        return social(path, json, null, 20000);
    }

    /** Come sopra, ma con piu' tempo (il PC scarica un video) oppure mandando un file intero. */
    static String social(String path, String json, File file, int timeoutMs) throws Exception {
        String url = socialBase() + path;
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(6000);
        c.setReadTimeout(timeoutMs);
        c.setRequestProperty("X-Token", token);
        int code;
        try {
            if (json != null) {
                c.setRequestMethod("POST");
                c.setDoOutput(true);
                c.setRequestProperty("Content-Type", "application/json");
                try (OutputStream o = c.getOutputStream()) { o.write(json.getBytes(StandardCharsets.UTF_8)); }
            }
            if (file != null) {
                c.setRequestMethod("POST");
                c.setDoOutput(true);
                c.setFixedLengthStreamingMode(file.length());
                c.setRequestProperty("Content-Type", "application/octet-stream");
                try (InputStream fi = new FileInputStream(file); OutputStream o = c.getOutputStream()) {
                    byte[] b = new byte[65536]; int n;
                    while ((n = fi.read(b)) > 0) o.write(b, 0, n);
                }
            }
            code = c.getResponseCode();
        } catch (IOException e) {
            social = "";
            throw new IOException("Il PC non risponde: attiva Tailscale sul telefono");
        }
        InputStream in = code < 400 ? c.getInputStream() : c.getErrorStream();
        String s = in == null ? "" : new String(readAll(in), StandardCharsets.UTF_8);
        c.disconnect();
        if (code >= 400) {
            String why = "";
            try { why = new org.json.JSONObject(s).optString("detail"); } catch (org.json.JSONException ignored) { }
            throw new IOException(why.isEmpty() ? "Errore " + code : why);
        }
        return s;
    }

    static String postJson(String path, String json) throws IOException {
        HttpURLConnection c = open(path, "POST", 20000);
        c.setDoOutput(true);
        c.setRequestProperty("Content-Type", "application/json");
        try (OutputStream o = c.getOutputStream()) { o.write(json.getBytes(StandardCharsets.UTF_8)); }
        return finish(c);
    }

    /** multipart/form-data: campi di testo + fino a tre file (audio, video, image). I file possono essere null. */
    static String postMultipart(String path, Map<String, String> fields, String f1Name, File f1, String f2Name, File f2,
                                String f3Name, File f3)
            throws IOException {
        String bd = "----aitiktok" + System.nanoTime();
        HttpURLConnection c = open(path, "POST", 600000);
        c.setDoOutput(true);
        c.setChunkedStreamingMode(65536);
        c.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + bd);
        try (OutputStream o = c.getOutputStream()) {
            for (Map.Entry<String, String> e : fields.entrySet()) {
                o.write(("--" + bd + "\r\nContent-Disposition: form-data; name=\"" + e.getKey() + "\"\r\n\r\n").getBytes(StandardCharsets.UTF_8));
                o.write(e.getValue().getBytes(StandardCharsets.UTF_8));
                o.write("\r\n".getBytes());
            }
            writeFile(o, bd, f1Name, f1, "audio/mp4");
            writeFile(o, bd, f2Name, f2, "video/mp4");
            writeFile(o, bd, f3Name, f3, "image/jpeg");
            o.write(("--" + bd + "--\r\n").getBytes());
        }
        return finish(c);
    }

    /** multipart/form-data: campi di testo + fino a due file (audio, video). I file possono essere null. */
    static String postMultipart(String path, Map<String, String> fields, String f1Name, File f1, String f2Name, File f2)
            throws IOException {
        return postMultipart(path, fields, f1Name, f1, f2Name, f2, "", null);
    }

    private static void writeFile(OutputStream o, String bd, String name, File f, String mime) throws IOException {
        if (f == null || !f.exists()) return;
        o.write(("--" + bd + "\r\nContent-Disposition: form-data; name=\"" + name + "\"; filename=\"" + f.getName()
                + "\"\r\nContent-Type: " + mime + "\r\n\r\n").getBytes(StandardCharsets.UTF_8));
        try (InputStream in = new FileInputStream(f)) {
            byte[] b = new byte[65536]; int n;
            while ((n = in.read(b)) > 0) o.write(b, 0, n);
        }
        o.write("\r\n".getBytes());
    }

    /** Carica un singolo file audio nella libreria musicale del server (POST /api/music). */
    static String uploadMusic(File audioFile) throws IOException {
        String bd = "----aitiktok" + System.nanoTime();
        HttpURLConnection c = open("/api/music", "POST", 120000);
        c.setDoOutput(true);
        c.setChunkedStreamingMode(65536);
        c.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + bd);
        try (OutputStream o = c.getOutputStream()) {
            // Solo il file audio, niente campi di testo
            o.write(("--" + bd + "\r\nContent-Disposition: form-data; name=\"files\"; filename=\"" + audioFile.getName()
                    + "\"\r\nContent-Type: audio/mpeg\r\n\r\n").getBytes(StandardCharsets.UTF_8));
            try (InputStream in = new FileInputStream(audioFile)) {
                byte[] b = new byte[65536]; int n;
                while ((n = in.read(b)) > 0) o.write(b, 0, n);
            }
            o.write(("\r\n--" + bd + "--\r\n").getBytes());
        }
        return finish(c);
    }

    private static final Map<String, Object> LOCKS = new java.util.concurrent.ConcurrentHashMap<>();

    /** Nome in cache di un video o foto: cambia quando arriva la versione HD. */
    static String videoName(int id, int hq, boolean photo) {
        return "v" + id + "_h" + hq + (photo ? ".png" : ".mp4");
    }

    /** Il video dalla cache; se manca lo scarica. Lo usano sia l'app aperta sia il servizio in background. */
    static File video(File dir, int id, int hq, boolean photo) throws IOException {
        File f = new File(dir, videoName(id, hq, photo));
        synchronized (LOCKS.computeIfAbsent(f.getName(), k -> new Object())) {
            if (!f.exists() || f.length() == 0) download("/api/video/" + id, f);
        }
        return f;
    }

    static void download(String path, File out) throws IOException {
        HttpURLConnection c = open(path, "GET", 120000);
        int code = c.getResponseCode();
        if (code >= 400) throw new IOException("Errore " + code);
        File tmp = new File(out.getPath() + ".part");
        try (InputStream in = c.getInputStream(); FileOutputStream fo = new FileOutputStream(tmp)) {
            byte[] b = new byte[65536]; int n;
            while ((n = in.read(b)) > 0) fo.write(b, 0, n);
        }
        long expected = c.getContentLengthLong();
        c.disconnect();
        if (expected >= 0 && tmp.length() != expected) throw new IOException("Download interrotto");
        if (!tmp.renameTo(out)) throw new IOException("Impossibile salvare il file");
    }
}
