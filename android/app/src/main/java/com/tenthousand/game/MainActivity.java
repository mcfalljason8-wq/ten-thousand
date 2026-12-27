package com.tenthousand.game;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageInstaller;
import android.media.AudioAttributes;
import android.media.SoundPool;
import android.net.wifi.WifiManager;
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

import java.io.IOException;
import java.io.OutputStream;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.net.SocketException;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;

/** Starts the Python game and does for it what only Android can. The public methods
 *  below "called by the game" are used from tenthousand/mobile.py. */
public class MainActivity extends Activity {
    private static final String INSTALLED = "com.tenthousand.game.INSTALLED";
    private GameView view;
    private PyObject phone;
    private SoundPool pool;
    private final Map<String, Integer> sounds = new HashMap<>();
    private WifiManager.MulticastLock hearing;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        view = new GameView(this);
        fillScreen();
        setContentView(view);
        loadSounds();
        WifiManager wifi = getApplicationContext().getSystemService(WifiManager.class);
        hearing = wifi.createMulticastLock("find games");
        hearing.setReferenceCounted(false);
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
        hearing.acquire();
        view.run(true);
    }

    @Override
    protected void onPause() {
        view.run(false);
        hearing.release();
        if (phone != null) phone.callAttr("pause");
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        unregisterReceiver(installing);
        pool.release();
        if (phone != null) phone.get("scene").callAttr("close");
        super.onDestroy();
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        view.event("back");
    }

    // ---- called by the game ----------------------------------------------------------
    /** Width of a text at size 100. */
    public double width(String text, String font) {
        return view.width(text, font);
    }

    public void play(String name, double volume) {
        Integer id = sounds.get(name);
        if (id != null) pool.play(id, (float) volume, (float) volume, 1, 0, 1);
    }

    public void buzz(boolean strong) {
        view.performHapticFeedback(strong ? HapticFeedbackConstants.LONG_PRESS : HapticFeedbackConstants.VIRTUAL_KEY);
    }

    /** "address broadcast-address" for each local network, Wi-Fi first. Mobile data has no broadcast. */
    public String nearby() {
        StringBuilder out = new StringBuilder();
        try {
            for (NetworkInterface card : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!card.isUp() || card.isLoopback()) continue;
                for (InterfaceAddress a : card.getInterfaceAddresses()) {
                    if (a.getBroadcast() == null) continue;
                    String line = a.getAddress().getHostAddress() + " " + a.getBroadcast().getHostAddress() + "\n";
                    if (card.getName().startsWith("wlan")) out.insert(0, line);
                    else out.append(line);
                }
            }
        } catch (SocketException e) {
            Log.w("TenThousand", e);
        }
        return out.toString();
    }

    /** Leave to the home screen, keeping the game as it is. */
    public void leave() {
        moveTaskToBack(true);
    }

    public void ask(String title, String text, int limit) {
        EditText field = new EditText(this);
        field.setText(text);
        field.setSelectAllOnFocus(true);
        field.setSingleLine();
        field.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS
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
    public void install(byte[] apk) {
        new Thread(() -> {
            try {
                PackageInstaller installer = getPackageManager().getPackageInstaller();
                PackageInstaller.SessionParams params =
                        new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
                params.setAppPackageName(getPackageName());
                try (PackageInstaller.Session session = installer.openSession(installer.createSession(params))) {
                    try (OutputStream out = session.openWrite("game", 0, apk.length)) {
                        out.write(apk);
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
