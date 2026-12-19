# C3 Mirror · egpucp

[安卓 v0.4.1 测试 APK](https://github.com/yuzucheng/C3Mirror/releases/download/v0.4.1/C3-Mirror-v0.4.1-debug.apk) · [独立客户端项目及未签名 iOS 版](https://github.com/yuzucheng/C3Mirror)

## 车友使用

1. 在已包含自动启动功能的 egpucp 版 C3 / C3X 上，随 openpilot 自动启动服务，无需另装设备端。原有投屏服务已正常运行的设备可直接连接。
2. 手机或车机安装 APK，允许局域网通信。与 C3 连接同一可信 Wi-Fi，搜索后点击连接屏幕。发现失败时输入 C3 当前的私网 IPv4，不带端口。
3. 连接使用 8743 上的 WSS /stream。7000 是独立的 Carrot 网页，能打开网页不代表可以投屏。没有 Carrot 的分支不能使用这个网页入口。
4. 首次连接自动记住该 IP 的证书指纹。提示证书变化请先确认设备身份。一次只允许一个客户端。保持 C3 和手机处于可信、隔离的网络，勿转发端口到公网。局域网内其他设备也可能连接、查看屏幕和请求触控。请停车操作。

## 不升级 CP 的独立组件（实验版）

适用于希望保留现有分支、且没有部署过服务的 AGNOS C3 / C3X。手机 APK 无法自行获取另一台设备的屏幕。旧版 egpucp 和其他分支需要设备所有者在 C3 上安装一次服务。无需更新、重置或改写 openpilot 仓库。

- 只有匹配内置 C3 Mirror UI 接口的版本才会启用触控和背光控制，沿用停车和行驶状态限制。无接口时尝试通过 DRM 只读采屏，要求 1080×2160 面板、gcc、libdrm 开发头、允许本机采屏的 sudo 权限、可用的 PyAV/libx264、aiohttp 和 NumPy。音频依赖匹配的 soundd。
- sunnypilot 等分支尚未实机验证。系统镜像、采屏权限、Python 环境、编码库或启动脚本不兼容时可能无法使用。不会自动下载依赖或强制修改自定义启动器。
- 安装器只适用于标准 /data/continue.sh 和全新 /data/c3mirror 目录。会备份原启动脚本，添加投屏自启，首次生成本机独立证书。只在停车熄火后由设备所有者通过已有的授权终端操作。

在电脑上从本目录构建，或使用发布的同名文件

```bash
python3 -B portable/build.py C3Mirror-Portable.pyz
```

把文件传到 C3 的 /data 目录，在 C3 终端运行以下命令，成功后停车重启一次

```bash
python3 /data/C3Mirror-Portable.pyz install
```

独立组件取消自启用 `python3 /data/c3mirror/boot.py disable` 后重启。以后换成自带投屏的 egpucp 时，独立组件会让出启动权。原有手动服务端口已被占用时，分支不会再启动第二个服务。

## 运行与排查

- 启动脚本在依赖和构建检查后异步启动 watchdog.py，关闭仓库锁描述符，服务异常退出时退避重试。启动故障不阻塞驾驶进程。模拟环境不自动启动。
- 查看 /tmp/c3mirror.log，独立组件查看 /tmp/c3mirror-portable.log。使用 `touch /data/c3mirror/disabled` 后重启可停用内置或独立服务，移除该标记并重启可恢复。
- 客户端始终重连时，先核对 IP 和热点设备隔离。C3 本机执行 `curl -ks -o /dev/null -w '%{http_code}' https://127.0.0.1:8743/preview` 返回 401 表示诊断接口在运行。它本身不能证明视频采集正常。
- 设备私钥仅保存在 C3 的 /data/c3mirror，勿分享该目录。更新客户端不需要删除设备证书。

## 开发

Android 使用 JDK 17 和 Android SDK 34，执行 `./gradlew assembleDebug`。iOS 需要 Xcode，执行 `bash ios/build_ipa.sh`。客户端实现与独立项目 v0.4.1 同步。

运行 `python3 -B -m unittest discover -s tests -v`。软编码回环测试使用 aiohttp、numpy、av、cv2 和 OpenSSL。安装回滚测试可将 OPENPILOT_ROOT 指向未集成的 31b1382 仓库副本。测试使用隔离目录及合成画面，不代表实机验收。
