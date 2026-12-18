package cn.c3.mirror;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.LinearLayout;
import android.widget.TextView;

public class CarrotActivity extends Activity {
    private WebView page;

    static boolean localAddress(String ip) {
        if (ip == null) return false;
        String[] p = ip.split("\\.", -1);
        if (p.length != 4) return false;
        int[] n = new int[4];
        for (int i = 0; i < 4; i++) {
            if (!p[i].matches("0|[1-9][0-9]{0,2}")) return false;
            n[i] = Integer.parseInt(p[i]);
            if (n[i] > 255) return false;
        }
        return n[0] == 10 || (n[0] == 192 && n[1] == 168) || (n[0] == 172 && n[1] >= 16 && n[1] <= 31);
    }

    private TextView barLabel(String s) {
        TextView tv = new TextView(this);
        tv.setText(s);
        tv.setTextSize(14f);
        tv.setGravity(Gravity.CENTER);
        tv.setTextColor(Color.rgb(88, 232, 192));
        tv.setPadding(24, 0, 24, 0);
        return tv;
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        String ip = getIntent().getStringExtra("host");
        if (!localAddress(ip)) { finish(); return; }
        String url = "http://" + ip + ":7000/";
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(10, 22, 35));

        LinearLayout bar = new LinearLayout(this);
        TextView back = barLabel("‹ 返回");
        back.setOnClickListener(v -> finish());
        TextView title = barLabel(ip + ":7000");
        TextView refresh = barLabel("刷新");
        refresh.setOnClickListener(v -> { if (page != null) page.loadUrl(url); });
        bar.addView(back, -2, -1);
        bar.addView(title, new LinearLayout.LayoutParams(0, -1, 1f));
        bar.addView(refresh, -2, -1);
        root.addView(bar, -1, (int) (44 * getResources().getDisplayMetrics().density));
        setContentView(root);

        WebView web;
        try {
            web = new WebView(this);
        } catch (Throwable t) {
            title.setText("无 WebView");
            try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url))); } catch (Throwable ignored) {}
            return;
        }
        page = web;
        root.addView(web, new LinearLayout.LayoutParams(-1, 0, 1f));
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setSupportMultipleWindows(false);
        s.setJavaScriptCanOpenWindowsAutomatically(false);
        web.setWebChromeClient(new WebChromeClient());
        web.setWebViewClient(new WebViewClient() {
            boolean trusted(Uri u) {
                return "http".equals(u.getScheme()) && ip.equals(u.getHost()) && u.getPort() == 7000;
            }
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) { return !trusted(r.getUrl()); }
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                String sc = u.getScheme();
                if (trusted(u) || (!r.isForMainFrame() && ("https".equals(sc) || "data".equals(sc) || "blob".equals(sc)))) return null;
                return new WebResourceResponse("text/plain", "utf-8", 403, "Blocked", null, null);
            }
            @Override public void onPageStarted(WebView v, String u, Bitmap icon) { title.setText(ip + ":7000"); }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) title.setText("连接失败，请检查网络");
            }
        });
        web.loadUrl(url);
    }

    @Override
    public void onBackPressed() {
        if (page != null && page.canGoBack()) page.goBack(); else finish();
    }

    @Override
    protected void onDestroy() {
        if (page != null) { page.destroy(); page = null; }
        super.onDestroy();
    }
}
