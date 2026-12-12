import SwiftUI

@main
struct AceMusicApp: App {
    @StateObject private var store = SongStore()
    @StateObject private var files = FilePlayer()

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environmentObject(store)
                .environmentObject(files)
        }
    }
}
