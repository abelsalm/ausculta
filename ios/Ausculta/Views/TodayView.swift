import SwiftUI

/// The latest episode of each topic. With several topics, each is a foldable section.
struct TodayView: View {
    @Environment(FeedStore.self) private var store
    @State private var showGenerate = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 28) {
                GenerationStatus()
                if store.usingSample {
                    Label("Sample episodes: no feed is published yet.", systemImage: "info.circle")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
                if store.hasSections {
                    ForEach(Array(store.podcasts.enumerated()), id: \.element.id) { i, podcast in
                        if i > 0 { SquiggleLine(waves: 9, seed: Double(i), height: 18).padding(.horizontal, 30) }
                        topic(podcast)
                    }
                } else if let episode = store.latest {
                    EpisodeContent(episode: episode, missed: Downloads.missed(in: store.episodes))
                } else {
                    empty
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 20)
            .padding(.bottom, 32)
        }
        .paperBackground()
        .navigationTitle("Today")
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button("New episode", systemImage: "plus") { showGenerate = true }
            }
        }
        .sheet(isPresented: $showGenerate) { GenerateView().presentationBackground(Color.paper) }
        .refreshable { await store.refresh() }
        .overlay { if store.feed == nil && store.isLoading { ProgressView("Loading the feed…") } }
    }

    private func topic(_ podcast: Podcast) -> some View {
        let latest = store.latest(of: podcast)
        return TopicSection(podcast: podcast, page: "today",
                            subtitle: latest.map { "Latest: \(Fmt.relativeDay($0))" } ?? "No episode yet") {
            if let latest {
                EpisodeContent(episode: latest, missed: Downloads.missed(in: store.episodes(of: podcast)))
            }
        } folded: {
            if let latest {
                FoldedEpisode(episode: latest)
            }
        }
    }

    @ViewBuilder private var empty: some View {
        if !store.isLoading {
            ContentUnavailableView {
                Label("No episode yet", systemImage: "ear")
            } description: {
                Text(store.errorMessage ?? "The next one comes out tomorrow morning.")
            } actions: {
                Button("Try again") { Task { await store.refresh() } }
            }
        }
    }
}

/// What a folded topic still shows: its latest episode, playable in one tap.
struct FoldedEpisode: View {
    @Environment(AudioPlayer.self) private var player
    let episode: Episode

    var body: some View {
        let playing = player.isCurrent(episode) && player.isPlaying
        HStack(spacing: 12) {
            Button {
                player.playOrToggle(episode)
            } label: {
                Image(systemName: playing ? "pause.fill" : "play.fill")
                    .font(.headline)
                    .frame(width: 42, height: 42)
                    .contentTransition(.symbolEffect(.replace))
            }
            .buttonStyle(InkCircleButtonStyle())
            NavigationLink(value: episode) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(episode.title)
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(Color.ink)
                        .lineLimit(2)
                        .multilineTextAlignment(.leading)
                    HStack(spacing: 6) {
                        Text("\(Fmt.relativeDay(episode)) · \(Fmt.minutes(episode.durationS))")
                        ProgressPill(episode: episode)
                    }
                    .font(.caption)
                    .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .buttonStyle(.plain)
        }
        .padding(14)
        .downloadFog(episode, logoWidth: 90, showsLabel: false)
        .inkCard(blob: .leaf, radius: 18, offset: CGSize(width: 4, height: 5))
    }
}

#Preview {
    NavigationStack { TodayView().appDestinations() }
        .previewEnvironment()
}
