import SwiftUI

/// The conversation, by chapter; each chapter can be played from its start.
struct TranscriptView: View {
    @Environment(FeedStore.self) private var store
    @Environment(AudioPlayer.self) private var player
    let episode: Episode
    @State private var transcript: Transcript?
    @State private var error: String?

    var body: some View {
        Group {
            if let transcript {
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 22) {
                        ForEach(Array(transcript.segments.enumerated()), id: \.offset) { i, segment in
                            segmentView(segment, index: i)
                        }
                    }
                    .padding(20)
                }
            } else if let error {
                ContentUnavailableView("Transcript unavailable", systemImage: "text.quote",
                                       description: Text(error))
            } else {
                ProgressView()
            }
        }
        .paperBackground()
        .navigationTitle("Transcript")
        .navigationBarTitleDisplayMode(.inline)
        .task {
            do { transcript = try await store.transcript(for: episode) }
            catch { self.error = (error as? FeedError)?.message ?? error.localizedDescription }
        }
    }

    private func segmentView(_ segment: Transcript.Segment, index: Int) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text(segment.title)
                    .font(.headline)
                    .fontDesign(.serif)
                    .foregroundStyle(Color.ink)
                Spacer()
                if let chapter = chapter(for: segment, index: index) {
                    Button {
                        player.play(episode, from: chapter.startS)
                    } label: {
                        Image(systemName: "play.circle.fill").font(.title2)
                            .foregroundStyle(Color.leafDeep)
                    }
                    .buttonStyle(.borderless)
                }
            }
            ForEach(Array(segment.turns.enumerated()), id: \.offset) { _, turn in
                TurnRow(turn: turn, isFirstHost: turn.speaker == firstSpeaker)
            }
        }
        .padding(16)
        .inkCard(blob: index.isMultiple(of: 2) ? .blush : .leaf)
    }

    private var firstSpeaker: String? { transcript?.segments.first?.turns.first?.speaker }

    private func chapter(for segment: Transcript.Segment, index: Int) -> Chapter? {
        let chapters = episode.allChapters
        if let id = segment.paperId { return chapters.first { $0.paperId == id } }
        return chapters.first { $0.title == segment.title } ?? (index < chapters.count ? chapters[index] : nil)
    }
}

struct TurnRow: View {
    let turn: Transcript.Turn
    let isFirstHost: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(turn.speaker)
                .font(.caption.weight(.heavy))
                .textCase(.uppercase)
                .foregroundStyle(isFirstHost ? Color.leafDeep : Color.plum)
            Text(turn.text)
                .font(.callout)
                .foregroundStyle(Color.ink)
        }
    }
}

#Preview {
    NavigationStack { TranscriptView(episode: Sample.episode) }
        .environment(FeedStore(feed: Sample.feed))
        .environment(AudioPlayer())
}
