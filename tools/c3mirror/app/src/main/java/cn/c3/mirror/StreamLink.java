package cn.c3.mirror;

import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioTrack;
import android.media.MediaCodec;
import android.media.MediaFormat;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.os.Process;
import android.util.Base64;
import android.view.Surface;

import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import android.content.SharedPreferences;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;

import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLHandshakeException;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/** Zero-dependency pinned TLS WebSocket + low-latency hardware MediaCodec stream. */
final class StreamLink {
    interface Listener {
        void onStatus(String mode, boolean screenOff);
        void onFrame();
    }

    private final Handler main = new Handler(Looper.getMainLooper());
    private final String host, clientId;
    private final SharedPreferences prefs;
    private final int quality;
    private final boolean initialScreenOff;
    private final Listener listener;

    private volatile Surface surface;
    private volatile boolean closed;
    private volatile String stamp = "";
    private volatile SSLSocket socket;
    private volatile OutputStream out;
    private final Object txLock = new Object();
    private HandlerThread txThread;
    private Handler txHandler;

    private MediaCodec codec;
    private int curW, curH;
    private Thread drainThread;
    private final Object codecLock = new Object();
    private AudioTrack audioTrack;
    private int audioRate;
    private volatile boolean muted;

    StreamLink(Surface surface, String host, SharedPreferences prefs, int quality, String clientId,
               boolean initialScreenOff, Listener listener) {
        this.surface = surface;
        this.host = host;
        this.prefs = prefs;
        this.quality = quality;
        this.clientId = clientId;
        this.initialScreenOff = initialScreenOff;
        this.listener = listener;
    }

    void setSurface(Surface s) {
        this.surface = s;
        if (s == null) releaseCodec();
    }

    void start() {
        txThread = new HandlerThread("c3-tx", Process.THREAD_PRIORITY_URGENT_DISPLAY);
        txThread.start();
        txHandler = new Handler(txThread.getLooper());
        Thread rx = new Thread(this::run, "c3-rx");
        rx.start();
    }

    private void uiStatus(String mode, boolean off) {
        main.post(() -> { if (!closed) listener.onStatus(mode, off); });
    }

    private SSLSocket openTls(int readTimeoutMs) throws Exception {
        X509TrustManager tm = new X509TrustManager() {
            @Override public void checkClientTrusted(X509Certificate[] c, String a) throws CertificateException { throw new CertificateException(); }
            @Override public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
            @Override public void checkServerTrusted(X509Certificate[] chain, String a) throws CertificateException {
                try {
                    byte[] d = MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded());
                    StringBuilder sb = new StringBuilder(64);
                    for (byte b : d) sb.append(String.format("%02x", b));
                    String pin = prefs.getString("tls." + host, null);
                    if (pin != null && !sb.toString().equals(pin)) throw new CertificateException("pin");
                } catch (CertificateException ce) { throw ce; }
                catch (Exception e) { throw new CertificateException(e); }
            }
        };
        SSLContext ctx = SSLContext.getInstance("TLS");
        ctx.init(null, new TrustManager[]{tm}, null);
        SSLSocket s = (SSLSocket) ctx.getSocketFactory().createSocket();
        s.setTcpNoDelay(true);
        try { s.setTrafficClass(0x10); s.setReceiveBufferSize(262144); } catch (Exception ignored) {}
        s.connect(new InetSocketAddress(host, 8743), 3000);
        s.setSoTimeout(readTimeoutMs);
        s.startHandshake();
        return s;
    }

    private int handshake(SSLSocket s) throws IOException {
        byte[] nonce = new byte[16];
        new SecureRandom().nextBytes(nonce);
        String wsKey = Base64.encodeToString(nonce, Base64.NO_WRAP);
        StringBuilder req = new StringBuilder(224);
        req.append("GET /stream?q=").append(quality).append("&id=").append(clientId).append(" HTTP/1.1\r\n")
           .append("Host: ").append(host).append(":8743\r\n")
           .append("Upgrade: websocket\r\n")
           .append("Connection: Upgrade\r\n")
           .append("Sec-WebSocket-Key: ").append(wsKey).append("\r\n")
           .append("Sec-WebSocket-Version: 13\r\n\r\n");
        OutputStream os = s.getOutputStream();
        os.write(req.toString().getBytes(StandardCharsets.US_ASCII));
        os.flush();
        return readHttpStatus(s);
    }

    private DataInputStream streamIn;

    private int readHttpStatus(SSLSocket s) throws IOException {
        streamIn = new DataInputStream(new BufferedInputStream(s.getInputStream(), 65536));
        String statusLine = readLine(streamIn);
        if (statusLine == null) return 0;
        int code = 0;
        String[] parts = statusLine.split(" ");
        if (parts.length >= 2) {
            try { code = Integer.parseInt(parts[1]); } catch (NumberFormatException ignored) {}
        }
        String line;
        while ((line = readLine(streamIn)) != null && !line.isEmpty()) {}
        return code;
    }

    private static String readLine(DataInputStream in) throws IOException {
        StringBuilder sb = new StringBuilder(64);
        int c;
        while ((c = in.read()) != -1) {
            if (c == '\n') break;
            if (c != '\r') sb.append((char) c);
        }
        return (c == -1 && sb.length() == 0) ? null : sb.toString();
    }

    private void run() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_DISPLAY);
        try {
            SSLSocket s = openTls(10000);
            socket = s;
            int code = handshake(s);
            if (code == 409) { uiStatus("busy", false); return; }
            if (code == 401 || code == 403) { uiStatus("auth", false); return; }
            if (code != 101) { uiStatus("retry", false); return; }
            // Remember a new device only after the TLS and WebSocket handshakes.
            synchronized (StreamLink.class) {
                String key = "tls." + host;
                byte[] der = s.getSession().getPeerCertificates()[0].getEncoded();
                StringBuilder hash = new StringBuilder(64);
                for (byte b : MessageDigest.getInstance("SHA-256").digest(der)) hash.append(String.format("%02x", b));
                String saved = prefs.getString(key, null);
                if (saved == null ? !prefs.edit().putString(key, hash.toString()).commit() : !saved.equals(hash.toString())) {
                    uiStatus("auth", false);
                    return;
                }
            }

            s.setSoTimeout(5000);
            out = s.getOutputStream();
            if (initialScreenOff) sendScreenOff(true);

            byte[] buf = new byte[131072];
            while (!closed) {
                int b0 = streamIn.readUnsignedByte();
                int b1 = streamIn.readUnsignedByte();
                int opcode = b0 & 0x0F;
                long len = b1 & 0x7F;
                if (len == 126) len = streamIn.readUnsignedShort();
                else if (len == 127) len = streamIn.readLong();
                if (len < 0 || len > 4_000_000) break;
                int n = (int) len;
                if (n > buf.length) buf = new byte[Math.max(n, buf.length * 2)];
                streamIn.readFully(buf, 0, n);

                if (opcode == 2 && n > 6 && buf[0] == 1) {
                    boolean isKey = (buf[1] & 1) != 0;
                    int w = ((buf[2] & 0xFF) << 8) | (buf[3] & 0xFF);
                    int h = ((buf[4] & 0xFF) << 8) | (buf[5] & 0xFF);
                    decode(buf, 6, n - 6, w, h, isKey);
                } else if (opcode == 2 && n > 4 && buf[0] == 2) {
                    int rate = ((buf[2] & 0xFF) << 8) | (buf[3] & 0xFF);
                    playAudio(buf, 4, n - 4, rate);
                } else if (opcode == 1) {
                    String msg = new String(buf, 0, n, StandardCharsets.UTF_8);
                    String[] p = msg.split(":", -1);
                    String mode = p.length > 0 ? p[0] : "";
                    stamp = p.length > 1 ? p[1] : "";
                    boolean off = p.length > 2 && "1".equals(p[2]);
                    uiStatus(mode, off);
                } else if (opcode == 9) {
                    byte[] payload = new byte[n];
                    System.arraycopy(buf, 0, payload, 0, n);
                    sendFrame(0xA, payload);
                } else if (opcode == 8) {
                    break;
                }
            }
            if (!closed) uiStatus("retry", false);
        } catch (SSLHandshakeException e) {
            if (!closed) uiStatus("auth", false);
        } catch (Exception e) {
            if (!closed) uiStatus("retry", false);
        } finally {
            releaseAudio();
            releaseCodec();
            safeClose(socket);
        }
    }

    private void playAudio(byte[] data, int off, int len, int rate) {
        if (muted || closed || rate < 8000 || rate > 96000) return;
        try {
            if (audioTrack == null || audioRate != rate) {
                releaseAudio();
                int minBuf = AudioTrack.getMinBufferSize(rate, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT);
                int bufSize = Math.max(minBuf, 3840);
                AudioTrack at = new AudioTrack.Builder()
                        .setAudioAttributes(new AudioAttributes.Builder()
                                .setUsage(AudioAttributes.USAGE_MEDIA)
                                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                                .build())
                        .setAudioFormat(new AudioFormat.Builder()
                                .setSampleRate(rate)
                                .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                                .build())
                        .setBufferSizeInBytes(bufSize)
                        .setTransferMode(AudioTrack.MODE_STREAM)
                        .setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY)
                        .build();
                at.play();
                audioTrack = at;
                audioRate = rate;
            }
            audioTrack.write(data, off, len, AudioTrack.WRITE_NON_BLOCKING);
        } catch (Exception ignored) {}
    }

    private void releaseAudio() {
        AudioTrack at = audioTrack;
        audioTrack = null;
        audioRate = 0;
        if (at != null) {
            try { at.stop(); } catch (Exception ignored) {}
            try { at.release(); } catch (Exception ignored) {}
        }
    }

    void setMuted(boolean m) {
        muted = m;
        if (closed || out == null) return;
        sendFrame(1, (m ? "audio:0" : "audio:1").getBytes(StandardCharsets.US_ASCII));
    }

    private void decode(byte[] data, int off, int len, int w, int h, boolean isKey) {
        Surface surf = surface;
        if (isKey && (surf == null || !surf.isValid())) {
            for (int i = 0; i < 40 && !closed && (surface == null || !surface.isValid()); i++) {
                try { Thread.sleep(5); } catch (InterruptedException ignored) { break; }
            }
            surf = surface;
        }
        if (surf == null || !surf.isValid() || closed) return;
        MediaCodec c;
        synchronized (codecLock) {
            if (codec == null || curW != w || curH != h) {
                if (!isKey) return;
                releaseCodecLocked();
                try {
                    MediaCodec mc = MediaCodec.createDecoderByType("video/avc");
                    MediaFormat fmt = MediaFormat.createVideoFormat("video/avc", w, h);
                    fmt.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 1024 * 1024);
                    fmt.setInteger(MediaFormat.KEY_PRIORITY, 0);
                    if (Build.VERSION.SDK_INT >= 30) fmt.setInteger(MediaFormat.KEY_LOW_LATENCY, 1);
                    mc.configure(fmt, surf, null, 0);
                    mc.start();
                    codec = mc;
                    curW = w;
                    curH = h;
                    startDrain(mc);
                } catch (Exception e) {
                    releaseCodecLocked();
                    return;
                }
            }
            c = codec;
        }
        try {
            int idx = c.dequeueInputBuffer(15000);
            if (idx >= 0) {
                ByteBuffer bb = c.getInputBuffer(idx);
                if (bb != null) {
                    bb.clear();
                    bb.put(data, off, len);
                    c.queueInputBuffer(idx, 0, len, System.nanoTime() / 1000L,
                            isKey ? MediaCodec.BUFFER_FLAG_KEY_FRAME : 0);
                }
            }
        } catch (Exception e) {
            releaseCodec();
        }
    }

    private void startDrain(MediaCodec mc) {
        drainThread = new Thread(() -> {
            Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_DISPLAY);
            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
            while (!closed && codec == mc) {
                try {
                    int outIdx = mc.dequeueOutputBuffer(info, 15000);
                    if (outIdx >= 0) {
                        mc.releaseOutputBuffer(outIdx, true);
                        listener.onFrame();
                    }
                } catch (Exception e) {
                    break;
                }
            }
        }, "c3-dec");
        drainThread.start();
    }

    private void releaseCodec() {
        synchronized (codecLock) { releaseCodecLocked(); }
    }

    private void releaseCodecLocked() {
        MediaCodec mc = codec;
        codec = null;
        curW = curH = 0;
        if (mc != null) {
            try { mc.stop(); } catch (Exception ignored) {}
            try { mc.release(); } catch (Exception ignored) {}
        }
    }

    private void sendFrame(int opcode, byte[] payload) {
        Handler h = txHandler;
        if (closed || h == null || out == null) return;
        h.post(() -> {
            OutputStream os = out;
            if (closed || os == null) return;
            synchronized (txLock) {
                try {
                    int len = payload.length;
                    byte[] hdr = new byte[(len < 126 ? 2 : 4) + 4];
                    hdr[0] = (byte) (0x80 | opcode);
                    int pos = 2;
                    if (len < 126) {
                        hdr[1] = (byte) (0x80 | len);
                    } else {
                        hdr[1] = (byte) (0x80 | 126);
                        hdr[2] = (byte) (len >> 8);
                        hdr[3] = (byte) len;
                        pos = 4;
                    }
                    hdr[pos] = 0x3A; hdr[pos + 1] = 0x5C; hdr[pos + 2] = 0x7E; hdr[pos + 3] = 0x19;
                    byte[] masked = new byte[len];
                    for (int i = 0; i < len; i++) masked[i] = (byte) (payload[i] ^ hdr[pos + (i & 3)]);
                    os.write(hdr);
                    os.write(masked);
                    os.flush();
                } catch (Exception ignored) {}
            }
        });
    }

    void sendTouch(int k, float x, float y) {
        if (closed || out == null) return;
        sendFrame(1, (stamp + ":" + k + "," + x + "," + y).getBytes(StandardCharsets.US_ASCII));
    }

    void sendScreenOff(boolean off) {
        if (closed || out == null) return;
        sendFrame(1, (off ? "screen:0" : "screen:1").getBytes(StandardCharsets.US_ASCII));
    }

    void close() {
        if (closed) return;
        closed = true;
        OutputStream os = out;
        if (os != null) {
            Handler h = txHandler;
            if (h != null) h.post(() -> safeClose(socket));
        }
        safeClose(socket);
        releaseAudio();
        releaseCodec();
        if (txThread != null) txThread.quitSafely();
    }

    private static void safeClose(SSLSocket s) {
        if (s != null) try { s.close(); } catch (Exception ignored) {}
    }
}
