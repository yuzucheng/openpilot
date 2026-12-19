import AVFoundation
import CoreMedia
import CryptoKit
import Foundation
import Security
import UIKit

final class H264Decoder {
    let displayLayer = AVSampleBufferDisplayLayer()
    private var formatDesc: CMVideoFormatDescription?
    private var lastSPS = Data()
    private var lastPPS = Data()
    private let queue = DispatchQueue(label: "cn.c3.mirror.h264", qos: .userInteractive)

    init() {
        displayLayer.videoGravity = .resizeAspect
        displayLayer.backgroundColor = UIColor.black.cgColor
    }

    func reset() {
        queue.async { [weak self] in
            guard let self else { return }
            self.formatDesc = nil
            self.lastSPS.removeAll(keepingCapacity: false)
            self.lastPPS.removeAll(keepingCapacity: false)
            DispatchQueue.main.async {
                self.displayLayer.flushAndRemoveImage()
            }
        }
    }

    func decode(annexB: Data, onFrame: @escaping () -> Void) {
        queue.async { [weak self] in
            self?.decodeLocked(annexB: annexB, onFrame: onFrame)
        }
    }

    private func decodeLocked(annexB: Data, onFrame: @escaping () -> Void) {
        let nalus = splitAnnexB(annexB)
        if nalus.isEmpty { return }

        var sps: Data?
        var pps: Data?
        var slices: [Data] = []
        slices.reserveCapacity(nalus.count)

        for nalu in nalus {
            guard let first = nalu.first else { continue }
            let nalType = first & 0x1F
            if nalType == 7 {
                sps = nalu
            } else if nalType == 8 {
                pps = nalu
            } else if nalType == 1 || nalType == 5 {
                slices.append(nalu)
            }
        }

        if let s = sps, let p = pps, (formatDesc == nil || s != lastSPS || p != lastPPS) {
            if let desc = makeFormatDescription(sps: s, pps: p) {
                formatDesc = desc
                lastSPS = s
                lastPPS = p
            }
        }

        guard let fmt = formatDesc, !slices.isEmpty else { return }

        var avcc = Data()
        avcc.reserveCapacity(annexB.count + slices.count * 4)
        for slice in slices {
            var bigLen = UInt32(slice.count).bigEndian
            withUnsafeBytes(of: &bigLen) { avcc.append(contentsOf: $0) }
            avcc.append(slice)
        }

        var blockBuf: CMBlockBuffer?
        let status1 = CMBlockBufferCreateWithMemoryBlock(
            allocator: kCFAllocatorDefault,
            memoryBlock: nil,
            blockLength: avcc.count,
            blockAllocator: kCFAllocatorDefault,
            customBlockSource: nil,
            offsetToData: 0,
            dataLength: avcc.count,
            flags: 0,
            blockBufferOut: &blockBuf
        )
        guard status1 == kCMBlockBufferNoErr, let block = blockBuf else { return }

        let status2 = avcc.withUnsafeBytes { raw -> OSStatus in
            guard let base = raw.baseAddress else { return -1 }
            return CMBlockBufferReplaceDataBytes(
                with: base,
                blockBuffer: block,
                offsetIntoDestination: 0,
                dataLength: avcc.count
            )
        }
        guard status2 == kCMBlockBufferNoErr else { return }

        var sampleBuf: CMSampleBuffer?
        var sampleSize = avcc.count
        var timing = CMSampleTimingInfo(
            duration: .invalid,
            presentationTimeStamp: CMClockGetTime(CMClockGetHostTimeClock()),
            decodeTimeStamp: .invalid
        )
        let status3 = CMSampleBufferCreateReady(
            allocator: kCFAllocatorDefault,
            dataBuffer: block,
            formatDescription: fmt,
            sampleCount: 1,
            sampleTimingEntryCount: 1,
            sampleTimingArray: &timing,
            sampleSizeEntryCount: 1,
            sampleSizeArray: &sampleSize,
            sampleBufferOut: &sampleBuf
        )
        guard status3 == noErr, let sb = sampleBuf else { return }

        if let attachments = CMSampleBufferGetSampleAttachmentsArray(sb, createIfNecessary: true) {
            let dict = unsafeBitCast(CFArrayGetValueAtIndex(attachments, 0), to: CFMutableDictionary.self)
            CFDictionarySetValue(
                dict,
                Unmanaged.passUnretained(kCMSampleAttachmentKey_DisplayImmediately).toOpaque(),
                Unmanaged.passUnretained(kCFBooleanTrue).toOpaque()
            )
        }

        DispatchQueue.main.async { [weak self] in
            guard let self else { return }
            if self.displayLayer.status == .failed {
                self.displayLayer.flush()
            }
            self.displayLayer.enqueue(sb)
            onFrame()
        }
    }

    private func splitAnnexB(_ data: Data) -> [Data] {
        let count = data.count
        if count < 4 { return [] }
        var result: [Data] = []
        data.withUnsafeBytes { raw in
            guard let ptr = raw.bindMemory(to: UInt8.self).baseAddress else { return }
            var i = 0
            var naluStart = -1
            while i < count {
                var scLen = 0
                if i + 3 < count && ptr[i] == 0 && ptr[i + 1] == 0 && ptr[i + 2] == 0 && ptr[i + 3] == 1 {
                    scLen = 4
                } else if i + 2 < count && ptr[i] == 0 && ptr[i + 1] == 0 && ptr[i + 2] == 1 {
                    scLen = 3
                }
                if scLen > 0 {
                    if naluStart >= 0 && i > naluStart {
                        result.append(Data(bytes: ptr + naluStart, count: i - naluStart))
                    }
                    i += scLen
                    naluStart = i
                } else {
                    i += 1
                }
            }
            if naluStart >= 0 && count > naluStart {
                result.append(Data(bytes: ptr + naluStart, count: count - naluStart))
            }
        }
        return result
    }

    private func makeFormatDescription(sps: Data, pps: Data) -> CMVideoFormatDescription? {
        var desc: CMVideoFormatDescription?
        let status: OSStatus = sps.withUnsafeBytes { spsRaw in
            pps.withUnsafeBytes { ppsRaw in
                guard let spsPtr = spsRaw.bindMemory(to: UInt8.self).baseAddress,
                      let ppsPtr = ppsRaw.bindMemory(to: UInt8.self).baseAddress else {
                    return -1
                }
                let pointers: [UnsafePointer<UInt8>] = [spsPtr, ppsPtr]
                let sizes: [Int] = [sps.count, pps.count]
                return CMVideoFormatDescriptionCreateFromH264ParameterSets(
                    allocator: kCFAllocatorDefault,
                    parameterSetCount: 2,
                    parameterSetPointers: pointers,
                    parameterSetSizes: sizes,
                    nalUnitHeaderLength: 4,
                    formatDescriptionOut: &desc
                )
            }
        }
        return status == noErr ? desc : nil
    }
}

final class AudioPlayer {
    private let engine = AVAudioEngine()
    private let player = AVAudioPlayerNode()
    private var format: AVAudioFormat?
    private var currentRate = 0
    private let queue = DispatchQueue(label: "cn.c3.mirror.audio", qos: .userInteractive)
    var muted = false

    func play(pcm16: Data, sampleRate: Int) {
        guard !muted, sampleRate >= 8000, sampleRate <= 96000, pcm16.count >= 2 else { return }
        queue.async { [weak self] in
            self?.playLocked(pcm16: pcm16, sampleRate: sampleRate)
        }
    }

    private func playLocked(pcm16: Data, sampleRate: Int) {
        if format == nil || currentRate != sampleRate {
            stopLocked()
            do {
                let session = AVAudioSession.sharedInstance()
                try session.setCategory(.playback, mode: .default, options: [.mixWithOthers])
                try session.setPreferredIOBufferDuration(0.01)
                try session.setActive(true)
            } catch {}
            guard let fmt = AVAudioFormat(standardFormatWithSampleRate: Double(sampleRate), channels: 1) else { return }
            engine.attach(player)
            engine.connect(player, to: engine.mainMixerNode, format: fmt)
            do {
                try engine.start()
                player.play()
                format = fmt
                currentRate = sampleRate
            } catch {
                return
            }
        }
        guard let fmt = format else { return }
        let frameCount = pcm16.count / 2
        guard let buf = AVAudioPCMBuffer(pcmFormat: fmt, frameCapacity: AVAudioFrameCount(frameCount)),
              let dst = buf.floatChannelData?[0] else { return }
        buf.frameLength = AVAudioFrameCount(frameCount)
        pcm16.withUnsafeBytes { raw in
            let src = raw.bindMemory(to: Int16.self)
            for i in 0..<frameCount {
                dst[i] = Float(Int16(littleEndian: src[i])) / 32768.0
            }
        }
        if !engine.isRunning {
            try? engine.start()
            player.play()
        }
        player.scheduleBuffer(buf, completionHandler: nil)
    }

    func stop() {
        queue.async { [weak self] in
            self?.stopLocked()
        }
    }

    private func stopLocked() {
        player.stop()
        if engine.isRunning {
            engine.stop()
        }
        if format != nil {
            engine.detach(player)
            format = nil
            currentRate = 0
        }
    }
}

final class StreamClient: NSObject, URLSessionWebSocketDelegate, URLSessionDelegate {
    private static let pinLock = NSLock()
    private var pendingPin: String?
    private var pinKey: String { "tls." + host }

    private let host: String
    private let quality: Int
    private let clientId: String
    private let initialScreenOff: Bool
    private let decoder: H264Decoder
    private let audio: AudioPlayer
    private let onStatus: (String, Bool) -> Void
    private let onFrame: () -> Void

    private var session: URLSession?
    private var task: URLSessionWebSocketTask?
    private var closed = false
    private var stamp = ""

    init(host: String, quality: Int, clientId: String, initialScreenOff: Bool,
         decoder: H264Decoder, audio: AudioPlayer,
         onStatus: @escaping (String, Bool) -> Void, onFrame: @escaping () -> Void) {
        self.host = host
        self.quality = quality
        self.clientId = clientId
        self.initialScreenOff = initialScreenOff
        self.decoder = decoder
        self.audio = audio
        self.onStatus = onStatus
        self.onFrame = onFrame
        super.init()
    }

    func start() {
        guard let url = URL(string: "wss://\(host):8743/stream?q=\(quality)&id=\(clientId)") else {
            notifyStatus("retry", false)
            return
        }
        let cfg = URLSessionConfiguration.ephemeral
        cfg.waitsForConnectivity = false
        cfg.timeoutIntervalForRequest = 6
        cfg.timeoutIntervalForResource = 0
        let s = URLSession(configuration: cfg, delegate: self, delegateQueue: nil)
        session = s
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 6)
        req.networkServiceType = .responsiveData
        let t = s.webSocketTask(with: req)
        t.maximumMessageSize = 4 * 1024 * 1024
        task = t
        t.resume()
        receiveNext()
    }

    private func notifyStatus(_ mode: String, _ off: Bool) {
        DispatchQueue.main.async { [weak self] in
            guard let self, !self.closed else { return }
            self.onStatus(mode, off)
        }
    }

    private func receiveNext() {
        task?.receive { [weak self] result in
            guard let self, !self.closed else { return }
            switch result {
            case .success(let message):
                switch message {
                case .data(let data):
                    self.handleBinary(data)
                case .string(let text):
                    self.handleText(text)
                @unknown default:
                    break
                }
                self.receiveNext()
            case .failure:
                let code = (self.task?.response as? HTTPURLResponse)?.statusCode ?? 0
                if code == 409 {
                    self.notifyStatus("busy", false)
                } else if code == 401 || code == 403 {
                    self.notifyStatus("auth", false)
                } else {
                    self.notifyStatus("retry", false)
                }
            }
        }
    }

    private func handleBinary(_ data: Data) {
        guard data.count > 4 else { return }
        let kind = data[0]
        if kind == 1 && data.count > 6 {
            let nalu = data.subdata(in: 6..<data.count)
            decoder.decode(annexB: nalu, onFrame: onFrame)
        } else if kind == 2 && data.count > 4 {
            let rate = (Int(data[2]) << 8) | Int(data[3])
            let pcm = data.subdata(in: 4..<data.count)
            audio.play(pcm16: pcm, sampleRate: rate)
        }
    }

    private func handleText(_ text: String) {
        let parts = text.split(separator: ":", omittingEmptySubsequences: false)
        let mode = parts.count > 0 ? String(parts[0]) : ""
        stamp = parts.count > 1 ? String(parts[1]) : ""
        let off = parts.count > 2 && parts[2] == "1"
        notifyStatus(mode, off)
    }

    func sendTouch(kind: Int, x: Float, y: Float) {
        guard !closed else { return }
        task?.send(.string("\(stamp):\(kind),\(x),\(y)")) { _ in }
    }

    func sendScreenOff(_ off: Bool) {
        guard !closed else { return }
        task?.send(.string(off ? "screen:0" : "screen:1")) { _ in }
    }

    func sendMuted(_ muted: Bool) {
        audio.muted = muted
        guard !closed else { return }
        task?.send(.string(muted ? "audio:0" : "audio:1")) { _ in }
    }

    func close() {
        if closed { return }
        closed = true
        task?.cancel(with: .normalClosure, reason: nil)
        task = nil
        session?.invalidateAndCancel()
        session = nil
        audio.stop()
        decoder.reset()
    }

    func urlSession(_ session: URLSession, webSocketTask: URLSessionWebSocketTask,
                    didOpenWithProtocol protocol: String?) {
        Self.pinLock.lock()
        let saved = UserDefaults.standard.string(forKey: pinKey)
        guard let pin = pendingPin, saved == nil || saved == pin else {
            Self.pinLock.unlock()
            webSocketTask.cancel(with: .policyViolation, reason: nil)
            notifyStatus("auth", false)
            return
        }
        UserDefaults.standard.set(pin, forKey: pinKey)
        Self.pinLock.unlock()
        if initialScreenOff {
            sendScreenOff(true)
        }
        if audio.muted {
            sendMuted(true)
        }
    }

    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              let trust = challenge.protectionSpace.serverTrust,
              let chain = SecTrustCopyCertificateChain(trust) as? [SecCertificate],
              let leaf = chain.first else {
            completionHandler(.cancelAuthenticationChallenge, nil)
            return
        }
        let der = SecCertificateCopyData(leaf) as Data
        let digest = SHA256.hash(data: der)
        let hex = digest.map { String(format: "%02x", $0) }.joined()
        let saved = UserDefaults.standard.string(forKey: pinKey)
        if challenge.protectionSpace.host == host && (saved == nil || saved == hex) {
            pendingPin = hex
            completionHandler(.useCredential, URLCredential(trust: trust))
        } else {
            notifyStatus("auth", false)
            completionHandler(.cancelAuthenticationChallenge, nil)
        }
    }
}
