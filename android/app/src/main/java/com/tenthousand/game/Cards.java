package com.tenthousand.game;

import android.graphics.Bitmap;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.util.LruCache;

import java.util.HashMap;
import java.util.Map;

/** Playing cards, painted like those of the Windows version (Art in tenthousand/rummy_table.py). */
final class Cards {
    private static final int RED = 0xffbe2226, BLACK = 0xff1e2028, SPADES = 0, HEARTS = 1, CLUBS = 2, DIAMONDS = 3;
    private static final float TALL = 1.4f;
    private static final String[] RANKS = {"", "A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"};
    // Where the pips go: column 0 to 2, row 0 to 6
    private static final float[][] PIPS = {{}, {}, {1, 0, 1, 6}, {1, 0, 1, 3, 1, 6}, {0, 0, 2, 0, 0, 6, 2, 6},
            {0, 0, 2, 0, 1, 3, 0, 6, 2, 6}, {0, 0, 2, 0, 0, 3, 2, 3, 0, 6, 2, 6},
            {0, 0, 2, 0, 1, 1.5f, 0, 3, 2, 3, 0, 6, 2, 6}, {0, 0, 2, 0, 1, 1.5f, 0, 3, 2, 3, 1, 4.5f, 0, 6, 2, 6},
            {0, 0, 2, 0, 0, 2, 2, 2, 1, 3, 0, 4, 2, 4, 0, 6, 2, 6},
            {0, 0, 2, 0, 1, 1, 0, 2, 2, 2, 0, 4, 2, 4, 1, 5, 0, 6, 2, 6}};
    private final Map<String, Typeface> fonts;
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG), art = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final Paint words = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF box = new RectF();
    private final Rect bounds = new Rect();
    private final LruCache<Integer, Bitmap> kept = new LruCache<>(170);

    private final Map<String, Bitmap> pictures;
    private final LruCache<String, Bitmap> backs = new LruCache<>(16);

    private final Map<String, Bitmap> posters = new HashMap<>();

    /** The back of a card in full size, for the show around a game. */
    Bitmap poster(String name) {
        Bitmap picture = name.isEmpty() ? null : pictures.get(name);
        String key = name + " " + System.identityHashCode(picture);
        Bitmap b = posters.get(key);
        if (b == null) {
            if (posters.size() > 7) posters.clear();
            posters.put(key, b = picture == null ? paint(-1, 600) : back(picture, 600));
            b.setHasMipMap(true);                       // stays smooth when it is drawn smaller
        }
        return b;
    }

    Cards(Map<String, Typeface> fonts, Map<String, Bitmap> pictures) {
        this.fonts = fonts;
        this.pictures = pictures;
    }

    /** C, middle x, top y, full width, share of the width that shows while it turns over, card or -1 for the back, dim,
     *  picture on the back */
    void draw(Canvas c, String[] a) {
        float x = Float.parseFloat(a[1]), y = Float.parseFloat(a[2]), w = Float.parseFloat(a[3]);
        float half = w * Float.parseFloat(a[4]) / 2;
        int card = Integer.parseInt(a[5]);
        int size = w <= 60 ? 60 : w <= 120 ? 120 : w <= 200 ? 200 : 320;
        Bitmap picture = a[7].isEmpty() ? null : pictures.get(a[7]), b;
        if (picture == null) {
            int key = size * 100 + card + 1;
            b = kept.get(key);
            if (b == null) kept.put(key, b = paint(card, size));
        } else {
            String key = a[7] + " " + size + " " + System.identityHashCode(picture);
            b = backs.get(key);
            if (b == null) backs.put(key, b = back(picture, size));
        }
        box.set(x - half, y, x + half, y + w * TALL);
        art.setAlpha(a[6].equals("1") ? 110 : 255);
        c.drawBitmap(b, null, box, art);
    }

    /** A back with a picture that fills it. */
    private Bitmap back(Bitmap picture, int w) {
        float t = w * TALL, edge = Math.max(1, w * .014f);
        int wide = Math.round(w - 2 * edge), high = Math.round(t - 2 * edge);
        while (picture.getWidth() >= 2 * wide)      // by halves, so that small ones stay smooth
            picture = Bitmap.createScaledBitmap(picture, picture.getWidth() / 2, picture.getHeight() / 2, true);
        picture = Bitmap.createScaledBitmap(picture, wide, high, true);
        Bitmap b = Bitmap.createBitmap(w, Math.round(t), Bitmap.Config.ARGB_8888);
        Canvas c = new Canvas(b);
        plate(c, 0, 0, w, t, w * .09f, 0xff787064);
        plate(c, edge, edge, w - edge, t - edge, w * .08f, 0xfffcfaf4);
        Paint print = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
        print.setShader(new BitmapShader(picture, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP));
        c.translate(edge, edge);
        c.drawRoundRect(0, 0, wide, high, w * .08f, w * .08f, print);
        return b;
    }

    private Bitmap paint(int card, int w) {
        float t = w * TALL, edge = Math.max(1, w * .014f);
        Bitmap b = Bitmap.createBitmap(w, Math.round(t), Bitmap.Config.ARGB_8888);
        Canvas c = new Canvas(b);
        plate(c, 0, 0, w, t, w * .09f, 0xff787064);
        plate(c, edge, edge, w - edge, t - edge, w * .08f, 0xfffcfaf4);
        if (card < 0) {
            float in = w * .065f, step = w * .13f;
            plate(c, in, in, w - in, t - in, w * .05f, 0xffdeae58);
            float rim = Math.max(1, w * .018f);
            plate(c, in + rim, in + rim, w - in - rim, t - in - rim, w * .035f, 0xff8e282c);
            c.save();
            c.clipRect(in + rim, in + rim, w - in - rim, t - in - rim);
            fill.setColor(0x6edeae58);
            fill.setStrokeWidth(Math.max(1, w * .012f));
            for (float at = -t; at < w + t; at += step) {
                c.drawLine(at, 0, at + t, t, fill);
                c.drawLine(at, t, at + t, 0, fill);
            }
            c.restore();
            return b;
        }
        if (card >= 52) {
            joker(c, card == 53, w, t);
            return b;
        }
        int suit = card / 13, rank = card % 13 + 1, ink = suit == HEARTS || suit == DIAMONDS ? RED : BLACK;
        for (int k = 0; k < 2; k++) {
            write(c, RANKS[rank], "bold", w * .27f, w * .145f, w * .17f, ink, w * .22f);
            pip(c, suit, w * .145f, w * .39f, w * .185f, ink);
            c.rotate(180, w / 2f, t / 2);
        }
        if (rank == 1) {
            pip(c, suit, w / 2f, t / 2, w * .5f, ink);
        } else if (rank > 10) {
            float x = w * .27f, y = t * .13f, rim = Math.max(1, w * .014f);
            plate(c, x, y, w - x, t - y, w * .04f, 0xffc8a054);
            plate(c, x + rim, y + rim, w - x - rim, t - y - rim, w * .03f, 0xfff6ecce);
            write(c, RANKS[rank], "display", w * .5f, w / 2f, t * .4f, ink, w * .36f);
            pip(c, suit, w / 2f, t * .68f, w * .24f, ink);
        } else {
            for (int k = 0; k < PIPS[rank].length; k += 2)
                pip(c, suit, w * (.33f + .17f * PIPS[rank][k]), t * (.17f + .11f * PIPS[rank][k + 1]), w * .17f, ink);
        }
        return b;
    }

    /** The two highest spades of a deck with jokers: a fool's cap, in colors for the big one. */
    private void joker(Canvas c, boolean big, float w, float t) {
        int ink = big ? RED : BLACK, rim = big ? 0xffdea63a : 0xff9698a0;
        int[] horns = big ? new int[]{0xffc6282c, 0xff3060b0, 0xffdea63a} : new int[]{0xff464852, 0xff464852, 0xff82848e};
        for (int k = 0; k < 2; k++) {
            for (int i = 0; i < 5; i++) write(c, "JOKER".substring(i, i + 1), "bold", w * .14f, w * .13f, w * (.14f + .135f * i), ink, w);
            pip(c, SPADES, w * .13f, w * .86f, w * .15f, BLACK);
            c.rotate(180, w / 2, t / 2);
        }
        float x = w / 2, y = t * .47f;
        for (int side = -1; side < 2; side += 2)
            cap(c, x, y, w, horns[(side + 1) / 2], rim, .3f * side, -.01f, .19f * side, .17f, .2f * side, .05f, .3f * side, -.01f,
                    .21f * side, -.12f, .08f * side, -.05f, 0, .17f);
        cap(c, x, y, w, horns[2], rim, 0, -.25f, -.1f, .17f, -.08f, -.04f, 0, -.25f, .08f, -.04f, .1f, .17f);
        plate(c, x - .19f * w, y + .15f * w, x + .19f * w, y + .225f * w, w * .03f, ink);
        write(c, big ? "BIG" : "LITTLE", "bold", w * .13f, x, y + .33f * w, ink, w * .5f);
    }

    /** One horn of the cap, with a bell at its tip. */
    private void cap(Canvas c, float x, float y, float w, int color, int bell, float tipX, float tipY, float... at) {
        Path p = new Path();
        shape(p, x, y, w, at);
        fill.setColor(color);
        c.drawPath(p, fill);
        fill.setColor(bell);
        c.drawCircle(x + tipX * w, y + tipY * w, w * .042f, fill);
    }

    private void plate(Canvas c, float x1, float y1, float x2, float y2, float r, int color) {
        fill.setColor(color);
        c.drawRoundRect(x1, y1, x2, y2, r, r, fill);
    }

    /** Text with its ink centred at x, y, narrowed if it is wider than most. */
    private void write(Canvas c, String text, String font, float size, float x, float y, int color, float most) {
        words.setTypeface(fonts.get(font));
        words.setTextSize(size);
        words.setTextScaleX(1);
        words.getTextBounds(text, 0, text.length(), bounds);
        if (bounds.width() > most) {
            words.setTextScaleX(most / bounds.width());
            words.getTextBounds(text, 0, text.length(), bounds);
        }
        words.setColor(color);
        c.drawText(text, x - bounds.exactCenterX(), y - bounds.exactCenterY(), words);
    }

    private void pip(Canvas c, int suit, float x, float y, float s, int color) {
        fill.setColor(color);
        Path p = new Path();
        if (suit == DIAMONDS) {
            shape(p, x, y, s, 0, -.52f, .4f, 0, 0, .52f, -.4f, 0);
        } else if (suit == HEARTS) {
            c.drawCircle(x - .225f * s, y - .2f * s, .255f * s, fill);
            c.drawCircle(x + .225f * s, y - .2f * s, .255f * s, fill);
            shape(p, x, y, s, -.45f, -.07f, 0, .5f, .45f, -.07f, 0, -.25f);
        } else {
            if (suit == SPADES) {
                c.drawCircle(x - .225f * s, y + .1f * s, .24f * s, fill);
                c.drawCircle(x + .225f * s, y + .1f * s, .24f * s, fill);
                shape(p, x, y, s, -.43f, -.02f, 0, -.52f, .43f, -.02f, 0, .2f);
            } else if (suit == CLUBS) {
                c.drawCircle(x, y - .25f * s, .235f * s, fill);
                c.drawCircle(x - .25f * s, y + .1f * s, .235f * s, fill);
                c.drawCircle(x + .25f * s, y + .1f * s, .235f * s, fill);
                c.drawCircle(x, y, .15f * s, fill);
            }
            shape(p, x, y, s, -.05f, 0, .05f, 0, .17f, .5f, -.17f, .5f);
        }
        c.drawPath(p, fill);
    }

    private static void shape(Path p, float x, float y, float s, float... at) {
        p.moveTo(x + at[0] * s, y + at[1] * s);
        for (int k = 2; k < at.length; k += 2) p.lineTo(x + at[k] * s, y + at[k + 1] * s);
        p.close();
    }
}
