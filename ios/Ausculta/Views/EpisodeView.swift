import SwiftUI

/// One episode as a page (from the Episodes tab).
struct EpisodeView: View {
    @Environment(FeedStore.self) private var store
    let episode: Episode

    var body: some View {
        ScrollView {
            EpisodeContent(episode: episode, showTopic: store.hasSections)
                .padding(.horizontal, 20)
                .padding(.bottom, 32)
        }
        .paperBackground()
        .navigationTitle(Fmt.shortDay(episode))
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// The body of an episode: header, play button, paper cards, chapters, top 10 and transcript.
/// Used by EpisodeView and inside the Today sections.
struct EpisodeContent: View {
    @Environment(FeedStore.self) private var store
    let episode: Episode
    var showTopic = false
    /// Earlier episodes not played yet, listed under the play button (Today page).
    var missed: [Episode] = []

    var body: some View {
        VStack(alignment: .leading, spacing: 26) {
            VStack(alignment: .leading, spacing: 26) {
                header
                PlayButton(episode: episode)
            }
            .downloadFog(episode)
            if !missed.isEmpty {
                VStack(alignment: .leading, spacing: 12) {
                    SectionTitle("Not played yet")
                    EpisodeList(episodes: missed)
                }
            }
            papers
            chapters
            more
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                Text(Fmt.longDay(episode))
                    .font(.footnote.weight(.bold))
                    .textCase(.uppercase)
                    .foregroundStyle(Color.leafDeep)
                if showTopic, let podcast = store.podcast(of: episode) {
                    Tag(text: podcast.name, fill: .leaf)
                }
            }
            Text(episode.title)
                .font(.title.weight(.bold))
                .fontDesign(.serif)
                .foregroundStyle(Color.ink)
            Text("\(Fmt.minutes(episode.durationS)) · \(episode.papers.count) paper\(episode.papers.count == 1 ? "" : "s")")
                .font(.subheadline.weight(.medium))
                .foregroundStyle(.secondary)
            SquiggleLine(waves: 10, seed: Double(episode.episode.utf8.reduce(0) { $0 + Int($1) } % 7), height: 14)
                .frame(maxWidth: 220)
                .padding(.vertical, 2)
            Text(episode.summary)
                .font(.body)
                .foregroundStyle(Color.ink.opacity(0.75))
        }
    }

    private var papers: some View {
        VStack(alignment: .leading, spacing: 18) {
            SectionTitle("In this episode")
            ForEach(Array(episode.papers.enumerated()), id: \.element.id) { i, paper in
                PaperCard(episode: episode, paper: paper, number: i + 1)
            }
        }
    }

    @ViewBuilder private var chapters: some View {
        if !episode.allChapters.isEmpty {
            VStack(alignment: .leading, spacing: 12) {
                SectionTitle("Chapters")
                VStack(spacing: 0) {
                    ForEach(episode.allChapters) { chapter in
                        ChapterRow(episode: episode, chapter: chapter)
                        if chapter != episode.allChapters.last {
                            Rectangle().fill(Color.ink.opacity(0.15)).frame(height: 1).padding(.leading, 64)
                        }
                    }
                }
                .inkCard(blob: .leaf)
            }
        }
    }

    private var more: some View {
        VStack(spacing: 0) {
            NavigationLink(value: EpisodeLink.top10(episode)) {
                MoreRow(title: "Top 10 of the day", subtitle: "The best candidates, and why they were or weren't picked",
                        systemImage: "list.number")
            }
            Rectangle().fill(Color.ink.opacity(0.15)).frame(height: 1).padding(.leading, 56)
            NavigationLink(value: EpisodeLink.transcript(episode)) {
                MoreRow(title: "Transcript", subtitle: "The full conversation", systemImage: "text.quote")
            }
        }
        .buttonStyle(.plain)
        .inkCard(blob: .blush)
    }
}

enum EpisodeLink: Hashable {
    case top10(Episode)
    case transcript(Episode)
}

struct SectionTitle: View {
    let text: String
    init(_ text: String) { self.text = text }
    var body: some View {
        Text(text)
            .font(.title3.weight(.bold))
            .fontDesign(.serif)
            .foregroundStyle(Color.ink)
    }
}

/// Big play / pause / resume button with the listening progress.
struct PlayButton: View {
    @Environment(AudioPlayer.self) private var player
    let episode: Episode

    var body: some View {
        let current = player.isCurrent(episode)
        let playing = current && player.isPlaying
        let position = current ? player.currentTime : ListeningProgress.position(of: episode)
        let duration = current && player.duration > 0 ? player.duration : episode.durationS

        VStack(alignment: .leading, spacing: 14) {
            Button {
                player.playOrToggle(episode)
            } label: {
                Label(playing ? "Pause" : position > 5 ? "Resume · \(Fmt.minutes(duration - position)) left" : "Play episode",
                      systemImage: playing ? "pause.fill" : "play.fill")
                    .font(.headline)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 15)
                    .contentTransition(.symbolEffect(.replace))
            }
            .buttonStyle(InkButtonStyle())
            .disabled(episode.audioUrl == nil)

            if position > 5 {
                InkProgressBar(value: min(position / max(duration, 1), 1))
            }
        }
    }
}

/// Thin ink-outlined bar filled with leaf green.
struct InkProgressBar: View {
    let value: Double

    var body: some View {
        GeometryReader { geo in
            Capsule().fill(Color.card)
                .overlay(alignment: .leading) {
                    Capsule().fill(Color.leaf).frame(width: max(8, geo.size.width * value))
                }
                .overlay { Capsule().strokeBorder(Color.ink, lineWidth: 1.2) }
        }
        .frame(height: 8)
    }
}

struct ChapterRow: View {
    @Environment(AudioPlayer.self) private var player
    let episode: Episode
    let chapter: Chapter

    var body: some View {
        let isCurrent = player.isCurrent(episode) && player.currentChapter == chapter
        Button {
            player.play(episode, from: chapter.startS)
        } label: {
            HStack(spacing: 14) {
                Text(Fmt.clock(chapter.startS))
                    .font(.subheadline.weight(.medium).monospacedDigit())
                    .foregroundStyle(isCurrent ? Color.leafDeep : .secondary)
                    .frame(width: 50, alignment: .leading)
                Text(chapter.title)
                    .font(.subheadline.weight(isCurrent ? .bold : .regular))
                    .foregroundStyle(Color.ink)
                    .multilineTextAlignment(.leading)
                    .frame(maxWidth: .infinity, alignment: .leading)
                if isCurrent && player.isPlaying {
                    Image(systemName: "waveform")
                        .symbolEffect(.variableColor.iterative)
                        .foregroundStyle(Color.leafDeep)
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 12)
            .background(isCurrent ? Color.leaf.opacity(0.25) : .clear)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
    }
}

struct MoreRow: View {
    let title: String
    let subtitle: String
    let systemImage: String

    var body: some View {
        HStack(spacing: 14) {
            Image(systemName: systemImage)
                .font(.title3)
                .foregroundStyle(Color.leafDeep)
                .frame(width: 26)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.body.weight(.semibold)).foregroundStyle(Color.ink)
                Text(subtitle).font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            Image(systemName: "chevron.right")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(.tertiary)
        }
        .padding(16)
        .contentShape(.rect)
    }
}

#Preview {
    NavigationStack { EpisodeView(episode: Sample.episode).appDestinations() }
        .previewEnvironment()
}
