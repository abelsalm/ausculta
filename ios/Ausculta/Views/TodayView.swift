import SwiftUI

struct TodayView: View {
    @Environment(FeedStore.self) private var store

    var body: some View {
        Group {
            if let episode = store.latest {
                EpisodeView(episode: episode, isToday: true)
            } else if store.isLoading {
                ProgressView("Loading the feed…")
            } else {
                ContentUnavailableView {
                    Label("No episode yet", systemImage: "waveform.slash")
                } description: {
                    Text(store.errorMessage ?? "The next one comes out tomorrow morning.")
                } actions: {
                    Button("Try again") { Task { await store.refresh() } }
                }
            }
        }
        .refreshable { await store.refresh() }
    }
}

#Preview {
    NavigationStack { TodayView() }
        .environment(FeedStore(feed: Sample.feed))
        .environment(AudioPlayer())
}
