import SwiftUI

struct RootView: View {
    @Environment(AudioPlayer.self) private var player
    @State private var showPlayer = false

    var body: some View {
        TabView {
            Tab("Today", systemImage: "ear") {
                NavigationStack { TodayView().appDestinations() }
            }
            Tab("Episodes", systemImage: "square.stack") {
                NavigationStack { EpisodesView().appDestinations() }
            }
        }
        .tabBarMinimizeBehavior(.onScrollDown)
        .tabViewBottomAccessory(isEnabled: player.episode != nil) {
            MiniPlayer { showPlayer = true }
        }
        .sheet(isPresented: $showPlayer) {
            PlayerView()
                .presentationBackground(Color.paper)
        }
    }
}

extension View {
    /// Pages reachable from any tab.
    func appDestinations() -> some View {
        navigationDestination(for: Episode.self) { EpisodeView(episode: $0) }
            .navigationDestination(for: EpisodeLink.self) { link in
                switch link {
                case .top10(let e): Top10View(episode: e)
                case .transcript(let e): TranscriptView(episode: e)
                }
            }
    }
}

#Preview {
    RootView()
        .environment(FeedStore(feed: Sample.feed))
        .environment(AudioPlayer())
}
