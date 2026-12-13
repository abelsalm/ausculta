import SwiftUI

/// The day's 10 best-scored candidates: picked ones first, then the runners-up.
struct Top10View: View {
    let episode: Episode

    var body: some View {
        List {
            Section {
                ForEach(Array(episode.allTop10.enumerated()), id: \.element.id) { i, entry in
                    Top10Row(rank: i + 1, entry: entry)
                }
            } footer: {
                Text("Score = relevance to your profile given by the reranker (0–10).")
            }
        }
        .navigationTitle("Top 10 · \(Fmt.shortDay(episode))")
        .navigationBarTitleDisplayMode(.inline)
        .overlay {
            if episode.allTop10.isEmpty {
                ContentUnavailableView("No top 10 for this episode", systemImage: "list.number")
            }
        }
    }
}

struct Top10Row: View {
    let rank: Int
    let entry: TopEntry
    @State private var expanded = false

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                Text("\(rank)")
                    .font(.subheadline.weight(.bold).monospacedDigit())
                    .foregroundStyle(entry.picked ? AnyShapeStyle(.tint) : AnyShapeStyle(.secondary))
                    .frame(width: 22, alignment: .trailing)
                VStack(alignment: .leading, spacing: 6) {
                    Text(entry.title)
                        .font(.subheadline.weight(.semibold))
                    HStack(spacing: 8) {
                        ScoreBadge(score: entry.score, picked: entry.picked)
                        if entry.picked {
                            Label("In the episode", systemImage: "headphones")
                                .font(.caption.weight(.medium))
                                .foregroundStyle(.tint)
                        }
                        if let source = entry.source {
                            Text(source == "biorxiv" ? "bioRxiv" : source == "arxiv" ? "arXiv" : source)
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    }
                    Text(entry.summary)
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .lineLimit(expanded ? nil : 3)
                    if expanded {
                        Text("\(Text(entry.picked ? "Why chosen:" : "Why not chosen:").bold()) \(entry.reason)")
                            .font(.footnote)
                        if let url = entry.url {
                            Link(destination: url) { Label("Open the paper", systemImage: "safari") }
                                .font(.footnote.weight(.medium))
                        }
                    }
                }
            }
        }
        .padding(.vertical, 4)
        .contentShape(.rect)
        .onTapGesture { withAnimation(.snappy) { expanded.toggle() } }
    }
}

struct ScoreBadge: View {
    let score: Double
    let picked: Bool

    var body: some View {
        Text("\(Int(score.rounded()))/10")
            .font(.caption.weight(.semibold).monospacedDigit())
            .padding(.horizontal, 7)
            .padding(.vertical, 2)
            .background(picked ? AnyShapeStyle(.tint.opacity(0.18)) : AnyShapeStyle(.quaternary), in: .capsule)
    }
}

#Preview {
    NavigationStack { Top10View(episode: Sample.episode) }
}
