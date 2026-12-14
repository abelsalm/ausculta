import SwiftUI

/// All episodes, newest first; one foldable section per topic when there are several.
struct EpisodesView: View {
    @Environment(FeedStore.self) private var store

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 26) {
                if store.hasSections {
                    ForEach(store.podcasts) { podcast in
                        let episodes = store.episodes(of: podcast)
                        TopicSection(podcast: podcast, page: "episodes",
                                     subtitle: "\(episodes.count) episode\(episodes.count == 1 ? "" : "s")") {
                            EpisodeList(episodes: episodes)
                        }
                    }
                } else {
                    EpisodeList(episodes: store.episodes)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 20)
            .padding(.vertical, 8)
            .padding(.bottom, 24)
        }
        .paperBackground()
        .navigationTitle("Episodes")
        .refreshable { await store.refresh() }
        .overlay {
            if store.episodes.isEmpty && !store.isLoading {
                ContentUnavailableView("No episodes", systemImage: "square.stack",
                                       description: Text(store.errorMessage ?? ""))
            }
        }
    }
}

/// Episodes in one ink card, separated by thin lines.
struct EpisodeList: View {
    let episodes: [Episode]

    var body: some View {
        VStack(spacing: 0) {
            ForEach(episodes) { episode in
                NavigationLink(value: episode) {
                    EpisodeRow(episode: episode)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 12)
                        .contentShape(.rect)
                }
                .buttonStyle(.plain)
                if episode != episodes.last {
                    Rectangle().fill(Color.ink.opacity(0.15)).frame(height: 1).padding(.leading, 72)
                }
            }
        }
        .inkCard(blob: .leaf)
    }
}

struct EpisodeRow: View {
    @Environment(AudioPlayer.self) private var player
    let episode: Episode

    var body: some View {
        HStack(alignment: .top, spacing: 14) {
            VStack(spacing: 0) {
                Text(episode.date?.formatted(.dateTime.day()) ?? "")
                    .font(.title2.weight(.bold).monospacedDigit())
                    .fontDesign(.serif)
                Text(episode.date?.formatted(.dateTime.month(.abbreviated)) ?? "")
                    .font(.caption2.weight(.bold))
                    .textCase(.uppercase)
            }
            .foregroundStyle(Color.ink)
            .frame(width: 46, height: 50)
            .background(Color.blush, in: .rect(cornerRadius: 12))
            .overlay { RoundedRectangle(cornerRadius: 12).strokeBorder(Color.ink, lineWidth: 1.2) }

            VStack(alignment: .leading, spacing: 5) {
                Text(episode.title)
                    .font(.headline)
                    .fontDesign(.serif)
                    .foregroundStyle(Color.ink)
                    .lineLimit(2)
                Text(episode.papers.map(\.title).joined(separator: " · "))
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
                HStack(spacing: 8) {
                    if player.isCurrent(episode) && player.isPlaying {
                        Image(systemName: "waveform")
                            .symbolEffect(.variableColor.iterative)
                            .foregroundStyle(Color.leafDeep)
                    }
                    Text("\(Fmt.minutes(episode.durationS)) · \(episode.papers.count) paper\(episode.papers.count == 1 ? "" : "s")")
                    ProgressPill(episode: episode)
                }
                .font(.caption)
                .foregroundStyle(.secondary)
            }
            Spacer(minLength: 0)
            DownloadBadge(episode: episode)
                .padding(.top, 4)
            Image(systemName: "chevron.right")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(.tertiary)
                .padding(.top, 4)
        }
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
                .foregroundStyle(Color.leafDeep)
        } else if position > 5 {
            Text("\(Fmt.minutes(episode.durationS - position)) left")
                .foregroundStyle(Color.leafDeep)
        }
    }
}

#Preview {
    NavigationStack { EpisodesView().appDestinations() }
        .previewEnvironment()
}
