import SwiftUI

/// The day's 10 best-scored candidates: picked ones first, then the runners-up.
struct Top10View: View {
    @Environment(Ratings.self) private var ratings
    let episode: Episode

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                ForEach(Array(episode.allTop10.enumerated()), id: \.element.id) { i, entry in
                    Top10Row(rank: i + 1, entry: entry)
                        .padding(14)
                    if i < episode.allTop10.count - 1 {
                        Rectangle().fill(Color.ink.opacity(0.15)).frame(height: 1).padding(.leading, 46)
                    }
                }
            }
            .inkCard(blob: .leaf)
            .padding(20)
            Text(ratings.errorMessage ?? "Score = relevance to your profile (0–10). Tap a paper for more. If a score looks wrong to you, say so: the next rankings take it into account.")
                .font(.footnote)
                .foregroundStyle(.secondary)
                .padding(.horizontal, 24)
                .padding(.bottom, 24)
        }
        .paperBackground()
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
    @Environment(Ratings.self) private var ratings
    @State private var expanded = false

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Text("\(rank)")
                .font(.headline.weight(.bold).monospacedDigit())
                .fontDesign(.serif)
                .foregroundStyle(entry.picked ? Color.leafDeep : .secondary)
                .frame(width: 22, alignment: .trailing)
            VStack(alignment: .leading, spacing: 7) {
                Text(entry.title)
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Color.ink)
                HStack(spacing: 8) {
                    ScoreBadge(score: entry.score, picked: entry.picked)
                    if entry.picked {
                        Label("In the episode", systemImage: "headphones")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(Color.leafDeep)
                    }
                    if let source = entry.source {
                        Text(source == "biorxiv" ? "bioRxiv" : source == "arxiv" ? "arXiv" : source)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                }
                if let topic = entry.topic {
                    Label(topic, systemImage: "tag")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(Color.plum)
                }
                Text(entry.summary)
                    .font(.footnote)
                    .foregroundStyle(Color.ink.opacity(0.7))
                    .lineLimit(expanded ? nil : 3)
                if expanded {
                    Text("\(Text(entry.picked ? "Why chosen:" : "Why not chosen:").bold()) \(entry.reason)")
                        .font(.footnote)
                        .foregroundStyle(Color.ink)
                    if let url = entry.url {
                        Link(destination: url) { Label("Open the paper", systemImage: "safari") }
                            .font(.footnote.weight(.semibold))
                            .tint(Color.leafDeep)
                    }
                }
                HStack(spacing: 8) {
                    ratingButton(.under, "Underrated", "arrow.up")
                    ratingButton(.over, "Overrated", "arrow.down")
                }
                .padding(.top, 2)
            }
            Spacer(minLength: 0)
        }
        .contentShape(.rect)
        .onTapGesture { withAnimation(.snappy) { expanded.toggle() } }
    }

    /// Optional: tap to rate the score, tap again to take it back.
    private func ratingButton(_ value: Ratings.Value, _ title: String, _ icon: String) -> some View {
        let isOn = ratings.value(for: entry.id) == value
        return Button {
            withAnimation(.snappy) { ratings.toggle(value, for: entry.id) }
        } label: {
            Label(title, systemImage: icon)
                .font(.caption.weight(.semibold))
                .foregroundStyle(isOn ? Color.ink : .secondary)
                .padding(.horizontal, 10)
                .padding(.vertical, 6)
                .background(isOn ? Color.leaf : .clear, in: .capsule)
                .overlay { Capsule().strokeBorder(Color.ink.opacity(isOn ? 1 : 0.25), lineWidth: 1) }
                .contentShape(.capsule)
        }
        .buttonStyle(.borderless)
        .accessibilityAddTraits(isOn ? .isSelected : [])
    }
}

struct ScoreBadge: View {
    let score: Double
    let picked: Bool

    var body: some View {
        Text("\(Int(score.rounded()))/10")
            .font(.caption.weight(.bold).monospacedDigit())
            .foregroundStyle(Color.ink)
            .padding(.horizontal, 7)
            .padding(.vertical, 2)
            .background(picked ? Color.leaf : Color.blush, in: .capsule)
            .overlay { Capsule().strokeBorder(Color.ink, lineWidth: 1) }
    }
}

#Preview {
    NavigationStack { Top10View(episode: Sample.episode) }
        .previewEnvironment()
}
