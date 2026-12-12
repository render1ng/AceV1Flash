import SwiftUI

struct CreateView: View {
    @EnvironmentObject private var store: SongStore
    @AppStorage("caption") private var caption = ""
    @AppStorage("lyrics") private var lyrics = ""
    @State private var instrumental = false
    @State private var duration = 0.0
    @State private var bpm = 0.0
    @State private var keyscale = ""
    @State private var seedText = ""
    @State private var abc = true
    @State private var streaming = true

    var body: some View {
        HStack(alignment: .top, spacing: 0) {
            Form {
                Section("설명") {
                    TextField("장르, 분위기, 악기, 보컬…", text: $caption, axis: .vertical)
                        .lineLimit(2...5)
                }
                Section {
                    Toggle("연주곡 (가사 없음)", isOn: $instrumental)
                    if !instrumental {
                        TextEditor(text: $lyrics)
                            .frame(minHeight: 180)
                            .font(.body.monospaced())
                    }
                } header: {
                    Text("가사")
                } footer: {
                    Text("[verse], [chorus] 같은 구간 표시를 쓸 수 있습니다.")
                }
                Section("옵션") {
                    LabeledContent("길이") {
                        Stepper(duration == 0 ? "자동" : "\(Int(duration))초", value: $duration, in: 0...600, step: 10)
                    }
                    LabeledContent("BPM") {
                        Stepper(bpm == 0 ? "자동" : "\(Int(bpm))", value: $bpm, in: 0...240, step: 5)
                    }
                    TextField("조성 (예: C major, 비우면 자동)", text: $keyscale)
                    TextField("시드 (비우면 무작위)", text: $seedText).keyboardType(.numberPad)
                    Toggle("악보(ABC) 먼저 쓰기", isOn: $abc)
                    Toggle("만들면서 재생", isOn: $streaming)
                }
                Section {
                    if store.running {
                        Button(role: .destructive) { store.cancel() } label: {
                            Label("취소", systemImage: "stop.fill").frame(maxWidth: .infinity)
                        }
                    } else {
                        Button { start() } label: {
                            Label("노래 만들기", systemImage: "play.fill").frame(maxWidth: .infinity)
                        }
                        .disabled(caption.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    }
                }
            }
            .frame(maxWidth: 520)
            ProgressPanel()
        }
        .navigationTitle("만들기")
    }

    private func start() {
        var request = SongRequest(caption: caption)
        request.lyrics = instrumental ? "" : lyrics
        request.duration = duration
        request.bpm = bpm
        request.keyscale = keyscale.isEmpty ? nil : keyscale
        request.seed = Int64(seedText) ?? -1
        request.abc = abc
        request.streaming = streaming
        store.generate(request)
    }
}

struct ProgressPanel: View {
    @EnvironmentObject private var store: SongStore

    var body: some View {
        let progress = store.progress
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack {
                    if store.running { ProgressView().padding(.trailing, 4) }
                    Text(progress.phase.isEmpty ? "대기 중" : progress.phase).font(.headline)
                    Spacer()
                    if progress.tokens > 0 {
                        Text(String(format: "%d 토큰 · %.0f초", progress.tokens, progress.seconds))
                            .font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                    }
                }
                if !progress.plan.isEmpty {
                    GroupBox("계획") {
                        VStack(alignment: .leading, spacing: 4) {
                            ForEach(progress.plan.keys.sorted(), id: \.self) { key in
                                HStack(alignment: .top) {
                                    Text(key).foregroundStyle(.secondary).frame(width: 120, alignment: .leading)
                                    Text(progress.plan[key] ?? "")
                                }
                                .font(.callout)
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
                if !progress.abc.isEmpty {
                    GroupBox("악보 (ABC)") {
                        Text(progress.abc).font(.caption.monospaced()).textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
                if !progress.log.isEmpty {
                    GroupBox("기록") {
                        VStack(alignment: .leading) {
                            ForEach(Array(progress.log.enumerated()), id: \.offset) { Text($0.element) }
                        }
                        .font(.caption).frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
                if !store.running && !progress.phase.isEmpty {
                    Button("재생 멈춤") { store.stopPlayback() }
                }
            }
            .padding()
        }
        .frame(maxWidth: .infinity)
        .background(Color(.secondarySystemBackground))
    }
}
