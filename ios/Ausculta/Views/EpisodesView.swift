import SwiftUI

/// All episodes, newest first.
struct EpisodesView: View {
    @Environment(FeedStore.self) private var store
    @Environment(AudioPlayer.self) private var player

    var body: some View {
        List(store.episodes) { episode in
            NavigationLink(value: episode) {
                EpisodeRow(episode: episode)
            }
        }
        .listStyle(.plain)
        .navigationTitle("Episodes")
        .navigationDestination(for: Episode.self) { EpisodeView(episode: $0) }
        .refreshable { await store.refresh() }
        .overlay {
            if store.episodes.isEmpty && !store.isLoading {
                ContentUnavailableView("No episodes", systemImage: "square.stack",
                                       description: Text(store.errorMessage ?? ""))
            }
        }
    }
}

struct EpisodeRow: View {
    @Environment(AudioPlayer.self) private var player
    let episode: Episode

    var body: some View {
        HStack(alignment: .top, spacing: 14) {
            VStack(spacing: 2) {
                Text(episode.date?.formatted(.dateTime.day()) ?? "")
                    .font(.title2.weight(.semibold).monospacedDigit())
                Text(episode.date?.formatted(.dateTime.month(.abbreviated)) ?? "")
                    .font(.caption.weight(.medium))
                    .foregroundStyle(.secondary)
                    .textCase(.uppercase)
            }
            .frame(width: 44)

            VStack(alignment: .leading, spacing: 6) {
                Text(episode.title)
                    .font(.headline)
                    .lineLimit(2)
                Text(episode.papers.map(\.title).joined(separator: " · "))
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
                HStack(spacing: 8) {
                    if player.isCurrent(episode) && player.isPlaying {
                        Image(systemName: "waveform")
                            .symbolEffect(.variableColor.iterative)
                            .foregroundStyle(.tint)
                    }
                    Text("\(Fmt.minutes(episode.durationS)) · \(episode.papers.count) paper\(episode.papers.count == 1 ? "" : "s")")
                    ProgressPill(episode: episode)
                }
                .font(.caption)
                .foregroundStyle(.secondary)
            }
        }
        .padding(.vertical, 6)
    }
}

/// "Played" / "12 min left" for an episode that has been started.
struct ProgressPill: View {
    @Environment(AudioPlayer.self) private var player
    let episode: Episode

    var body: some View {
        let position = player.isCurrent(episode) ? player.currentTime : ListeningProgress.position(of: episode)
        if ListeningProgress.isFinished(episode) && position < 1 {
            Label("Played", systemImage: "checkmark")
                .labelStyle(.titleAndIcon)
                .foregroundStyle(.tint)
        } else if position > 5 {
            Text("\(Fmt.minutes(episode.durationS - position)) left")
                .foregroundStyle(.tint)
        }
    }
}

#Preview {
    NavigationStack { EpisodesView() }
        .environment(FeedStore(feed: Sample.feed))
        .environment(AudioPlayer())
}
