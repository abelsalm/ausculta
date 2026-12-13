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
                List {
                    ForEach(Array(transcript.segments.enumerated()), id: \.offset) { i, segment in
                        Section {
                            ForEach(Array(segment.turns.enumerated()), id: \.offset) { _, turn in
                                TurnRow(turn: turn, isFirstHost: turn.speaker == firstSpeaker)
                            }
                        } header: {
                            HStack {
                                Text(segment.title)
                                Spacer()
                                if let chapter = chapter(for: segment, index: i) {
                                    Button {
                                        player.play(episode, from: chapter.startS)
                                    } label: {
                                        Image(systemName: "play.circle.fill").font(.title3)
                                    }
                                }
                            }
                        }
                    }
                }
                .listStyle(.plain)
            } else if let error {
                ContentUnavailableView("Transcript unavailable", systemImage: "text.quote",
                                       description: Text(error))
            } else {
                ProgressView()
            }
        }
        .navigationTitle("Transcript")
        .navigationBarTitleDisplayMode(.inline)
        .task {
            do { transcript = try await store.transcript(for: episode) }
            catch { self.error = (error as? FeedError)?.message ?? error.localizedDescription }
        }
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
                .font(.caption.weight(.bold))
                .foregroundStyle(isFirstHost ? AnyShapeStyle(.tint) : AnyShapeStyle(Color.indigo))
            Text(turn.text)
                .font(.callout)
        }
        .listRowSeparator(.hidden)
        .padding(.vertical, 2)
    }
}

#Preview {
    NavigationStack { TranscriptView(episode: Sample.episode) }
        .environment(FeedStore(feed: Sample.feed))
        .environment(AudioPlayer())
}
