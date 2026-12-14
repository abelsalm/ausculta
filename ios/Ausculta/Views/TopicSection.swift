import SwiftUI

/// A foldable section for one podcast (topic). Its open/closed state is remembered per page;
/// by default a topic is open unless the feed marks it `collapsed` (less important topics).
struct TopicSection<Content: View, Folded: View>: View {
    let podcast: Podcast
    let subtitle: String
    @ViewBuilder var content: () -> Content
    @ViewBuilder var folded: () -> Folded
    @AppStorage private var expanded: Bool

    init(podcast: Podcast, page: String, subtitle: String,
         @ViewBuilder content: @escaping () -> Content,
         @ViewBuilder folded: @escaping () -> Folded = { EmptyView() }) {
        self.podcast = podcast
        self.subtitle = subtitle
        self.content = content
        self.folded = folded
        _expanded = AppStorage(wrappedValue: !(podcast.collapsed ?? false), "expanded.\(page).\(podcast.id)")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Button {
                withAnimation(.snappy) { expanded.toggle() }
            } label: {
                HStack(alignment: .center, spacing: 12) {
                    VStack(alignment: .leading, spacing: 3) {
                        Text(podcast.name)
                            .font(.title2.weight(.bold))
                            .fontDesign(.serif)
                            .foregroundStyle(Color.ink)
                        Text(subtitle)
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    }
                    Spacer()
                    if let frequency = podcast.frequency {
                        Tag(text: frequency, fill: .leaf)
                    }
                    Image(systemName: "chevron.down")
                        .font(.subheadline.weight(.bold))
                        .foregroundStyle(Color.ink)
                        .rotationEffect(.degrees(expanded ? 0 : -90))
                        .frame(width: 30, height: 30)
                        .background(Color.card, in: .circle)
                        .overlay { Circle().strokeBorder(Color.ink, lineWidth: 1.4) }
                }
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityHint(expanded ? "Folds this topic" : "Unfolds this topic")

            if expanded {
                content()
                    .transition(.opacity.combined(with: .move(edge: .top)))
            } else {
                folded()
                    .transition(.opacity)
            }
        }
    }
}
