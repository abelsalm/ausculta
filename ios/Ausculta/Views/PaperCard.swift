import SwiftUI

/// A picked paper: why it matters to you, the link to your Zotero library, links, play its chapter.
struct PaperCard: View {
    @Environment(AudioPlayer.self) private var player
    let episode: Episode
    let paper: Paper
    let number: Int

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 8) {
                Text("\(number)")
                    .font(.caption.weight(.heavy))
                    .foregroundStyle(Color.ink)
                    .frame(width: 24, height: 24)
                    .background(Color.leaf, in: .circle)
                    .overlay { Circle().strokeBorder(Color.ink, lineWidth: 1.2) }
                Tag(text: paper.sourceLabel, fill: .blush)
                switch paper.textRead {
                case "full": Tag(text: "Full paper", fill: .card)
                case "shortened": Tag(text: "Shortened", fill: .card)
                case "abstract": Tag(text: "Abstract only", fill: .card)
                default: EmptyView()
                }
                Spacer()
                if let chapter = episode.chapter(for: paper) {
                    Button {
                        player.play(episode, from: chapter.startS)
                    } label: {
                        Label(Fmt.clock(chapter.startS), systemImage: "play.circle.fill")
                            .font(.subheadline.weight(.semibold).monospacedDigit())
                            .foregroundStyle(Color.leafDeep)
                    }
                    .buttonStyle(.borderless)
                }
            }

            VStack(alignment: .leading, spacing: 4) {
                Text(paper.title)
                    .font(.headline)
                    .fontDesign(.serif)
                    .foregroundStyle(Color.ink)
                if !paper.authors.isEmpty {
                    Text(paper.shortAuthors)
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                }
            }

            VStack(alignment: .leading, spacing: 4) {
                Text("Why it matters to you")
                    .font(.caption.weight(.bold))
                    .foregroundStyle(Color.leafDeep)
                    .textCase(.uppercase)
                Text(paper.why)
                    .font(.callout)
                    .foregroundStyle(Color.ink)
            }

            if let anchor = paper.zoteroAnchor {
                AnchorView(anchor: anchor)
            }

            HStack(spacing: 10) {
                if let url = paper.url {
                    Link(destination: url) { Label("Abstract", systemImage: "doc.text") }
                }
                if let pdf = paper.pdfUrl {
                    Link(destination: pdf) { Label("PDF", systemImage: "arrow.down.doc") }
                }
                Spacer()
                ShareLink(item: paper.url ?? URL(string: "https://doi.org/\(paper.id)")!) {
                    Image(systemName: "square.and.arrow.up")
                }
            }
            .font(.subheadline.weight(.semibold))
            .buttonStyle(.bordered)
            .tint(Color.leafDeep)
            .controlSize(.small)
        }
        .padding(16)
        .inkCard(blob: .blush)
    }
}

/// "Connects to your library: Bryan 2024 — …" (or "already in your library").
struct AnchorView: View {
    let anchor: ZoteroAnchor

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: "books.vertical.fill")
                .foregroundStyle(Color.leafDeep)
            VStack(alignment: .leading, spacing: 2) {
                Text(anchor.samePaper == true ? "Already in your library" : "Connects to your library")
                    .font(.caption.weight(.bold))
                    .foregroundStyle(Color.ink)
                Text(anchor.citation.isEmpty ? anchor.title : "\(anchor.citation) — \(anchor.title)")
                    .font(.footnote)
                    .foregroundStyle(Color.ink.opacity(0.7))
                    .lineLimit(3)
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.leaf.opacity(0.3), in: .rect(cornerRadius: 12))
        .overlay {
            RoundedRectangle(cornerRadius: 12)
                .strokeBorder(Color.ink.opacity(0.6), style: StrokeStyle(lineWidth: 1, dash: [4, 3]))
        }
    }
}

#Preview {
    ScrollView {
        PaperCard(episode: Sample.episode, paper: Sample.episode.papers[0], number: 1)
            .padding()
    }
    .paperBackground()
    .previewEnvironment()
}
