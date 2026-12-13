import SwiftUI

/// One episode: header, play button, paper cards, chapters, links to the top 10 and transcript.
struct EpisodeView: View {
    @Environment(FeedStore.self) private var store
    @Environment(AudioPlayer.self) private var player
    let episode: Episode
    var isToday = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 28) {
                if store.usingSample {
                    Label("Sample episode: no feed is published yet.", systemImage: "info.circle")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
                header
                PlayButton(episode: episode)
                papers
                chapters
                more
            }
            .padding(.horizontal, 20)
            .padding(.bottom, 32)
        }
        .navigationTitle(isToday ? "Today" : Fmt.shortDay(episode))
        .navigationBarTitleDisplayMode(isToday ? .large : .inline)
        .navigationDestination(for: EpisodeLink.self) { link in
            switch link {
            case .top10(let e): Top10View(episode: e)
            case .transcript(let e): TranscriptView(episode: e)
            }
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(Fmt.longDay(episode))
                .font(.footnote.weight(.semibold))
                .textCase(.uppercase)
                .foregroundStyle(.tint)
            Text(episode.title)
                .font(.title.weight(.bold))
                .fontDesign(.serif)
            Text("\(Fmt.minutes(episode.durationS)) · \(episode.papers.count) paper\(episode.papers.count == 1 ? "" : "s")")
                .font(.subheadline)
                .foregroundStyle(.secondary)
            Text(episode.summary)
                .font(.body)
                .foregroundStyle(.secondary)
                .padding(.top, 4)
        }
    }

    private var papers: some View {
        VStack(alignment: .leading, spacing: 14) {
            SectionTitle("In this episode")
            ForEach(Array(episode.papers.enumerated()), id: \.element.id) { i, paper in
                PaperCard(episode: episode, paper: paper, number: i + 1)
            }
        }
    }

    @ViewBuilder private var chapters: some View {
        if !episode.allChapters.isEmpty {
            VStack(alignment: .leading, spacing: 8) {
                SectionTitle("Chapters")
                VStack(spacing: 0) {
                    ForEach(episode.allChapters) { chapter in
                        ChapterRow(episode: episode, chapter: chapter)
                        if chapter != episode.allChapters.last { Divider().padding(.leading, 64) }
                    }
                }
                .background(.background.secondary, in: .rect(cornerRadius: 20))
            }
        }
    }

    private var more: some View {
        VStack(spacing: 0) {
            NavigationLink(value: EpisodeLink.top10(episode)) {
                MoreRow(title: "Top 10 of the day", subtitle: "The best candidates, and why they were or weren't picked",
                        systemImage: "list.number")
            }
            Divider().padding(.leading, 56)
            NavigationLink(value: EpisodeLink.transcript(episode)) {
                MoreRow(title: "Transcript", subtitle: "The full conversation", systemImage: "text.quote")
            }
        }
        .buttonStyle(.plain)
        .background(.background.secondary, in: .rect(cornerRadius: 20))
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
        Text(text).font(.title3.weight(.semibold))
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

        VStack(alignment: .leading, spacing: 10) {
            Button {
                player.playOrToggle(episode)
            } label: {
                Label(playing ? "Pause" : position > 5 ? "Resume · \(Fmt.minutes(duration - position)) left" : "Play episode",
                      systemImage: playing ? "pause.fill" : "play.fill")
                    .font(.headline)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 6)
                    .contentTransition(.symbolEffect(.replace))
            }
            .buttonStyle(.glassProminent)
            .controlSize(.large)
            .disabled(episode.audioUrl == nil)

            if position > 5 {
                ProgressView(value: min(position / max(duration, 1), 1))
                    .tint(.accentColor)
            }
        }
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
                    .font(.subheadline.monospacedDigit())
                    .foregroundStyle(isCurrent ? AnyShapeStyle(.tint) : AnyShapeStyle(.secondary))
                    .frame(width: 50, alignment: .leading)
                Text(chapter.title)
                    .font(.subheadline.weight(isCurrent ? .semibold : .regular))
                    .multilineTextAlignment(.leading)
                    .frame(maxWidth: .infinity, alignment: .leading)
                if isCurrent && player.isPlaying {
                    Image(systemName: "waveform")
                        .symbolEffect(.variableColor.iterative)
                        .foregroundStyle(.tint)
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 12)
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
                .foregroundStyle(.tint)
                .frame(width: 26)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.body.weight(.medium))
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
    NavigationStack { EpisodeView(episode: Sample.episode) }
        .environment(FeedStore(feed: Sample.feed))
        .environment(AudioPlayer())
}
