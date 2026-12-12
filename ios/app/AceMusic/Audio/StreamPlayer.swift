import AVFoundation

/// Plays the song while it is being made. The core delivers committed 48 kHz interleaved
/// stereo pieces in order; each becomes an AVAudioPCMBuffer on one player node. Playback
/// starts once a little audio is queued, so a slow window does not stutter at the start.
final class StreamPlayer {
    static let sampleRate = 48_000.0
    private let engine = AVAudioEngine()
    private let node = AVAudioPlayerNode()
    private let format = AVAudioFormat(standardFormatWithSampleRate: StreamPlayer.sampleRate, channels: 2)!
    private var queuedFrames: Int64 = 0
    private var started = false
    private let lock = NSLock()
    /// Frames queued before playback starts.
    var prerollFrames: Int64 = 48_000

    init() {
        engine.attach(node)
        engine.connect(node, to: engine.mainMixerNode, format: format)
    }

    func reset() {
        lock.lock(); defer { lock.unlock() }
        node.stop()
        queuedFrames = 0
        started = false
    }

    /// Queues interleaved stereo samples.
    func enqueue(_ interleaved: [Float]) {
        let frames = interleaved.count / 2
        guard frames > 0, let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(frames)) else { return }
        buffer.frameLength = AVAudioFrameCount(frames)
        let left = buffer.floatChannelData![0], right = buffer.floatChannelData![1]
        interleaved.withUnsafeBufferPointer { samples in
            for i in 0..<frames {
                left[i] = samples[2 * i]
                right[i] = samples[2 * i + 1]
            }
        }
        lock.lock(); defer { lock.unlock() }
        do {
            if !engine.isRunning {
                try AVAudioSession.sharedInstance().setCategory(.playback, mode: .default)
                try AVAudioSession.sharedInstance().setActive(true)
                try engine.start()
            }
        } catch {
            return
        }
        node.scheduleBuffer(buffer)
        queuedFrames += Int64(frames)
        if !started && queuedFrames >= prerollFrames {
            node.play()
            started = true
        }
    }

    /// Starts playback of whatever is queued (the song ended before the preroll filled).
    func flush() {
        lock.lock(); defer { lock.unlock() }
        if !started && queuedFrames > 0 && engine.isRunning {
            node.play()
            started = true
        }
    }

    func stop() {
        reset()
        engine.stop()
    }

    var isPlaying: Bool { node.isPlaying }
}

/// Plays a finished song from its file.
final class FilePlayer: NSObject, ObservableObject, AVAudioPlayerDelegate {
    @Published private(set) var playingURL: URL?
    private var player: AVAudioPlayer?

    func toggle(_ url: URL) {
        if playingURL == url {
            stop()
            return
        }
        do {
            try AVAudioSession.sharedInstance().setCategory(.playback, mode: .default)
            try AVAudioSession.sharedInstance().setActive(true)
            player = try AVAudioPlayer(contentsOf: url)
            player?.delegate = self
            player?.play()
            playingURL = url
        } catch {
            playingURL = nil
        }
    }

    func stop() {
        player?.stop()
        player = nil
        playingURL = nil
    }

    func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
        playingURL = nil
    }
}

/// Writes 48 kHz stereo as a 16-bit WAV, a format every player and the Files app open.
enum WavWriter {
    static func write(_ interleaved: [Float], to url: URL) throws {
        var data = Data()
        let frames = interleaved.count / 2
        let bytes = UInt32(frames * 4)
        func u32(_ v: UInt32) { withUnsafeBytes(of: v.littleEndian) { data.append(contentsOf: $0) } }
        func u16(_ v: UInt16) { withUnsafeBytes(of: v.littleEndian) { data.append(contentsOf: $0) } }
        data.append(contentsOf: Array("RIFF".utf8)); u32(36 + bytes)
        data.append(contentsOf: Array("WAVE".utf8))
        data.append(contentsOf: Array("fmt ".utf8)); u32(16); u16(1); u16(2); u32(48_000); u32(48_000 * 4); u16(4); u16(16)
        data.append(contentsOf: Array("data".utf8)); u32(bytes)
        data.reserveCapacity(data.count + Int(bytes))
        var pcm = [Int16](repeating: 0, count: interleaved.count)
        for i in 0..<interleaved.count {
            pcm[i] = Int16(max(-1, min(1, interleaved[i])) * 32767)
        }
        pcm.withUnsafeBytes { data.append(contentsOf: $0) }  // little-endian on every iPad
        try data.write(to: url, options: .atomic)
    }
}
