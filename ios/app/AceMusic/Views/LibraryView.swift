import SwiftUI

struct LibraryView: View {
    @EnvironmentObject private var store: SongStore
    @EnvironmentObject private var player: FilePlayer

    var body: some View {
        List {
            if store.songs.isEmpty {
                ContentUnavailableView("아직 노래가 없습니다", systemImage: "music.note",
                                       description: Text("만들기에서 첫 노래를 만들어 보세요."))
            }
            ForEach(store.songs) { song in
                NavigationLink(value: song) {
                    HStack {
                        Button { player.toggle(song.audio) } label: {
                            Image(systemName: player.playingURL == song.audio ? "stop.circle.fill" : "play.circle.fill")
                                .font(.title)
                        }
                        .buttonStyle(.borderless)
                        VStack(alignment: .leading) {
                            Text(song.title).font(.headline)
                            Text("\(song.created.formatted(date: .abbreviated, time: .shortened)) · \(Int(song.seconds))초 · 시드 \(song.seed)")
                                .font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
                .swipeActions {
                    Button(role: .destructive) { store.delete(song) } label: { Label("삭제", systemImage: "trash") }
                }
            }
        }
        .navigationTitle("보관함")
        .navigationDestination(for: Song.self) { SongDetailView(song: $0) }
    }
}

struct SongDetailView: View {
    let song: Song
    @EnvironmentObject private var player: FilePlayer

    var body: some View {
        Form {
            Section {
                Button { player.toggle(song.audio) } label: {
                    Label(player.playingURL == song.audio ? "멈춤" : "재생",
                          systemImage: player.playingURL == song.audio ? "stop.fill" : "play.fill")
                }
                ShareLink(item: song.audio) { Label("WAV 공유", systemImage: "square.and.arrow.up") }
            }
            Section("설명") { Text(song.caption) }
            if !song.lyrics.isEmpty { Section("가사") { Text(song.lyrics).font(.body.monospaced()) } }
            if !song.metadata.isEmpty {
                Section("계획") {
                    ForEach(song.metadata.keys.sorted(), id: \.self) { key in
                        LabeledContent(key, value: song.metadata[key] ?? "")
                    }
                }
            }
            if !song.abc.isEmpty {
                Section("악보 (ABC)") { Text(song.abc).font(.caption.monospaced()).textSelection(.enabled) }
            }
        }
        .navigationTitle(song.title)
    }
}
