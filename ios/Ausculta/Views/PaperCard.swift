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
                    .font(.caption.weight(.bold))
                    .frame(width: 22, height: 22)
                    .background(.tint.opacity(0.18), in: .circle)
                    .foregroundStyle(.tint)
                Text(paper.sourceLabel)
                    .font(.caption.weight(.semibold))
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background(.quaternary, in: .capsule)
                Spacer()
                if let chapter = episode.chapter(for: paper) {
                    Button {
                        player.play(episode, from: chapter.startS)
                    } label: {
                        Label(Fmt.clock(chapter.startS), systemImage: "play.circle.fill")
                            .font(.subheadline.weight(.medium).monospacedDigit())
                    }
                    .buttonStyle(.borderless)
                }
            }

            VStack(alignment: .leading, spacing: 4) {
                Text(paper.title)
                    .font(.headline)
                    .fontDesign(.serif)
                if !paper.authors.isEmpty {
                    Text(paper.shortAuthors)
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                }
            }

            VStack(alignment: .leading, spacing: 4) {
                Text("Why it matters to you")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(.tint)
                    .textCase(.uppercase)
                Text(paper.why)
                    .font(.callout)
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
            .font(.subheadline.weight(.medium))
            .buttonStyle(.bordered)
            .controlSize(.small)
        }
        .padding(16)
        .background(.background.secondary, in: .rect(cornerRadius: 20))
    }
}

/// "In your library: Bryan 2024 — …" (or "already in your library").
struct AnchorView: View {
    let anchor: ZoteroAnchor

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: "books.vertical.fill")
                .foregroundStyle(.tint)
            VStack(alignment: .leading, spacing: 2) {
                Text(anchor.samePaper == true ? "Already in your library" : "Connects to your library")
                    .font(.caption.weight(.semibold))
                Text(anchor.citation.isEmpty ? anchor.title : "\(anchor.citation) — \(anchor.title)")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .lineLimit(3)
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.tint.opacity(0.08), in: .rect(cornerRadius: 12))
    }
}

#Preview {
    ScrollView {
        PaperCard(episode: Sample.episode, paper: Sample.episode.papers[0], number: 1)
            .padding()
    }
    .environment(AudioPlayer())
}
