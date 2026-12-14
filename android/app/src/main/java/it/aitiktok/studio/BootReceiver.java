package it.aitiktok.studio;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Dopo il riavvio del telefono riparte l'ascolto, se l'app era già collegata al PC. */
public class BootReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context c, Intent i) {
        if (Intent.ACTION_BOOT_COMPLETED.equals(i.getAction()) && !c.getSharedPreferences("p", 0).getString("host", "").isEmpty()) {
            try { WatchService.startWatch(c); } catch (Exception ignored) { }
        }
    }
}
