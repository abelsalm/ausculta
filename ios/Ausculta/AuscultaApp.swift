import SwiftUI

@main
struct AuscultaApp: App {
    @State private var store = FeedStore()
    @State private var player = AudioPlayer()

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(store)
                .environment(player)
                .task { await store.refresh() }
        }
    }
}
