import SwiftUI

@main
struct AuscultaApp: App {
    @State private var store = FeedStore()
    @State private var player = AudioPlayer()
    @State private var downloads = Downloads()
    @State private var generator = Generator()
    @State private var ratings = Ratings()
    @Environment(\.scenePhase) private var scenePhase
    @State private var lastRefresh = Date.distantPast

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(store)
                .environment(player)
                .environment(downloads)
                .environment(generator)
                .environment(ratings)
                .task { await refresh() }
                // Whatever reloaded the feed (opening the app, pulling down, a finished run):
                // download the new audio.
                .onChange(of: store.feed) { downloads.sync(with: store) }
                .onChange(of: generator.completedRuns) { Task { await refresh() } }
                .onChange(of: scenePhase) { _, phase in
                    // Coming back to the app: look for a new episode (at most once a minute).
                    if phase == .active, Date.now.timeIntervalSince(lastRefresh) > 60 {
                        Task { await refresh() }
                    }
                }
        }
    }

    private func refresh() async {
        lastRefresh = .now
        await store.refresh()
        downloads.sync(with: store)     // also retries a download that failed
        await ratings.send()            // ratings given without a connection
        await generator.followActiveRun()
    }
}

extension View {
    /// Everything the views need, with the sample feed (for #Preview).
    func previewEnvironment() -> some View {
        environment(FeedStore(feed: Sample.feed))
            .environment(AudioPlayer())
            .environment(Downloads())
            .environment(Generator())
            .environment(Ratings())
    }
}
