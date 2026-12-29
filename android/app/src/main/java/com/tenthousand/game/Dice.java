package com.tenthousand.game;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.ColorMatrix;
import android.graphics.ColorMatrixColorFilter;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;

import java.util.Arrays;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/** Rounded, shaded dice: the same shape and light as tenthousand/dice3d.py. */
class Dice {
    private static final float ROUND = .30f, TILT = .42f, D = .46f;
    // Face 1..6 -> normal, u, v in the die's own frame.
    private static final float[][][] FACES = {
            {{0, 0, 1}, {1, 0, 0}, {0, 1, 0}}, {{0, -1, 0}, {1, 0, 0}, {0, 0, 1}},
            {{1, 0, 0}, {0, 1, 0}, {0, 0, 1}}, {{-1, 0, 0}, {0, 0, 1}, {0, 1, 0}},
            {{0, 1, 0}, {0, 0, 1}, {1, 0, 0}}, {{0, 0, -1}, {0, 1, 0}, {1, 0, 0}}};
    private static final float[][][] PIPS = {
            {{0, 0}}, {{-D, -D}, {D, D}}, {{-D, -D}, {0, 0}, {D, D}},
            {{-D, -D}, {-D, D}, {D, -D}, {D, D}}, {{-D, -D}, {-D, D}, {D, -D}, {D, D}, {0, 0}},
            {{-D, -D}, {-D, 0}, {-D, D}, {D, -D}, {D, 0}, {D, D}}};
    private static final int QUADS = 150;

    private final float[] corners = new float[QUADS * 4 * 3], normals = new float[QUADS * 3];
    private final float[] flat = new float[QUADS * 4 * 2], tri = new float[QUADS * 6 * 2];
    private final int[] colors = new int[QUADS * 6];
    private final float[] light = unit(-.45f, .35f, .82f);
    private final long[] order = new long[QUADS * 4];
    private final int[] hull = new int[QUADS * 8];
    private final Path path = new Path();
    private final Paint solid = new Paint(), smooth = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final float SKIN = .84f;             // how much of a face a picture covers
    private final Paint print = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final ColorMatrix tone = new ColorMatrix();
    private final Matrix onto = new Matrix();
    final Map<String, Bitmap> skins = new ConcurrentHashMap<>();

    Dice() {
        float in = 1 - ROUND;
        float[] steps = {-1, -1 + ROUND * .42f, -in, in, 1 - ROUND * .42f, 1};
        int q = 0;
        for (float[][] f : FACES) {
            float[][] at = new float[36][], away = new float[36][];
            for (int i = 0; i < 36; i++) {
                float a = steps[i / 6], b = steps[i % 6];
                float[] core = new float[3], d = new float[3];
                for (int k = 0; k < 3; k++) {
                    float p = f[0][k] + a * f[1][k] + b * f[2][k];
                    core[k] = Math.max(-in, Math.min(in, p));
                    d[k] = p - core[k];
                }
                d = unit(d[0], d[1], d[2]);
                away[i] = d;
                at[i] = new float[]{core[0] + ROUND * d[0], core[1] + ROUND * d[1], core[2] + ROUND * d[2]};
            }
            for (int i = 0; i < 5; i++)
                for (int j = 0; j < 5; j++, q++) {
                    int[] ids = {i * 6 + j, i * 6 + j + 1, i * 6 + j + 7, i * 6 + j + 6};
                    float[] m = new float[3];
                    for (int n = 0; n < 4; n++)
                        for (int k = 0; k < 3; k++) {
                            corners[(q * 4 + n) * 3 + k] = at[ids[n]][k];
                            m[k] += away[ids[n]][k];
                        }
                    System.arraycopy(unit(m[0], m[1], m[2]), 0, normals, q * 3, 3);
                }
        }
    }

    private static float[] unit(float x, float y, float z) {
        float n = (float) Math.sqrt(x * x + y * y + z * z);
        return new float[]{x / n, y / n, z / n};
    }

    private static int shade(int color, double lit, double add) {
        int r = (int) Math.min(255, (color >> 16 & 255) * lit + add);
        int g = (int) Math.min(255, (color >> 8 & 255) * lit + add);
        int b = (int) Math.min(255, (color & 255) * lit + add);
        return 0xff000000 | r << 16 | g << 8 | b;
    }

    /** a: D x y side, nine numbers of the orientation, body, pips, dim, picture */
    void draw(Canvas canvas, String[] a) {
        float x0 = Float.parseFloat(a[1]), y0 = Float.parseFloat(a[2]), h = Float.parseFloat(a[3]) / 2;
        float[] r = new float[9];
        for (int i = 0; i < 9; i++) r[i] = Float.parseFloat(a[4 + i]);
        int body = (int) Long.parseLong(a[13], 16), pips = (int) Long.parseLong(a[14], 16);
        double dim = a[15].equals("1") ? .6 : 1;
        Bitmap skin = a[16].isEmpty() ? null : skins.get(a[16]);
        // On a picture the pips get a wider rim that stands out from them.
        int rim = skin == null ? body : .3 * (pips >> 16 & 255) + .59 * (pips >> 8 & 255) + .11 * (pips & 255) > 120
                ? 0xff261e22 : 0xfff4ecd9;
        float wide = skin == null ? 1.12f : 1.3f;
        float ct = (float) Math.cos(TILT), st = (float) Math.sin(TILT);
        // Screen x, screen y and depth for a point in the die's own frame.
        float[] sx = new float[3], sy = new float[3], sz = new float[3], l = new float[3], s = new float[3];
        float[] half = unit(light[0], light[1] - st, light[2] + ct);
        for (int i = 0; i < 3; i++) {
            sx[i] = h * r[i];
            sy[i] = -h * (r[3 + i] * ct + r[6 + i] * st);
            sz[i] = r[6 + i] * ct - r[3 + i] * st;
            l[i] = light[0] * r[i] + light[1] * r[3 + i] + light[2] * r[6 + i];
            s[i] = half[0] * r[i] + half[1] * r[3 + i] + half[2] * r[6 + i];
        }
        int t = 0, seen = 0;
        for (int q = 0; q < QUADS; q++) {
            float nx = normals[q * 3], ny = normals[q * 3 + 1], nz = normals[q * 3 + 2];
            if (sz[0] * nx + sz[1] * ny + sz[2] * nz <= -.02f) continue;
            double lit = l[0] * nx + l[1] * ny + l[2] * nz;
            double shine = s[0] * nx + s[1] * ny + s[2] * nz;
            int color = shade(body, (.5 + (lit > 0 ? .52 * lit : 0)) * dim,
                    shine > .85 ? 70 * Math.pow(shine, 40) * dim : 0);
            for (int n = 0; n < 4; n++) {
                int p = (q * 4 + n) * 3;
                float px = corners[p], py = corners[p + 1], pz = corners[p + 2];
                flat[n * 2] = x0 + sx[0] * px + sx[1] * py + sx[2] * pz;
                flat[n * 2 + 1] = y0 + sy[0] * px + sy[1] * py + sy[2] * pz;
                order[seen++] = (long) Math.round((flat[n * 2] + 10000) * 16) << 32
                        | Math.round((flat[n * 2 + 1] + 10000) * 16);
            }
            for (int n : new int[]{0, 1, 2, 0, 2, 3}) {
                tri[t * 2] = flat[n * 2];
                tri[t * 2 + 1] = flat[n * 2 + 1];
                colors[t++] = color;
            }
        }
        outline(seen);                  // triangles have hard edges; this softens the rim
        smooth.setColor(shade(body, .62 * dim, 0));
        canvas.drawPath(path, smooth);
        canvas.drawVertices(Canvas.VertexMode.TRIANGLES, t * 2, tri, 0, null, 0, colors, 0, null, 0, 0, solid);

        for (int f = 0; f < 6; f++) {
            float[] n = FACES[f][0], u = FACES[f][1], v = FACES[f][2];
            if (sz[0] * n[0] + sz[1] * n[1] + sz[2] * n[2] <= .03f) continue;
            double lit = .5 + .5 * Math.max(0, l[0] * n[0] + l[1] * n[1] + l[2] * n[2]);
            if (skin != null) paste(canvas, skin, x0, y0, sx, sy, n, u, v, (float) (lit * dim));
            float size = f == 0 ? .24f : .165f;
            for (float[] at : PIPS[f])
                for (int ring = 0; ring < 2; ring++) {
                    path.rewind();
                    for (int i = 0; i < 20; i++) {
                        double angle = i * Math.PI / 10;
                        float cu = at[0] + (float) Math.cos(angle) * size * (ring == 0 ? wide : 1);
                        float cv = at[1] + (float) Math.sin(angle) * size * (ring == 0 ? wide : 1);
                        float px = n[0] + cu * u[0] + cv * v[0], py = n[1] + cu * u[1] + cv * v[1];
                        float pz = n[2] + cu * u[2] + cv * v[2];
                        float x = x0 + sx[0] * px + sx[1] * py + sx[2] * pz;
                        float y = y0 + sy[0] * px + sy[1] * py + sy[2] * pz;
                        if (i == 0) path.moveTo(x, y);
                        else path.lineTo(x, y);
                    }
                    path.close();
                    smooth.setColor(ring == 0 ? shade(rim, lit * (skin == null ? .8 : 1) * dim, 0) : shade(pips, (.6 + .4 * lit) * dim, 0));
                    canvas.drawPath(path, smooth);
                }
        }
    }

    /** Lay the picture flat on the face with normal n, its right side towards u and its top towards v. */
    private void paste(Canvas canvas, Bitmap skin, float x0, float y0, float[] sx, float[] sy,
                       float[] n, float[] u, float[] v, float lit) {
        float w = skin.getWidth(), h = skin.getHeight();
        float[] from = {0, 0, w, 0, w, h}, to = new float[6];
        for (int k = 0; k < 3; k++) {
            float a = k == 0 ? -SKIN : SKIN, b = k == 2 ? -SKIN : SKIN;
            for (int i = 0; i < 3; i++) {
                float p = n[i] + a * u[i] + b * v[i];
                to[k * 2] += sx[i] * p;
                to[k * 2 + 1] += sy[i] * p;
            }
            to[k * 2] += x0;
            to[k * 2 + 1] += y0;
        }
        onto.setPolyToPoly(from, 0, to, 0, 3);
        tone.setScale(lit, lit, lit, 1);
        print.setColorFilter(new ColorMatrixColorFilter(tone));
        canvas.drawBitmap(skin, onto, print);
    }

    /** Puts the convex outline of the first n points in order[] into path. */
    private void outline(int n) {
        Arrays.sort(order, 0, n);
        int m = 0;
        for (int pass = 0; pass < 2; pass++) {
            int start = m;
            for (int k = 0; k < n; k++) {
                int i = pass == 0 ? k : n - 1 - k;
                while (m >= start + 2 && cross(hull[m - 2], hull[m - 1], i) <= 0) m--;
                hull[m++] = i;
            }
            m--;
        }
        path.rewind();
        for (int k = 0; k < m; k++) {
            float x = (order[hull[k]] >> 32) / 16f - 10000, y = (int) order[hull[k]] / 16f - 10000;
            if (k == 0) path.moveTo(x, y);
            else path.lineTo(x, y);
        }
        path.close();
    }

    private long cross(int a, int b, int c) {
        long ax = order[a] >> 32, ay = (int) order[a];
        return ((order[b] >> 32) - ax) * ((int) order[c] - ay) - ((int) order[b] - ay) * ((order[c] >> 32) - ax);
    }
}
