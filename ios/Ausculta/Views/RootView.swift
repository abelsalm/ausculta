import SwiftUI

struct RootView: View {
    @Environment(FeedStore.self) private var store
    @Environment(AudioPlayer.self) private var player
    @Environment(Downloads.self) private var downloads
    @State private var showPlayer = false
    @State private var tab = AppTab.today
    @State private var todayPath = NavigationPath()

    enum AppTab: Hashable { case today, episodes }

    var body: some View {
        TabView(selection: $tab) {
            Tab("Today", systemImage: "ear", value: AppTab.today) {
                NavigationStack(path: $todayPath) { TodayView().appDestinations() }
            }
            Tab("Episodes", systemImage: "square.stack", value: AppTab.episodes) {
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
        #if DEBUG
        .onChange(of: store.latest?.id, initial: true) { openDebugScreen() }
        #endif
    }

    #if DEBUG
    /// Screenshots: launch with `-screen episodes|player|top10|transcript|downloading` to open that screen
    /// on the latest episode (debug builds only).
    private func openDebugScreen() {
        guard let screen = UserDefaults.standard.string(forKey: "screen"),
              let latest = store.latest else { return }
        switch screen {
        case "episodes": tab = .episodes
        case "player":
            player.prepare(latest)
            showPlayer = true
        case "top10": todayPath.append(EpisodeLink.top10(latest))
        case "transcript": todayPath.append(EpisodeLink.transcript(latest))
        case "downloading": downloads.simulateDownloading(latest, progress: 0.55)
        default: break
        }
    }
    #endif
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
        .previewEnvironment()
}
