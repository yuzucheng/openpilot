import UIKit
import WebKit

private let mintColor = UIColor(red: 88 / 255.0, green: 232 / 255.0, blue: 192 / 255.0, alpha: 1.0)
private let bgColor = UIColor(red: 10 / 255.0, green: 22 / 255.0, blue: 35 / 255.0, alpha: 1.0)
private let fieldBg = UIColor(red: 29 / 255.0, green: 47 / 255.0, blue: 65 / 255.0, alpha: 1.0)
private let pillBg = UIColor(red: 16 / 255.0, green: 32 / 255.0, blue: 48 / 255.0, alpha: 0.78)
private let darkText = UIColor(red: 9 / 255.0, green: 32 / 255.0, blue: 44 / 255.0, alpha: 1.0)

private func isLocalIPv4(_ ip: String) -> Bool {
    let p = ip.split(separator: ".", omittingEmptySubsequences: false)
    if p.count != 4 { return false }
    var nums: [Int] = []
    for s in p {
        guard !s.isEmpty, s.allSatisfy({ $0.isNumber }),
              (s.count == 1 || s.first != "0"),
              let v = Int(s), v >= 0 && v <= 255 else { return false }
        nums.append(v)
    }
    return nums[0] == 10 || (nums[0] == 192 && nums[1] == 168) || (nums[0] == 172 && (16...31).contains(nums[1]))
}

final class VideoCanvasView: UIView {
    let decoder: H264Decoder
    var onTouchEvent: ((Int, Float, Float) -> Void)?

    init(decoder: H264Decoder) {
        self.decoder = decoder
        super.init(frame: .zero)
        backgroundColor = .black
        isMultipleTouchEnabled = false
        layer.addSublayer(decoder.displayLayer)
    }

    required init?(coder: NSCoder) { fatalError() }

    override func layoutSubviews() {
        super.layoutSubviews()
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        decoder.displayLayer.frame = bounds
        CATransaction.commit()
    }

    private func send(_ kind: Int, touches: Set<UITouch>) {
        guard touches.count == 1, let t = touches.first, bounds.width > 0, bounds.height > 0 else {
            onTouchEvent?(3, 0, 0)
            return
        }
        let pt = t.location(in: self)
        let nx = Float(pt.x / bounds.width)
        let ny = Float(pt.y / bounds.height)
        if nx >= 0 && nx < 1 && ny >= 0 && ny < 1 {
            onTouchEvent?(kind, nx, ny)
        } else {
            onTouchEvent?(3, 0, 0)
        }
    }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) { send(0, touches: touches) }
    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) { send(1, touches: touches) }
    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) { send(2, touches: touches) }
    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) { onTouchEvent?(3, 0, 0) }
}

final class CarrotViewController: UIViewController, WKNavigationDelegate {
    private let host: String
    private var webView: WKWebView!
    private let titleLabel = UILabel()

    init(host: String) {
        self.host = host
        super.init(nibName: nil, bundle: nil)
    }

    required init?(coder: NSCoder) { fatalError() }

    override var prefersStatusBarHidden: Bool { true }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = bgColor

        let bar = UIStackView()
        bar.axis = .horizontal
        bar.alignment = .center
        bar.spacing = 12
        bar.translatesAutoresizingMaskIntoConstraints = false

        let back = UIButton(type: .system)
        back.setTitle("‹ 返回", for: .normal)
        back.setTitleColor(mintColor, for: .normal)
        back.titleLabel?.font = .systemFont(ofSize: 15, weight: .medium)
        back.addTarget(self, action: #selector(onBack), for: .touchUpInside)

        titleLabel.text = "\(host):7000"
        titleLabel.textColor = mintColor
        titleLabel.textAlignment = .center
        titleLabel.font = .systemFont(ofSize: 14, weight: .medium)

        let refresh = UIButton(type: .system)
        refresh.setTitle("刷新", for: .normal)
        refresh.setTitleColor(mintColor, for: .normal)
        refresh.titleLabel?.font = .systemFont(ofSize: 15, weight: .medium)
        refresh.addTarget(self, action: #selector(onRefresh), for: .touchUpInside)

        bar.addArrangedSubview(back)
        bar.addArrangedSubview(titleLabel)
        bar.addArrangedSubview(refresh)
        view.addSubview(bar)

        let cfg = WKWebViewConfiguration()
        webView = WKWebView(frame: .zero, configuration: cfg)
        webView.navigationDelegate = self
        webView.backgroundColor = bgColor
        webView.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(webView)

        let g = view.safeAreaLayoutGuide
        NSLayoutConstraint.activate([
            bar.topAnchor.constraint(equalTo: g.topAnchor),
            bar.leadingAnchor.constraint(equalTo: g.leadingAnchor, constant: 14),
            bar.trailingAnchor.constraint(equalTo: g.trailingAnchor, constant: -14),
            bar.heightAnchor.constraint(equalToConstant: 44),
            webView.topAnchor.constraint(equalTo: bar.bottomAnchor),
            webView.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            webView.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            webView.bottomAnchor.constraint(equalTo: view.bottomAnchor),
        ])

        if let url = URL(string: "http://\(host):7000/") {
            webView.load(URLRequest(url: url))
        }
    }

    @objc private func onBack() {
        if webView.canGoBack {
            webView.goBack()
        } else {
            dismiss(animated: true)
        }
    }

    @objc private func onRefresh() {
        if let url = URL(string: "http://\(host):7000/") {
            webView.load(URLRequest(url: url))
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if let u = navigationAction.request.url, u.scheme == "http", u.host == host, u.port == 7000 {
            decisionHandler(.allow)
        } else {
            decisionHandler(.cancel)
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        titleLabel.text = "连接失败，请检查网络"
    }
}

final class MainViewController: UIViewController, NetServiceBrowserDelegate, NetServiceDelegate, UITextFieldDelegate {
    private let defaults = UserDefaults.standard
    private let decoder = H264Decoder()
    private let audio = AudioPlayer()

    private lazy var canvas = VideoCanvasView(decoder: decoder)
    private let cover = UIView()
    private let toolbar = UIStackView()
    private let carrotPill = UIButton(type: .system)
    private let audioPill = UIButton(type: .system)
    private let screenPill = UIButton(type: .system)
    private let badgePill = UIButton(type: .system)

    private let panel = UIScrollView()
    private let statusLabel = UILabel()
    private let hostField = UITextField()
    private let qualitySeg = UISegmentedControl(items: ["流畅 · 512p", "均衡 · 640p", "高清 · 960p"])
    private let autoSwitch = UISwitch()
    private let autoOffSwitch = UISwitch()

    private var client: StreamClient?
    private var browser: NetServiceBrowser?
    private var resolving: [NetService] = []
    private var watchTimer: Timer?
    private var holdTimer: Timer?
    private var reconnectWork: DispatchWorkItem?

    private var wanted = false
    private var active = true
    private var connecting = false
    private var screenOff = false
    private var muted = false
    private var finger = false
    private var mode = ""
    private var lastBeat: TimeInterval = 0
    private var lastFrame: TimeInterval = 0
    private var pendingVideo: TimeInterval = 0
    private var tx: Float = 0
    private var ty: Float = 0

    private var clientId: String {
        if let id = defaults.string(forKey: "clientId") { return id }
        let id = UUID().uuidString
        defaults.set(id, forKey: "clientId")
        return id
    }

    override var prefersStatusBarHidden: Bool { true }
    override var prefersHomeIndicatorAutoHidden: Bool { wanted }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .black
        setupVideoLayer()
        setupToolbar()
        setupPanel()

        NotificationCenter.default.addObserver(self, selector: #selector(onActive),
                                               name: UIApplication.didBecomeActiveNotification, object: nil)
        NotificationCenter.default.addObserver(self, selector: #selector(onBackground),
                                               name: UIApplication.willResignActiveNotification, object: nil)

        wanted = autoSwitch.isOn && !(hostField.text ?? "").isEmpty
        if (hostField.text ?? "").isEmpty {
            discover()
        } else if wanted {
            connect()
        }
    }

    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        let rw = view.bounds.width
        let rh = view.bounds.height
        let w = min(rw, rh * 2)
        let h = w / 2
        canvas.frame = CGRect(x: (rw - w) / 2, y: (rh - h) / 2, width: w, height: h)
        cover.frame = view.bounds
        panel.frame = view.bounds
    }

    private func setupVideoLayer() {
        canvas.onTouchEvent = { [weak self] kind, x, y in
            self?.handleTouch(kind: kind, x: x, y: y)
        }
        view.addSubview(canvas)
        cover.backgroundColor = .black
        cover.isUserInteractionEnabled = false
        view.addSubview(cover)
    }

    private func stylePill(_ btn: UIButton, title: String, fg: UIColor = mintColor, bg: UIColor = pillBg) {
        btn.setTitle(title, for: .normal)
        btn.setTitleColor(fg, for: .normal)
        btn.backgroundColor = bg
        btn.titleLabel?.font = .systemFont(ofSize: 13, weight: .semibold)
        btn.layer.cornerRadius = 11
        btn.contentEdgeInsets = UIEdgeInsets(top: 6, left: 10, bottom: 6, right: 10)
    }

    private func setupToolbar() {
        toolbar.axis = .horizontal
        toolbar.spacing = 6
        toolbar.translatesAutoresizingMaskIntoConstraints = false

        stylePill(carrotPill, title: "Carrot :7000")
        carrotPill.addTarget(self, action: #selector(openCarrot), for: .touchUpInside)

        stylePill(audioPill, title: "声音")
        audioPill.addTarget(self, action: #selector(toggleAudio), for: .touchUpInside)

        stylePill(screenPill, title: "熄屏")
        screenPill.addTarget(self, action: #selector(toggleScreenOff), for: .touchUpInside)

        stylePill(badgePill, title: "正在连接  ×")
        badgePill.addTarget(self, action: #selector(onDisconnectTap), for: .touchUpInside)

        for b in [carrotPill, audioPill, screenPill, badgePill] {
            toolbar.addArrangedSubview(b)
        }
        view.addSubview(toolbar)
        let g = view.safeAreaLayoutGuide
        NSLayoutConstraint.activate([
            toolbar.topAnchor.constraint(equalTo: g.topAnchor, constant: 6),
            toolbar.trailingAnchor.constraint(equalTo: g.trailingAnchor, constant: -10),
        ])
    }

    private func setupPanel() {
        panel.backgroundColor = bgColor
        panel.keyboardDismissMode = .interactive
        view.addSubview(panel)

        let stack = UIStackView()
        stack.axis = .vertical
        stack.spacing = 12
        stack.translatesAutoresizingMaskIntoConstraints = false
        panel.addSubview(stack)

        let title = UILabel()
        title.text = "C3   /   MIRROR"
        title.textColor = mintColor
        title.font = .systemFont(ofSize: 24, weight: .bold)

        statusLabel.text = "在同一 Wi-Fi 下直连 C3"
        statusLabel.textColor = .lightGray
        statusLabel.font = .systemFont(ofSize: 14)

        hostField.placeholder = "C3 局域网 IP (如 192.168.11.221)"
        hostField.textColor = .white
        hostField.backgroundColor = fieldBg
        hostField.layer.cornerRadius = 12
        hostField.font = .systemFont(ofSize: 16)
        hostField.keyboardType = .numbersAndPunctuation
        hostField.returnKeyType = .go
        hostField.delegate = self
        hostField.leftView = UIView(frame: CGRect(x: 0, y: 0, width: 14, height: 1))
        hostField.leftViewMode = .always
        hostField.attributedPlaceholder = NSAttributedString(
            string: "C3 局域网 IP",
            attributes: [.foregroundColor: UIColor.lightGray]
        )
        hostField.text = defaults.string(forKey: "host") ?? defaults.string(forKey: "webHost") ?? ""

        let searchBtn = makeMainButton("搜索", bg: mintColor, fg: darkText)
        searchBtn.widthAnchor.constraint(equalToConstant: 82).isActive = true
        searchBtn.addTarget(self, action: #selector(discover), for: .touchUpInside)

        let ipRow = UIStackView(arrangedSubviews: [hostField, searchBtn])
        ipRow.axis = .horizontal
        ipRow.spacing = 8
        ipRow.heightAnchor.constraint(equalToConstant: 46).isActive = true

        let note = UILabel()
        note.text = "局域网内免确认直连，支持音频与 C3 熄屏"
        note.textColor = .lightGray
        note.font = .systemFont(ofSize: 13)

        let savedQ = defaults.object(forKey: "quality") as? Int ?? 2
        qualitySeg.selectedSegmentIndex = min(max(savedQ, 0), 2)
        qualitySeg.selectedSegmentTintColor = mintColor
        qualitySeg.setTitleTextAttributes([.foregroundColor: darkText], for: .selected)
        qualitySeg.setTitleTextAttributes([.foregroundColor: UIColor.white], for: .normal)
        qualitySeg.backgroundColor = fieldBg

        autoSwitch.isOn = defaults.object(forKey: "auto") as? Bool ?? true
        autoSwitch.onTintColor = mintColor
        autoOffSwitch.isOn = defaults.bool(forKey: "autoOff")
        autoOffSwitch.onTintColor = mintColor

        let swRow = UIStackView(arrangedSubviews: [
            makeSwitchItem("启动连接", autoSwitch),
            makeSwitchItem("连接熄屏", autoOffSwitch),
        ])
        swRow.axis = .horizontal
        swRow.distribution = .fillEqually
        swRow.spacing = 12

        let connectBtn = makeMainButton("连接屏幕", bg: mintColor, fg: darkText)
        connectBtn.addTarget(self, action: #selector(connect), for: .touchUpInside)

        let webBtn = makeMainButton("Carrot :7000", bg: UIColor(red: 30 / 255, green: 61 / 255, blue: 78 / 255, alpha: 1), fg: mintColor)
        webBtn.addTarget(self, action: #selector(openCarrot), for: .touchUpInside)

        let actions = UIStackView(arrangedSubviews: [connectBtn, webBtn])
        actions.axis = .horizontal
        actions.distribution = .fillEqually
        actions.spacing = 10
        actions.heightAnchor.constraint(equalToConstant: 48).isActive = true

        let tip = UILabel()
        tip.text = "投屏时可点右上角「熄屏」关闭 C3 屏幕，断开或触摸 C3 自动亮屏。"
        tip.textColor = .lightGray
        tip.font = .systemFont(ofSize: 12)
        tip.numberOfLines = 0

        for v in [title, statusLabel, ipRow, note, qualitySeg, swRow, actions, tip] {
            stack.addArrangedSubview(v)
        }

        NSLayoutConstraint.activate([
            stack.centerYAnchor.constraint(equalTo: panel.frameLayoutGuide.centerYAnchor),
            stack.centerXAnchor.constraint(equalTo: panel.frameLayoutGuide.centerXAnchor),
            stack.widthAnchor.constraint(lessThanOrEqualToConstant: 480),
            stack.widthAnchor.constraint(equalTo: panel.frameLayoutGuide.widthAnchor, constant: -40).withPriority(.defaultHigh),
        ])
    }

    private func makeMainButton(_ title: String, bg: UIColor, fg: UIColor) -> UIButton {
        let b = UIButton(type: .system)
        b.setTitle(title, for: .normal)
        b.setTitleColor(fg, for: .normal)
        b.backgroundColor = bg
        b.titleLabel?.font = .systemFont(ofSize: 16, weight: .semibold)
        b.layer.cornerRadius = 12
        return b
    }

    private func makeSwitchItem(_ text: String, _ sw: UISwitch) -> UIStackView {
        let lbl = UILabel()
        lbl.text = text
        lbl.textColor = .white
        lbl.font = .systemFont(ofSize: 15)
        let row = UIStackView(arrangedSubviews: [lbl, sw])
        row.axis = .horizontal
        row.alignment = .center
        row.spacing = 8
        return row
    }

    func textFieldShouldReturn(_ textField: UITextField) -> Bool {
        connect()
        return true
    }

    @objc private func discover() {
        stopSearch()
        statusLabel.text = "正在查找附近的 C3…"
        let b = NetServiceBrowser()
        b.delegate = self
        b.searchForServices(ofType: "_c3mirror._tcp.", inDomain: "local.")
        browser = b
        DispatchQueue.main.asyncAfter(deadline: .now() + 5) { [weak self] in
            guard let self, self.browser === b else { return }
            self.stopSearch()
            self.statusLabel.text = "未发现设备，请手动输入 IP"
        }
    }

    private func stopSearch() {
        browser?.stop()
        browser = nil
        resolving.forEach { $0.stop() }
        resolving.removeAll()
    }

    func netServiceBrowser(_ browser: NetServiceBrowser, didFind service: NetService, moreComing: Bool) {
        guard service.name.hasPrefix("C3 Mirror") else { return }
        service.delegate = self
        resolving.append(service)
        service.resolve(withTimeout: 4)
    }

    func netServiceDidResolveAddress(_ sender: NetService) {
        guard let addrs = sender.addresses else { return }
        for data in addrs {
            var ipBuf = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            let ok = data.withUnsafeBytes { raw -> Bool in
                guard let sa = raw.baseAddress?.assumingMemoryBound(to: sockaddr.self) else { return false }
                if sa.pointee.sa_family != UInt8(AF_INET) { return false }
                return getnameinfo(sa, socklen_t(data.count), &ipBuf, socklen_t(ipBuf.count), nil, 0, NI_NUMERICHOST) == 0
            }
            if ok {
                let ip = String(cString: ipBuf)
                if isLocalIPv4(ip) {
                    hostField.text = ip
                    statusLabel.text = "已发现 C3，请点击连接屏幕"
                    stopSearch()
                    break
                }
            }
        }
    }

    @objc private func openCarrot() {
        let ip = (hostField.text ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        guard isLocalIPv4(ip) else {
            statusLabel.text = "请先输入 C3 的局域网 IP"
            return
        }
        stopSearch()
        defaults.set(ip, forKey: "webHost")
        let vc = CarrotViewController(host: ip)
        vc.modalPresentationStyle = .fullScreen
        present(vc, animated: true)
    }

    @objc private func toggleAudio() {
        muted.toggle()
        audioPill.setTitle(muted ? "静音" : "声音", for: .normal)
        audioPill.setTitleColor(muted ? .lightGray : mintColor, for: .normal)
        client?.sendMuted(muted)
    }

    @objc private func toggleScreenOff() {
        guard let c = client, !connecting else { return }
        let next = !screenOff
        updateScreenBtn(next)
        c.sendScreenOff(next)
    }

    private func updateScreenBtn(_ off: Bool) {
        screenOff = off
        if off {
            stylePill(screenPill, title: "亮屏", fg: darkText, bg: mintColor)
        } else {
            stylePill(screenPill, title: "熄屏", fg: mintColor, bg: pillBg)
        }
    }

    @objc private func onDisconnectTap() {
        showPanel("已断开，可重新连接")
    }

    @objc private func connect() {
        stopSearch()
        view.endEditing(true)
        let ip = (hostField.text ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        guard isLocalIPv4(ip) else {
            showPanel("请检查 C3 的局域网 IPv4 地址")
            return
        }
        disconnect()
        wanted = true
        connecting = true
        pendingVideo = 0
        mode = ""
        lastFrame = 0
        lastBeat = CACurrentMediaTime()
        updateScreenBtn(false)
        panel.isHidden = true
        cover.isHidden = false
        UIApplication.shared.isIdleTimerDisabled = true
        setNeedsUpdateOfHomeIndicatorAutoHidden()
        badgePill.setTitle("正在连接  ×", for: .normal)

        let q = qualitySeg.selectedSegmentIndex
        let c = StreamClient(
            host: ip,
            quality: q,
            clientId: clientId,
            initialScreenOff: autoOffSwitch.isOn,
            decoder: decoder,
            audio: audio,
            onStatus: { [weak self] value, off in
                guard let self else { return }
                switch value {
                case "retry": self.retry()
                case "busy": self.showPanel("C3 正在投屏，请先断开原设备再连接")
                case "auth": self.showPanel("证书校验失败，请确认连接到本机 C3")
                case "touch", "menu", "view", "sleep":
                    if self.connecting {
                        self.defaults.set(ip, forKey: "host")
                        self.defaults.set(q, forKey: "quality")
                        self.defaults.set(self.autoSwitch.isOn, forKey: "auto")
                        self.defaults.set(self.autoOffSwitch.isOn, forKey: "autoOff")
                    }
                    self.connecting = false
                    self.lastBeat = CACurrentMediaTime()
                    self.mode = value
                    self.updateScreenBtn(off)
                    if value != "touch" && value != "menu" { self.cancelGesture() }
                default:
                    break
                }
            },
            onFrame: { [weak self] in
                guard let self else { return }
                self.lastFrame = CACurrentMediaTime()
                if !self.cover.isHidden {
                    self.cover.isHidden = true
                }
            }
        )
        client = c
        c.start()
        watchTimer = Timer.scheduledTimer(withTimeInterval: 0.2, repeats: true) { [weak self] _ in
            self?.tickWatch()
        }
    }

    private func tickWatch() {
        let now = CACurrentMediaTime()
        if now - lastBeat > (connecting ? 12.0 : 3.5) {
            retry()
            return
        }
        if !connecting {
            let stale = now - lastFrame > 0.85
            if stale && mode != "sleep" {
                if pendingVideo == 0 { pendingVideo = now }
                if now - pendingVideo > 6.5 { retry(); return }
            } else {
                pendingVideo = 0
            }
            if stale || mode == "sleep" {
                cover.isHidden = false
                cancelGesture()
            } else {
                cover.isHidden = true
            }
            if mode == "sleep" { badgePill.setTitle("等待 C3 亮屏  ×", for: .normal) }
            else if stale { badgePill.setTitle("等待画面  ×", for: .normal) }
            else if mode == "menu" { badgePill.setTitle("菜单浏览  ×", for: .normal) }
            else if mode == "touch" { badgePill.setTitle("可操作  ×", for: .normal) }
            else { badgePill.setTitle("只读  ×", for: .normal) }
        }
    }

    private func retry() {
        disconnect()
        badgePill.setTitle("连接中断，正在重连  ×", for: .normal)
        let work = DispatchWorkItem { [weak self] in
            guard let self, self.wanted, self.active else { return }
            self.connect()
        }
        reconnectWork = work
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.0, execute: work)
    }

    private func disconnect() {
        watchTimer?.invalidate()
        watchTimer = nil
        reconnectWork?.cancel()
        reconnectWork = nil
        cancelGesture()
        client?.close()
        client = nil
        cover.isHidden = false
        mode = ""
        updateScreenBtn(false)
    }

    private func showPanel(_ msg: String) {
        wanted = false
        disconnect()
        panel.isHidden = false
        statusLabel.text = msg
        UIApplication.shared.isIdleTimerDisabled = false
        setNeedsUpdateOfHomeIndicatorAutoHidden()
    }

    private func cancelGesture() {
        if finger {
            client?.sendTouch(kind: 3, x: 0, y: 0)
        }
        finger = false
        holdTimer?.invalidate()
        holdTimer = nil
    }

    private func handleTouch(kind: Int, x: Float, y: Float) {
        guard (mode == "touch" || mode == "menu"), CACurrentMediaTime() - lastFrame <= 0.5 else {
            cancelGesture()
            return
        }
        tx = x
        ty = y
        switch kind {
        case 0:
            finger = true
            client?.sendTouch(kind: 0, x: x, y: y)
            holdTimer?.invalidate()
            holdTimer = Timer.scheduledTimer(withTimeInterval: 0.16, repeats: true) { [weak self] _ in
                guard let self, self.finger else { return }
                self.client?.sendTouch(kind: 1, x: self.tx, y: self.ty)
            }
        case 1:
            if finger { client?.sendTouch(kind: 1, x: x, y: y) }
        case 2:
            if finger {
                client?.sendTouch(kind: 2, x: x, y: y)
                finger = false
                holdTimer?.invalidate()
                holdTimer = nil
            }
        default:
            cancelGesture()
        }
    }

    @objc private func onActive() {
        active = true
        if wanted && client == nil { connect() }
    }

    @objc private func onBackground() {
        active = false
        stopSearch()
        disconnect()
    }
}

private extension NSLayoutConstraint {
    func withPriority(_ p: UILayoutPriority) -> NSLayoutConstraint {
        priority = p
        return self
    }
}

@main
final class AppDelegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?

    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        let win = UIWindow(frame: UIScreen.main.bounds)
        win.rootViewController = MainViewController()
        win.makeKeyAndVisible()
        window = win
        return true
    }
}
