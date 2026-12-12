import SwiftUI

struct ContentView: View {
    @EnvironmentObject private var store: SongStore
    @State private var selection: Section? = .create

    enum Section: Hashable { case create, library, settings }

    var body: some View {
        NavigationSplitView {
            List(selection: $selection) {
                Label("만들기", systemImage: "wand.and.stars").tag(Section.create)
                Label("보관함 (\(store.songs.count))", systemImage: "music.note.list").tag(Section.library)
                Label("설정 · 모델", systemImage: "gearshape").tag(Section.settings)
            }
            .navigationTitle("ACE Music")
        } detail: {
            NavigationStack {
                switch selection ?? .create {
                case .create: CreateView()
                case .library: LibraryView()
                case .settings: SettingsView()
                }
            }
        }
        .alert("오류", isPresented: Binding(get: { store.lastError != nil }, set: { if !$0 { store.lastError = nil } })) {
            Button("확인", role: .cancel) {}
        } message: {
            Text(store.lastError ?? "")
        }
    }
}
