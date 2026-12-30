package it.aitiktok.studio;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.media.AudioAttributes;
import android.media.RingtoneManager;
import android.os.IBinder;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.HashSet;
import java.util.Set;

/**
 * Resta in ascolto del server anche con l'app chiusa. Quando l'agente ha una DOMANDA nuova (scheda trend / ballo /
 * musica) fa SQUILLARE il telefono (suoneria ripetuta fino a un minuto); per i video nuovi manda una notifica normale.
 * Se non rispondi non succede niente di male: l'agente va avanti da solo.
 */
public class WatchService extends Service {
    static final String CH_WATCH = "watch", CH_ASK = "ask_ring2", CH_NEW = "new_video";
    private volatile boolean running;
    private Thread thread;

    @Override public IBinder onBind(Intent i) { return null; }

    @Override public int onStartCommand(Intent i, int flags, int startId) {
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CH_WATCH, "In ascolto", NotificationManager.IMPORTANCE_MIN));
        nm.deleteNotificationChannel("ask_ring");     // vecchio canale: usava il tipo "chiamata" che passa anche col Non disturbare
        NotificationChannel ask = new NotificationChannel(CH_ASK, "Domande dell'agente (squillo)", NotificationManager.IMPORTANCE_HIGH);
        ask.setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE), new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_NOTIFICATION).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build());
        ask.enableVibration(true);
        ask.setVibrationPattern(new long[]{0, 600, 300, 600, 300, 600});
        ask.setBypassDnd(false);
        ask.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
        nm.createNotificationChannel(ask);
        nm.createNotificationChannel(new NotificationChannel(CH_NEW, "Video nuovi", NotificationManager.IMPORTANCE_DEFAULT));

        Notification n = new Notification.Builder(this, CH_WATCH).setSmallIcon(R.mipmap.ic_launcher)
                .setContentTitle("SwipeReel").setContentText("In ascolto del tuo agente").setOngoing(true)
                .setContentIntent(open()).build();
        startForeground(1, n, android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);

        if (!running) {
            running = true;
            thread = new Thread(this::loop, "watch");
            thread.setDaemon(true);
            thread.start();
        }
        return START_STICKY;
    }

    @Override public void onDestroy() {
        running = false;
        super.onDestroy();
    }

    private PendingIntent open() {
        return PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class).setFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    private void loop() {
        SharedPreferences p = getSharedPreferences("p", 0);
        long lastVideoNote = 0;
        while (running) {
            try {
                String host = p.getString("host", "");
                if (!host.isEmpty()) {
                    if (!host.equals(Api.home) || !p.getString("host2", "").equals(Api.alt))
                        Api.configure(host, p.getString("host2", ""), p.getString("token", ""));
                    // domande (schede trend): squillo
                    boolean ringOn = p.getBoolean("ring", true);
                    JSONArray cards = ringOn ? new JSONArray(Api.get("/api/trendcards?limit=30")) : new JSONArray();
                    Set<String> asked = new HashSet<>(p.getStringSet("asked", new HashSet<>()));
                    for (int k = 0; k < cards.length(); k++) {
                        JSONObject c = cards.optJSONObject(k);
                        String id = String.valueOf(c.optInt("id"));
                        if (!asked.add(id)) continue;
                        p.edit().putStringSet("asked", asked).apply();
                        if (MainActivity.foreground) continue;       // la stai guardando: nessuno squillo
                        String kind = c.optString("kind");
                        String icon = "dance".equals(kind) ? "💃" : "music".equals(kind) ? "🎵" : "🔥";
                        ring(1000 + c.optInt("id"), icon + " Ti piace? " + c.optString("title"), c.optString("description"));
                    }
                    // video nuovi: notifica normale, al massimo una ogni 10 minuti
                    JSONArray feed = new JSONArray(Api.get("/api/feed?limit=8"));
                    Set<String> seen = new HashSet<>(p.getStringSet("notified", new HashSet<>()));
                    int fresh = 0;
                    for (int k = 0; k < feed.length(); k++) {
                        if (seen.add(String.valueOf(feed.optJSONObject(k).optInt("id")))) fresh++;
                    }
                    if (fresh > 0 && ringOn) {
                        p.edit().putStringSet("notified", seen).apply();
                        if (!MainActivity.foreground && System.currentTimeMillis() - lastVideoNote > 10 * 60 * 1000L) {
                            lastVideoNote = System.currentTimeMillis();
                            Notification n = new Notification.Builder(this, CH_NEW).setSmallIcon(R.mipmap.ic_launcher)
                                    .setContentTitle("🎬 Nuovi video da giudicare")
                                    .setContentText(feed.length() + " video ti aspettano").setAutoCancel(true)
                                    .setContentIntent(open()).build();
                            getSystemService(NotificationManager.class).notify(2, n);
                        }
                    }
                    prefetch(feed);
                }
            } catch (Exception e) {
                android.util.Log.w("SwipeReel", "ascolto: " + e);   // server non raggiungibile (fuori dal Wi-Fi o PC spento): riprovo dopo
            }
            try { Thread.sleep(15000); } catch (InterruptedException e) { return; }
        }
    }

    /** Scarica in anticipo i video in attesa, cosi' aprendo l'app sono gia' sul telefono. */
    private void prefetch(JSONArray feed) {
        Set<String> wanted = new HashSet<>();
        for (int k = 0; k < feed.length(); k++) {
            JSONObject o = feed.optJSONObject(k);
            wanted.add(Api.videoName(o.optInt("id"), o.optInt("hq"), "photo".equals(o.optString("kind"))));
        }
        for (int k = 0; k < feed.length() && running; k++) {
            JSONObject o = feed.optJSONObject(k);
            try {
                Api.video(getCacheDir(), o.optInt("id"), o.optInt("hq"), "photo".equals(o.optString("kind")));
            } catch (Exception e) {
                android.util.Log.w("SwipeReel", "download " + o.optInt("id") + ": " + e);
            }
        }
        // via dalla cache i video vecchi che non sono piu' in attesa
        java.io.File[] old = getCacheDir().listFiles();
        if (old != null) for (java.io.File f : old)
            if (f.getName().matches("v\\d+.*\\.(mp4|png)(\\.part)?") && !wanted.contains(f.getName())
                    && System.currentTimeMillis() - f.lastModified() > 86400000L) f.delete();
    }

    /** Niente squillo dalle 21 alle 8 e quando e' attivo Non disturbare: solo notifiche normali. */
    boolean quietHours() {
        int h = java.util.Calendar.getInstance().get(java.util.Calendar.HOUR_OF_DAY);
        if (h >= 21 || h < 8) return true;
        // Non disturbare (o altra modalita' di silenzio) acceso: niente squillo, solo notifica normale
        return getSystemService(NotificationManager.class).getCurrentInterruptionFilter() != NotificationManager.INTERRUPTION_FILTER_ALL;
    }

    /** Suoneria ripetuta (FLAG_INSISTENT) per al massimo un minuto: poi smette da sola.
     *  Di notte (21-8) invece e' una notifica normale, senza squillo. */
    private void ring(int id, String title, String text) {
        if (quietHours()) {
            Notification q = new Notification.Builder(this, CH_NEW).setSmallIcon(R.mipmap.ic_launcher)
                    .setContentTitle(title).setContentText(text).setStyle(new Notification.BigTextStyle().bigText(text))
                    .setAutoCancel(true).setContentIntent(open()).build();
            getSystemService(NotificationManager.class).notify(id, q);
            return;
        }
        Notification n = new Notification.Builder(this, CH_ASK).setSmallIcon(R.mipmap.ic_launcher)
                .setContentTitle(title).setContentText(text).setStyle(new Notification.BigTextStyle().bigText(text))
                .setCategory(Notification.CATEGORY_RECOMMENDATION).setAutoCancel(true).setTimeoutAfter(60000)
                .setContentIntent(open()).build();
        n.flags |= Notification.FLAG_INSISTENT;
        getSystemService(NotificationManager.class).notify(id, n);
    }

    static void startWatch(Context c) {
        c.startForegroundService(new Intent(c, WatchService.class));
    }
}
