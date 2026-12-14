import SwiftUI

/// Full-screen player (sheet): artwork, chapter, scrubber, controls, speed, chapters.
struct PlayerView: View {
    @Environment(FeedStore.self) private var store
    @Environment(AudioPlayer.self) private var player
    @State private var scrub: Double?

    var body: some View {
        if let episode = player.episode {
            ScrollView {
                VStack(spacing: 22) {
                    artwork
                        .padding(.top, 36)

                    VStack(spacing: 6) {
                        if store.hasSections, let podcast = store.podcast(of: episode) {
                            Tag(text: podcast.name, fill: .leaf)
                        }
                        Text(player.currentChapter?.title ?? Fmt.longDay(episode))
                            .font(.subheadline.weight(.bold))
                            .foregroundStyle(Color.leafDeep)
                            .multilineTextAlignment(.center)
                        Text(episode.title)
                            .font(.title3.weight(.bold))
                            .fontDesign(.serif)
                            .foregroundStyle(Color.ink)
                            .multilineTextAlignment(.center)
                    }
                    .padding(.horizontal)

                    scrubber
                    controls
                    speed
                    chapterList(episode)
                }
                .padding(.horizontal, 24)
                .padding(.bottom, 24)
            }
            .presentationDragIndicator(.visible)
        } else {
            ContentUnavailableView("Nothing playing", systemImage: "ear")
        }
    }

    /// The logo, with a green blob offset behind it like the ear's.
    private var artwork: some View {
        Image("Artwork")
            .resizable()
            .scaledToFit()
            .clipShape(.rect(cornerRadius: 30, style: .continuous))
            .overlay { RoundedRectangle(cornerRadius: 30, style: .continuous).strokeBorder(Color.ink, lineWidth: 2) }
            .background {
                RoundedRectangle(cornerRadius: 34, style: .continuous)
                    .fill(Color.leaf)
                    .offset(x: 9, y: 11)
            }
            .frame(maxWidth: 250)
            .scaleEffect(player.isPlaying ? 1 : 0.92)
            .animation(.spring(duration: 0.4), value: player.isPlaying)
    }

    private var scrubber: some View {
        VStack(spacing: 4) {
            Slider(value: Binding(get: { scrub ?? player.currentTime }, set: { scrub = $0 }),
                   in: 0...max(player.duration, 1)) { editing in
                if !editing, let s = scrub {
                    player.seek(to: s)
                    scrub = nil
                }
            }
            .tint(Color.leafDeep)
            HStack {
                Text(Fmt.clock(scrub ?? player.currentTime))
                Spacer()
                Text("−" + Fmt.clock(player.duration - (scrub ?? player.currentTime)))
            }
            .font(.caption.monospacedDigit())
            .foregroundStyle(.secondary)
        }
    }

    private var controls: some View {
        HStack {
            Button { player.previousChapter() } label: { Image(systemName: "backward.end.fill").font(.title3) }
            Spacer()
            Button { player.skip(-15) } label: { Image(systemName: "gobackward.15").font(.title) }
            Spacer()
            Button {
                player.isPlaying ? player.pause() : player.play()
            } label: {
                Image(systemName: player.isPlaying ? "pause.fill" : "play.fill")
                    .font(.system(size: 32))
                    .frame(width: 76, height: 76)
                    .contentTransition(.symbolEffect(.replace))
            }
            .buttonStyle(InkCircleButtonStyle())
            Spacer()
            Button { player.skip(30) } label: { Image(systemName: "goforward.30").font(.title) }
            Spacer()
            Button { player.nextChapter() } label: { Image(systemName: "forward.end.fill").font(.title3) }
        }
        .buttonStyle(.borderless)
        .foregroundStyle(Color.ink)
    }

    private var speed: some View {
        Menu {
            Picker("Speed", selection: Binding(get: { player.rate }, set: { player.rate = $0 })) {
                ForEach(AudioPlayer.rates, id: \.self) { r in
                    Text(r.formatted() + "×").tag(r)
                }
            }
        } label: {
            Label(player.rate.formatted() + "×", systemImage: "gauge.with.dots.needle.50percent")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(Color.ink)
                .padding(.horizontal, 14)
                .padding(.vertical, 7)
                .background(Color.blush, in: .capsule)
                .overlay { Capsule().strokeBorder(Color.ink, lineWidth: 1.4) }
        }
    }

    private func chapterList(_ episode: Episode) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            SectionTitle("Chapters")
            VStack(spacing: 0) {
                ForEach(episode.allChapters) { chapter in
                    ChapterRow(episode: episode, chapter: chapter)
                }
            }
            .inkCard(blob: .leaf)
        }
        .padding(.top, 8)
    }
}
