package com.tenthousand.game;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageInstaller;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.media.AudioAttributes;
import android.media.MediaPlayer;
import android.media.SoundPool;
import android.os.Build;
import android.os.Bundle;
import android.text.InputFilter;
import android.text.InputType;
import android.util.Log;
import android.view.HapticFeedbackConstants;
import android.view.View;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import android.widget.FrameLayout;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;

/** Starts the Python game and does for it what only Android can. The public methods
 *  below "called by the game" are used from tenthousand/mobile.py. */
public class MainActivity extends Activity {
    private static final String INSTALLED = "com.tenthousand.game.INSTALLED";
    private GameView view;
    private PyObject phone;
    private SoundPool pool;
    private final Map<String, Integer> sounds = new HashMap<>();

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        view = new GameView(this);
        fillScreen();
        setContentView(view);
        loadSounds();
        IntentFilter filter = new IntentFilter(INSTALLED);
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(installing, filter, Context.RECEIVER_NOT_EXPORTED);
        else registerReceiver(installing, filter);
        // Only debug builds can be pointed at another place for updates (tools/try_android.py).
        String testing = BuildConfig.DEBUG ? getIntent().getStringExtra("updates") : null;
        if (testing == null) testing = "";
        try {
            if (!Python.isStarted()) Python.start(new AndroidPlatform(this));
            phone = Python.getInstance().getModule("tenthousand.mobile")
                    .callAttr("start", this, getFilesDir().getPath(), !BuildConfig.DEBUG, testing);
            view.play(phone);
        } catch (RuntimeException e) {
            view.fail(e);
        }
    }

    /** Draw behind the system bars, as Android 15 does by itself. GameView keeps clear of them. */
    @SuppressWarnings("deprecation")
    private void fillScreen() {
        WindowManager.LayoutParams look = getWindow().getAttributes();
        look.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        getWindow().setAttributes(look);
        if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);
        else view.setSystemUiVisibility(View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }

    private void loadSounds() {
        pool = new SoundPool.Builder().setMaxStreams(16).setAudioAttributes(new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_GAME)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()).build();
        pool.setOnLoadCompleteListener((p, id, status) -> {
            synchronized (ready) {
                String path = loading.remove(id);
                if (path != null && status == 0) ready.put(path, id);
            }
        });
        try {
            for (String file : getAssets().list("game"))
                if (file.endsWith(".wav"))
                    sounds.put(file.replace(".wav", ""), pool.load(getAssets().openFd("game/" + file), 1));
        } catch (IOException e) {
            Log.w("TenThousand", "no sound", e);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        view.run(true);
        SensorManager sensors = getSystemService(SensorManager.class);
        Sensor motion = sensors.getDefaultSensor(Sensor.TYPE_ACCELEROMETER);
        if (motion != null) sensors.registerListener(shaking, motion, SensorManager.SENSOR_DELAY_GAME);
    }

    @Override
    protected void onPause() {
        view.run(false);
        getSystemService(SensorManager.class).unregisterListener(shaking);
        if (phone != null) phone.callAttr("pause");
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        unregisterReceiver(installing);
        pool.release();
        for (MediaPlayer player : new HashSet<>(playing)) done(player);
        if (phone != null) phone.callAttr("close");
        super.onDestroy();
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        view.event("back");
    }

    /** Tells the game about every jolt while the phone is being shaken: each time it is pushed
     *  hard one way after it was at rest or pushed the other way. */
    private final SensorEventListener shaking = new SensorEventListener() {
        private static final float HARD = 9, SOFT = 5;
        private final float[] still = new float[3], push = new float[3], before = new float[3];
        private boolean started, calm = true;

        @Override
        public void onSensorChanged(SensorEvent e) {
            float size = 0, turn = 0;
            for (int i = 0; i < 3; i++) {
                still[i] = started ? still[i] * .9f + e.values[i] * .1f : e.values[i];      // mostly gravity
                push[i] = e.values[i] - still[i];
                size += push[i] * push[i];
                turn += push[i] * before[i];
            }
            started = true;
            size = (float) Math.sqrt(size);
            if (size < SOFT) calm = true;
            if (size < HARD || !calm && turn >= 0) return;
            calm = false;
            System.arraycopy(push, 0, before, 0, 3);
            view.event("shake");
        }

        @Override
        public void onAccuracyChanged(Sensor sensor, int accuracy) {
        }
    };

    // ---- called by the game ----------------------------------------------------------
    /** Width of a text at size 100. */
    public double width(String text, String font) {
        return view.width(text, font);
    }

    /** Get a picture for dice ready. False if the file is no good. */
    public boolean skin(String name, String path) {
        return view.skin(name, path);
    }

    public void play(String name, double volume) {
        Integer id = sounds.get(name);
        if (id != null) pool.play(id, (float) volume, (float) volume, 1, 0, 1);
    }

    /** Get the pictures of an emoji ready. False if the file is no good. */
    public boolean emoji(String name, String path) {
        return view.emoji(name, path);
    }

    private final Set<MediaPlayer> playing = new HashSet<>();       // until they are done

    private final Map<Integer, String> loading = new HashMap<>();   // sounds that the server sent, by their number in the pool
    private final Map<String, Integer> ready = new HashMap<>();     // those that can start at once

    /** Get a short sound that the server sent ready. */
    public void ready(String path) {
        synchronized (ready) {
            loading.put(pool.load(path, 1), path);
        }
    }

    /** Play a sound that the server sent, of any length. */
    public void sound(String path, double volume) {
        Integer id;
        synchronized (ready) {
            id = ready.get(path);
        }
        if (id != null && pool.play(id, (float) volume, (float) volume, 1, 0, 1) != 0) {
            if (BuildConfig.DEBUG) Log.d("TenThousand", "sound of " + path + ", at once");
            return;
        }
        MediaPlayer player = new MediaPlayer();
        playing.add(player);
        try {
            player.setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_GAME)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build());
            player.setVolume((float) volume, (float) volume);
            player.setOnPreparedListener(p -> {
                if (BuildConfig.DEBUG) Log.d("TenThousand", "sound of " + p.getDuration() + " ms");
                p.start();
            });
            player.setOnCompletionListener(this::done);
            player.setOnErrorListener((p, what, extra) -> {
                Log.w("TenThousand", "no sound: " + what + " " + extra);
                done(p);
                return true;
            });
            player.setDataSource(path);
            player.prepareAsync();
        } catch (IOException | RuntimeException e) {
            Log.w("TenThousand", "no sound", e);
            done(player);
        }
    }

    private void done(MediaPlayer player) {
        if (playing.remove(player)) player.release();
    }

    public void buzz(boolean strong) {
        view.performHapticFeedback(strong ? HapticFeedbackConstants.LONG_PRESS : HapticFeedbackConstants.VIRTUAL_KEY);
    }

    /** Leave to the home screen, keeping the game as it is. */
    public void leave() {
        moveTaskToBack(true);
    }

    public void ask(String title, String text, int limit, boolean secret) {
        EditText field = new EditText(this);
        field.setText(text);
        field.setSelectAllOnFocus(true);
        field.setSingleLine();
        field.setInputType(secret ? InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD
                : InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS
                | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        field.setImeOptions(EditorInfo.IME_ACTION_DONE);
        field.setFilters(new InputFilter[]{new InputFilter.LengthFilter(limit)});
        FrameLayout box = new FrameLayout(this);
        int pad = (int) (20 * getResources().getDisplayMetrics().density);
        box.setPadding(pad, 0, pad, 0);
        box.addView(field);
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle(title).setView(box)
                .setNegativeButton("Cancel", null)
                .setPositiveButton("OK", (d, w) -> typed(field)).create();
        field.setOnEditorActionListener((v, action, key) -> {
            typed(field);
            dialog.dismiss();
            return true;
        });
        dialog.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_VISIBLE);
        dialog.show();
        field.requestFocus();
    }

    private void typed(EditText field) {
        view.event("text " + field.getText().toString().replace('\n', ' '));
    }

    /** Hand a downloaded, checked update to Android, which asks the player and
     *  accepts it only if it was signed with the same key as this copy. */
    public void install(String path) {
        new Thread(() -> {
            File apk = new File(path);
            try {
                PackageInstaller installer = getPackageManager().getPackageInstaller();
                PackageInstaller.SessionParams params =
                        new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
                params.setAppPackageName(getPackageName());
                try (PackageInstaller.Session session = installer.openSession(installer.createSession(params))) {
                    try (InputStream in = new FileInputStream(apk);
                         OutputStream out = session.openWrite("game", 0, apk.length())) {
                        byte[] part = new byte[65536];
                        for (int n; (n = in.read(part)) > 0; ) out.write(part, 0, n);
                        session.fsync(out);
                    }
                    int flags = PendingIntent.FLAG_UPDATE_CURRENT
                            | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
                    session.commit(PendingIntent.getBroadcast(this, 0,
                            new Intent(INSTALLED).setPackage(getPackageName()), flags).getIntentSender());
                }
            } catch (IOException | RuntimeException e) {
                Log.w("TenThousand", "install", e);
                view.event("failed Android could not install the update. Nothing was changed.");
            } finally {
                apk.delete();
            }
        }).start();
    }

    private final BroadcastReceiver installing = new BroadcastReceiver() {
        @Override
        @SuppressWarnings("deprecation")
        public void onReceive(Context context, Intent intent) {
            int status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
            if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
                Intent ask = intent.getParcelableExtra(Intent.EXTRA_INTENT);
                if (ask != null) startActivity(ask);
            } else if (status != PackageInstaller.STATUS_SUCCESS) {
                Log.w("TenThousand", "install: " + intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE));
                view.event(status == PackageInstaller.STATUS_FAILURE_ABORTED
                        ? "failed The update was not installed. Nothing was changed."
                        : "failed Android could not install the update. Nothing was changed.");
            }
        }
    };
}
