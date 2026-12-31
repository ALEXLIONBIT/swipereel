package it.aitiktok.studio;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.view.Gravity;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.MediaController;
import android.widget.ProgressBar;
import android.widget.Toast;
import android.widget.VideoView;

/** Un film di SwipeTube a tutto schermo, in orizzontale. «Indietro» torna all'elenco, in verticale. */
public class TubePlayerActivity extends Activity {
    private VideoView video;
    private int at;                          // dove eri arrivato, se l'app va in secondo piano
    private boolean playing = true;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        String url = getIntent().getStringExtra("url");
        if (url == null) { finish(); return; }
        if (b != null) { at = b.getInt("at"); playing = b.getBoolean("playing", true); }
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        video = new VideoView(this);              // VideoView rispetta da sola le proporzioni: qui basta centrarla
        root.addView(video, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));
        ProgressBar wait = new ProgressBar(this);
        root.addView(wait, new FrameLayout.LayoutParams(-2, -2, Gravity.CENTER));
        setContentView(root);

        getWindow().setDecorFitsSystemWindows(false);
        WindowInsetsController bars = getWindow().getInsetsController();
        if (bars != null) {
            bars.hide(WindowInsets.Type.systemBars());
            bars.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
        }

        MediaController controls = new MediaController(this);      // play/pausa, avanti e indietro, barra di scorrimento
        controls.setAnchorView(root);
        video.setMediaController(controls);
        video.setOnPreparedListener(mp -> {
            wait.setVisibility(ProgressBar.GONE);
            controls.show();
        });
        video.setOnErrorListener((mp, what, extra) -> {
            Toast.makeText(this, "Il film non si riesce a riprodurre: controlla che il PC sia acceso", Toast.LENGTH_LONG).show();
            finish();
            return true;
        });
        video.setVideoPath(url);
    }

    @Override protected void onResume() {
        super.onResume();
        if (video == null) return;
        if (at > 0) video.seekTo(at);
        if (playing) video.start(); else video.pause();
    }

    @Override protected void onPause() {
        if (video != null) {
            int now = video.getCurrentPosition();
            if (now > 0) at = now;
            if (video.getDuration() > 0) playing = video.isPlaying();     // non ancora pronto: resta com'era
            video.pause();
        }
        super.onPause();
    }

    @Override protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        out.putInt("at", at);
        out.putBoolean("playing", playing);
    }
}
