package it.aitiktok.studio;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.TimePickerDialog;
import android.content.ClipData;
import android.content.ContentValues;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Insets;
import android.graphics.drawable.GradientDrawable;
import android.media.MediaPlayer;
import android.media.MediaRecorder;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.text.InputType;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.VelocityTracker;
import androidx.core.content.FileProvider;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.inputmethod.InputMethodManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.content.res.ColorStateList;
import android.widget.TextView;
import android.widget.Toast;
import android.widget.VideoView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

public class MainActivity extends Activity {
    static final int BG = 0xFF0F1115, CARD = 0xFF181B22, LINE = 0xFF2A2F3B, ACC = 0xFF7C5CFF, OK = 0xFF3DDC84,
            BAD = 0xFFFF5D6C, MUT = 0xFF8B93A7;
    static final int REQ_MIC = 7, REQ_VIDEO = 8, REQ_NOTIF = 9, REQ_DASH_FILE = 10, REQ_COPY = 11;
    static volatile boolean foreground;     // l'app e' aperta davanti a te: niente squilli
    static final int DIALOG = android.R.style.Theme_DeviceDefault_Dialog_Alert;

    static class Item { int id, hq; String title = "", desc = "", kind = "", sourceUrl = "", comment = "", commentStatus = "", platform = ""; File file; boolean downloading, ready, trend, photo; }

    /** VideoView che non stira mai il filmato: rispetta il rapporto larghezza/altezza del video, centrandolo. */
    static class FitVideoView extends VideoView {
        int vw, vh;   // dimensioni effettive del video, note appena il video è preparato
        FitVideoView(Activity a) { super(a); }
        void setVideoSize(int w, int h) { vw = w; vh = h; requestLayout(); }
        @Override protected void onMeasure(int wSpec, int hSpec) {
            if (vw > 0 && vh > 0) {
                int pw = View.MeasureSpec.getSize(wSpec);
                int ph = View.MeasureSpec.getSize(hSpec);
                float ar = (float) vw / vh;
                int w, h;
                if ((float) pw / ph > ar) { h = ph; w = (int) (ph * ar); }
                else { w = pw; h = (int) (pw / ar); }
                setMeasuredDimension(w, h);
                return;
            }
            super.onMeasure(wSpec, hSpec);
        }
    }

    SharedPreferences prefs;
    final Handler ui = new Handler(Looper.getMainLooper());
    float dens;
    FrameLayout root;

    // feed
    FrameLayout cardHolder, card;
    FitVideoView video;
    TextView capTitle, capDesc, stampUp, stampNo, emptyTv, statusTv;
    Switch agentSw;
    final List<Item> queue = new ArrayList<>();
    final List<Item> history = new ArrayList<>();   // video precedentemente scrollati: si torna indietro con lo swipe verso il basso
    final Set<Integer> seen = new HashSet<>();
    final Set<Integer> seenTrend = new HashSet<>();
    LinearLayout trendBox;
    MediaPlayer preview;
    android.widget.ImageView photoView;
    TextView trendKind, trendTitle, trendDesc, draftTag;
    Item current;
    boolean busy, suppressSw, active, paused;

    // motivo del voto
    LinearLayout sheet;
    Item reasonItem;
    final Set<String> chosen = new LinkedHashSet<>();
    EditText reasonInput;
    JSONObject reasons;
    TextView dlTv;
    static class Job { int id; boolean photo, hq; String title = ""; }
    final List<Job> dlq = new ArrayList<>();      // download in coda (il primo è quello in lavorazione)
    boolean dlRun;
    int dlOk;
    String dlNow = "";

    // registrazione vocale (motivi e proposte)
    MediaRecorder rec;
    File recFile;
    TextView pendingMic;

    // proposta
    File attachedVideo;
    File attachedImage;
    int attachSourceId;
    TextView attachBtn;

    // ricerca server sulla rete + dashboard PC dentro l'app
    int setupGen;
    WebView dashWeb;
    LinearLayout dashBox;
    ValueCallback<Uri[]> fileChooseCb;
    boolean dashResumeVideo;
    boolean songFilePending;

    final Runnable pollR = new Runnable() {
        public void run() { if (!active) return; pollStatus(); ui.postDelayed(this, 4000); }
    };
    final Runnable feedR = new Runnable() {
        public void run() { if (!active) return; refreshFeed(); ensureDownloads(); ui.postDelayed(this, 7000); }
    };

    // ------------------------------------------------------------------ ciclo di vita
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        dens = getResources().getDisplayMetrics().density;
        prefs = getSharedPreferences("p", 0);
        root = new FrameLayout(this);
        root.setBackgroundColor(BG);
        setContentView(root);
        root.setOnApplyWindowInsetsListener((v, in) -> {
            Insets sb = in.getInsets(WindowInsets.Type.systemBars());
            Insets ime = in.getInsets(WindowInsets.Type.ime());
            v.setPadding(sb.left, sb.top, sb.right, Math.max(sb.bottom, ime.bottom));
            return WindowInsets.CONSUMED;
        });
        handleIntent(getIntent());
        start();
    }

    @Override protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        setIntent(i);
        if (handleIntent(i)) start();
    }

    void start() {
        String host = prefs.getString("host", "");
        if (host.isEmpty()) { showSetup(); return; }
        Api.configure(host, prefs.getString("host2", ""), prefs.getString("token", ""));
        showMain();
        startWatch();
    }

    /** aitiktok://IP:PORTA/CODICE (QR del PC) */
    boolean handleIntent(Intent i) {
        Uri d = i == null ? null : i.getData();
        if (d == null || !"aitiktok".equals(d.getScheme()) || d.getHost() == null) return false;
        String path = d.getPath() == null ? "" : d.getPath().replace("/", "");
        String alt = d.getQueryParameter("alt");
        prefs.edit().putString("host", d.getHost() + ":" + (d.getPort() > 0 ? d.getPort() : 8787))
                .putString("host2", alt == null ? "" : alt)
                .putString("token", path).apply();
        return true;
    }

    @Override protected void onResume() {
        super.onResume();
        active = true;
        foreground = true;
        if (card != null) { startLoops(); if (current != null && !paused) startVideo(); }
    }

    @Override protected void onPause() {
        super.onPause();
        active = false;
        foreground = false;
        stopPreview();
        ui.removeCallbacks(pollR);
        ui.removeCallbacks(feedR);
        if (video != null && video.isPlaying()) video.pause();
        cancelRec();
    }

    /** Servizio in ascolto + permesso per le notifiche (Android 13+). */
    void startWatch() {
        if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIF);
        try { WatchService.startWatch(this); } catch (Exception e) { toast("Notifiche non attive: " + e.getMessage()); }
    }

    /** Anteprima audio (loop di 4 battute) della scheda trend: parte da sola e si ferma quando cambi scheda. */
    void playPreview(Item t) {
        stopPreview();
        Api.async(() -> {
            File f = new File(getCacheDir(), "beat" + t.id + ".wav");
            if (!f.exists() || f.length() == 0) Api.download("/api/trendcards/" + t.id + "/audio", f);
            return f;
        }, (f, e) -> {
            if (e != null || current != t || !active || quiet) return;
            try {
                stopPreview();
                preview = new MediaPlayer();
                preview.setDataSource(f.getPath());
                preview.setLooping(true);
                preview.setOnPreparedListener(MediaPlayer::start);
                preview.prepareAsync();
            } catch (Exception ex) { preview = null; }
        });
    }

    void stopPreview() {
        if (preview != null) {
            try { preview.stop(); } catch (Exception ignored) { }
            preview.release();
            preview = null;
        }
    }

    void startLoops() {
        ui.removeCallbacks(pollR);
        ui.removeCallbacks(feedR);
        ui.post(pollR);
        ui.post(feedR);
    }

    // ------------------------------------------------------------------ schermata di collegamento
    void showSetup() {
        setupGen++;
        root.removeAllViews();
        card = null;
        LinearLayout l = vbox();
        l.setPadding(dp(24), dp(32), dp(24), dp(24));
        l.addView(text("🎬 AI TikTok", 28, Color.WHITE, true));
        TextView sub = text("Scegli il server trovato in casa o nella rete, poi inserisci il codice di abbinamento (lo vedi sul PC aprendo http://localhost:8787).", 14, MUT, false);
        sub.setPadding(0, dp(8), 0, dp(14));
        l.addView(sub);
        TextView scanMsg = text("Cerco server sulla rete...", 13, MUT, false);
        LinearLayout found = vbox();
        l.addView(scanMsg);
        l.addView(found);
        final String[] picked = {"", ""};      // host e indirizzo Tailscale del server scelto
        l.addView(text("Oppure inserisci l'indirizzo a mano:", 13, MUT, false));
        EditText addr = field("Indirizzo del PC, es. 192.168.1.20:8787");
        addr.setText(prefs.getString("host", ""));
        addr.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        EditText code = field("Codice di abbinamento");
        code.setText(prefs.getString("token", ""));
        TextView msg = text("", 14, BAD, false);
        TextView redo = button("🔄 Cerca di nuovo", CARD);
        redo.setOnClickListener(v -> discoverServers(found, scanMsg, addr, code, msg, picked));
        l.addView(redo);
        TextView go = button("Collega", ACC);
        go.setOnClickListener(v -> {
            String h = addr.getText().toString().trim().replace("http://", "").replace("/", "");
            if (h.isEmpty()) { msg.setTextColor(BAD); msg.setText("Scegli un server o inserisci l'indirizzo del PC"); return; }
            if (!h.contains(":")) h += ":8787";
            final String host = h;
            final String alt = host.equals(picked[0]) ? picked[1] : "";
            final String tok = code.getText().toString().trim();
            Api.configure(host, alt, tok);
            msg.setTextColor(MUT);
            msg.setText("Mi collego...");
            Api.async(() -> Api.get("/api/status"), (r, e) -> {
                if (e != null) { msg.setTextColor(BAD); msg.setText("Non riesco a collegarmi: " + e.getMessage()); return; }
                prefs.edit().putString("host", host).putString("host2", alt).putString("token", tok).apply();
                showMain();
                startWatch();
            });
        });
        l.addView(addr);
        l.addView(code);
        l.addView(go);
        l.addView(msg);
        ScrollView sv = new ScrollView(this);
        sv.addView(l);
        root.addView(sv, new FrameLayout.LayoutParams(-1, -1));
        discoverServers(found, scanMsg, addr, code, msg, picked);
    }

    void discoverServers(LinearLayout found, TextView scanMsg, EditText addr, EditText code, TextView msg, String[] picked) {
        final int gen = ++setupGen;
        found.removeAllViews();
        scanMsg.setText("Cerco server sulla rete...");
        Api.IO.execute(() -> {
            List<String[]> servers = new ArrayList<>();
            DatagramSocket sock = null;
            try {
                sock = new DatagramSocket();
                sock.setBroadcast(true);
                sock.setSoTimeout(500);
                byte[] probe = "SWIPEREEL_DISCOVER".getBytes(StandardCharsets.UTF_8);
                Set<String> targets = new HashSet<>();
                targets.add("255.255.255.255");
                for (NetworkInterface ni : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                    if (!ni.isUp() || ni.isLoopback()) continue;
                    for (InterfaceAddress ia : ni.getInterfaceAddresses()) {
                        if (ia.getBroadcast() != null) targets.add(ia.getBroadcast().getHostAddress());
                    }
                }
                for (int round = 0; round < 2; round++) {
                    for (String t : targets) {
                        try { sock.send(new DatagramPacket(probe, probe.length, InetAddress.getByName(t), 8788)); } catch (Exception ignored) { }
                    }
                    Thread.sleep(120);
                }
                long end = System.currentTimeMillis() + 2200;
                Set<String> seenHosts = new HashSet<>();
                byte[] buf = new byte[1024];
                while (System.currentTimeMillis() < end) {
                    try {
                        DatagramPacket p = new DatagramPacket(buf, buf.length);
                        sock.receive(p);
                        String s = new String(p.getData(), 0, p.getLength(), StandardCharsets.UTF_8);
                        JSONObject o = new JSONObject(s);
                        if (!"swipereel".equals(o.optString("app"))) continue;
                        String host = p.getAddress().getHostAddress() + ":" + o.optInt("port", 8787);
                        if (seenHosts.add(host))
                            servers.add(new String[]{o.optString("name", host), host, o.optString("alt", "")});
                    } catch (java.net.SocketTimeoutException te) { /* continua ad ascoltare */ }
                }
            } catch (Exception ignored) {
            } finally {
                if (sock != null) sock.close();
            }
            final List<String[]> res = servers;
            ui.post(() -> {
                if (gen != setupGen) return;
                found.removeAllViews();
                if (res.isEmpty()) {
                    scanMsg.setText("Nessun server trovato. Controlla di essere sulla stessa Wi-Fi del PC (o accendi Tailscale) e tocca «Cerca di nuovo», oppure inserisci l'indirizzo a mano.");
                    return;
                }
                scanMsg.setText("Server trovati — tocca quello del tuo PC:");
                for (String[] sv : res) {
                    TextView b = button("🖥️ " + sv[0] + "\n" + sv[1], CARD);
                    b.setGravity(Gravity.START);
                    b.setOnClickListener(v -> {
                        addr.setText(sv[1]);
                        picked[0] = sv[1];
                        picked[1] = sv[2];
                        msg.setTextColor(MUT);
                        msg.setText("Server scelto: " + sv[0] + " — inserisci il codice e tocca Collega");
                        code.requestFocus();
                    });
                    found.addView(b);
                }
            });
        });
    }

    // ------------------------------------------------------------------ schermata principale (swipe)
    void showMain() {
        root.removeAllViews();
        queue.clear();
        history.clear();
        seen.clear();
        current = null;
        busy = false;
        sheet = null;
        LinearLayout col = vbox();

        LinearLayout bar = hbox();
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(14), dp(6), dp(8), dp(6));
        statusTv = text("Collego...", 13, MUT, false);
        bar.addView(statusTv, new LinearLayout.LayoutParams(0, -2, 1f));
        agentSw = new Switch(this);
        paintSwitch(false);
        agentSw.setOnCheckedChangeListener((b, on) -> {
            paintSwitch(on);
            if (suppressSw) return;
            Api.async(() -> Api.postJson("/api/enabled", "{\"enabled\":" + on + "}"), (r, e) -> {
                if (e != null) toast("Errore: " + e.getMessage());
                pollStatus();
            });
        });
        bar.addView(agentSw);
        HorizontalScrollView btnScroll = new HorizontalScrollView(this);
        btnScroll.setHorizontalScrollBarEnabled(false);
        LinearLayout btnRow = hbox();
        btnRow.setGravity(Gravity.CENTER_VERTICAL);
        btnRow.setPadding(0, dp(4), 0, dp(4));
        TextView bThink = iconBtn("🧠"), bRep = iconBtn("🚩"), bProp = iconBtn("💡"), bLiked = iconBtn("❤️"), bSet = iconBtn("⚙️"), bCopy = iconBtn("📋"), bDown = iconBtn("⬇️"), bAcc = iconBtn("🔑");
        bThink.setOnClickListener(v -> showThinking());
        bRep.setOnClickListener(v -> showReport());
        bProp.setOnClickListener(v -> showProposal(0, ""));
        bLiked.setOnClickListener(v -> showLiked());
        bSet.setOnClickListener(v -> showSettings());
        bCopy.setOnClickListener(v -> copyFromTikTok());
        bCopy.setOnLongClickListener(v -> { chooseTikTok(); return true; });
        bDown.setOnClickListener(v -> saveCurrent());
        TextView bTube = iconBtn("🎬");
        bTube.setContentDescription("SwipeTube");
        bTube.setOnClickListener(v -> showTube());
        btnRow.addView(bTube);
        btnRow.addView(bDown);
        btnRow.addView(bThink);
        btnRow.addView(bRep);
        btnRow.addView(bProp);
        btnRow.addView(bLiked);
        btnRow.addView(bSet);
        btnRow.addView(bCopy);
        bAcc.setOnClickListener(v -> showAccounts());
        btnRow.addView(bAcc);
        btnScroll.addView(btnRow);
        bar.addView(btnScroll, new LinearLayout.LayoutParams(0, -2, 1f));
        col.addView(bar);

        cardHolder = new FrameLayout(this);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, 0, 1f);
        lp.setMargins(dp(10), 0, dp(10), dp(8));
        col.addView(cardHolder, lp);

        card = new FrameLayout(this);
        card.setBackground(rounded(Color.BLACK, 26));
        card.setClipToOutline(true);
        video = new FitVideoView(this);
        card.addView(video, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));
        photoView = new android.widget.ImageView(this);
        photoView.setScaleType(android.widget.ImageView.ScaleType.CENTER_CROP);
        photoView.setVisibility(View.GONE);
        card.addView(photoView, new FrameLayout.LayoutParams(-1, -1));
        LinearLayout cap = vbox();
        cap.setPadding(dp(16), dp(40), dp(16), dp(16));
        GradientDrawable scrim = new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, new int[]{0x00000000, 0xCC000000});
        cap.setBackground(scrim);
        capTitle = text("", 19, Color.WHITE, true);
        capDesc = text("", 13, 0xFFDDDDDD, false);
        cap.addView(capTitle);
        cap.addView(capDesc);
        card.addView(cap, new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM));
        trendBox = vbox();
        trendBox.setGravity(Gravity.CENTER);
        trendBox.setPadding(dp(28), dp(28), dp(28), dp(28));
        trendBox.setBackground(new GradientDrawable(GradientDrawable.Orientation.TL_BR, new int[]{0xFF2B1A66, 0xFF7C5CFF, 0xFFE0408A}));
        trendKind = text("", 54, Color.WHITE, false);
        trendKind.setGravity(Gravity.CENTER);
        trendTitle = text("", 26, Color.WHITE, true);
        trendTitle.setGravity(Gravity.CENTER);
        trendTitle.setPadding(0, dp(10), 0, dp(10));
        trendDesc = text("", 16, 0xFFEFEAFF, false);
        trendDesc.setGravity(Gravity.CENTER);
        TextView snd = text("🔊 Anteprima: la canzone vera (se non disponibile, il ritmo)", 12, 0xFFEFEAFF, false);
        snd.setGravity(Gravity.CENTER);
        snd.setPadding(0, dp(18), 0, 0);
        TextView q = text("Ti piace? ➡ sì   ·   ⬅ no", 14, Color.WHITE, true);
        q.setGravity(Gravity.CENTER);
        q.setPadding(0, dp(24), 0, 0);
        trendBox.addView(trendKind);
        trendBox.addView(trendTitle);
        trendBox.addView(trendDesc);
        trendBox.addView(snd);
        trendBox.addView(q);
        trendBox.setVisibility(View.GONE);
        card.addView(trendBox, new FrameLayout.LayoutParams(-1, -1));
        draftTag = text("BOZZA", 11, Color.WHITE, true);
        draftTag.setPadding(dp(8), dp(3), dp(8), dp(3));
        draftTag.setBackground(rounded(0x99000000, 8));
        FrameLayout.LayoutParams dtp = new FrameLayout.LayoutParams(-2, -2, Gravity.BOTTOM | Gravity.END);
        dtp.setMargins(0, 0, dp(12), dp(14));
        card.addView(draftTag, dtp);
        stampUp = stamp("👍 TOP", OK, -14f);
        stampNo = stamp("👎 NOPE", BAD, 14f);
        card.addView(stampUp, new FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.START));
        card.addView(stampNo, new FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.END));
        View overlay = new View(this);
        overlay.setOnTouchListener(this::onCardTouch);
        card.addView(overlay, new FrameLayout.LayoutParams(-1, -1));
        cardHolder.addView(card, new FrameLayout.LayoutParams(-1, -1));
        card.setVisibility(View.GONE);
        emptyTv = text("Cerco i video...", 16, MUT, false);
        emptyTv.setGravity(Gravity.CENTER);
        emptyTv.setPadding(dp(32), 0, dp(32), 0);
        cardHolder.addView(emptyTv, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));
        dlTv = text("", 12, Color.WHITE, true);
        dlTv.setPadding(dp(12), dp(6), dp(12), dp(6));
        dlTv.setBackground(rounded(0xCC000000, 18));
        dlTv.setVisibility(View.GONE);
        FrameLayout.LayoutParams dp0 = new FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.END);
        dp0.setMargins(0, dp(10), dp(10), 0);
        dlTv.setOnClickListener(v -> new AlertDialog.Builder(this, DIALOG).setTitle("Download in corso")
                .setMessage(dlq.size() + (dlq.size() == 1 ? " elemento" : " elementi") + " in coda (compreso quello in lavorazione).")
                .setNegativeButton("Annulla tutti", (d, w) -> { dlq.clear(); dlRefresh(); toast("Download annullati"); })
                .setPositiveButton("Continua", null).show());
        cardHolder.addView(dlTv, dp0);
        pubTv = text("", 15, Color.WHITE, true);
        pubTv.setPadding(dp(16), dp(12), dp(16), dp(12));
        GradientDrawable pg = rounded(0xF0181B22, 16);
        pg.setStroke(dp(1), ACC);
        pubTv.setBackground(pg);
        pubTv.setVisibility(View.GONE);
        FrameLayout.LayoutParams pubP = new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM);
        pubP.setMargins(dp(10), 0, dp(10), dp(10));
        cardHolder.addView(pubTv, pubP);
        dlRefresh();

        TextView hint = text("⬆ scorri per il prossimo  ·  ⬅ no  ·  sì ➡", 12, MUT, false);
        hint.setGravity(Gravity.CENTER);
        hint.setPadding(0, 0, 0, dp(6));
        col.addView(hint, new LinearLayout.LayoutParams(-1, -2));
        LinearLayout btns = hbox();
        btns.setGravity(Gravity.CENTER);
        btns.setPadding(0, 0, 0, dp(10));
        TextView no = roundBtn("✖", BAD), share = roundBtn("📤", ACC), yes = roundBtn("❤", OK);
        no.setOnClickListener(v -> fling(false));
        yes.setOnClickListener(v -> fling(true));
        share.setContentDescription("Pubblica sui social scelti nelle impostazioni");
        share.setOnClickListener(v -> shareNow());
        share.setOnLongClickListener(v -> { if (current != null) showShareDialog(current); return true; });   // scegli al volo
        for (TextView t : new TextView[]{no, share, yes}) {
            int size = dp(t == share ? 74 : 64);
            LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(size, size);
            p.setMargins(dp(16), 0, dp(16), 0);
            btns.addView(t, p);
        }
        col.addView(btns);
        root.addView(col, new FrameLayout.LayoutParams(-1, -1));

        Api.async(() -> new JSONObject(Api.get("/api/reasons")), (j, e) -> { if (e == null) reasons = j; });
        if (active) startLoops();
    }

    // ------------------------------------------------------------------ stato, feed, download
    void pollStatus() {
        Api.async(() -> new JSONObject(Api.get("/api/status")), (j, e) -> {
            if (j != null) {   // impara da solo l'indirizzo Tailscale del PC (per usare l'app fuori casa)
                String ts = j.optString("ts", "");
                if (!ts.isEmpty() && !ts.equals(prefs.getString("host2", ""))) {
                    prefs.edit().putString("host2", ts).apply();
                    Api.alt = ts;
                }
            }
            if (statusTv == null) return;
            if (e != null) {
                if (String.valueOf(e.getMessage()).contains("Codice")) { toast("Codice non valido: ricollega il telefono"); showSetup(); return; }
                statusTv.setText("⚠️ PC non raggiungibile");
                return;
            }
            suppressSw = true;
            agentSw.setChecked(j.optBoolean("enabled"));
            paintSwitch(j.optBoolean("enabled"));
            suppressSw = false;
            JSONObject st = j.optJSONObject("state");
            String ph = st == null ? "" : st.optString("phase");
            String label;
            switch (ph) {
                case "idea": label = "🧠 Sto inventando una gag"; break;
                case "video": label = "🎬 Genero il video " + (st == null ? 0 : st.optInt("progress")) + "%"; break;
                case "coda_piena": label = "⏸ Coda piena"; break;
                case "serve_foto": label = "📷 Carica una foto dal PC"; break;
                case "errore": label = "⚠️ Errore, riprovo"; break;
                case "disco_pieno": label = "⚠️ Disco quasi pieno"; break;
                default: label = j.optBoolean("enabled") ? "Attivo" : "⏹ Agente spento";
            }
            String timer = j.optString("timer");
            statusTv.setText(label + " · " + j.optInt("pending") + " da giudicare" + (timer.isEmpty() ? "" : "\n⏰ " + timer));
        });
    }

    void refreshFeed() {
        if (queue.size() >= 6) return;
        Api.async(() -> new JSONArray(Api.get("/api/feed?limit=8")), (arr, e) -> {
            if (e != null || arr == null || card == null) return;
            for (int i = 0; i < arr.length(); i++) {
                JSONObject o = arr.optJSONObject(i);
                if (o == null || !seen.add(o.optInt("id"))) continue;
                Item it = new Item();
                it.id = o.optInt("id");
                it.title = o.optString("title");
                it.desc = o.optString("description");
                it.photo = "photo".equals(o.optString("kind"));
                it.hq = o.optInt("hq");
                it.sourceUrl = o.optString("source_url", "");
                it.comment = o.optString("comment", "");
                it.commentStatus = o.optString("comment_status", "");
                it.platform = o.optString("platform", "");
                queue.add(it);
            }
            ensureDownloads();
            showTop();
            refreshTrends();
        });
    }

    /** Una scheda "ti piace questa musica / questo trend?" ogni due video, nello stesso swipe. */
    void refreshTrends() {
        boolean has = false;
        for (Item q : queue) if (q.trend) { has = true; break; }
        if (has) return;
        Api.async(() -> new JSONArray(Api.get("/api/trendcards?limit=2")), (arr, e) -> {
            if (e != null || arr == null || card == null) return;
            for (int i = 0; i < arr.length(); i++) {
                JSONObject o = arr.optJSONObject(i);
                if (o == null || !seenTrend.add(o.optInt("id"))) continue;
                Item it = new Item();
                it.id = o.optInt("id");
                it.trend = true;
                it.ready = true;
                it.kind = o.optString("kind");
                it.title = o.optString("title");
                it.desc = o.optString("description");
                queue.add(Math.min(queue.size(), 2), it);
                break;
            }
            showTop();
        });
    }

    void ensureDownloads() {
        int n = 0;
        for (Item it : queue) {
            if (n++ >= 3) break;
            if (it.trend || it.ready || it.downloading) continue;
            it.downloading = true;
            Api.async(() -> Api.video(getCacheDir(), it.id, it.hq, it.photo), (f, e) -> {
                it.downloading = false;
                if (e == null) { it.file = f; it.ready = true; }
                showTop();
            });
        }
    }

    void showTop() {
        if (card == null) return;
        if (queue.isEmpty()) {
            video.stopPlayback();
            card.setVisibility(View.GONE);
            emptyTv.setText("Nessun video nuovo.\nL'agente sta lavorando: appena è pronto lo vedi qui.");
            emptyTv.setVisibility(View.VISIBLE);
            current = null;
            return;
        }
        Item t = queue.get(0);
        if (!t.ready) {
            if (current != null) video.stopPlayback();
            card.setVisibility(View.GONE);
            emptyTv.setText("Scarico il prossimo video...");
            emptyTv.setVisibility(View.VISIBLE);
            current = null;
            return;
        }
        emptyTv.setVisibility(View.GONE);
        card.setVisibility(View.VISIBLE);
        if (current == t) return;
        current = t;
        resetCard();
        if (t.trend) {
            video.stopPlayback();
            video.setVisibility(View.INVISIBLE);
            trendBox.setVisibility(View.VISIBLE);
            draftTag.setVisibility(View.GONE);
            photoView.setVisibility(View.GONE);
            playPreview(t);
            trendKind.setText("dance".equals(t.kind) ? "💃" : "music".equals(t.kind) ? "🎵" : "🔥");
            trendTitle.setText(t.title);
            trendDesc.setText(t.desc);
            capTitle.setText("");
            capDesc.setText("dance".equals(t.kind) ? "Ballo di TikTok" : "music".equals(t.kind) ? "Musica / suono" : "Trend / formato");
            return;
        }
        stopPreview();
        trendBox.setVisibility(View.GONE);
        draftTag.setVisibility(View.VISIBLE);
        if (t.photo) {
            video.stopPlayback();
            video.setVisibility(View.INVISIBLE);
            draftTag.setText("FOTO · BOZZA");
            capTitle.setText(t.title);
            capDesc.setText(t.desc);
            android.graphics.BitmapFactory.Options bo = new android.graphics.BitmapFactory.Options();
            bo.inSampleSize = 1;
            photoView.setImageBitmap(android.graphics.BitmapFactory.decodeFile(t.file.getPath(), bo));
            photoView.setVisibility(View.VISIBLE);
            return;
        }
        draftTag.setText("BOZZA");
        photoView.setVisibility(View.GONE);
        video.setVisibility(View.VISIBLE);
        capTitle.setText(t.title);
        capDesc.setText(t.desc);
        if (!t.sourceUrl.isEmpty() && !t.comment.isEmpty()) {
            capDesc.append("\n\n💬 Commento proposto: «" + t.comment + "»\n➡ approva e copia · ⬅ scarta");
        }
        paused = false;
        video.setVideoPath(t.file.getPath());
        video.setOnPreparedListener(mp -> {
            video.setVideoSize(mp.getVideoWidth(), mp.getVideoHeight());
            mp.setLooping(true);
        });
        video.setOnErrorListener((mp, w, x) -> true);
        startVideo();
    }

    boolean quiet;                        // c'e' TikTok (o gli accessi) davanti: qui sotto non deve suonare niente

    void startVideo() { if (!quiet) video.start(); }

    /** Zitto finche' la finestra e' aperta, anche se nel frattempo arriva un video nuovo; poi riprende da dov'era. */
    void setQuiet(boolean on) {
        quiet = on;
        if (video == null) return;
        if (on) { stopPreview(); video.pause(); }
        else if (active && current != null) {
            if (current.trend) playPreview(current);
            else if (!current.photo && !paused) video.start();
        }
    }

    // ------------------------------------------------------------------ swipe
    boolean onCardTouch(View v, MotionEvent e) {
        final int act = e.getActionMasked();
        Object[] st = (Object[]) v.getTag();
        if (st == null) { st = new Object[]{0f, 0f, 0L, null, false, 0}; v.setTag(st); }
        if (busy || current == null) return true;
        float w = Math.max(1, cardHolder.getWidth());
        switch (act) {
            case MotionEvent.ACTION_DOWN:
                st[0] = e.getRawX(); st[1] = e.getRawY(); st[2] = System.currentTimeMillis(); st[4] = false; st[5] = 0;
                st[3] = VelocityTracker.obtain();
                ((VelocityTracker) st[3]).addMovement(e);
                card.animate().cancel();
                return true;
            case MotionEvent.ACTION_MOVE: {
                if (st[3] == null) return true;
                ((VelocityTracker) st[3]).addMovement(e);
                float dx = e.getRawX() - (float) st[0], dy = e.getRawY() - (float) st[1];
                if (Math.abs(dx) > dp(8) || Math.abs(dy) > dp(8)) st[4] = true;
                // Blocco dell'asse: appena capisco la direzione, il gesto resta o solo scroll o solo voto.
                // Scrollare verso l'alto vince facilmente; per votare il gesto deve essere chiaramente orizzontale.
                if ((int) st[5] == 0 && (Math.abs(dx) > dp(14) || Math.abs(dy) > dp(14))) {
                    st[5] = Math.abs(dx) > Math.abs(dy) * 2.2f ? 1 : 2;
                }
                if ((int) st[5] == 2) {                          // scroll: segue il dito in verticale, nessun voto
                    card.setTranslationX(0);
                    card.setTranslationY(dy > 0 ? Math.min(dy, dp(90)) * 0.5f : Math.min(0f, dy) * 0.9f);
                    card.setRotation(0);
                    stampUp.setAlpha(0f);
                    stampNo.setAlpha(0f);
                    return true;
                }
                if ((int) st[5] == 0) return true;
                card.setTranslationX(dx);
                card.setTranslationY(0);
                card.setRotation(dx / w * 18f);
                float a = Math.min(1f, Math.abs(dx) / (w * 0.35f));
                stampUp.setAlpha(dx > 0 ? a : 0f);
                stampNo.setAlpha(dx < 0 ? a : 0f);
                return true;
            }
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL: {
                VelocityTracker vt = (VelocityTracker) st[3];
                float vx = 0, vy = 0;
                if (vt != null) { vt.computeCurrentVelocity(1000); vx = vt.getXVelocity(); vy = vt.getYVelocity(); vt.recycle(); }
                st[3] = null;
                float dx = e.getRawX() - (float) st[0];
                boolean moved = (boolean) st[4];
                if (act == MotionEvent.ACTION_CANCEL) { springBack(); return true; }
                if (!moved && System.currentTimeMillis() - (long) st[2] < 300) { togglePause(); return true; }
                float dy = e.getRawY() - (float) st[1];
                float hh = Math.max(1, cardHolder.getHeight());
                int axis = (int) st[5];
                if (axis == 2) {                                  // scroll: basta un piccolo gesto o un colpetto veloce
                    if (dy < -hh * 0.07f || vy < -450) skip();
                    else if (dy > hh * 0.07f || vy > 450) back();
                    else springBack();
                    return true;
                }
                if (axis == 1 && (dx > w * 0.4f || vx > 2400)) fling(true);          // il voto richiede un gesto deciso
                else if (axis == 1 && (dx < -w * 0.4f || vx < -2400)) fling(false);
                else springBack();
                return true;
            }
        }
        return true;
    }

    void springBack() {
        card.animate().translationX(0).translationY(0).rotation(0).setDuration(160).start();
        stampUp.animate().alpha(0).setDuration(120).start();
        stampNo.animate().alpha(0).setDuration(120).start();
    }

    /** Scroll come TikTok: passa al prossimo senza giudicare. Il video resta in coda e ritorna: giro infinito. */
    void skip() {
        if (busy || current == null || queue.isEmpty()) return;
        busy = true;
        stopPreview();
        float h = cardHolder.getHeight();
        stampUp.setAlpha(0f);
        stampNo.setAlpha(0f);
        card.animate().translationY(-h * 1.1f).translationX(0).rotation(0).alpha(0.3f).setDuration(120).withEndAction(() -> {
            if (current != null) {
                history.add(current);
                if (history.size() > 30) history.remove(0);
            }
            if (current != null && current.trend) {          // domande/musica/balli scrollati: non ricompaiono
                final int tid = current.id;
                queue.remove(0);
                Api.async(() -> Api.postJson("/api/trendcards/" + tid + "/vote", "{\"vote\":\"skip\"}"), (r, e) -> { });
            } else if (queue.size() > 1) queue.add(queue.remove(0));
            current = null;
            video.stopPlayback();
            resetCard();
            showTop();
            ensureDownloads();
            busy = false;
        }).start();
    }

    /** Scroll indietro: riporta il video precedente, quello scrollato via per sbaglio. */
    void back() {
        if (busy || current == null || history.isEmpty()) { springBack(); return; }
        Item prev = null;
        while (!history.isEmpty()) {
            Item h = history.remove(history.size() - 1);
            if (h.trend || (h.ready && h.file != null && h.file.exists())) { prev = h; break; }
        }
        if (prev == null) { springBack(); return; }
        busy = true;
        stopPreview();
        final Item target = prev;
        float h = cardHolder.getHeight();
        stampUp.setAlpha(0f);
        stampNo.setAlpha(0f);
        card.animate().translationY(h * 1.1f).translationX(0).rotation(0).alpha(0.3f).setDuration(120).withEndAction(() -> {
            video.stopPlayback();
            queue.remove(target);
            queue.add(0, target);
            current = null;
            resetCard();
            showTop();
            busy = false;
        }).start();
    }

    // ------------------------------------------------------------------ 🧠 Thinking: cosa pensa e cosa fa l'agente
    void showThinking() {
        dismissReason(true);
        ScrollView sv = new ScrollView(this);
        LinearLayout root = vbox();
        root.setPadding(dp(14), dp(6), dp(14), dp(10));
        sv.addView(root);
        TextView now = text("Carico...", 14, Color.WHITE, true);
        now.setPadding(dp(12), dp(10), dp(12), dp(10));
        now.setBackground(rounded(CARD, 12));
        root.addView(now, new LinearLayout.LayoutParams(-1, -2));
        LinearLayout list = vbox();
        root.addView(list, new LinearLayout.LayoutParams(-1, -2));
        AlertDialog dlg = new AlertDialog.Builder(this, DIALOG).setTitle("🧠 Cosa pensa l'agente").setView(sv)
                .setPositiveButton("Chiudi", null).create();
        final int[] topId = {-1};
        final String[] topNow = {""};
        final Runnable[] tick = new Runnable[1];
        tick[0] = () -> {
            if (!dlg.isShowing()) return;
            Api.async(() -> new JSONObject(Api.get("/api/thoughts?limit=40")), (o, e) -> {
                if (dlg.isShowing()) {
                    if (e == null) {
                        JSONObject st = o.optJSONObject("now");
                        String ph = st == null ? "" : st.optString("phase");
                        String det = st == null ? "" : st.optString("detail");
                        int pr = st == null ? 0 : st.optInt("progress");
                        boolean on = o.optBoolean("enabled");
                        now.setText((on ? "● " : "○ ") + phaseName(ph) + (det.isEmpty() ? "" : "\n" + det)
                                + (pr > 0 && "video".equals(ph) ? "\n" + pr + "%" : ""));
                        now.setTextColor(on ? OK : MUT);
                        JSONArray items = o.optJSONArray("items");
                        int newTop = items != null && items.length() > 0 ? items.optJSONObject(0).optInt("id") : 0;
                        if (newTop != topId[0] && items != null) {
                            topId[0] = newTop;
                            list.removeAllViews();
                            if (items.length() == 0) list.addView(text("\nNessun pensiero ancora: accendi l'agente e aspetta la prima idea.", 13, MUT, false));
                            for (int i = 0; i < items.length(); i++) list.addView(thoughtCard(items.optJSONObject(i)));
                        }
                    }
                    ui.postDelayed(tick[0], 3000);
                }
            });
        };
        dlg.show();
        tick[0].run();
    }

    String phaseName(String ph) {
        switch (ph) {
            case "idea": return "Sto pensando a una gag";
            case "video": return "LTX sta generando il video";
            case "coda_piena": return "In pausa: hai già tanti video da giudicare";
            case "serve_foto": return "Mi serve una tua foto (dal PC)";
            case "disco_pieno": return "In pausa: disco quasi pieno";
            case "errore": return "Errore, riprovo";
            default: return "Spento";
        }
    }

    View thoughtCard(JSONObject it) {
        String kind = it.optString("kind");
        String icon = "💡";
        switch (kind) {
            case "volto": icon = "📷"; break;
            case "profilo": icon = "🧬"; break;
            case "render": icon = "🎞️"; break;
            case "video": icon = "✅"; break;
            case "montaggio": icon = "✂️"; break;
            case "errore": icon = "⚠️"; break;
            default: break;
        }
        LinearLayout c = vbox();
        c.setPadding(dp(12), dp(10), dp(12), dp(10));
        c.setBackground(rounded(CARD, 12));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.setMargins(0, dp(8), 0, 0);
        c.setLayoutParams(lp);
        long ms = (long) (it.optDouble("t") * 1000);
        c.addView(text(icon + "  " + new java.text.SimpleDateFormat("HH:mm", java.util.Locale.ITALY).format(new java.util.Date(ms)), 11, MUT, false));
        c.addView(text(it.optString("title"), 15, Color.WHITE, true));
        String body = it.optString("body");
        if (!body.isEmpty()) {
            TextView b = text(body, 13, 0xFFC9CEDB, false);
            b.setPadding(0, dp(4), 0, 0);
            b.setMaxLines(5);
            b.setEllipsize(android.text.TextUtils.TruncateAt.END);
            boolean[] open = {false};
            c.setOnClickListener(v -> {
                open[0] = !open[0];
                b.setMaxLines(open[0] ? 200 : 5);
            });
            c.addView(b);
            if (body.length() > 220) c.addView(text("tocca per leggere tutto", 11, ACC, false));
        }
        return c;
    }

    // ------------------------------------------------------------------ segnalazioni
    void showReport() {
        dismissReason(true);
        final Item watching0 = (current != null && !current.trend) ? current : null;
        final Item watching = watching0;
        LinearLayout l = vbox();
        l.setPadding(dp(20), dp(8), dp(20), dp(8));
        final boolean[] aboutVideo = {watching != null};
        final TextView hint = text("", 13, MUT, false);
        final TextView optVideo = button("🎬 Questo video", LINE);
        final TextView optOther = button("📱 Altro, non il video", LINE);
        Runnable paint = () -> {
            optVideo.setBackground(rounded(aboutVideo[0] ? ACC : LINE, 12));
            optOther.setBackground(rounded(aboutVideo[0] ? LINE : ACC, 12));
            hint.setText(aboutVideo[0]
                    ? "Scrivi o racconta cosa non va nel video «" + (watching != null ? watching.title : "") + "». Verrà tolto."
                    : "Scrivi o racconta cosa non va nell'app (o in altro). Il video resta dov'è.");
        };
        if (watching != null) {
            LinearLayout row = new LinearLayout(this);
            row.addView(optVideo, new LinearLayout.LayoutParams(0, -2, 1));
            row.addView(optOther, new LinearLayout.LayoutParams(0, -2, 1));
            optVideo.setOnClickListener(v -> { aboutVideo[0] = true; paint.run(); });
            optOther.setOnClickListener(v -> { aboutVideo[0] = false; paint.run(); });
            l.addView(row);
        }
        paint.run();
        l.addView(hint);
        EditText in = field("Cosa non va?");
        in.setMinLines(3);
        in.setGravity(Gravity.TOP);
        in.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        l.addView(in);
        TextView mic = button("🎤 Parla", LINE);
        mic.setOnClickListener(v -> toggleMic(mic));
        l.addView(mic);
        AlertDialog dlg = new AlertDialog.Builder(this, DIALOG).setTitle("🚩 Segnala").setView(l)
                .setPositiveButton("Invia", null).setNegativeButton("Annulla", (d, w) -> cancelRec()).create();
        dlg.show();
        Button ok = dlg.getButton(AlertDialog.BUTTON_POSITIVE);
        ok.setOnClickListener(v -> {
            String text = in.getText().toString().trim();
            File audio = takeRec();
            final Item target = aboutVideo[0] ? watching : null;
            if (text.isEmpty() && audio == null && target == null) { toast("Scrivi o racconta cosa non va"); return; }
            ok.setEnabled(false);
            ok.setText("Invio...");
            Map<String, String> f = new HashMap<>();
            f.put("text", text);
            f.put("video_id", String.valueOf(target != null ? target.id : 0));
            f.put("scope", target != null ? "video" : "altro");
            f.put("info", "app 1.18; " + android.os.Build.MODEL + "; Android " + android.os.Build.VERSION.RELEASE
                    + "; stato: " + statusTv.getText());
            Api.async(() -> Api.postMultipart("/api/reports", f, "audio", audio, "", null), (r, e) -> {
                if (e != null) { toast("Non inviato: " + e.getMessage()); ok.setEnabled(true); ok.setText("Invia"); return; }
                if (audio != null) audio.delete();
                toast("Segnalazione inviata ✓" + (target != null ? " — video tolto" : ""));
                dlg.dismiss();
                if (target != null) removeFromFeed(target);
            });
        });
    }

    void removeFromFeed(Item t) {
        queue.remove(t);
        if (t.file != null) t.file.delete();
        if (current == t) { current = null; video.stopPlayback(); resetCard(); }
        history.remove(t);
        showTop();
        ensureDownloads();
    }

    void resetCard() {
        card.animate().cancel();
        card.setTranslationX(0); card.setTranslationY(0); card.setRotation(0); card.setAlpha(1f);
        stampUp.setAlpha(0f); stampNo.setAlpha(0f);
    }

    void togglePause() {
        if (video.isPlaying()) { video.pause(); paused = true; } else { video.start(); paused = false; }
    }

    void fling(boolean up) {
        if (busy || current == null || queue.isEmpty()) return;
        busy = true;
        float w = cardHolder.getWidth();
        (up ? stampUp : stampNo).setAlpha(1f);
        card.animate().translationX(up ? w * 1.3f : -w * 1.3f).rotation(up ? 20 : -20).alpha(0.2f).setDuration(220)
                .withEndAction(() -> { completeVote(up); busy = false; }).start();
    }

    void completeVote(boolean up) {
        if (queue.isEmpty()) return;
        Item t = queue.remove(0);
        history.remove(t);
        current = null;
        video.stopPlayback();
        resetCard();
        if (t.trend) {
            stopPreview();
            Api.async(() -> Api.postJson("/api/trendcards/" + t.id + "/vote", "{\"vote\":\"" + (up ? "up" : "down") + "\"}"),
                    (r, e) -> { if (e != null) toast("Voto non inviato: " + e.getMessage()); });
            toast(up ? "Ok, ne farò di più così 👍" : "Ok, lo evito 👎");
            showTop();
            refreshFeed();
            return;
        }
        // commento su video sorgente (TikTok/Shorts): like lo approva e lo copia negli appunti, dislike lo scarta
        if (!t.sourceUrl.isEmpty()) {
            stopPreview();
            Api.async(() -> Api.postJson("/api/vote", "{\"id\":" + t.id + ",\"vote\":\"" + (up ? "up" : "down") + "\"}"),
                    (r, e) -> { if (e != null) toast("Voto non inviato: " + e.getMessage()); });
            if (up) {
                ((android.content.ClipboardManager) getSystemService(CLIPBOARD_SERVICE))
                        .setPrimaryClip(ClipData.newPlainText("commento", t.comment));
                toast("Commento copiato: incollalo sotto il video");
            } else {
                toast("Commento scartato");
            }
            if (t.file != null) t.file.delete();
            showTop();
            ensureDownloads();
            refreshFeed();
            return;
        }
        Api.async(() -> Api.postJson("/api/vote", "{\"id\":" + t.id + ",\"vote\":\"" + (up ? "up" : "down") + "\"}"),
                (r, e) -> { if (e != null) toast("Voto non inviato: " + e.getMessage()); });
        if (t.file != null) t.file.delete();
        if (prefs.getBoolean("speed", false)) toast(up ? "👍" : "👎");
        else showReason(t, up);
        showTop();
        ensureDownloads();
        refreshFeed();
    }

    // ------------------------------------------------------------------ motivo del voto (chip, testo, vocale)
    void showReason(Item t, boolean up) {
        dismissReason(true);
        reasonItem = t;
        chosen.clear();
        sheet = vbox();
        sheet.setBackground(topRounded(CARD));
        sheet.setPadding(dp(16), dp(14), dp(16), dp(14));
        sheet.setElevation(dp(14));
        sheet.addView(text(up ? "👍 Perché ti è piaciuto?" : "👎 Perché no?", 17, Color.WHITE, true));
        TextView hint = text("Facoltativo: tocca, scrivi o parla. L'agente impara da quello che dici.", 12, MUT, false);
        hint.setPadding(0, dp(2), 0, dp(10));
        sheet.addView(hint);
        Flow flow = new Flow(this, dp(8));
        for (String label : reasonList(up)) {
            TextView chip = text(label, 13, Color.WHITE, false);
            chip.setPadding(dp(12), dp(7), dp(12), dp(7));
            chip.setBackground(rounded(LINE, 20));
            chip.setOnClickListener(v -> {
                if (chosen.remove(label)) chip.setBackground(rounded(LINE, 20));
                else { chosen.add(label); chip.setBackground(rounded(up ? OK : BAD, 20)); }
            });
            flow.addView(chip);
        }
        sheet.addView(flow);
        reasonInput = field("Scrivi il motivo (facoltativo)");
        sheet.addView(reasonInput);
        LinearLayout row = hbox();
        row.setPadding(0, dp(8), 0, 0);
        TextView mic = button("🎤 Vocale", LINE), skip = button("Salta", LINE), send = button("Invia", ACC), share = button("📤 Condividi", ACC);
        mic.setOnClickListener(v -> toggleMic(mic));
        skip.setOnClickListener(v -> dismissReason(false));
        send.setOnClickListener(v -> { submitReason(); dismissReason(false); });
        share.setOnClickListener(v -> { dismissReason(false); showShareDialog(t); });
        row.addView(mic, new LinearLayout.LayoutParams(0, -2, 1.4f));
        row.addView(skip, new LinearLayout.LayoutParams(0, -2, 1f));
        row.addView(send, new LinearLayout.LayoutParams(0, -2, 1f));
        row.addView(share, new LinearLayout.LayoutParams(0, -2, 1f));
        sheet.addView(row);
        root.addView(sheet, new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM));
        sheet.setTranslationY(dp(320));
        sheet.animate().translationY(0).setDuration(180).start();
    }

    List<String> reasonList(boolean up) {
        List<String> out = new ArrayList<>();
        JSONArray a = reasons == null ? null : reasons.optJSONArray(up ? "up" : "down");
        if (a != null) for (int i = 0; i < a.length(); i++) out.add(a.optString(i));
        if (out.isEmpty()) {
            if (up) { out.add("Mi ha fatto ridere"); out.add("Idea geniale"); out.add("Bella qualità"); }
            else { out.add("Non fa ridere"); out.add("Non mi somiglia"); out.add("Qualità brutta"); out.add("Noioso"); }
        }
        return out;
    }

    void submitReason() {
        if (reasonItem == null || reasonInput == null) return;
        String text = reasonInput.getText().toString().trim();
        File audio = takeRec();
        if (chosen.isEmpty() && text.isEmpty() && audio == null) return;
        Map<String, String> f = new HashMap<>();
        f.put("id", String.valueOf(reasonItem.id));
        f.put("tags", new JSONArray(chosen).toString());
        f.put("text", text);
        final File a = audio;
        Api.async(() -> Api.postMultipart("/api/reason", f, "audio", a, "", null), (r, e) -> {
            toast(e == null ? "Grazie! L'agente impara da questo." : "Motivo non inviato: " + e.getMessage());
            if (a != null) a.delete();
        });
        reasonItem = null;
    }

    void dismissReason(boolean autoSubmit) {
        if (sheet == null) return;
        if (autoSubmit) submitReason();
        cancelRec();
        InputMethodManager imm = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
        if (reasonInput != null) imm.hideSoftInputFromWindow(reasonInput.getWindowToken(), 0);
        root.removeView(sheet);
        sheet = null;
        reasonItem = null;
    }

    /** Dialog per condividere il video su YouTube Shorts / Instagram / TikTok. */
    void showShareDialog(final Item t) {
        if (t == null || t.trend) { toast("Nessun video da condividere"); return; }
        
        LinearLayout box = vbox();
        box.setPadding(dp(22), dp(16), dp(22), dp(16));
        box.addView(text("Condividi «" + t.title + "»", 18, Color.WHITE, true));
        
        TextView note = text("Un tocco e il PC lo pubblica da solo, visibile a tutti, con l'etichetta «creato con l'IA».", 13, MUT, false);
        box.addView(note);
        final android.widget.CheckBox hd = new android.widget.CheckBox(this), kids = new android.widget.CheckBox(this);
        hd.setText("Aspetta l'HD"); hd.setTextColor(Color.WHITE); hd.setChecked(true);
        kids.setText("Video creato per bambini (YouTube)"); kids.setTextColor(Color.WHITE);
        if (t.hq != 1) box.addView(hd);
        box.addView(kids);

        String[][] sites = {{"📺 YouTube Shorts", "youtube"}, {"📷 Instagram Reels", "instagram"}, {"🎵 TikTok", "tiktok"}};
        for (String[] s : sites) {
            TextView b = button(s[0], ACC);
            b.setOnClickListener(v -> publish(t, s[1], hd.isChecked(), kids.isChecked(), false, b, note));
            box.addView(b);
        }
        TextView acc = button("🔑 Accessi", LINE);
        acc.setOnClickListener(v -> showAccounts());
        box.addView(acc);

        TextView generic = button("📤 Altro (sistema)", LINE);
        generic.setOnClickListener(v -> shareToPlatform(t, "generic", null));
        box.addView(generic);
        
        android.widget.ScrollView scroll = new android.widget.ScrollView(this);
        scroll.addView(box);
        new AlertDialog.Builder(this, DIALOG).setTitle("Condividi video").setView(scroll)
                .setNegativeButton("Chiudi", null).show();
    }

    TextView pubTv;                       // avviso sopra il video: conto alla rovescia e stato della pubblicazione
    Runnable pubR;
    boolean sent;                         // il video e' gia' partito: non si annulla piu'
    AlertDialog pubDlg;                   // stesso avviso quando si condivide dalla galleria

    static String siteName(String id) { return "youtube".equals(id) ? "YouTube" : "tiktok".equals(id) ? "TikTok" : "Instagram"; }

    /** Mostra l'avviso; next (se c'e') parte dopo ms, altrimenti l'avviso sparisce. Un tocco esegue onTap. */
    void pub(String s, Runnable onTap, int ms, Runnable next) {
        ui.removeCallbacks(pubR);
        if (pubDlg != null) pubDlg.setMessage(s.replace("\nTocca qui per annullare", ""));
        pubTv.setText(s);
        pubTv.setVisibility(View.VISIBLE);
        pubTv.setOnClickListener(v -> { ui.removeCallbacks(pubR); pubTv.setVisibility(View.GONE); if (onTap != null) onTap.run(); });
        pubR = next != null ? next : () -> pubTv.setVisibility(View.GONE);
        ui.postDelayed(pubR, ms);
    }

    /** Tasto 📤 al centro: pubblica sui social scelti nelle impostazioni, con 5 secondi per annullare. */
    void shareNow() { shareItem(current); }

    /** Dalla galleria l'avviso sta in una finestra, perche' quella dei preferiti copre il video. */
    void shareFromGallery(int id, String title, boolean photo) {
        Item t = new Item();
        t.id = id; t.title = title; t.photo = photo;
        pubDlg = new AlertDialog.Builder(this, DIALOG).setTitle("📤 Condividi").setMessage("Un attimo…")
                .setPositiveButton("Chiudi", null).setNegativeButton("Annulla", (x, w) -> x.cancel()).create();
        pubDlg.setCanceledOnTouchOutside(false);
        pubDlg.setOnCancelListener(x -> {                         // Annulla o tasto indietro durante il conto
            ui.removeCallbacks(pubR);
            pubTv.setVisibility(View.GONE);
            toast(sent ? "Continua il PC" : "Annullato");
        });
        pubDlg.setOnDismissListener(x -> { pubDlg = null; });
        sent = false;
        pubDlg.show();
        pubDlg.getButton(AlertDialog.BUTTON_POSITIVE).setVisibility(View.GONE);        // durante il conto si puo' solo annullare
        shareItem(t);
    }

    void shareItem(final Item t) {
        if (t == null || t.trend || "source".equals(t.kind)) { toast("Nessun video da condividere"); return; }
        Api.async(() -> new JSONObject(Api.social("/api/settings", null)), (p, e) -> {
            if (e != null) { pub("⚠️ " + e.getMessage(), null, 8000, null); return; }
            JSONArray to = p.optJSONArray("targets");
            if (to == null || to.length() == 0) { if (pubDlg != null) pubDlg.dismiss(); toast("Scegli dove pubblicare quando premi 📤"); showSettings(); return; }
            StringBuilder where = new StringBuilder();
            for (int i = 0; i < to.length(); i++) {
                String id = to.optString(i);
                where.append(i == 0 ? "" : ", ").append(siteName(id)).append(t.photo && "youtube".equals(id) ? " (post)" : "");
            }
            countdown(t, where.toString(), 5);
        });
    }

    void countdown(Item t, String where, int left) {
        if (left == 0) { sendToSocials(t); return; }
        pub("📤 «" + t.title + "» esce su " + where + " tra " + left + "…\nTocca qui per annullare", () -> toast("Annullato"), 1000,
                () -> countdown(t, where, left - 1));
    }

    void sendToSocials(Item t) {
        sent = true;
        if (pubDlg != null) {                                    // da qui in poi non si annulla piu': solo Chiudi
            pubDlg.getButton(AlertDialog.BUTTON_NEGATIVE).setVisibility(View.GONE);
            pubDlg.getButton(AlertDialog.BUTTON_POSITIVE).setVisibility(View.VISIBLE);
        }
        pub("📤 Mando al PC…", null, 60000, null);
        Api.async(() -> new JSONArray(Api.social("/api/share", new JSONObject().put("id", t.id).toString())), (r, e) -> {
            if (e != null) { pub("⚠️ " + e.getMessage(), null, 8000, null); return; }
            List<Integer> ids = new ArrayList<>();
            StringBuilder errors = new StringBuilder();
            for (int i = 0; i < r.length(); i++) {
                JSONObject o = r.optJSONObject(i);
                if (o.optInt("job") > 0) ids.add(o.optInt("job"));
                else errors.append("\n⚠️ ").append(o.optString("error"));
            }
            followJobs(ids, errors.toString());
        });
    }

    /** Stato delle pubblicazioni appena mandate, finche' il PC non ha finito. */
    void followJobs(List<Integer> ids, String errors) {
        if (ids.isEmpty()) { pub(errors.trim(), this::showAccounts, 10000, null); return; }
        Api.async(() -> new JSONArray(Api.social("/api/jobs", null)), (r, e) -> {
            if (e != null) { pub("In coda sul PC ✓" + errors, this::showAccounts, 8000, null); return; }
            StringBuilder s = new StringBuilder();
            boolean busy = false;
            for (int i = 0; i < r.length(); i++) {
                JSONObject j = r.optJSONObject(i);
                if (!ids.contains(j.optInt("id"))) continue;
                String st = j.optString("state");
                String icon = "done".equals(st) ? "✅" : "error".equals(st) ? "⚠️" : "help".equals(st) ? "✋" : "cancelled".equals(st) ? "✖" : "⏫";
                busy |= "⏫".equals(icon);
                s.append("\n").append(icon).append(" ").append(siteName(j.optString("platform"))).append(": ").append(j.optString("detail"));
            }
            pub((s + errors).trim(), this::showAccounts, busy ? 4000 : 12000, busy && active ? () -> followJobs(ids, errors) : null);
        });
    }

    /** Impostazioni del tasto Condividi: le tiene il PC, quindi valgono anche per il web. */
    void addShareSettings(LinearLayout box) {
        box.addView(text("📤 Il tasto Condividi pubblica su", 16, Color.WHITE, true));
        final TextView note = text("Carico…", 12, MUT, false);
        note.setPadding(0, dp(2), 0, dp(4));
        box.addView(note);
        final String[] ids = {"youtube", "instagram", "tiktok"};
        final String[] names = {"📺 YouTube Shorts (le foto come Post)", "📷 Instagram", "🎵 TikTok", "Aspetta la versione HD", "Video creati per bambini (YouTube)"};
        final android.widget.CheckBox[] c = new android.widget.CheckBox[5];
        for (int i = 0; i < 5; i++) {
            c[i] = new android.widget.CheckBox(this);
            c[i].setText(names[i]);
            c[i].setTextColor(i < 3 ? Color.WHITE : MUT);
            c[i].setEnabled(false);
            box.addView(c[i]);
        }
        TextView acc = button("🔑 Accessi ai social", LINE);
        acc.setOnClickListener(v -> showAccounts());
        box.addView(acc);
        Api.async(() -> new JSONObject(Api.social("/api/settings", null)), (p, e) -> {
            if (e != null) { note.setText("⚠️ " + e.getMessage()); return; }
            note.setText("Puoi sceglierne più di uno. Vale anche per il web. Tieni premuto 📤 per scegliere al volo.");
            String to = String.valueOf(p.optJSONArray("targets"));
            for (int i = 0; i < 5; i++) {
                c[i].setChecked(i < 3 ? to.contains(ids[i]) : p.optBoolean(i == 3 ? "hd" : "kids"));
                c[i].setEnabled(true);
                c[i].setOnCheckedChangeListener((b, on) -> Api.async(() -> {
                    JSONArray t = new JSONArray();
                    for (int k = 0; k < 3; k++) if (c[k].isChecked()) t.put(ids[k]);
                    return Api.social("/api/settings", new JSONObject().put("targets", t).put("hd", c[3].isChecked()).put("kids", c[4].isChecked()).toString());
                }, (r, x) -> note.setText(x == null ? "Salvato ✓" : "⚠️ Non salvato: " + x.getMessage())));
            }
        });
    }

    /** Mette il video in coda sul PC, che lo pubblica con il browser virtuale. */
    void publish(Item t, String site, boolean hd, boolean kids, boolean again, TextView btn, TextView note) {
        btn.setEnabled(false);
        Api.async(() -> Api.social("/api/publish", new JSONObject().put("id", t.id).put("platform", site)
                .put("hd", hd).put("kids", kids).put("again", again).toString()), (r, e) -> {
            btn.setEnabled(true);
            if (e == null) { note.setText("In coda ✓ Ci pensa il PC: a che punto è lo vedi in 🔑 Accessi."); return; }
            String why = String.valueOf(e.getMessage());
            if (!again && why.startsWith("Già pubblicato")) {
                new AlertDialog.Builder(this, DIALOG).setMessage(why + " Pubblicarlo un'altra volta?")
                        .setPositiveButton("Pubblica", (d, w) -> publish(t, site, hd, kids, true, btn, note))
                        .setNegativeButton("Annulla", null).show();
                return;
            }
            note.setText("⚠️ " + why);
        });
    }

    /** Pagina Accessi del PC: login a TikTok, YouTube, Instagram e stato delle pubblicazioni. */
    void showAccounts() { showPcPage("/accessi", "✕ Chiudi accessi"); }

    void showPcPage(String path, String closeText) {
        toast("Un attimo...");
        Api.async(() -> { Api.social("/api/accounts", null); return Api.socialBase(); }, (base, e) -> {
            if (e != null) { toast(e.getMessage()); return; }
            final android.webkit.WebView web = new android.webkit.WebView(this);
            web.getSettings().setJavaScriptEnabled(true);
            web.setBackgroundColor(0xFF181B22);
            web.getSettings().setMediaPlaybackRequiresUserGesture(false);        // l'audio di TikTok parte da solo
            web.setWebViewClient(new android.webkit.WebViewClient() {
                @Override public boolean shouldOverrideUrlLoading(android.webkit.WebView v, android.webkit.WebResourceRequest r) {
                    if (r.getUrl().toString().startsWith(base + "/")) return false;
                    try { startActivity(new Intent(Intent.ACTION_VIEW, r.getUrl())); } catch (Exception x) { toast("Nessun browser"); }
                    return true;                                    // i link ai video si aprono fuori
                }
            });
            web.setWebChromeClient(new android.webkit.WebChromeClient());       // serve per le conferme (confirm)
            android.app.Dialog d = new android.app.Dialog(this, android.R.style.Theme_Material_NoActionBar);
            LinearLayout col = vbox();
            col.setFitsSystemWindows(true);
            col.setBackgroundColor(0xFF181B22);
            TextView close = button(closeText, LINE);
            close.setOnClickListener(v -> d.dismiss());
            col.addView(close);
            col.addView(web, new LinearLayout.LayoutParams(-1, 0, 1f));
            d.setContentView(col);
            d.getWindow().setSoftInputMode(android.view.WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
            d.setOnDismissListener(x -> { web.destroy(); setQuiet(false); });
            setQuiet(true);
            d.show();
            web.loadUrl(base + path + "#t=" + Uri.encode(Api.token));
        });
    }

    /** Condivide in HD con titolo e descrizione: l'HD (e il video fatto da una foto) li prepara il PC. */
    void shareToPlatform(Item t, String platform, String packageName) {
        final boolean[] done = {false};                     // annullato oppure gia' in condivisione
        final Runnable[] poll = new Runnable[1];
        final AlertDialog dlg = new AlertDialog.Builder(this, DIALOG).setTitle("Preparo il video")
                .setMessage("Chiedo l'HD al PC...").setCancelable(false)
                .setPositiveButton("Condividi la bozza ora", null)
                .setNegativeButton("Annulla", (d, w) -> { done[0] = true; ui.removeCallbacks(poll[0]); }).create();
        dlg.show();
        // YouTube vuole un video: per una foto lo crea il PC
        final boolean photo = t.photo && !"youtube".equals(platform);
        final String path = "/api/video/" + t.id + (t.photo && !photo ? "?as_video=1" : "");
        final Runnable fetch = () -> {
            if (done[0]) return;
            done[0] = true;
            ui.removeCallbacks(poll[0]);
            dlg.setMessage("Scarico sul telefono...");
            dlg.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);
            Api.async(() -> {
                File dir = new File(getCacheDir(), "share");       // a parte: il nome e' il titolo
                dir.mkdirs();
                File[] old = dir.listFiles();
                if (old != null) for (File o : old) if (System.currentTimeMillis() - o.lastModified() > 86400000L) o.delete();
                File f = new File(dir, fileName(t.title, t.id) + (photo ? ".png" : ".mp4"));
                f.delete();
                Api.download(path, f);
                return f;
            }, (f, e) -> {
                if (!dlg.isShowing()) return;               // annullato mentre scaricava
                if (e != null) { dlg.setMessage("Non riuscito: " + e.getMessage()); return; }
                Runnable send = () -> { dlg.dismiss(); sendShare(t, f, photo, platform, packageName); };
                if (foreground) { send.run(); return; }     // con l'app in secondo piano Android non apre la condivisione
                dlg.setMessage("Pronto.");
                android.widget.Button ok = dlg.getButton(AlertDialog.BUTTON_POSITIVE);
                ok.setText("Condividi");
                ok.setEnabled(true);
                ok.setOnClickListener(v -> send.run());
            });
        };
        dlg.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> fetch.run());
        final long t0 = System.currentTimeMillis();
        final java.util.function.Consumer<JSONObject> check = r -> {
            if (done[0]) return;
            int hq = r.optInt("hq");
            boolean give = hq == -1 || !r.optBoolean("enabled", true) || System.currentTimeMillis() - t0 > 20 * 60 * 1000;
            if (hq == 1 || give) {
                if (hq != 1) toast("HD non disponibile: condivido la bozza");
                fetch.run();
                return;
            }
            dlg.setMessage(r.optBoolean("working") ? "Preparo l'HD... " + r.optInt("progress") + "%" : "Aspetto che il PC prepari l'HD...");
            ui.postDelayed(poll[0], 3000);
        };
        poll[0] = () -> Api.async(() -> new JSONObject(Api.get("/api/hd/" + t.id)), (r, e) -> {
            if (done[0]) return;
            if (e != null) { dlg.setMessage("PC non raggiungibile, riprovo..."); ui.postDelayed(poll[0], 4000); return; }
            check.accept(r);
        });
        Api.async(() -> new JSONObject(Api.postJson("/api/hd/" + t.id, "{}")), (r, e) -> {
            if (done[0]) return;
            if (e != null) { done[0] = true; dlg.setMessage("Questo video non c'è più sul PC."); return; }
            check.accept(r);
        });
    }

    /** Nome del file = titolo del video, senza i caratteri che i nomi dei file non possono avere. */
    static String fileName(String title, int id) {
        String n = title.replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}]+", " ").replaceAll("\\s+", " ").replaceAll("^[. ]+|[. ]+$", "");
        if (n.codePointCount(0, n.length()) > 60) n = n.substring(0, n.offsetByCodePoints(0, 60)).replaceAll("[. ]+$", "");
        return n.isEmpty() ? "SwipeReel_" + id : n;
    }

    /** Passa il file scaricato a YouTube, Instagram, TikTok o alla condivisione di sistema. */
    void sendShare(Item t, File file, boolean photo, String platform, String packageName) {
        Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".provider", file);
        Intent share = new Intent(Intent.ACTION_SEND);
        share.setType(photo ? "image/png" : "video/mp4");
        share.putExtra(Intent.EXTRA_STREAM, uri);
        share.putExtra(Intent.EXTRA_TEXT, t.title + "\n\n" + t.desc + "\n\n#SwipeReel #Shorts #TikTok #Reels");
        share.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        if (packageName != null) share.setPackage(packageName);
        try {
            startActivity(Intent.createChooser(share, "Condividi su " + platform));
        } catch (Exception e) {
            share.setPackage(null);
            try {
                startActivity(Intent.createChooser(share, "Condividi"));
            } catch (Exception e2) {
                toast("Nessuna app per condividere");
            }
        }
    }

    // ------------------------------------------------------------------ microfono
    void toggleMic(TextView btn) {
        if (rec != null) {
            stopRecKeep();
            btn.setText("🎤 Vocale ✓ (rifai)");
            btn.setBackground(rounded(OK, 12));
            return;
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            pendingMic = btn;
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_MIC);
            return;
        }
        if (video != null && video.isPlaying()) video.pause();      // niente audio del video nel microfono
        if (startRec()) {
            btn.setText("⏹ Registro... tocca per fermare");
            btn.setBackground(rounded(BAD, 12));
        } else toast("Microfono non disponibile");
    }

    @Override public void onRequestPermissionsResult(int code, String[] perms, int[] res) {
        super.onRequestPermissionsResult(code, perms, res);
        if (code == REQ_MIC && res.length > 0 && res[0] == PackageManager.PERMISSION_GRANTED && pendingMic != null) toggleMic(pendingMic);
        pendingMic = null;
    }

    @SuppressWarnings("deprecation")
    boolean startRec() {
        try {
            if (recFile != null) recFile.delete();
            recFile = File.createTempFile("voce", ".m4a", getCacheDir());
            rec = new MediaRecorder();
            rec.setAudioSource(MediaRecorder.AudioSource.MIC);
            rec.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4);
            rec.setAudioEncoder(MediaRecorder.AudioEncoder.AAC);
            rec.setAudioEncodingBitRate(64000);
            rec.setAudioSamplingRate(16000);
            rec.setOutputFile(recFile.getPath());
            rec.prepare();
            rec.start();
            return true;
        } catch (Exception e) {
            if (rec != null) { rec.release(); rec = null; }
            return false;
        }
    }

    void stopRecKeep() {
        if (rec == null) return;
        try { rec.stop(); } catch (RuntimeException e) { if (recFile != null) { recFile.delete(); recFile = null; } }
        rec.release();
        rec = null;
        if (video != null && current != null && !paused && active) startVideo();
    }

    File takeRec() {
        if (rec != null) stopRecKeep();
        File f = recFile;
        recFile = null;
        return (f != null && f.exists() && f.length() > 1000) ? f : null;
    }

    void cancelRec() {
        if (rec != null) stopRecKeep();
        if (recFile != null) { recFile.delete(); recFile = null; }
    }

    // ------------------------------------------------------------------ proposte e montaggio
    void showProposal(int sourceId, String sourceTitle) {
        dismissReason(true);
        attachedVideo = null;
        attachedImage = null;
        attachSourceId = sourceId;
        LinearLayout l = vbox();
        l.setPadding(dp(20), dp(8), dp(20), dp(8));
        String info = sourceId > 0
                ? "✏️ Montaggio del video «" + sourceTitle + "». Scrivi o racconta cosa vuoi cambiare."
                : "Scrivi o racconta il video che vuoi. Per far MODIFICARE un video/immagine, allegalo e scrivi cosa cambiare "
                + "(es. «edita: taglia l'inizio, aggiungi titolo e dissolvenze»). Puoi anche incollare un link TikTok come ispirazione.";
        l.addView(text(info, 13, MUT, false));
        EditText in = field("La tua idea...");
        in.setMinLines(3);
        in.setGravity(Gravity.TOP);
        in.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        l.addView(in);
        LinearLayout row = hbox();
        TextView mic = button("🎤 Parla", LINE);
        mic.setOnClickListener(v -> toggleMic(mic));
        row.addView(mic, new LinearLayout.LayoutParams(0, -2, 1f));
        if (sourceId <= 0) {
            attachBtn = button("📎 Allega video/foto", LINE);
            attachBtn.setOnClickListener(v -> {
                Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                i.setType("*/*");
                i.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"video/*", "image/*"});
                startActivityForResult(i, REQ_VIDEO);
            });
            row.addView(attachBtn, new LinearLayout.LayoutParams(0, -2, 1f));
        }
        l.addView(row);
        AlertDialog dlg = new AlertDialog.Builder(this, DIALOG).setTitle("💡 Proponi").setView(l)
                .setPositiveButton("Invia", null).setNegativeButton("Annulla", (d, w) -> cancelRec()).create();
        dlg.show();
        Button ok = dlg.getButton(AlertDialog.BUTTON_POSITIVE);
        ok.setOnClickListener(v -> {
            String text = in.getText().toString().trim();
            File audio = takeRec();
            if (text.isEmpty() && audio == null && attachedVideo == null && attachedImage == null && attachSourceId <= 0) { toast("Scrivi o racconta qualcosa"); return; }
            ok.setEnabled(false);
            ok.setText("Invio...");
            Map<String, String> f = new HashMap<>();
            f.put("text", text);
            f.put("source_id", String.valueOf(attachSourceId));
            final File vid = attachedVideo;
            final File img = attachedImage;
            Api.async(() -> Api.postMultipart("/api/proposals", f, "audio", audio, "video", vid, "image", img), (r, e) -> {
                if (e == null) {
                    String resp = r != null ? r.toString() : "";
                    boolean edit = resp.contains("\"edit\":true");
                    toast(edit ? "Montaggio in coda ✓ (accendi l'agente se è spento)" : "Proposta inviata ✓ (accendi l'agente se è spento)");
                    if (audio != null) audio.delete();
                    dlg.dismiss();
                } else { toast("Non inviata: " + e.getMessage()); ok.setEnabled(true); ok.setText("Invia"); }
            });
        });
    }

    @Override protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req == REQ_DASH_FILE) {
            if (songFilePending) {
                songFilePending = false;
                if (res == RESULT_OK && data != null && data.getData() != null) {
                    addSongFile(data.getData());
                }
                return;
            }
            if (fileChooseCb != null) {
                Uri[] uris = null;
                if (res == RESULT_OK && data != null) {
                    ClipData cp = data.getClipData();
                    if (cp != null && cp.getItemCount() > 0) {
                        uris = new Uri[cp.getItemCount()];
                        for (int i = 0; i < cp.getItemCount(); i++) uris[i] = cp.getItemAt(i).getUri();
                    } else if (data.getData() != null) {
                        uris = new Uri[]{data.getData()};
                    }
                }
                fileChooseCb.onReceiveValue(uris);
                fileChooseCb = null;
            }
            return;
        }
        if (req == REQ_COPY) {
            if (res != RESULT_OK || data == null) return;
            List<Uri> uris = new ArrayList<>();
            ClipData cp = data.getClipData();
            if (cp != null && cp.getItemCount() > 0) {
                for (int i = 0; i < cp.getItemCount(); i++) uris.add(cp.getItemAt(i).getUri());
            } else if (data.getData() != null) {
                uris.add(data.getData());
            }
            if (!uris.isEmpty()) copyVideos(uris);
            return;
        }
        if (req != REQ_VIDEO || res != RESULT_OK || data == null || data.getData() == null) return;
        Uri uri = data.getData();
        String mime = getContentResolver().getType(uri);
        boolean isVideo = mime != null && mime.startsWith("video/");
        boolean isImage = mime != null && mime.startsWith("image/");
        if (!isVideo && !isImage) { toast("Tipo file non supportato: " + mime); return; }
        
        if (attachBtn != null) attachBtn.setText(isVideo ? "Copio il video..." : "Copio l'immagine...");
        Api.async(() -> {
            String ext = isVideo ? "mp4" : "jpg";
            File f = new File(getCacheDir(), "allegato." + ext);
            try (InputStream in = getContentResolver().openInputStream(uri); OutputStream out = new FileOutputStream(f)) {
                byte[] b = new byte[65536]; int n;
                while ((n = in.read(b)) > 0) out.write(b, 0, n);
            }
            return f;
        }, (f, e) -> {
            if (e != null) { toast("Non riesco a leggere il file"); return; }
            if (isVideo) {
                attachedVideo = f;
                if (attachBtn != null) { attachBtn.setText("📎 Video allegato ✓"); attachBtn.setBackground(rounded(OK, 12)); }
            } else {
                attachedImage = f;
                if (attachBtn != null) { attachBtn.setText("📎 Foto allegata ✓"); attachBtn.setBackground(rounded(OK, 12)); }
            }
        });
    }

    // ------------------------------------------------------------------ copia con me (video dalla galleria)
    void pickCopyVideos() {
        Intent i = new Intent(Intent.ACTION_GET_CONTENT);
        i.setType("video/*");
        i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        startActivityForResult(Intent.createChooser(i, "Scegli i video da copiare"), REQ_COPY);
    }

    /** Copia uno o piu' video dalla galleria: l'AI li guarda e li rifa' con te protagonista (stessa scena/azione). */
    void copyVideos(List<Uri> uris) {
        int n = uris.size();
        toast("Copia con te: preparo " + n + (n == 1 ? " video..." : " video..."));
        Api.async(() -> {
            List<File> files = new ArrayList<>();
            for (int i = 0; i < n; i++) {
                File f = new File(getCacheDir(), "copia_" + System.currentTimeMillis() + "_" + i + ".mp4");
                try (InputStream in = getContentResolver().openInputStream(uris.get(i)); OutputStream out = new FileOutputStream(f)) {
                    byte[] b = new byte[65536]; int k;
                    while ((k = in.read(b)) > 0) out.write(b, 0, k);
                }
                files.add(f);
            }
            return files;
        }, (files, e) -> {
            if (e != null) { toast("Non riesco a leggere i video: " + e.getMessage()); return; }
            final int[] done = {0}, fail = {0};
            for (File f : files) {
                Api.async(() -> Api.social("/api/copy/file", null, f, 120000), (r, err) -> {
                    f.delete();
                    if (err == null) done[0]++; else { fail[0]++; toast("⚠️ " + err.getMessage()); }
                    if (done[0] > 0 && done[0] + fail[0] == files.size()) {
                        toast(done[0] + " video da copiare ✓ Quando sono pronti li trovi in home");
                    }
                });
            }
        });
    }

    // ------------------------------------------------------------------ copia da TikTok
    /** 📋: il TikTok del PC (gia' collegato, con audio e tasto Copia) oppure l'app TikTok, se l'hai scelta. */
    void copyFromTikTok() {
        if ("app".equals(prefs.getString("tiktok", ""))) openTikTokApp();
        else showPcPage("/tiktok", "✕ Chiudi TikTok");
    }

    void chooseTikTok() {
        String[] opts = {"🖥️ TikTok del PC\nQui dentro, con il tasto Copia", "🎵 App TikTok\nScorri lì, poi Condividi → SwipeReel"};
        new AlertDialog.Builder(this, DIALOG).setTitle("📋 Da dove copio?").setItems(opts, (d, w) -> {
            prefs.edit().putString("tiktok", w == 0 ? "pc" : "app").apply();
            copyFromTikTok();
        }).show();
    }

    void openTikTokApp() {
        for (String p : new String[]{"com.zhiliaoapp.musically", "com.ss.android.ugc.trill"}) {
            Intent i = getPackageManager().getLaunchIntentForPackage(p);
            if (i == null) continue;
            startActivity(i);
            Toast.makeText(this, "Sul video: Condividi → SwipeReel, e lo copio", Toast.LENGTH_LONG).show();
            return;
        }
        prefs.edit().remove("tiktok").apply();
        toast("L'app TikTok non è installata: scegli un altro modo");
    }

    // ------------------------------------------------------------------ preferiti, galleria, impostazioni
    void showLiked() {
        Api.async(() -> new JSONArray(Api.get("/api/liked")), (arr, e) -> {
            if (e != null) { toast("Errore: " + e.getMessage()); return; }
            if (arr.length() == 0) { toast("Ancora nessun preferito: scorri a destra i video che ti piacciono"); return; }
            ScrollView sv = new ScrollView(this);
            LinearLayout grid = vbox();
            grid.setPadding(dp(6), dp(4), dp(6), dp(8));
            sv.addView(grid);
            AlertDialog dlg = new AlertDialog.Builder(this, DIALOG).setTitle("❤️ I tuoi preferiti (" + arr.length() + ")")
                    .setView(sv).setPositiveButton("Chiudi", null).setNeutralButton("🗑 Elimina", null)
                    .setNegativeButton("⬇ Scarica", null).create();
            final boolean[] selecting = {false};
            final boolean[] dl = {false};
            final Map<Integer, Boolean> photos = new HashMap<>(), hqs = new HashMap<>();
            final Map<Integer, String> titles = new HashMap<>();
            final Set<Integer> sel = new LinkedHashSet<>();
            final Map<Integer, View> marks = new HashMap<>();       // id -> segno di selezione sulla miniatura
            final Map<Integer, Double> created = new HashMap<>();
            final List<Integer> order = new ArrayList<>();           // dal più nuovo al più vecchio
            final int cols = 3;
            LinearLayout row = null;
            for (int i = 0; i < arr.length(); i++) {
                if (i % cols == 0) {
                    row = hbox();
                    grid.addView(row, new LinearLayout.LayoutParams(-1, -2));
                }
                final JSONObject o = arr.optJSONObject(i);
                final int id = o.optInt("id");
                final String title = o.optString("title");
                final boolean isPhoto = "photo".equals(o.optString("kind"));
                created.put(id, o.optDouble("created"));
                photos.put(id, isPhoto);
                titles.put(id, title);
                hqs.put(id, o.optInt("hq") == 1);
                order.add(id);
                FrameLayout cell = new FrameLayout(this);
                LinearLayout.LayoutParams cp = new LinearLayout.LayoutParams(0, dp(170), 1f);
                cp.setMargins(dp(3), dp(3), dp(3), dp(3));
                cell.setLayoutParams(cp);
                cell.setBackground(rounded(CARD, 10));
                android.widget.ImageView img = new android.widget.ImageView(this);
                img.setScaleType(android.widget.ImageView.ScaleType.CENTER_CROP);
                cell.addView(img, new FrameLayout.LayoutParams(-1, -1));
                TextView cap = text(title, 11, Color.WHITE, true);
                cap.setPadding(dp(6), dp(14), dp(6), dp(6));
                cap.setMaxLines(2);
                cap.setEllipsize(android.text.TextUtils.TruncateAt.END);
                cap.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, new int[]{0x00000000, 0xCC000000}));
                cell.addView(cap, new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM));
                boolean hd = o.optInt("hq") == 1;
                TextView badge = text((isPhoto ? "📷 " : "") + (hd ? "HD" : "bozza"), 10, Color.WHITE, true);
                badge.setPadding(dp(6), dp(2), dp(6), dp(2));
                badge.setBackground(rounded(hd ? ACC : 0x99000000, 8));
                FrameLayout.LayoutParams bp = new FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.END);
                bp.setMargins(0, dp(6), dp(6), 0);
                cell.addView(badge, bp);
                TextView mark = text("✓", 30, Color.WHITE, true);
                mark.setGravity(Gravity.CENTER);
                mark.setBackgroundColor(0x99FF5D6C);
                mark.setVisibility(View.GONE);
                cell.addView(mark, new FrameLayout.LayoutParams(-1, -1));
                marks.put(id, mark);
                cell.setOnClickListener(v -> {
                    if (!selecting[0]) { likedActions(id, title, isPhoto); return; }
                    if (!sel.remove(id)) sel.add(id);
                    mark.setVisibility(sel.contains(id) ? View.VISIBLE : View.GONE);
                    if (dl[0]) dlg.getButton(AlertDialog.BUTTON_NEGATIVE).setText("⬇ Scarica (" + sel.size() + ")");
                    else dlg.getButton(AlertDialog.BUTTON_NEUTRAL).setText("🗑 Elimina (" + sel.size() + ")");
                });
                row.addView(cell);
                loadThumb(id, img);
                if (i == arr.length() - 1) {                    // completa l'ultima riga con celle vuote
                    for (int k = (i % cols) + 1; k < cols; k++) {
                        View sp = new View(this);
                        sp.setLayoutParams(new LinearLayout.LayoutParams(0, dp(170), 1f));
                        row.addView(sp);
                    }
                }
            }
            dlg.show();
            Button del = dlg.getButton(AlertDialog.BUTTON_NEUTRAL);
            Button dwn = dlg.getButton(AlertDialog.BUTTON_NEGATIVE);
            dwn.setOnClickListener(v -> {
                if (!selecting[0]) {                                    // entra in modalità scelta dei video da scaricare
                    selecting[0] = true; dl[0] = true;
                    dlg.setTitle("Tocca i video da scaricare");
                    dwn.setText("⬇ Scarica (0)");
                    del.setVisibility(View.GONE);
                    toast("Tocca le miniature da scaricare");
                    return;
                }
                if (sel.isEmpty()) { toast("Tocca prima le miniature da scaricare"); return; }
                List<Integer> pick = new ArrayList<>();
                for (int i : order) if (sel.contains(i)) pick.add(i);   // dal più nuovo al più vecchio
                dlg.dismiss();
                batchSave(pick, photos, hqs, titles);
            });
            del.setOnClickListener(v -> {
                if (!selecting[0]) {                                    // entra in modalità selezione
                    selecting[0] = true;
                    dwn.setVisibility(View.GONE);
                    dlg.setTitle("Tocca ciò che vuoi eliminare");
                    del.setText("🗑 Elimina (0)");
                    Button old = dlg.getButton(AlertDialog.BUTTON_NEGATIVE);
                    toast("Tocca le miniature, oppure usa «Vecchi…»");
                    showOldPicker(order, created, sel, marks, del);
                    return;
                }
                if (sel.isEmpty()) { toast("Tocca prima le miniature da eliminare"); return; }
                new AlertDialog.Builder(this, DIALOG).setTitle("Eliminare " + sel.size() + (sel.size() == 1 ? " elemento?" : " elementi?"))
                        .setMessage("Vengono cancellati dal PC e non si possono recuperare. L'agente ricorda comunque che ti erano piaciuti.")
                        .setNegativeButton("Annulla", null)
                        .setPositiveButton("Elimina", (d, w) -> {
                            JSONArray ids = new JSONArray();
                            for (int i : sel) ids.put(i);
                            Api.async(() -> Api.postJson("/api/liked/delete", new JSONObject().put("ids", ids).toString()), (r, er) -> {
                                if (er != null) { toast("Errore: " + er.getMessage()); return; }
                                for (int i : sel) new File(getCacheDir(), "thumb" + i + ".jpg").delete();
                                toast("Eliminati " + sel.size());
                                dlg.dismiss();
                                showLiked();
                            });
                        }).show();
            });
        });
    }

    /** Aggiunge più elementi alla coda dei download (in background). */
    void batchSave(final List<Integer> ids, final Map<Integer, Boolean> photos, final Map<Integer, Boolean> hqs, final Map<Integer, String> titles) {
        int n = 0;
        for (int id : ids) if (enqueue(id, Boolean.TRUE.equals(photos.get(id)), Boolean.TRUE.equals(hqs.get(id)), titles.get(id))) n++;
        toast(n == 0 ? "Erano già in coda" : n + (n == 1 ? " download in coda" : " download in coda") + ": intanto continua pure a scorrere");
    }

    /** Scorciatoie per selezionare i vecchi: più di 7 / 30 giorni, tutti tranne gli ultimi 10, oppure tutti. */
    void showOldPicker(List<Integer> order, Map<Integer, Double> created, Set<Integer> sel, Map<Integer, View> marks, Button del) {
        String[] opts = {"Più vecchi di 7 giorni", "Più vecchi di 30 giorni", "Tutti tranne gli ultimi 10", "Seleziona tutti"};
        new AlertDialog.Builder(this, DIALOG).setTitle("Scegli i vecchi da eliminare").setItems(opts, (d, w) -> {
            sel.clear();
            double now = System.currentTimeMillis() / 1000.0;
            for (int i = 0; i < order.size(); i++) {
                int id = order.get(i);
                boolean pick = w == 0 ? now - created.get(id) > 7 * 86400 : w == 1 ? now - created.get(id) > 30 * 86400
                        : w == 2 ? i >= 10 : true;
                if (pick) sel.add(id);
            }
            for (Map.Entry<Integer, View> en : marks.entrySet()) en.getValue().setVisibility(sel.contains(en.getKey()) ? View.VISIBLE : View.GONE);
            del.setText("🗑 Elimina (" + sel.size() + ")");
            if (sel.isEmpty()) toast("Nessun elemento corrisponde");
        }).setNegativeButton("Scelgo io", null).show();
    }

    /** Miniatura dal server, tenuta in cache sul telefono. */
    void loadThumb(int id, android.widget.ImageView img) {
        File f = new File(getCacheDir(), "thumb" + id + ".jpg");
        Api.async(() -> {
            if (!f.exists() || f.length() == 0) Api.download("/api/thumb/" + id, f);
            android.graphics.BitmapFactory.Options o = new android.graphics.BitmapFactory.Options();
            o.inSampleSize = 1;
            return android.graphics.BitmapFactory.decodeFile(f.getPath(), o);
        }, (bmp, e) -> {
            if (e == null && bmp != null) img.setImageBitmap(bmp);
        });
    }

    void likedActions(int id, String title, boolean photo) {
        String look = photo ? "🖼️ Guarda e salva nella galleria" : "▶️ Guarda e salva nella galleria";
        String[] opts = photo ? new String[]{"📤 Condividi", look} : new String[]{"📤 Condividi", look, "✏️ Modifica con l'AI"};
        new AlertDialog.Builder(this, DIALOG).setTitle(title)
                .setItems(opts, (d, w) -> {
                    if (w == 0) shareFromGallery(id, title, photo);
                    else if (w == 1) saveLiked(id, title, photo);
                    else showProposal(id, title);
                }).show();
    }

    /** Interruttore dell'agente: verde = acceso, rosso = spento. */
    void paintSwitch(boolean on) {
        agentSw.setText(on ? "Agente ON " : "Agente OFF ");
        agentSw.setTextColor(on ? OK : BAD);
        int[][] st = {{android.R.attr.state_checked}, {}};
        agentSw.setThumbTintList(new ColorStateList(st, new int[]{OK, BAD}));
        agentSw.setTrackTintList(new ColorStateList(st, new int[]{0x883DDC84, 0x88FF5D6C}));
    }

    /** Tasto Scarica: mette l'elemento in coda; il PC crea l'HD e il telefono lo salva in galleria, in background. */
    void saveHd(final int id, final boolean photo, final String title) {
        if (enqueue(id, photo, false, title)) toast("In coda (" + dlq.size() + "): intanto scorri pure, lo salvo da solo in galleria");
        else toast("È già in coda");
    }

    boolean enqueue(int id, boolean photo, boolean hq, String title) {
        for (Job j : dlq) if (j.id == id) return false;
        Job j = new Job(); j.id = id; j.photo = photo; j.hq = hq; j.title = title == null ? "" : title;
        dlq.add(j);
        dlRefresh();
        if (!dlRun) { dlRun = true; dlOk = 0; dlNext(); }
        return true;
    }

    void dlRefresh() {
        if (dlTv == null) return;
        if (dlq.isEmpty()) { dlTv.setVisibility(View.GONE); return; }
        dlTv.setVisibility(View.VISIBLE);
        dlTv.setText("⬇ " + dlq.size() + (dlNow.isEmpty() ? "" : " · " + dlNow));
    }

    void dlNext() {
        if (dlq.isEmpty()) {
            dlRun = false; dlNow = ""; dlRefresh();
            if (dlOk > 0) toast("✅ Download finiti: " + dlOk + (dlOk == 1 ? " salvato" : " salvati") + " in Filmati/AITikTok");
            return;
        }
        final Job j = dlq.get(0);
        dlNow = "chiedo l'HD";
        dlRefresh();
        final Runnable grab = () -> {
            dlNow = "scarico";
            dlRefresh();
            Api.async(() -> {
                File f = new File(getCacheDir(), "dl" + j.id + (j.photo ? ".png" : ".mp4"));
                f.delete();
                Api.download("/api/video/" + j.id, f);
                if (j.photo) savePhotoToGallery(f, fileName(j.title, j.id)); else saveToGallery(f, fileName(j.title, j.id));
                f.delete();
                return true;
            }, (r, e) -> {
                if (e == null) { dlOk++; } else toast("Download non riuscito: " + e.getMessage());
                dlq.remove(j);
                dlNext();
            });
        };
        if (j.hq) { grab.run(); return; }
        final long t0 = System.currentTimeMillis();
        final Runnable[] poll = new Runnable[1];
        poll[0] = () -> {
            if (!dlq.contains(j)) { dlNext(); return; }          // annullato
            Api.async(() -> new JSONObject(Api.get("/api/hd/" + j.id)), (r, e) -> {
                if (!dlq.contains(j)) { dlNext(); return; }
                if (e != null) { dlNow = "PC non raggiungibile"; dlRefresh(); ui.postDelayed(poll[0], 4000); return; }
                int hq = r.optInt("hq");
                boolean give = hq == -1 || !r.optBoolean("enabled", true) || System.currentTimeMillis() - t0 > 20 * 60 * 1000;
                if (hq == 1 || give) { grab.run(); return; }          // se l'HD non arriva salva la bozza
                dlNow = r.optBoolean("working") ? "HD " + r.optInt("progress") + "%" : "attendo il PC";
                dlRefresh();
                ui.postDelayed(poll[0], 3000);
            });
        };
        Api.async(() -> new JSONObject(Api.postJson("/api/hd/" + j.id, "{}")), (r, e) -> {
            if (e != null) { toast("Errore: " + e.getMessage()); dlq.remove(j); dlNext(); return; }
            poll[0].run();
        });
    }

    void fetchAndSave(final int id, final boolean photo, final boolean draft) {
        toast("Scarico...");
        Api.async(() -> {
            File f = new File(getCacheDir(), (draft ? "dl" : "hd") + id + (photo ? ".png" : ".mp4"));
            f.delete();
            Api.download("/api/video/" + id, f);
            return photo ? savePhotoToGallery(f, "AITikTok_" + id) : saveToGallery(f, "AITikTok_" + id);
        }, (uri, e) -> {
            if (e != null) { toast("Errore: " + e.getMessage()); return; }
            toast((draft ? "Bozza salvata in " : "HD salvato in ") + (photo ? "Immagini/AITikTok" : "Filmati/AITikTok"));
            try {
                Intent v = new Intent(Intent.ACTION_VIEW);
                v.setDataAndType(uri, photo ? "image/png" : "video/mp4");
                v.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                startActivity(v);
            } catch (Exception ignored) { }
        });
    }

    void saveLiked(int id, String title, boolean photo) {
        saveHd(id, photo, title);
    }

    void saveCurrent() {
        if (current == null || current.trend) { toast("Nessun video da salvare"); return; }
        saveHd(current.id, current.photo, current.title);
    }

    Uri saveToGallery(File f, String name) throws IOException {
        ContentValues cv = new ContentValues();
        cv.put(MediaStore.Video.Media.DISPLAY_NAME, name + ".mp4");
        cv.put(MediaStore.Video.Media.MIME_TYPE, "video/mp4");
        cv.put(MediaStore.Video.Media.RELATIVE_PATH, Environment.DIRECTORY_MOVIES + "/AITikTok");
        cv.put(MediaStore.Video.Media.IS_PENDING, 1);
        Uri uri = getContentResolver().insert(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, cv);
        if (uri == null) throw new IOException("galleria non disponibile");
        try (InputStream in = new java.io.FileInputStream(f); OutputStream out = getContentResolver().openOutputStream(uri)) {
            byte[] b = new byte[65536]; int n;
            while ((n = in.read(b)) > 0) out.write(b, 0, n);
        }
        cv.clear();
        cv.put(MediaStore.Video.Media.IS_PENDING, 0);
        getContentResolver().update(uri, cv, null, null);
        return uri;
    }

    Uri savePhotoToGallery(File f, String name) throws IOException {
        ContentValues cv = new ContentValues();
        cv.put(MediaStore.Images.Media.DISPLAY_NAME, name + ".png");
        cv.put(MediaStore.Images.Media.MIME_TYPE, "image/png");
        cv.put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/AITikTok");
        cv.put(MediaStore.Images.Media.IS_PENDING, 1);
        Uri uri = getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, cv);
        if (uri == null) throw new IOException("galleria non disponibile");
        try (InputStream in = new java.io.FileInputStream(f); OutputStream out = getContentResolver().openOutputStream(uri)) {
            byte[] b = new byte[65536]; int n;
            while ((n = in.read(b)) > 0) out.write(b, 0, n);
        }
        cv.clear();
        cv.put(MediaStore.Images.Media.IS_PENDING, 0);
        getContentResolver().update(uri, cv, null, null);
        return uri;
    }

    void showSettings() {
        LinearLayout box = vbox();
        box.setPadding(dp(22), dp(8), dp(22), dp(4));
        addShareSettings(box);
        addTubeSettings(box);
        Switch sp = new Switch(this);
        sp.setText("⚡ Modalità veloce  ");
        sp.setTextColor(Color.WHITE);
        sp.setTextSize(16);
        sp.setChecked(prefs.getBoolean("speed", false));
        sp.setOnCheckedChangeListener((b, on) -> { prefs.edit().putBoolean("speed", on).apply(); });
        TextView spd = text("Con la modalità veloce attiva, dopo un like o un dislike non ti chiede il motivo.", 12, MUT, false);
        spd.setPadding(0, dp(2), 0, dp(14));
        
        Switch sr = new Switch(this);
        sr.setText("🔔 Squillo chiamate  ");
        sr.setTextColor(Color.WHITE);
        sr.setTextSize(16);
        sr.setChecked(prefs.getBoolean("ring", true));
        sr.setOnCheckedChangeListener((b, on) -> { prefs.edit().putBoolean("ring", on).apply(); });
        TextView srd = text("Se attivo, quando l'agente ha una domanda (trend/ballo/musica) il telefono squilla (suoneria ripetuta 1 min). Di notte (21-8) e con Non disturbare non squilla mai.", 12, MUT, false);
        srd.setPadding(0, dp(2), 0, dp(14));
        
        TextView info = text("Collegato a: " + prefs.getString("host", "") + (prefs.getString("host2", "").isEmpty() ? "" : "\nDa fuori casa (Tailscale): " + prefs.getString("host2", "")) + "\n\nFoto, persone secondarie, trend, canzoni e impostazioni dell'agente si cambiano dalla Dashboard PC, anche dal telefono.", 14, Color.WHITE, false);
        info.setPadding(0, dp(8), 0, dp(8));
        box.addView(sp);
        box.addView(spd);
        box.addView(sr);
        box.addView(srd);

        TextView timerBtn = button("⏰ Timer agente", ACC);
        timerBtn.setOnClickListener(v -> showTimer());
        box.addView(timerBtn);
        
        TextView gal = button("📋 Copia un video dalla galleria", ACC);
        gal.setOnClickListener(v -> pickCopyVideos());
        box.addView(gal);
        TextView from = button("📋 Da dove copio i TikTok", LINE);
        from.setOnClickListener(v -> chooseTikTok());
        box.addView(from);

        TextView addSong = button("🎵 Aggiungi canzone", ACC);
        addSong.setOnClickListener(v -> showAddSongDialog());
        box.addView(addSong);
        
        box.addView(info);
        android.widget.ScrollView scroll = new android.widget.ScrollView(this);
        scroll.addView(box);
        AlertDialog dlg = new AlertDialog.Builder(this, DIALOG).setTitle("⚙️ Impostazioni").setView(scroll)
                .setPositiveButton("Chiudi", null)
                .setNegativeButton("Scollega", (d, w) -> {
                    prefs.edit().remove("host").remove("token").apply();
                    ui.removeCallbacks(pollR);
                    ui.removeCallbacks(feedR);
                    showSetup();
                }).create();
        TextView dash = button("📊 Dashboard del PC", ACC);
        dash.setOnClickListener(v -> { dlg.dismiss(); showDashboard(); });
        box.addView(dash);
        dlg.show();
    }

    /** SwipeTube: un film a notte. L'impostazione la tiene il PC, quindi vale anche per il web. */
    void addTubeSettings(LinearLayout box) {
        final Switch on = new Switch(this);
        on.setText("🎬 SwipeTube: crea un film ogni notte  ");
        on.setTextColor(Color.WHITE);
        on.setTextSize(16);
        on.setPadding(0, dp(14), 0, 0);
        on.setEnabled(false);
        final TextView hour = button("🕐 Ora di inizio: …", CARD);
        hour.setEnabled(false);
        final TextView note = text("Carico…", 12, MUT, false);
        note.setPadding(0, dp(2), 0, dp(14));
        box.addView(on);
        box.addView(hour);
        box.addView(note);
        final String about = "Tiene la scheda video del PC occupata per ore. Vale l'orario del PC.";
        Api.async(() -> new JSONObject(Api.social("/api/settings", null)), (p, e) -> {
            if (e != null) { note.setText("⚠️ " + e.getMessage()); return; }
            final String[] at = {p.optString("tube_hour", "01:00")};
            on.setChecked(p.optBoolean("tube_night", true));
            hour.setText("🕐 Ora di inizio: " + at[0]);
            note.setText(about);
            on.setEnabled(true);
            hour.setEnabled(true);
            on.setOnCheckedChangeListener((b, checked) -> Api.async(() -> Api.social("/api/settings", new JSONObject().put("tube_night", checked).toString()),
                    (r, x) -> note.setText(x == null ? "Salvato ✓ " + about : "⚠️ Non salvato: " + x.getMessage())));
            hour.setOnClickListener(v -> {
                String[] hm = at[0].split(":");
                new TimePickerDialog(this, DIALOG, (view, h, m) -> {
                    final String value = String.format(java.util.Locale.ROOT, "%02d:%02d", h, m);
                    Api.async(() -> Api.social("/api/settings", new JSONObject().put("tube_hour", value).toString()), (r, x) -> {
                        if (x != null) { note.setText("⚠️ Non salvato: " + x.getMessage()); return; }
                        at[0] = value;
                        hour.setText("🕐 Ora di inizio: " + value);
                        note.setText("Salvato ✓ " + about);
                    });
                }, Integer.parseInt(hm[0]), Integer.parseInt(hm[1]), true).show();
            });
        });
    }

    // ------------------------------------------------------------------ SwipeTube: i film lunghi, uno a notte
    final Map<String, android.graphics.Bitmap> covers = new HashMap<>();
    boolean tubeOpen;                     // evita due finestre con un doppio tocco

    void showTube() {
        if (tubeOpen) return;
        tubeOpen = true;
        toast("Un attimo...");
        Api.async(() -> { String list = Api.social("/api/tube", null); return new String[]{Api.socialBase(), list}; }, (first, e) -> {
            if (e != null || isFinishing()) { tubeOpen = false; if (e != null) toast(e.getMessage()); return; }
            final String base = first[0];
            final android.app.Dialog d = new android.app.Dialog(this, android.R.style.Theme_Material_NoActionBar);
            LinearLayout col = vbox();
            col.setFitsSystemWindows(true);
            col.setBackgroundColor(BG);
            TextView close = button("✕ Chiudi SwipeTube", LINE);
            close.setOnClickListener(v -> d.dismiss());
            col.addView(close);
            final LinearLayout list = vbox();
            list.setPadding(dp(14), dp(6), dp(14), dp(14));
            ScrollView scroll = new ScrollView(this);
            scroll.addView(list);
            col.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1f));
            d.setContentView(col);

            covers.clear();
            final String[] shown = {first[1]};
            paintTube(list, base, first[1]);
            final Runnable[] again = new Runnable[1];
            again[0] = () -> {                                    // avanzamento in diretta finche' l'elenco e' aperto
                if (!d.isShowing()) return;
                if (!active) { ui.postDelayed(again[0], 5000); return; }
                Api.async(() -> Api.social("/api/tube", null), (json, x) -> {
                    if (!d.isShowing()) return;
                    if (x == null && !json.equals(shown[0])) { shown[0] = json; paintTube(list, base, json); }
                    ui.postDelayed(again[0], 5000);
                });
            };
            d.setOnDismissListener(x -> { tubeOpen = false; ui.removeCallbacks(again[0]); setQuiet(false); });
            setQuiet(true);
            d.show();
            ui.postDelayed(again[0], 5000);
        });
    }

    void paintTube(LinearLayout list, String base, String json) {
        list.removeAllViews();
        JSONArray films;
        try { films = new JSONArray(json); } catch (org.json.JSONException e) { films = new JSONArray(); }
        if (films.length() == 0)
            list.addView(text("Ancora nessun film. Il primo arriva di notte: l'orario si cambia in ⚙️ Impostazioni.", 15, MUT, false));
        final int coverHeight = (getResources().getDisplayMetrics().widthPixels - dp(28)) * 9 / 16;
        for (int i = 0; i < films.length(); i++) {
            final JSONObject f = films.optJSONObject(i);
            if (f == null) continue;
            final String url = base + "/api/tube/" + Uri.encode(f.optString("id")), key = "?t=" + Uri.encode(Api.token);
            final String state = f.optString("state"), detail = f.optString("detail");
            LinearLayout box = vbox();
            box.setPadding(0, 0, 0, dp(22));

            android.widget.ImageView cover = new android.widget.ImageView(this);
            cover.setScaleType(android.widget.ImageView.ScaleType.CENTER_CROP);
            cover.setBackground(rounded(CARD, 12));
            cover.setClipToOutline(true);
            box.addView(cover, new LinearLayout.LayoutParams(-1, coverHeight));
            if (f.optBoolean("has_cover")) tubeCover(cover, url + "/cover" + key);

            TextView title = text(f.optString("title"), 18, Color.WHITE, true);
            title.setPadding(0, dp(8), 0, dp(2));
            box.addView(title);
            if ("generating".equals(state)) {
                android.widget.ProgressBar bar = new android.widget.ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
                bar.setMax(100);
                bar.setProgress(f.optInt("progress"));
                box.addView(bar, new LinearLayout.LayoutParams(-1, -2));
                box.addView(text(f.optInt("progress") + "% · " + detail, 13, MUT, false));
            } else if ("error".equals(state)) {
                box.addView(text("⚠️ " + (detail.isEmpty() ? "Non riuscito" : detail), 13, BAD, false));
            } else {
                int s = (int) Math.round(f.optDouble("seconds", 0));
                if (s > 0) box.addView(text(String.format(java.util.Locale.ROOT, "▶ %d:%02d", s / 60, s % 60), 13, OK, false));
            }
            TextView desc = text(f.optString("description"), 14, 0xFFDDDDDD, false);
            desc.setPadding(0, dp(4), 0, 0);
            box.addView(desc);

            box.setOnClickListener(v -> {
                if (f.optBoolean("has_film")) startActivity(new Intent(this, TubePlayerActivity.class).putExtra("url", url + "/film" + key));
                else toast("error".equals(state) ? "Questo film non è riuscito" : "Il film non è ancora pronto");
            });
            list.addView(box);
        }
    }

    void tubeCover(android.widget.ImageView into, String url) {
        android.graphics.Bitmap ready = covers.get(url);
        if (ready != null) { into.setImageBitmap(ready); return; }
        Api.async(() -> {
            java.net.URLConnection c = new java.net.URL(url).openConnection();
            c.setConnectTimeout(6000);
            c.setReadTimeout(20000);
            android.graphics.BitmapFactory.Options half = new android.graphics.BitmapFactory.Options();
            half.inSampleSize = 2;                                  // 1920x1080 sul telefono basta a meta'
            try (InputStream in = c.getInputStream()) { return android.graphics.BitmapFactory.decodeStream(in, null, half); }
        }, (b, e) -> {
            if (b == null) return;
            covers.put(url, b);
            into.setImageBitmap(b);
        });
    }

    /** Timer dell'agente: a che ora si accende e a che ora si spegne (orari del PC). */
    void showTimer() {
        Api.async(() -> new JSONObject(Api.get("/api/timer")), (j, e) -> {
            if (e != null) { toast("Errore: " + e.getMessage()); return; }
            final String[] t = {j.optString("start", "09:00"), j.optString("stop", "23:00")};
            LinearLayout box = vbox();
            box.setPadding(dp(22), dp(8), dp(22), dp(4));
            Switch on = new Switch(this);
            on.setText("Timer attivo  ");
            on.setTextColor(Color.WHITE);
            on.setTextSize(16);
            on.setChecked(j.optBoolean("on"));
            box.addView(on);
            TextView from = button("", CARD), to = button("", CARD);
            Runnable paint = () -> {
                from.setText("▶ Si accende alle " + t[0]);
                to.setText("⏹ Si spegne alle " + t[1]);
            };
            paint.run();
            from.setOnClickListener(v -> pickTime(t, 0, on, paint));
            to.setOnClickListener(v -> pickTime(t, 1, on, paint));
            box.addView(from);
            box.addView(to);
            TextView info = text("All'orario scelto l'agente si accende o si spegne da solo (se sta generando, si ferma subito). Tra un orario e l'altro l'interruttore in alto funziona come sempre. Valgono gli orari del PC.", 12, MUT, false);
            info.setPadding(0, dp(10), 0, dp(4));
            box.addView(info);
            AlertDialog dlg = new AlertDialog.Builder(this, DIALOG).setTitle("⏰ Timer agente").setView(box)
                    .setPositiveButton("Salva", null).setNegativeButton("Annulla", null).create();
            dlg.show();
            dlg.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
                String body = "{\"on\":" + on.isChecked() + ",\"start\":\"" + t[0] + "\",\"stop\":\"" + t[1] + "\"}";
                Api.async(() -> new JSONObject(Api.postJson("/api/timer", body)), (r, err) -> {
                    if (err != null) { toast("Non salvato: " + err.getMessage()); return; }
                    String next = r.optString("next");
                    toast(next.isEmpty() ? "Timer disattivato" : "L'agente " + next);
                    dlg.dismiss();
                    pollStatus();
                });
            });
        });
    }

    /** Sceglie l'ora (formato 24h) e accende il timer. */
    void pickTime(String[] t, int i, Switch on, Runnable paint) {
        String[] hm = t[i].split(":");
        new TimePickerDialog(this, DIALOG, (view, h, m) -> {
            t[i] = String.format(java.util.Locale.ROOT, "%02d:%02d", h, m);
            on.setChecked(true);
            paint.run();
        }, Integer.parseInt(hm[0]), Integer.parseInt(hm[1]), true).show();
    }

    /** Dialog per aggiungere una canzone: cerca su YouTube o carica file. */
    void showAddSongDialog() {
        LinearLayout box = vbox();
        box.setPadding(dp(22), dp(8), dp(22), dp(4));
        
        TextView searchLabel = text("Cerca e scarica (nome + artista, es. \"LUNATIC Slowed\")", 14, MUT, false);
        EditText searchField = field("LUNATIC Slowed CASAP");
        searchField.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        box.addView(searchLabel);
        box.addView(searchField);
        
        TextView fileLabel = text("Oppure carica file audio", 14, MUT, false);
        fileLabel.setPadding(0, dp(12), 0, dp(4));
        TextView fileBtn = button("📎 Scegli file audio", CARD);
        fileBtn.setOnClickListener(v -> {
            Intent i = new Intent(Intent.ACTION_GET_CONTENT);
            i.addCategory(Intent.CATEGORY_OPENABLE);
            i.setType("audio/*");
            i.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"audio/mpeg", "audio/mp4", "audio/wav", "audio/ogg", "audio/opus", "audio/flac", "audio/aac"});
                songFilePending = true;
                startActivityForResult(Intent.createChooser(i, "Scegli file audio"), REQ_DASH_FILE);
        });
        box.addView(fileLabel);
        box.addView(fileBtn);
        
        AlertDialog dlg = new AlertDialog.Builder(this, DIALOG).setTitle("🎵 Aggiungi canzone").setView(box)
                .setPositiveButton("Cerca e scarica", (d, w) -> {
                    String q = searchField.getText().toString().trim();
                    if (!q.isEmpty()) addSongSearch(q);
                })
                .setNegativeButton("Chiudi", null)
                .create();
        dlg.show();
    }

    void addSongSearch(String query) {
        toast("Scarico: " + query + "...");
        Api.async(() -> Api.postJson("/api/music/search", "{\"query\":\"" + query.replace("\"", "\\\"") + "\"}"),
                (r, e) -> {
                    if (e != null) toast("Errore: " + e.getMessage());
                    else toast("Canzone aggiunta ✓");
                });
    }

    void addSongFile(Uri uri) {
        toast("Carico file...");
        Api.async(() -> {
            File f = new File(getCacheDir(), "song_upload" + System.currentTimeMillis());
            try (InputStream in = getContentResolver().openInputStream(uri); OutputStream out = new FileOutputStream(f)) {
                byte[] b = new byte[65536]; int n;
                while ((n = in.read(b)) > 0) out.write(b, 0, n);
            }
            return f;
        }, (f, e) -> {
            if (e != null) { toast("Errore lettura: " + e.getMessage()); return; }
            Api.async(() -> Api.uploadMusic(f), (r, ex) -> {
                f.delete();
                if (ex != null) toast("Errore upload: " + ex.getMessage());
                else toast("Canzone caricata ✓");
            });
        });
    }

    /** La dashboard del PC (stessa pagina web) dentro l'app, con upload di foto/file. */
    void showDashboard() {
        ui.removeCallbacks(pollR);
        ui.removeCallbacks(feedR);
        stopPreview();
        if (sheet != null) { root.removeView(sheet); sheet = null; }
        if (video != null) { try { if (video.isPlaying()) video.pause(); } catch (Exception ignored) { } }
        root.removeAllViews();
        card = null;
        LinearLayout col = vbox();
        LinearLayout bar = hbox();
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(8), dp(6), dp(8), dp(6));
        TextView back = iconBtn("←");
        back.setOnClickListener(v -> closeDashboard());
        bar.addView(back);
        TextView title = text("📊 Dashboard PC", 18, Color.WHITE, true);
        title.setPadding(dp(4), 0, 0, 0);
        bar.addView(title, new LinearLayout.LayoutParams(0, -2, 1f));
        TextView reload = iconBtn("🔄");
        reload.setOnClickListener(v -> { if (dashWeb != null) dashWeb.reload(); });
        bar.addView(reload);
        col.addView(bar);
        WebView w = new WebView(this);
        dashWeb = w;
        WebSettings st = w.getSettings();
        st.setJavaScriptEnabled(true);
        st.setDomStorageEnabled(true);
        st.setAllowFileAccess(true);
        st.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        w.setBackgroundColor(BG);
        w.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> cb, FileChooserParams params) {
                if (fileChooseCb != null) { try { fileChooseCb.onReceiveValue(null); } catch (Exception ignored) { } }
                fileChooseCb = cb;
                try {
                    Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                    i.addCategory(Intent.CATEGORY_OPENABLE);
                    i.setType("*/*");
                    if (params != null && params.getAcceptTypes() != null) {
                        for (String a : params.getAcceptTypes()) {
                            if (a != null && !a.trim().isEmpty()) { i.setType(a.startsWith(".") ? "*/*" : a); break; }
                        }
                    }
                    if (params != null && params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                    startActivityForResult(Intent.createChooser(i, "Scegli file"), REQ_DASH_FILE);
                    return true;
                } catch (Exception e) {
                    fileChooseCb = null;
                    return false;
                }
            }
        });
        col.addView(w, new LinearLayout.LayoutParams(-1, 0, 1f));
        root.addView(col, new FrameLayout.LayoutParams(-1, -1));
        w.loadUrl(Api.base + "/?t=" + Uri.encode(Api.token));
    }

    void closeDashboard() {
        if (dashWeb != null) {
            try { dashWeb.stopLoading(); dashWeb.loadUrl("about:blank"); dashWeb.destroy(); } catch (Exception ignored) { }
            dashWeb = null;
        }
        if (fileChooseCb != null) {
            try { fileChooseCb.onReceiveValue(null); } catch (Exception ignored) { }
            fileChooseCb = null;
        }
        showMain();
    }

    @Override public void onBackPressed() {
        if (dashWeb != null) { closeDashboard(); return; }
        super.onBackPressed();
    }

    // ------------------------------------------------------------------ utilità di interfaccia
    int dp(int v) { return Math.round(v * dens); }

    void toast(String s) { Toast.makeText(this, s, Toast.LENGTH_LONG).show(); }

    LinearLayout vbox() { LinearLayout l = new LinearLayout(this); l.setOrientation(LinearLayout.VERTICAL); return l; }

    LinearLayout hbox() { LinearLayout l = new LinearLayout(this); l.setOrientation(LinearLayout.HORIZONTAL); return l; }

    TextView text(String s, int sp, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        if (bold) t.setTypeface(t.getTypeface(), android.graphics.Typeface.BOLD);
        return t;
    }

    TextView button(String s, int bg) {
        TextView t = text(s, 15, Color.WHITE, true);
        t.setGravity(Gravity.CENTER);
        t.setPadding(dp(12), dp(12), dp(12), dp(12));
        t.setBackground(rounded(bg, 12));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
        p.setMargins(dp(4), dp(6), dp(4), dp(2));
        t.setLayoutParams(p);
        return t;
    }

    TextView iconBtn(String s) {
        TextView t = text(s, 22, Color.WHITE, false);
        t.setPadding(dp(8), dp(6), dp(8), dp(6));
        return t;
    }

    TextView roundBtn(String s, int color) {
        TextView t = text(s, 26, Color.WHITE, true);
        t.setGravity(Gravity.CENTER);
        GradientDrawable g = new GradientDrawable();
        g.setShape(GradientDrawable.OVAL);
        g.setColor(color);
        t.setBackground(g);
        return t;
    }

    TextView stamp(String s, int color, float rot) {
        TextView t = text(s, 26, color, true);
        t.setPadding(dp(12), dp(4), dp(12), dp(4));
        GradientDrawable g = new GradientDrawable();
        g.setStroke(dp(3), color);
        g.setCornerRadius(dp(8));
        t.setBackground(g);
        t.setRotation(rot);
        t.setAlpha(0f);
        FrameLayout.LayoutParams p = new FrameLayout.LayoutParams(-2, -2);
        p.setMargins(dp(20), dp(28), dp(20), 0);
        t.setLayoutParams(p);
        return t;
    }

    EditText field(String hint) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setHintTextColor(MUT);
        e.setTextColor(Color.WHITE);
        e.setBackground(rounded(BG, 12));
        e.setPadding(dp(12), dp(10), dp(12), dp(10));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
        p.setMargins(0, dp(8), 0, dp(4));
        e.setLayoutParams(p);
        return e;
    }

    GradientDrawable rounded(int color, int radiusDp) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color);
        g.setCornerRadius(dp(radiusDp));
        return g;
    }

    GradientDrawable topRounded(int color) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color);
        float r = dp(22);
        g.setCornerRadii(new float[]{r, r, r, r, 0, 0, 0, 0});
        return g;
    }

    /** Disposizione "a capo automatico" per i motivi da toccare. */
    static class Flow extends ViewGroup {
        final int gap;
        Flow(android.content.Context c, int gap) { super(c); this.gap = gap; }

        @Override protected void onMeasure(int wSpec, int hSpec) {
            int maxW = MeasureSpec.getSize(wSpec), x = 0, y = 0, rowH = 0;
            for (int i = 0; i < getChildCount(); i++) {
                View c = getChildAt(i);
                c.measure(MeasureSpec.makeMeasureSpec(maxW, MeasureSpec.AT_MOST), MeasureSpec.UNSPECIFIED);
                int cw = c.getMeasuredWidth(), ch = c.getMeasuredHeight();
                if (x + cw > maxW && x > 0) { x = 0; y += rowH + gap; rowH = 0; }
                x += cw + gap;
                rowH = Math.max(rowH, ch);
            }
            setMeasuredDimension(maxW, y + rowH);
        }

        @Override protected void onLayout(boolean changed, int l, int t, int r, int b) {
            int maxW = r - l, x = 0, y = 0, rowH = 0;
            for (int i = 0; i < getChildCount(); i++) {
                View c = getChildAt(i);
                int cw = c.getMeasuredWidth(), ch = c.getMeasuredHeight();
                if (x + cw > maxW && x > 0) { x = 0; y += rowH + gap; rowH = 0; }
                c.layout(x, y, x + cw, y + ch);
                x += cw + gap;
                rowH = Math.max(rowH, ch);
            }
        }
    }
}
