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
                TurnRow(turn: turn, host: speakers.firstIndex(of: turn.speaker) ?? 0)
            }
        }
        .padding(16)
        .inkCard(blob: index.isMultiple(of: 2) ? .blush : .leaf)
    }

    /// The hosts, in the order they first speak.
    private var speakers: [String] {
        (transcript?.segments ?? []).flatMap(\.turns).map(\.speaker).reduce(into: []) {
            if !$0.contains($1) { $0.append($1) }
        }
    }

    private func chapter(for segment: Transcript.Segment, index: Int) -> Chapter? {
        let chapters = episode.allChapters
        if let id = segment.paperId { return chapters.first { $0.paperId == id } }
        return chapters.first { $0.title == segment.title } ?? (index < chapters.count ? chapters[index] : nil)
    }
}

struct TurnRow: View {
    let turn: Transcript.Turn
    /// 0, 1 or 2: each host has a colour.
    let host: Int

    private static let colors: [Color] = [.leafDeep, .plum, .ink]

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(turn.speaker)
                .font(.caption.weight(.heavy))
                .textCase(.uppercase)
                .foregroundStyle(Self.colors[host % Self.colors.count])
            Text(turn.text)
                .font(.callout)
                .foregroundStyle(Color.ink)
        }
    }
}

#Preview {
    NavigationStack { TranscriptView(episode: Sample.episode) }
        .previewEnvironment()
}
