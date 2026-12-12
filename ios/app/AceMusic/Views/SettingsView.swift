import SwiftUI
import UniformTypeIdentifiers

struct SettingsView: View {
    @EnvironmentObject private var store: SongStore
    @State private var importing = false

    var body: some View {
        Form {
            Section {
                Text(store.modelStatus)
                Button("모델 폴더 가져오기…") { importing = true }
                Button("다시 확인") { store.refreshModelStatus() }
            } header: {
                Text("모델")
            } footer: {
                Text("Mac에서 ios/scripts/prepare_models.sh로 만든 폴더(lm.gguf, dit.gguf, decoder.gguf, 선택: drafter.gguf)를 고르면 앱 안으로 복사합니다. Finder의 파일 공유로 ACE Music › Models 폴더에 직접 넣어도 됩니다.")
            }
            Section {
                Toggle("단계별 로딩 (메모리 절약)", isOn: $store.settings.staged)
                Toggle("드래프터 사용 (텍스트 단계 가속)", isOn: $store.settings.useDrafter)
                Picker("루프 깊이", selection: $store.settings.loopDepth) {
                    Text("1 (빠름)").tag(1)
                    Text("2 (기본)").tag(2)
                    Text("3 (정밀)").tag(3)
                }
                Picker("컨텍스트", selection: $store.settings.context) {
                    Text("12k 토큰").tag(12288)
                    Text("16k 토큰").tag(16384)
                    Text("24k 토큰 (10분 곡)").tag(24576)
                }
            } header: {
                Text("엔진")
            } footer: {
                Text("단계별 로딩은 언어 모델을 끝낸 뒤 내려놓고 DiT와 디코더를 올립니다. 동시 재생(스트리밍)은 늦게 시작되지만 8 GB 기기에서도 들어갈 수 있습니다. 16 GB iPad Pro에서는 끄고 써 보세요. 컨텍스트는 곡 길이의 한계를 정합니다(음악 토큰 25개/초).")
            }
            Section("정보") {
                LabeledContent("코어", value: AceEngine.version)
                LabeledContent("기기 메모리", value: String(format: "%.0f GB", Double(ProcessInfo.processInfo.physicalMemory) / 1e9))
            }
        }
        .navigationTitle("설정 · 모델")
        .fileImporter(isPresented: $importing, allowedContentTypes: [.folder]) { result in
            if case .success(let url) = result {
                Task { await store.importModels(from: url) }
            }
        }
    }
}
