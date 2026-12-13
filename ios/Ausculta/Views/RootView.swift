import SwiftUI

struct RootView: View {
    @Environment(AudioPlayer.self) private var player
    @State private var showPlayer = false

    var body: some View {
        TabView {
            Tab("Today", systemImage: "sun.horizon") {
                NavigationStack { TodayView() }
            }
            Tab("Episodes", systemImage: "square.stack") {
                NavigationStack { EpisodesView() }
            }
        }
        .tabBarMinimizeBehavior(.onScrollDown)
        .tabViewBottomAccessory(isEnabled: player.episode != nil) {
            MiniPlayer { showPlayer = true }
        }
        .sheet(isPresented: $showPlayer) {
            PlayerView()
        }
    }
}

#Preview {
    RootView()
        .environment(FeedStore(feed: Sample.feed))
        .environment(AudioPlayer())
}
