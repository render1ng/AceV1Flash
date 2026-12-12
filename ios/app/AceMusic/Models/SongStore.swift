import Foundation
import SwiftUI
import UIKit

/// A finished song in the library: Documents/Songs/<id>/song.wav and song.json.
struct Song: Identifiable, Codable, Hashable {
    let id: UUID
    var caption: String
    var lyrics: String
    var created: Date
    var seed: Int64
    var seconds: Double
    var metadata: [String: String]
    var abc: String

    static var root: URL {
        let url = URL.documentsDirectory.appendingPathComponent("Songs", isDirectory: true)
        try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }
    var folder: URL { Song.root.appendingPathComponent(id.uuidString, isDirectory: true) }
    var audio: URL { folder.appendingPathComponent("song.wav") }
    var title: String {
        let line = caption.split(separator: "\n").first.map(String.init) ?? caption
        return line.count > 60 ? String(line.prefix(60)) + "…" : line
    }
}

/// What the screen shows about the running song.
struct Progress {
    var phase = ""
    var plan: [String: String] = [:]
    var abc = ""
    var tokens = 0
    var seconds = 0.0
    var log: [String] = []
}

@MainActor
final class SongStore: ObservableObject {
    @Published var songs: [Song] = []
    @Published var running = false
    @Published var progress = Progress()
    @Published var lastError: String?
    @Published var settings: EngineSettings {
        didSet {
            if settings != oldValue {
                save(settings)
                dropEngine()
            }
        }
    }
    @Published private(set) var modelStatus = ""

    private var engine: AceEngine?
    private let player = StreamPlayer()
    private let worker = WorkerThread()

    static var modelsFolder: URL {
        let url = URL.documentsDirectory.appendingPathComponent("Models", isDirectory: true)
        try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }
    var files: ModelFiles { ModelFiles(directory: SongStore.modelsFolder) }

    init() {
        if let data = UserDefaults.standard.data(forKey: "settings"),
           let saved = try? JSONDecoder().decode(EngineSettings.self, from: data) {
            settings = saved
        } else {
            settings = EngineSettings()
        }
        loadLibrary()
        refreshModelStatus()
        NotificationCenter.default.addObserver(forName: UIApplication.didReceiveMemoryWarningNotification,
                                               object: nil, queue: .main) { [weak self] _ in
            Task { @MainActor in self?.memoryWarning() }
        }
    }

    // MARK: models

    func refreshModelStatus() {
        let missing = files.missing
        if missing.isEmpty {
            let bytes = [files.lm, files.dit, files.decoder, files.drafter].compactMap {
                try? FileManager.default.attributesOfItem(atPath: $0.path)[.size] as? Int64
            }.reduce(0, +)
            modelStatus = String(format: "모델 준비됨 (%.1f GB)%@", Double(bytes) / 1e9,
                                 files.hasDrafter ? ", 드래프터 포함" : "")
        } else {
            modelStatus = "없는 파일: " + missing.joined(separator: ", ")
        }
    }

    /// Copies lm.gguf, dit.gguf, decoder.gguf and drafter.gguf from a folder picked in Files.
    func importModels(from folder: URL) async {
        let scoped = folder.startAccessingSecurityScopedResource()
        defer { if scoped { folder.stopAccessingSecurityScopedResource() } }
        dropEngine()
        modelStatus = "모델 복사 중…"
        let destination = SongStore.modelsFolder
        let result = await Task.detached { () -> String? in
            let manager = FileManager.default
            for name in ["lm.gguf", "drafter.gguf", "dit.gguf", "decoder.gguf", "manifest.json"] {
                let source = folder.appendingPathComponent(name)
                guard manager.fileExists(atPath: source.path) else { continue }
                let target = destination.appendingPathComponent(name)
                do {
                    try? manager.removeItem(at: target)
                    try manager.copyItem(at: source, to: target)
                } catch {
                    return "\(name): \(error.localizedDescription)"
                }
            }
            return nil
        }.value
        lastError = result
        refreshModelStatus()
    }

    private func makeEngine() throws -> AceEngine {
        if let engine { return engine }
        let missing = files.missing
        guard missing.isEmpty else {
            throw EngineError.message("모델 파일이 없습니다: \(missing.joined(separator: ", ")). 설정에서 모델 폴더를 가져오세요.")
        }
        let made = try AceEngine(files: files, settings: settings)
        engine = made
        return made
    }

    private func dropEngine() {
        guard !running else { return }
        engine = nil
    }

    private func memoryWarning() {
        if !running { engine?.unload() }
    }

    private func save(_ settings: EngineSettings) {
        if let data = try? JSONEncoder().encode(settings) {
            UserDefaults.standard.set(data, forKey: "settings")
        }
    }

    // MARK: generation

    func generate(_ request: SongRequest) {
        guard !running else { return }
        let engine: AceEngine
        do {
            engine = try makeEngine()
        } catch {
            lastError = error.localizedDescription
            return
        }
        running = true
        lastError = nil
        progress = Progress(phase: "준비 중")
        player.reset()
        let collector = PcmCollector()
        let player = self.player
        let started = Date()

        worker.run { [weak self] in
            var result: EngineEvent?
            let status = engine.generate(request) { event in
                switch event.type {
                case "pcm":
                    collector.append(event.pcm)
                    if request.streaming { player.enqueue(event.pcm) }
                case "result":
                    result = event
                default:
                    break
                }
                if event.type != "pcm" {
                    Task { @MainActor in self?.apply(event) }
                }
            }
            let samples = collector.take()
            if !request.streaming { player.enqueue(samples) }
            player.flush()
            Task { @MainActor in
                self?.finish(request: request, status: status, result: result, samples: samples,
                             seconds: Date().timeIntervalSince(started))
            }
        }
    }

    func cancel() { engine?.cancel() }

    func stopPlayback() { player.stop() }

    private func apply(_ event: EngineEvent) {
        switch event.type {
        case "loading":
            progress.phase = "\(event.string("model") ?? "") 모델 불러오는 중"
        case "loaded":
            progress.log.append(String(format: "%@ 모델 %.1f초", event.string("model") ?? "", event.number("seconds") ?? 0))
        case "metadata_preview", "metadata":
            if let metadata = event.object("metadata") { progress.plan = stringify(metadata) }
            progress.phase = event.type == "metadata" ? "악보·음악 토큰 작성 중" : "계획 작성 중"
        case "abc":
            progress.abc = event.string("text") ?? progress.abc
        case "lm_progress":
            progress.tokens = Int(event.number("tokens") ?? 0)
            progress.seconds = event.number("seconds") ?? 0
            progress.phase = "언어 모델: \(event.string("stage") ?? "")"
        case "dit":
            progress.phase = "DiT 렌더링"
        case "decoder":
            progress.phase = "오디오 디코딩"
        case "stage_handoff":
            progress.phase = "오디오 모델로 전환"
        case "retry", "warning":
            progress.log.append("\(event.type): \(event.string("message") ?? event.string("reason") ?? "")")
        case "error":
            lastError = event.string("message")
        default:
            break
        }
    }

    private func finish(request: SongRequest, status: Int32, result: EngineEvent?, samples: [Float], seconds: Double) {
        running = false
        progress.phase = status == 0 ? String(format: "완료 (%.0f초)", seconds) : status == 1 ? "취소됨" : "실패"
        guard status == 0, !samples.isEmpty else { return }
        let song = Song(id: UUID(), caption: request.caption, lyrics: request.lyrics, created: Date(),
                        seed: Int64(result?.number("seed") ?? Double(request.seed)),
                        seconds: Double(samples.count / 2) / StreamPlayer.sampleRate,
                        metadata: stringify(result?.object("metadata") ?? [:]),
                        abc: result?.string("abc") ?? "")
        do {
            try FileManager.default.createDirectory(at: song.folder, withIntermediateDirectories: true)
            try WavWriter.write(samples, to: song.audio)
            try JSONEncoder().encode(song).write(to: song.folder.appendingPathComponent("song.json"))
            songs.insert(song, at: 0)
        } catch {
            lastError = "저장 실패: \(error.localizedDescription)"
        }
    }

    // MARK: library

    func loadLibrary() {
        let manager = FileManager.default
        let folders = (try? manager.contentsOfDirectory(at: Song.root, includingPropertiesForKeys: nil)) ?? []
        songs = folders.compactMap { folder in
            guard let data = try? Data(contentsOf: folder.appendingPathComponent("song.json")) else { return nil }
            return try? JSONDecoder().decode(Song.self, from: data)
        }.sorted { $0.created > $1.created }
    }

    func delete(_ song: Song) {
        try? FileManager.default.removeItem(at: song.folder)
        songs.removeAll { $0.id == song.id }
    }
}

private func stringify(_ object: [String: Any]) -> [String: String] {
    object.reduce(into: [:]) { out, item in
        switch item.value {
        case let text as String: out[item.key] = text
        case let number as NSNumber: out[item.key] = number.stringValue
        case is NSNull: break
        default: out[item.key] = "\(item.value)"
        }
    }
}

/// Collects the song's samples from the engine's threads.
private final class PcmCollector: @unchecked Sendable {
    private var samples: [Float] = []
    private let lock = NSLock()
    func append(_ piece: [Float]) {
        lock.lock(); samples.append(contentsOf: piece); lock.unlock()
    }
    func take() -> [Float] {
        lock.lock(); defer { lock.unlock() }
        return samples
    }
}

/// A thread with a large stack: llama.cpp and ggml graph building recurse deeper than the
/// 512 KB a GCD worker thread gets.
final class WorkerThread: @unchecked Sendable {
    func run(_ body: @escaping @Sendable () -> Void) {
        let thread = Thread { body() }
        thread.stackSize = 16 << 20
        thread.qualityOfService = .userInitiated
        thread.name = "acemusic.generate"
        thread.start()
    }
}
