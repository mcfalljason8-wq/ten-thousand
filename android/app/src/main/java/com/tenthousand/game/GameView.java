package com.tenthousand.game;

import android.annotation.SuppressLint;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.BitmapShader;
import android.graphics.BlurMaskFilter;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.os.Build;
import android.util.Log;
import android.util.LruCache;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowInsets;

import com.chaquo.python.PyObject;

import java.io.IOException;
import java.io.InputStream;
import java.util.HashMap;
import java.util.Map;

/** Runs the game's clock and carries out the drawing commands of tenthousand/mobile.py. */
@SuppressLint("ViewConstructor")
public class GameView extends View {
    private final Map<String, Typeface> fonts = new HashMap<>();
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG), edge = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint words = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.SUBPIXEL_TEXT_FLAG | Paint.LINEAR_TEXT_FLAG);
    private final Paint ruler = new Paint(words), art = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final Paint felt = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final Paint glow = new Paint(Paint.ANTI_ALIAS_FLAG), dark = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint light = new Paint(), large = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final RectF box = new RectF();
    private final Dice dice = new Dice();
    private final Cards cards = new Cards(fonts, dice.skins);
    private final Bitmap[] shadows = new Bitmap[6];
    private final StringBuilder events = new StringBuilder();
    private Bitmap wood;
    private final java.util.Map<String, Bitmap> banners = new java.util.HashMap<>();
    private final Paint banner = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private BitmapShader cloth;
    private String feltFor = "";
    private PyObject phone;
    private String failure;
    private boolean running;
    private long last;
    private int top, bottom;
    private float downX, downY;
    private boolean moved;

    public GameView(Context context) {
        super(context);
        edge.setStyle(Paint.Style.STROKE);
        fonts.put("ui", Typeface.create("sans-serif", Typeface.NORMAL));
        fonts.put("bold", Typeface.create("sans-serif-medium", Typeface.NORMAL));
        fonts.put("display", Typeface.createFromAsset(context.getAssets(), "fonts/CrimsonText-Bold.ttf"));
        fonts.put("hand", Typeface.createFromAsset(context.getAssets(), "fonts/Kalam-Regular.ttf"));
        fonts.put("handb", Typeface.createFromAsset(context.getAssets(), "fonts/Kalam-Bold.ttf"));
        ruler.setTextSize(100);
        wood = picture("game/wood.jpg");
        cloth = new BitmapShader(picture("game/felt.png"), Shader.TileMode.REPEAT, Shader.TileMode.REPEAT);
        setOnApplyWindowInsetsListener((v, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets in = insets.getInsets(
                        WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                top = in.top;
                bottom = in.bottom;
            } else {
                top = insets.getSystemWindowInsetTop();
                bottom = insets.getSystemWindowInsetBottom();
            }
            return insets;
        });
    }

    private Bitmap picture(String name) {
        try (InputStream in = getContext().getAssets().open(name)) {
            return BitmapFactory.decodeStream(in);
        } catch (IOException e) {
            throw new IllegalStateException(e);
        }
    }

    void play(PyObject phone) {
        this.phone = phone;
    }

    void run(boolean on) {
        running = on;
        last = 0;
        if (on) postInvalidateOnAnimation();
    }

    /** Queue something for the game's next frame. May come from any thread. */
    void event(String line) {
        if (BuildConfig.DEBUG && !line.startsWith("move")) Log.d("TenThousand", "event " + line);
        synchronized (events) {
            events.append(line).append('\n');
        }
    }

    void fail(Throwable e) {
        Log.e("TenThousand", "the game stopped", e);
        failure = String.valueOf(e.getMessage());
        invalidate();
    }

    boolean skin(String name, String path) {
        Bitmap b = BitmapFactory.decodeFile(path);
        if (b != null) {
            b.setHasMipMap(true);
            dice.skins.put(name, b);
        }
        return b != null;
    }

    // Emojis: where the pictures of each are, and those that were drawn last
    private final Map<String, String> sheets = new HashMap<>();
    private final LruCache<String, Bitmap> moving = new LruCache<>(96_000_000) {
        @Override
        protected int sizeOf(String name, Bitmap b) {
            return b.getAllocationByteCount();
        }
    };

    // Single pictures cut from those, so that a screen full of emojis does not need all the sheets at once
    private final LruCache<String, Bitmap> cut = new LruCache<>(24_000_000) {
        @Override
        protected int sizeOf(String name, Bitmap b) {
            return b.getAllocationByteCount();
        }
    };

    /** The picture in this column and row of a sheet, or null. */
    private Bitmap cut(String name, int column, int row, float columns, float rows) {
        String key = name + " " + column + " " + row;
        Bitmap b = cut.get(key);
        if (b != null) return b;
        Bitmap all = sheet(name);
        if (all == null) return null;
        int w = Math.round(all.getWidth() / columns), h = Math.round(all.getHeight() / rows);
        int x = Math.max(0, Math.min(all.getWidth() - w, column * w)), y = Math.max(0, Math.min(all.getHeight() - h, row * h));
        b = Bitmap.createBitmap(all, x, y, w, h);
        if (b != all) b.setHasMipMap(true);
        cut.put(key, b);
        return b;
    }

    boolean emoji(String name, String path) {
        sheets.put(name, path);
        moving.remove(name);
        return sheet(name) != null;
    }

    private Bitmap sheet(String name) {
        Bitmap b = moving.get(name);
        String path = sheets.get(name);
        if (b == null && path != null) {
            BitmapFactory.Options how = new BitmapFactory.Options();
            how.inJustDecodeBounds = true;
            BitmapFactory.decodeFile(path, how);
            how.inJustDecodeBounds = false;
            how.inSampleSize = 1;                       // a very large one is read in half the size
            while ((long) how.outWidth * how.outHeight / (how.inSampleSize * how.inSampleSize) > 12_000_000) how.inSampleSize *= 2;
            b = BitmapFactory.decodeFile(path, how);
            if (b == null) {
                sheets.remove(name);
                return null;
            }
            b.setHasMipMap(true);
            moving.put(name, b);
        }
        return b;
    }

    double width(String text, String font) {
        ruler.setTypeface(fonts.get(font));
        return ruler.measureText(text);
    }

    @Override
    @SuppressLint("ClickableViewAccessibility")
    public boolean onTouchEvent(MotionEvent e) {
        float x = e.getX(), y = e.getY();
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                downX = x;
                downY = y;
                moved = false;
                event("down " + x + " " + y);
                break;
            case MotionEvent.ACTION_MOVE:
                if (Math.hypot(x - downX, y - downY) > 16 * getResources().getDisplayMetrics().density) moved = true;
                event("move " + x + " " + y);
                break;
            case MotionEvent.ACTION_UP:
                event(moved ? "up" : "tap " + downX + " " + downY);     // a tap counts where it began
                break;
            case MotionEvent.ACTION_CANCEL:
                event("up");
                break;
        }
        return true;
    }

    @Override
    protected void onDraw(Canvas canvas) {
        if (failure == null && phone != null) {
            long now = System.nanoTime();
            double dt = last == 0 ? 0 : (now - last) / 1e9;
            last = now;
            String heard;
            synchronized (events) {
                heard = events.toString();
                events.setLength(0);
            }
            try {
                String todo = phone.callAttr("tick", dt, getWidth(), getHeight(), top, bottom, heard).toString();
                if (BuildConfig.DEBUG) watched(todo, now);
                int from = 0;
                while (from < todo.length()) {
                    int to = todo.indexOf('\n', from);
                    if (to < 0) to = todo.length();
                    if (to > from) draw(canvas, todo.substring(from, to).split("\t", -1));
                    from = to + 1;
                }
            } catch (RuntimeException e) {
                fail(e);
            }
        }
        if (failure != null) {
            canvas.drawColor(0xff22150f);
            words.setTypeface(fonts.get("ui"));
            words.setTextSize(getWidth() / 28f);
            words.setTextAlign(Paint.Align.LEFT);
            words.setColor(0xfff5ecd8);
            float y = top + getWidth() / 8f;
            for (String line : ("Sorry, the game had to stop. Close it and start it again.\n\n" + failure).split("\n"))
                for (int i = 0; i == 0 || i < line.length(); i += 52, y += getWidth() / 20f)
                    canvas.drawText(line.substring(i, Math.min(line.length(), i + 52)), getWidth() / 24f, y, words);
        } else if (running) {
            postInvalidateOnAnimation();
        }
    }

    // For tools/try_android.py: debug builds save what is on screen, and how long frames take.
    private long saved, spent;
    private int frames;

    private void watched(String todo, long began) {
        spent += System.nanoTime() - began;
        frames++;
        if (began - saved < 300_000_000L) return;
        java.io.File file = new java.io.File(getContext().getFilesDir(), "frame.txt");
        if (new java.io.File(getContext().getFilesDir(), "watch").exists()) {
            String speed = String.format(java.util.Locale.ROOT, "fps %.0f, game %.1f ms\n",
                    frames * 1e9 / (began - saved), spent / 1e6 / frames);
            try (java.io.FileOutputStream out = new java.io.FileOutputStream(file)) {
                out.write((speed + todo).getBytes(java.nio.charset.StandardCharsets.UTF_8));
            } catch (IOException e) {
                Log.w("TenThousand", e);
            }
        }
        saved = began;
        spent = frames = 0;
    }

    // ---- the commands ------------------------------------------------------------------
    private static float num(String s) {
        return Float.parseFloat(s);
    }

    private static int ink(String s) {
        return (int) Long.parseLong(s, 16);
    }

    private void area(String[] a) {
        float x = num(a[1]), y = num(a[2]);
        box.set(x, y, x + num(a[3]), y + num(a[4]));
    }

    private void draw(Canvas c, String[] a) {
        switch (a[0]) {
            case "W": {
                float k = Math.max(getWidth() / (float) wood.getWidth(), getHeight() / (float) wood.getHeight());
                box.set(0, 0, wood.getWidth() * k, wood.getHeight() * k);
                c.drawBitmap(wood, null, box, art);
                break;
            }
            case "V":
                c.drawColor(ink(a[1]));
                break;
            case "B": {
                area(a);
                float r = Math.min(num(a[5]), Math.min(box.width(), box.height()) / 2);
                fill.setColor(ink(a[6]));
                c.drawRoundRect(box, r, r, fill);
                if (!a[7].equals("0")) {
                    float w = num(a[8]);
                    edge.setColor(ink(a[7]));
                    edge.setStrokeWidth(w);
                    box.inset(w / 2, w / 2);
                    c.drawRoundRect(box, Math.max(0, r - w / 2), Math.max(0, r - w / 2), edge);
                }
                break;
            }
            case "L":
                edge.setColor(ink(a[5]));
                edge.setStrokeWidth(num(a[6]));
                c.drawLine(num(a[1]), num(a[2]), num(a[3]), num(a[4]), edge);
                break;
            case "T": {
                words.setTypeface(fonts.get(a[3]));
                words.setTextSize(num(a[4]));
                words.setColor(ink(a[5]));
                words.setTextAlign(a[6].equals("0") ? Paint.Align.LEFT
                        : a[6].equals("1") ? Paint.Align.CENTER : Paint.Align.RIGHT);
                c.drawText(a[7], num(a[1]), num(a[2]) - (words.ascent() + words.descent()) / 2, words);
                break;
            }
            case "F":
                tray(c, a);
                break;
            case "P": {
                area(a);
                float k = num(a[5]);
                softShadow(c, k);
                fill.setColor(0xfff0e6cd);
                c.drawRoundRect(box, 6 * k, 6 * k, fill);
                fill.setColor(0xff963028);
                c.drawRoundRect(box.left, box.top, box.right, box.top + 16 * k, 4 * k, 4 * k, fill);
                break;
            }
            case "D":
                dice.draw(c, a);
                break;
            case "C":
                cards.draw(c, a);
                break;
            case "N": {                 // the picture of a game: area, radius, which, its name, the server's picture if there is one
                Bitmap b = a[8].isEmpty() ? null : dice.skins.get(a[8]);
                if (b == null) b = banners.get(a[6]);
                if (b == null) {
                    banners.put(a[6], b = picture("game/banner-" + a[6] + ".jpg"));
                    b.setHasMipMap(true);               // stays smooth when it is drawn smaller
                }
                area(a);
                float r = num(a[5]);
                android.graphics.Matrix fit = new android.graphics.Matrix();
                fit.setScale(box.width() / b.getWidth(), box.height() / b.getHeight());
                fit.postTranslate(box.left, box.top);
                android.graphics.BitmapShader print = new android.graphics.BitmapShader(b, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
                print.setLocalMatrix(fit);
                banner.setShader(print);
                c.drawRoundRect(box, r, r, banner);
                break;
            }
            case "M":
                domino(c, a);
                break;
            case "Y": {                 // any shape: color, corners
                android.graphics.Path p = new android.graphics.Path();
                p.moveTo(num(a[2]), num(a[3]));
                for (int k = 4; k < a.length; k += 2) p.lineTo(num(a[k]), num(a[k + 1]));
                p.close();
                fill.setColor(ink(a[1]));
                c.drawPath(p, fill);
                break;
            }
            case "G": {                 // light around a point: x, y, radius, color
                float x = num(a[1]), y = num(a[2]), r = num(a[3]);
                int color = ink(a[4]), clear = color & 0xffffff;
                light.setShader(new RadialGradient(x, y, r, new int[]{color, (color >>> 24) / 4 << 24 | clear, clear},
                        new float[]{0, .5f, 1}, Shader.TileMode.CLAMP));
                c.drawCircle(x, y, r, light);
                break;
            }
            case "I": {                 // a large picture: middle x, y, width, scale, turn, alpha, dice or cards, name
                Bitmap b = a[7].equals("cards") ? cards.poster(a[8]) : dice.skins.get(a[8]);
                if (b == null) break;
                float shape = b.getWidth() / (float) b.getHeight(), w = num(a[3]) * num(a[4]);
                if (!a[7].equals("cards")) w *= Math.min(1.12f, Math.max(.8f, (float) Math.sqrt(shape)));
                box.set(-w / 2, -w / shape / 2, w / 2, w / shape / 2);
                c.save();
                c.translate(num(a[1]), num(a[2]));
                c.rotate(-num(a[5]));
                large.setAlpha(Math.max(0, Math.min(255, Integer.parseInt(a[6]))));
                c.drawBitmap(b, null, box, large);
                c.restore();
                break;
            }
            case "E": {                 // a picture of an emoji: middle x, y, width, its column and row, how many of those there are, name
                Bitmap b = cut(a[8], Integer.parseInt(a[4]), Integer.parseInt(a[5]), num(a[6]), num(a[7]));
                if (b == null) break;
                float half = num(a[3]) / 2;
                box.set(num(a[1]) - half, num(a[2]) - half, num(a[1]) + half, num(a[2]) + half);
                large.setAlpha(255);
                c.drawBitmap(b, null, box, large);
                break;
            }
            case "S": {
                float x = num(a[1]), y = num(a[2]), side = num(a[3]);
                Bitmap b = shadow(Math.max(0, Math.min(5, (int) num(a[4]))));
                float half = side * b.getWidth() / 200f;            // drawn for a side of 100
                box.set(x - half, y - half, x + half, y + half);
                c.drawBitmap(b, null, box, art);
                break;
            }
            default:
                throw new IllegalArgumentException("unknown command " + a[0]);
        }
    }

    /** M, middle x, y, width, turn against the clock, share of the width that shows while it turns over, its two
     *  numbers or -1 for the back, colors of the body, edge, pin, pips and the line between the halves, alpha, shadow,
     *  picture on the back.
     *  Like Bones in tenthousand/domino_table.py. */
    private void domino(Canvas c, String[] a) {
        float w = num(a[3]), share = num(a[5]), h = w / 2, r = w / 6, rim = Math.max(1, w / 22);
        int alpha = Math.max(0, Math.min(255, Integer.parseInt(a[13])));
        c.save();
        c.translate(num(a[1]), num(a[2]));
        if (a[14].equals("1")) {
            c.save();
            c.translate(w * .07f, w * .07f);
            c.rotate(-num(a[4]));
            fill.setColor(0x6e041212);
            fill.setAlpha(110 * alpha / 255);
            c.drawRoundRect(-h * share, -w, h * share, w, r, r, fill);
            c.restore();
        }
        c.rotate(-num(a[4]));
        c.scale(share, 1);
        Bitmap back = a[15].isEmpty() ? null : dice.skins.get(a[15]);
        if (back != null) {
            float x = h - rim, y = w - rim;
            if (back != tileBackOf) {
                tileBackOf = back;
                tileBack = new BitmapShader(back, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
            }
            Matrix fit = new Matrix();
            fit.setScale(2 * x / back.getWidth(), 2 * y / back.getHeight());
            fit.postTranslate(-x, -y);
            tileBack.setLocalMatrix(fit);
            plate(c, h, w, r, 0xff1e1614, alpha);
            banner.setShader(tileBack);
            banner.setAlpha(alpha);
            c.drawRoundRect(-x, -y, x, y, r - rim / 2, r - rim / 2, banner);
            banner.setAlpha(255);
            c.restore();
            return;
        }
        plate(c, h, w, r, ink(a[9]), alpha);
        plate(c, h - rim, w - rim, r - rim / 2, ink(a[8]), alpha);
        if (a[6].equals("-1")) {
            float in = w / 7;
            plate(c, h - in, w - in, r / 2, ink(a[10]), alpha);
            plate(c, h - in - Math.max(1, w / 34), w - in - Math.max(1, w / 34), r / 2, ink(a[8]), alpha);
            android.graphics.Path p = new android.graphics.Path();
            p.moveTo(0, -.4f * w);
            p.lineTo(.2f * w, 0);
            p.lineTo(0, .4f * w);
            p.lineTo(-.2f * w, 0);
            p.close();
            fill.setColor(ink(a[10]));
            fill.setAlpha(alpha);
            c.drawPath(p, fill);
        } else {
            fill.setColor(ink(a[12]));
            fill.setAlpha(alpha);
            float line = Math.max(1, w / 28) / 2;
            c.drawRect(-.36f * w, -line, .36f * w, line, fill);
            fill.setColor(ink(a[10]));
            fill.setAlpha(alpha);
            c.drawCircle(0, 0, w / 13, fill);
            fill.setColor(ink(a[11]));
            fill.setAlpha(alpha);
            for (int half = 0; half < 2; half++)
                for (int spot : SPOTS[Integer.parseInt(a[6 + half])])        // column and row, 0 to 2
                    c.drawCircle((spot / 3 - 1) * .25f * w, (half - .5f + (spot % 3 - 1) * .25f) * w, w * .095f, fill);
        }
        c.restore();
    }

    private Bitmap tileBackOf;          // the picture on the back of the dominoes, and how it is painted
    private BitmapShader tileBack;
    private static final int[][] SPOTS = {{}, {4}, {0, 8}, {0, 4, 8}, {0, 2, 6, 8}, {0, 2, 4, 6, 8}, {0, 1, 2, 6, 7, 8}};

    private void plate(Canvas c, float halfWidth, float halfHeight, float r, int color, int alpha) {
        fill.setColor(color);
        fill.setAlpha(alpha);
        c.drawRoundRect(-halfWidth, -halfHeight, halfWidth, halfHeight, r, r, fill);
    }

    private void softShadow(Canvas c, float k) {
        dark.setShader(null);
        for (int i = 6; i > 0; i--) {
            dark.setColor(0x18080402);
            float d = 4 * i * k;
            c.drawRoundRect(box.left - d, box.top - d + 10 * k, box.right + d, box.bottom + d + 10 * k,
                    d + 10 * k, d + 10 * k, dark);
        }
    }

    private void tray(Canvas c, String[] a) {
        area(a);
        float k = num(a[5]);
        softShadow(c, k);
        fill.setColor(0xff8c5e40);
        c.drawRoundRect(box, 24 * k, 24 * k, fill);
        box.inset(3 * k, 3 * k);
        fill.setColor(0xff68412c);
        c.drawRoundRect(box, 22 * k, 22 * k, fill);
        box.inset(9 * k, 9 * k);
        fill.setColor(0xff2e1b13);
        c.drawRoundRect(box, 15 * k, 15 * k, fill);
        box.inset(3 * k, 3 * k);
        String size = box.toShortString();
        if (!size.equals(feltFor)) {
            feltFor = size;
            Matrix m = new Matrix();
            m.setScale(k, k);
            cloth.setLocalMatrix(m);
            felt.setShader(cloth);
            Matrix oval = new Matrix();
            oval.setScale(1, box.height() / box.width(), 0, box.centerY());
            RadialGradient light = new RadialGradient(box.centerX(), box.centerY(), box.width() * .78f,
                    new int[]{0x00000000, 0x22000000, 0x88000000}, new float[]{0, .5f, 1}, Shader.TileMode.CLAMP);
            light.setLocalMatrix(oval);
            glow.setShader(light);
            dark.setShader(null);
        }
        c.drawRoundRect(box, 12 * k, 12 * k, felt);
        c.drawRoundRect(box, 12 * k, 12 * k, glow);
        fill.setShader(new LinearGradient(0, box.top, 0, box.top + 26 * k, 0x66000000, 0, Shader.TileMode.CLAMP));
        fill.setColor(0xff000000);
        c.drawRect(box.left + 6 * k, box.top, box.right - 6 * k, box.top + 26 * k, fill);
        fill.setShader(null);
    }

    private Bitmap shadow(int soft) {
        if (shadows[soft] == null) {
            float blur = 10 + 5 * soft;
            int size = (int) (100 + blur * 6);
            Bitmap b = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
            Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
            p.setColor((215 - 28 * soft) << 24 | 0x020a0c);
            p.setMaskFilter(new BlurMaskFilter(blur * 1.6f, BlurMaskFilter.Blur.NORMAL));
            new Canvas(b).drawRoundRect(blur * 3, blur * 3, blur * 3 + 100, blur * 3 + 92, 25, 25, p);
            shadows[soft] = b;
        }
        return shadows[soft];
    }
}
