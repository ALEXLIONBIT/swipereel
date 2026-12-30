package it.aitiktok.studio;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.widget.Toast;

import org.json.JSONObject;

/** «Condividi → SwipeReel» da TikTok: manda il link al PC e sparisce subito, si resta su TikTok. */
public class CopyActivity extends Activity {
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        final android.content.Context c = getApplicationContext();
        Intent i = getIntent();
        String text = i == null ? null : i.getStringExtra(Intent.EXTRA_TEXT);
        SharedPreferences p = getSharedPreferences("p", 0);
        if (p.getString("host", "").isEmpty()) {
            Toast.makeText(c, "Prima collega SwipeReel al PC", Toast.LENGTH_LONG).show();
        } else if (text == null || !text.contains("tiktok.com/")) {
            Toast.makeText(c, "Qui non c'è un link di TikTok", Toast.LENGTH_LONG).show();
        } else {
            if (Api.token.isEmpty()) Api.configure(p.getString("host", ""), p.getString("host2", ""), p.getString("token", ""));
            Toast.makeText(c, "Copio questo video…", Toast.LENGTH_SHORT).show();
            Api.async(() -> Api.social("/api/copy", new JSONObject().put("url", text).toString(), null, 120000), (r, e) ->
                    Toast.makeText(c, e == null ? "Copiato ✓ Quando è pronto lo trovi in SwipeReel" : "⚠️ " + e.getMessage(), Toast.LENGTH_LONG).show());
        }
        finish();
    }
}
