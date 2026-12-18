# C3 Mirror v0.4.0

超轻、超低延迟 C3 无线投屏、反向触控、实时音频与熄屏控制套件（支持 Android 与未签名 iOS）。

## 特性
- **极简零依赖客户端**：移除 45 MB WebRTC/Kotlin 依赖栈，Android APK 仅 **60 KB**；新增纯原生 Swift 未签名 iOS `.ipa`（1.04 MB，支持 iOS 15.0+）。
- **直连超低延迟 & 高画质**：TLS WebSocket (`/stream`, `TCP_NODELAY`) + QCOM V4L2 硬件 H.264 编码 + Android `MediaCodec` / iOS `AVSampleBufferDisplayLayer` 硬解直出；ARM64 NEON 加速 DRM 采图；全三档 20 fps（512p 2.4 Mbps / 640p 5.0 Mbps / 960p 9.0 Mbps，默认高清 960p）。
- **实时音频转发**：订阅 openpilot `soundd` 与 Carrot 语音提示，48 kHz 单声道 16-bit PCM 零编码延迟转发（静音零流量），支持一键 `声音/静音`。
- **C3 熄屏功能**：投屏时可一键关闭 C3 物理面板背光（`brightness=0 / bl_power=4`），保持后台渲染与实时投屏/触控；点击亮屏、断连、退后台或物理触摸 C3 屏幕均立即恢复亮屏。
- **局域网免确认直连**：同一局域网私网 IPv4 内直连，自动 NSD/Bonjour 发现，单客户端独占防抢占，内置 `Carrot :7000` 网页与画中画小窗。

## 安装与部署
- **Android**：直接安装 `dist/C3-Mirror-v0.4.0.apk`（Android 8+）。
- **iOS（未签名）**：通过 TrollStore / AltStore / Sideloadly / 轻松签安装 `dist/C3-Mirror-v0.4.0-unsigned.ipa`。
- **C3 设备端**：将 `device/` 部署到 `/data/c3mirror`（权限 700），执行 `bash manage.sh build`，若 openpilot 已内置 UI 钩子可直接 `bash manage.sh control` 启动；否则先 `bash manage.sh install-input` 再启动。开机自启执行 `python3 boot.py enable`。

## 构建与测试
- Android：`JAVA_HOME=<jdk17> ANDROID_HOME=<sdk> ./gradlew assembleDebug`
- iOS（未签名 IPA）：`bash ios/build_ipa.sh`
- 单元测试：`python3 -m unittest discover -s tests -v`
