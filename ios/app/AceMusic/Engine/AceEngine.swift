import AceMusicCore
import Foundation
import NaturalLanguage

/// The four GGUF files ios/scripts/prepare_models.sh writes into one folder.
struct ModelFiles {
    let directory: URL
    var lm: URL { directory.appendingPathComponent("lm.gguf") }
    var drafter: URL { directory.appendingPathComponent("drafter.gguf") }
    var dit: URL { directory.appendingPathComponent("dit.gguf") }
    var decoder: URL { directory.appendingPathComponent("decoder.gguf") }

    var hasDrafter: Bool { FileManager.default.fileExists(atPath: drafter.path) }

    /// Names of required files that are missing.
    var missing: [String] {
        [lm, dit, decoder].filter { !FileManager.default.fileExists(atPath: $0.path) }.map(\.lastPathComponent)
    }
}

struct EngineSettings: Codable, Equatable {
    var staged = true          // one model set in memory at a time; needed on most iPads
    var loopDepth = 2
    var context = 16384
    var useDrafter = true
}

struct SongRequest {
    var caption: String
    var lyrics: String = ""
    var duration: Double = 0           // 0: the plan decides
    var bpm: Double = 0
    var keyscale: String? = nil
    var timesignature: String? = nil
    var seed: Int64 = -1
    var abc = true
    var streaming = true
    var sampler = "ab3"
}

/// One event from the C core: its type, parsed JSON and, for "pcm", the samples.
struct EngineEvent {
    let type: String
    let json: [String: Any]
    var pcm: [Float] = []
    var pcmBegin: Int64 = 0

    func string(_ key: String) -> String? { json[key] as? String }
    func number(_ key: String) -> Double? { (json[key] as? NSNumber)?.doubleValue }
    func object(_ key: String) -> [String: Any]? { json[key] as? [String: Any] }
}

enum EngineError: LocalizedError {
    case message(String)
    var errorDescription: String? {
        if case .message(let text) = self { return text }
        return nil
    }
}

/// The C engine. `generate` blocks, so call it off the main thread (SongStore runs it on a
/// dedicated thread); `cancel` and `unload` are safe from any thread.
final class AceEngine: @unchecked Sendable {
    private let handle: OpaquePointer
    let settings: EngineSettings

    init(files: ModelFiles, settings: EngineSettings) throws {
        self.settings = settings
        var config = am_config()
        am_config_defaults(&config)
        let lm = strdup(files.lm.path), dit = strdup(files.dit.path), decoder = strdup(files.decoder.path)
        let drafter = settings.useDrafter && files.hasDrafter ? strdup(files.drafter.path) : nil
        defer { free(lm); free(dit); free(decoder); free(drafter) }
        config.lm = UnsafePointer(lm)
        config.dit = UnsafePointer(dit)
        config.decoder = UnsafePointer(decoder)
        config.drafter = UnsafePointer(drafter)
        config.staged = settings.staged ? 1 : 0
        config.loop_depth = Int32(settings.loopDepth)
        config.context = Int32(settings.context)
        if drafter == nil { config.draft_text = 0 }

        var error = [CChar](repeating: 0, count: 512)
        guard let engine = am_engine_create(&config, &error, error.count) else {
            throw EngineError.message(String(cString: error))
        }
        handle = engine
        am_set_language_detector(handle, detectLanguage, nil)
    }

    deinit { am_engine_destroy(handle) }

    static var version: String { String(cString: am_version()) }

    func load() throws {
        var error = [CChar](repeating: 0, count: 512)
        if am_engine_load(handle, &error, error.count) != 0 {
            throw EngineError.message(String(cString: error))
        }
    }

    func unload() { am_engine_unload(handle) }
    func cancel() { am_cancel(handle) }

    /// Runs one song and returns 0 complete, 1 cancelled, -1 failed. Events arrive on the
    /// calling thread and on the language model's thread, one at a time.
    @discardableResult
    func generate(_ song: SongRequest, onEvent: @escaping (EngineEvent) -> Void) -> Int32 {
        var request = am_request()
        am_request_defaults(&request)
        var owned: [UnsafeMutablePointer<CChar>?] = []
        func c(_ text: String?) -> UnsafePointer<CChar>? {
            guard let text else { return nil }
            let pointer = strdup(text)
            owned.append(pointer)
            return UnsafePointer(pointer)
        }
        defer { owned.forEach { free($0) } }
        request.caption = c(song.caption)
        request.lyrics = c(song.lyrics)
        request.duration = song.duration
        request.bpm = song.bpm
        request.keyscale = c(song.keyscale?.isEmpty == false ? song.keyscale : nil)
        request.timesignature = c(song.timesignature?.isEmpty == false ? song.timesignature : nil)
        request.seed = song.seed
        request.abc = song.abc ? 1 : 0
        request.streaming = song.streaming ? 1 : 0
        request.sampler = c(song.sampler)

        let box = Unmanaged.passRetained(CallbackBox(onEvent))
        defer { box.release() }
        return am_generate(handle, &request, { user, event in
            guard let user, let event else { return }
            let box = Unmanaged<CallbackBox>.fromOpaque(user).takeUnretainedValue()
            let type = String(cString: event.pointee.type)
            let data = Data(String(cString: event.pointee.json).utf8)
            let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:]
            var item = EngineEvent(type: type, json: json)
            if let pcm = event.pointee.pcm, event.pointee.pcm_frames > 0 {
                item.pcm = Array(UnsafeBufferPointer(start: pcm, count: Int(event.pointee.pcm_frames) * 2))
                item.pcmBegin = event.pointee.pcm_begin
            }
            box.call(item)
        }, box.toOpaque())
    }

    static func setLog(_ log: @escaping (Int32, String) -> Void) {
        LogBox.shared.log = log
        am_set_log({ _, level, text in
            guard let text else { return }
            LogBox.shared.log?(level, String(cString: text))
        }, nil)
    }
}

private final class CallbackBox {
    let call: (EngineEvent) -> Void
    init(_ call: @escaping (EngineEvent) -> Void) { self.call = call }
}

private final class LogBox: @unchecked Sendable {
    static let shared = LogBox()
    var log: ((Int32, String) -> Void)?
}

/// NaturalLanguage stands in for py3langid. The core keeps a code only when it is one of the
/// DiT's training languages and otherwise falls back to its own script heuristic.
private let detectLanguage: am_language_fn = { _, text, out, size in
    guard let text, let out, size > 2 else { return 0 }
    let recognizer = NLLanguageRecognizer()
    recognizer.processString(String(cString: text))
    guard let language = recognizer.dominantLanguage, language != .undetermined else { return 0 }
    var code = language.rawValue.split(separator: "-").first.map(String.init) ?? language.rawValue
    if code == "no" { code = "nb" }
    let bytes = Array(code.utf8.prefix(size - 1))
    for (index, byte) in bytes.enumerated() { out[index] = CChar(bitPattern: byte) }
    out[bytes.count] = 0
    return 1
}
