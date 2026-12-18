package cn.c3.mirror;

import android.app.Activity;
import android.app.PictureInPictureParams;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Rational;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.View;
import android.view.WindowManager;
import android.view.inputmethod.InputMethodManager;
import android.widget.ArrayAdapter;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import java.util.UUID;

public class MainActivity extends Activity {
    private static final int MINT = Color.rgb(88, 232, 192);
    private static final int DARK_PILL = 0xC8102030;
    private static final String CERT_PIN = "9c862db056b4109a-";

    private SharedPreferences prefs;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private FrameLayout root;
    private SurfaceView screen;
    private View cover;
    private LinearLayout toolbar;
    private ScrollView panel;
    private TextView status, badge, screenBtn, audioBtn;
    private EditText host;
    private Spinner quality;
    private CheckBox auto, autoOff;

    private StreamLink link;
    private NsdManager nsd;
    private NsdManager.DiscoveryListener search;
    private boolean wanted, running, connecting, finger, screenOff, muted, surfaceReady;
    private long lastBeat, pendingVideo;
    private volatile long lastFrame;
    private String mode = "";
    private float tx, ty;

    private int dp(int v) { return (int) (v * getResources().getDisplayMetrics().density); }

    private GradientDrawable box(int color) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color);
        g.setCornerRadius(dp(12));
        return g;
    }

    private TextView label(String s, int sz, int c) {
        TextView tv = new TextView(this);
        tv.setText(s);
        tv.setTextSize(sz);
        tv.setTextColor(c);
        tv.setGravity(Gravity.CENTER_VERTICAL);
        return tv;
    }

    private TextView button(String s, Runnable action) {
        TextView tv = label(s, 16, Color.rgb(9, 32, 44));
        tv.setBackground(box(MINT));
        tv.setGravity(Gravity.CENTER);
        tv.setOnClickListener(v -> action.run());
        return tv;
    }

    private String clientId() {
        String id = prefs.getString("clientId", null);
        if (id == null) {
            id = UUID.randomUUID().toString();
            prefs.edit().putString("clientId", id).apply();
        }
        return id;
    }

    private String identity() {
        String k = prefs.getString("key", null);
        if (k == null || !k.startsWith(CERT_PIN)) {
            k = CERT_PIN + UUID.randomUUID().toString().replace("-", "");
            prefs.edit().putString("key", k).apply();
        }
        return k;
    }

    private void layoutVideo() {
        int rw = root.getWidth(), rh = root.getHeight();
        if (rw <= 0 || rh <= 0) return;
        int w = Math.min(rw, rh * 2);
        int h = w / 2;
        FrameLayout.LayoutParams lp = (FrameLayout.LayoutParams) screen.getLayoutParams();
        if (lp.width != w || lp.height != h) {
            lp.width = w;
            lp.height = h;
            screen.setLayoutParams(lp);
        }
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        prefs = getSharedPreferences("mirror", MODE_PRIVATE);
        nsd = (NsdManager) getSystemService(NSD_SERVICE);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);

        root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        root.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) -> layoutVideo());

        screen = new SurfaceView(this);
        screen.setOnTouchListener((v, e) -> gesture(e));
        screen.getHolder().addCallback(new SurfaceHolder.Callback() {
            @Override public void surfaceCreated(SurfaceHolder h) {
                surfaceReady = true;
                if (link != null) link.setSurface(h.getSurface());
            }
            @Override public void surfaceChanged(SurfaceHolder h, int f, int w, int ht) {}
            @Override public void surfaceDestroyed(SurfaceHolder h) {
                surfaceReady = false;
                if (link != null) link.setSurface(null);
            }
        });
        root.addView(screen, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));

        cover = new View(this);
        cover.setBackgroundColor(Color.BLACK);
        root.addView(cover, new FrameLayout.LayoutParams(-1, -1));

        toolbar = new LinearLayout(this);
        toolbar.setPadding(dp(8), dp(14), dp(8), dp(6));

        TextView carrotBtn = pill("Carrot :7000", MINT, DARK_PILL);
        carrotBtn.setOnClickListener(v -> { if (!isInPictureInPictureMode()) openCarrot(); });
        toolbar.addView(carrotBtn);

        audioBtn = pill("声音", MINT, DARK_PILL);
        LinearLayout.LayoutParams aLp = new LinearLayout.LayoutParams(-2, -2);
        aLp.leftMargin = dp(6);
        audioBtn.setOnClickListener(v -> {
            muted = !muted;
            updateAudioBtn();
            if (link != null) link.setMuted(muted);
        });
        toolbar.addView(audioBtn, aLp);

        screenBtn = pill("熄屏", MINT, DARK_PILL);
        LinearLayout.LayoutParams sLp = new LinearLayout.LayoutParams(-2, -2);
        sLp.leftMargin = dp(6);
        screenBtn.setOnClickListener(v -> {
            if (link != null && !connecting) {
                boolean next = !screenOff;
                updateScreenBtn(next);
                link.sendScreenOff(next);
            }
        });
        toolbar.addView(screenBtn, sLp);

        badge = pill("", MINT, DARK_PILL);
        LinearLayout.LayoutParams bLp = new LinearLayout.LayoutParams(-2, -2);
        bLp.leftMargin = dp(6);
        badge.setOnClickListener(v -> showPanel("已断开，可重新连接"));
        badge.setOnLongClickListener(v -> {
            if (getPackageManager().hasSystemFeature(PackageManager.FEATURE_PICTURE_IN_PICTURE)) {
                enterPictureInPictureMode(new PictureInPictureParams.Builder().setAspectRatio(new Rational(2, 1)).build());
            }
            return true;
        });
        toolbar.addView(badge, bLp);
        root.addView(toolbar, new FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.END));

        panel = new ScrollView(this);
        panel.setBackgroundColor(Color.rgb(10, 22, 35));
        panel.setFillViewport(true);
        LinearLayout list = new LinearLayout(this);
        list.setOrientation(LinearLayout.VERTICAL);
        list.setGravity(Gravity.CENTER);
        list.setPadding(dp(20), dp(14), dp(20), dp(14));

        addRow(list, label("C3   /   MIRROR", 23, MINT), 34);
        status = label("在同一 Wi-Fi 下连接 C3", 14, Color.LTGRAY);
        addRow(list, status, 28);

        host = new EditText(this);
        host.setHint("C3 局域网 IP");
        host.setTextSize(16f);
        host.setSingleLine();
        host.setTextColor(Color.WHITE);
        host.setHintTextColor(Color.LTGRAY);
        host.setPadding(dp(14), 0, dp(10), 0);
        host.setBackground(box(Color.rgb(29, 47, 65)));
        host.setText(prefs.getString("host", prefs.getString("webHost", "")));

        LinearLayout line = new LinearLayout(this);
        line.addView(host, new LinearLayout.LayoutParams(0, -1, 1f));
        LinearLayout.LayoutParams sbLp = new LinearLayout.LayoutParams(dp(84), -1);
        sbLp.leftMargin = dp(8);
        line.addView(button("搜索", this::discover), sbLp);
        addRow(list, line, 45);

        addRow(list, label("局域网内免确认直连，支持开机自动连接", 14, Color.LTGRAY), 30);

        LinearLayout options = new LinearLayout(this);
        quality = new Spinner(this);
        quality.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item,
                new String[]{"流畅 · 512p", "均衡 · 640p", "高清 · 960p"}));
        quality.setSelection(prefs.getInt("quality", 2));
        auto = new CheckBox(this);
        auto.setText("启动连接");
        auto.setTextColor(Color.WHITE);
        auto.setChecked(prefs.getBoolean("auto", true));
        autoOff = new CheckBox(this);
        autoOff.setText("连接熄屏");
        autoOff.setTextColor(Color.WHITE);
        autoOff.setChecked(prefs.getBoolean("autoOff", false));
        options.addView(quality, new LinearLayout.LayoutParams(0, -1, 1f));
        options.addView(auto);
        options.addView(autoOff);
        addRow(list, options, 44);

        LinearLayout actions = new LinearLayout(this);
        actions.addView(button("连接屏幕", this::connect), new LinearLayout.LayoutParams(0, -1, 1f));
        TextView webBtn = button("Carrot :7000", this::openCarrot);
        webBtn.setBackground(box(Color.rgb(30, 61, 78)));
        webBtn.setTextColor(MINT);
        LinearLayout.LayoutParams wbLp = new LinearLayout.LayoutParams(0, -1, 1f);
        wbLp.leftMargin = dp(8);
        actions.addView(webBtn, wbLp);
        addRow(list, actions, 48);

        addRow(list, label("投屏时点「熄屏」关闭 C3 屏幕，长按状态进入小窗。", 13, Color.LTGRAY), 28);
        panel.addView(list);
        root.addView(panel, new FrameLayout.LayoutParams(-1, -1));
        setContentView(root);

        wanted = auto.isChecked() && host.getText().length() > 0;
        if (host.getText().length() == 0) discover();
    }

    private TextView pill(String text, int fg, int bg) {
        TextView tv = label(text, 12, fg);
        tv.setBackground(box(bg));
        tv.setPadding(dp(11), dp(7), dp(11), dp(7));
        return tv;
    }

    private void addRow(LinearLayout list, View v, int hDp) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, dp(hDp));
        lp.bottomMargin = dp(6);
        list.addView(v, lp);
    }

    private void updateAudioBtn() {
        audioBtn.setText(muted ? "静音" : "声音");
        audioBtn.setTextColor(muted ? Color.LTGRAY : MINT);
    }

    private void updateScreenBtn(boolean off) {
        screenOff = off;
        if (off) {
            screenBtn.setText("亮屏");
            screenBtn.setTextColor(Color.rgb(9, 32, 44));
            screenBtn.setBackground(box(MINT));
        } else {
            screenBtn.setText("熄屏");
            screenBtn.setTextColor(MINT);
            screenBtn.setBackground(box(DARK_PILL));
        }
    }

    private void openCarrot() {
        String ip = host.getText().toString().trim();
        if (!CarrotActivity.localAddress(ip)) {
            Toast.makeText(this, "请先输入 C3 的局域网 IP", Toast.LENGTH_SHORT).show();
            return;
        }
        stopSearch();
        if (!ip.equals(prefs.getString("host", ""))) prefs.edit().putString("webHost", ip).apply();
        startActivity(new Intent(this, CarrotActivity.class).putExtra("host", ip));
    }

    private void discover() {
        if (search != null) return;
        status.setText("正在查找附近的 C3…");
        NsdManager.DiscoveryListener listener = new NsdManager.DiscoveryListener() {
            @Override public void onServiceFound(NsdServiceInfo info) {
                if (info.getServiceName() == null || !info.getServiceName().startsWith("C3 Mirror")) return;
                nsd.resolveService(info, new NsdManager.ResolveListener() {
                    @Override public void onResolveFailed(NsdServiceInfo i, int c) {}
                    @Override public void onServiceResolved(NsdServiceInfo i) {
                        if (i.getHost() == null) return;
                        String ip = i.getHost().getHostAddress();
                        if (ip == null || ip.contains(":")) return;
                        runOnUiThread(() -> {
                            if (search != null && (!wanted || link == null)) {
                                host.setText(ip);
                                status.setText("已发现 C3，请点击连接屏幕");
                                stopSearch();
                            }
                        });
                    }
                });
            }
            @Override public void onDiscoveryStarted(String t) {}
            @Override public void onDiscoveryStopped(String t) {}
            @Override public void onServiceLost(NsdServiceInfo i) {}
            @Override public void onStartDiscoveryFailed(String t, int c) {}
            @Override public void onStopDiscoveryFailed(String t, int c) {}
        };
        search = listener;
        try { nsd.discoverServices("_c3mirror._tcp.", NsdManager.PROTOCOL_DNS_SD, listener); } catch (Exception ignored) {}
        handler.postDelayed(() -> {
            if (search == listener) { stopSearch(); status.setText("未发现设备，请手动输入 IP"); }
        }, 5000);
    }

    private void stopSearch() {
        if (search != null) {
            try { nsd.stopServiceDiscovery(search); } catch (Exception ignored) {}
            search = null;
        }
    }

    private void connect() {
        stopSearch();
        String ip = host.getText().toString().trim();
        if (!CarrotActivity.localAddress(ip)) {
            showPanel("请检查 C3 的局域网 IPv4 地址");
            return;
        }
        String code = identity();
        wanted = true;
        connecting = true;
        pendingVideo = 0;
        mode = "";
        lastFrame = 0;
        lastBeat = SystemClock.elapsedRealtime();
        updateScreenBtn(false);
        panel.setVisibility(View.GONE);
        cover.setVisibility(View.VISIBLE);
        InputMethodManager imm = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
        if (imm != null) imm.hideSoftInputFromWindow(host.getWindowToken(), 0);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        getWindow().getDecorView().setSystemUiVisibility(5894);
        badge.setText("正在连接  ×");
        int q = quality.getSelectedItemPosition();

        link = new StreamLink(surfaceReady ? screen.getHolder().getSurface() : null,
                ip, code, q, clientId(), autoOff.isChecked(), new StreamLink.Listener() {
            @Override public void onStatus(String value, boolean off) {
                switch (value) {
                    case "retry": retry(); break;
                    case "busy": showPanel("C3 正在投屏，请先断开原设备再连接"); break;
                    case "auth": showPanel("证书校验失败，请确认连接到本机 C3"); break;
                    case "touch":
                    case "menu":
                    case "view":
                    case "sleep":
                        if (connecting) {
                            prefs.edit().putString("host", ip).putString("key", code)
                                 .putInt("quality", q).putBoolean("auto", auto.isChecked())
                                 .putBoolean("autoOff", autoOff.isChecked()).apply();
                        }
                        connecting = false;
                        lastBeat = SystemClock.elapsedRealtime();
                        mode = value;
                        updateScreenBtn(off);
                        if (!"touch".equals(mode) && !"menu".equals(mode)) cancelGesture();
                        break;
                }
            }
            @Override public void onFrame() {
                lastFrame = SystemClock.elapsedRealtime();
                if (cover.getVisibility() == View.VISIBLE) {
                    runOnUiThread(() -> cover.setVisibility(View.GONE));
                }
            }
        });
        link.start();
        if (muted) link.setMuted(true);
        handler.postDelayed(watch, 200);
    }

    private final Runnable watch = new Runnable() {
        @Override public void run() {
            long now = SystemClock.elapsedRealtime();
            if (now - lastBeat > (connecting ? 42000 : 3500)) { retry(); return; }
            if (!connecting) {
                boolean stale = now - lastFrame > 850;
                if (stale && !"sleep".equals(mode)) {
                    if (pendingVideo == 0) pendingVideo = now;
                    if (now - pendingVideo > 6500) { retry(); return; }
                } else pendingVideo = 0;
                if (stale || "sleep".equals(mode)) {
                    cover.setVisibility(View.VISIBLE);
                    cancelGesture();
                } else {
                    cover.setVisibility(View.GONE);
                }
                if ("sleep".equals(mode)) badge.setText("等待 C3 亮屏  ×");
                else if (stale) badge.setText("等待画面  ×");
                else if ("menu".equals(mode)) badge.setText("菜单浏览  ×");
                else if ("touch".equals(mode)) badge.setText("可操作  ×");
                else badge.setText("只读  ×");
            }
            handler.postDelayed(this, 200);
        }
    };

    private final Runnable reconnect = () -> { if (wanted && running) connect(); };

    private void retry() {
        disconnect();
        badge.setText("连接中断，正在重连  ×");
        if (search == null) discover();
        handler.postDelayed(reconnect, 1000);
    }

    private void disconnect() {
        handler.removeCallbacks(watch);
        handler.removeCallbacks(reconnect);
        cancelGesture();
        if (link != null) { link.close(); link = null; }
        cover.setVisibility(View.VISIBLE);
        mode = "";
        updateScreenBtn(false);
    }

    private void showPanel(String msg) {
        wanted = false;
        disconnect();
        panel.setVisibility(View.VISIBLE);
        status.setText(msg);
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        getWindow().getDecorView().setSystemUiVisibility(0);
    }

    private void cancelGesture() {
        if (finger && link != null) link.sendTouch(3, 0f, 0f);
        finger = false;
        handler.removeCallbacks(hold);
    }

    private final Runnable hold = new Runnable() {
        @Override public void run() {
            if (finger && link != null) {
                link.sendTouch(1, tx, ty);
                handler.postDelayed(this, 160);
            }
        }
    };

    private boolean gesture(MotionEvent e) {
        if ((!"touch".equals(mode) && !"menu".equals(mode)) || isInPictureInPictureMode()
                || e.getPointerCount() != 1 || SystemClock.elapsedRealtime() - lastFrame > 500) {
            cancelGesture();
            return true;
        }
        int sw = screen.getWidth(), sh = screen.getHeight();
        if (sw <= 0 || sh <= 0) return true;
        tx = e.getX() / sw;
        ty = e.getY() / sh;
        if (!(tx >= 0f && tx < 1f && ty >= 0f && ty < 1f)) { cancelGesture(); return true; }
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                finger = true;
                if (link != null) link.sendTouch(0, tx, ty);
                handler.postDelayed(hold, 160);
                break;
            case MotionEvent.ACTION_MOVE:
                if (finger && link != null) link.sendTouch(1, tx, ty);
                break;
            case MotionEvent.ACTION_UP:
                if (finger) {
                    if (link != null) link.sendTouch(2, tx, ty);
                    finger = false;
                    handler.removeCallbacks(hold);
                }
                break;
            default:
                cancelGesture();
        }
        return true;
    }

    @Override
    public void onPictureInPictureModeChanged(boolean isInPip, Configuration cfg) {
        super.onPictureInPictureModeChanged(isInPip, cfg);
        toolbar.setVisibility(isInPip ? View.GONE : View.VISIBLE);
    }

    @Override protected void onStart() { super.onStart(); running = true; if (wanted) connect(); }
    @Override protected void onStop() { running = false; stopSearch(); disconnect(); super.onStop(); }
    @Override public void onBackPressed() { if (wanted) showPanel("已断开"); else super.onBackPressed(); }
    @Override protected void onDestroy() { handler.removeCallbacksAndMessages(null); disconnect(); super.onDestroy(); }
}
