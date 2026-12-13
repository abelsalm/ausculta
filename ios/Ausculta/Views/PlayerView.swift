import SwiftUI

/// Full-screen player (sheet): artwork, chapter, scrubber, controls, speed, chapters.
struct PlayerView: View {
    @Environment(AudioPlayer.self) private var player
    @State private var scrub: Double?

    var body: some View {
        if let episode = player.episode {
            ScrollView {
                VStack(spacing: 22) {
                    Image("Artwork")
                        .resizable()
                        .scaledToFit()
                        .frame(maxWidth: 260)
                        .clipShape(.rect(cornerRadius: 28))
                        .shadow(color: .black.opacity(0.25), radius: 20, y: 10)
                        .scaleEffect(player.isPlaying ? 1 : 0.9)
                        .animation(.spring(duration: 0.4), value: player.isPlaying)
                        .padding(.top, 36)

                    VStack(spacing: 6) {
                        Text(player.currentChapter?.title ?? Fmt.longDay(episode))
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(.tint)
                            .multilineTextAlignment(.center)
                        Text(episode.title)
                            .font(.title3.weight(.bold))
                            .fontDesign(.serif)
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
            ContentUnavailableView("Nothing playing", systemImage: "waveform")
        }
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
                    .font(.system(size: 34))
                    .frame(width: 72, height: 72)
                    .contentTransition(.symbolEffect(.replace))
            }
            .buttonStyle(.glassProminent)
            .buttonBorderShape(.circle)
            Spacer()
            Button { player.skip(30) } label: { Image(systemName: "goforward.30").font(.title) }
            Spacer()
            Button { player.nextChapter() } label: { Image(systemName: "forward.end.fill").font(.title3) }
        }
        .buttonStyle(.borderless)
        .foregroundStyle(.primary)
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
                .font(.subheadline.weight(.medium))
        }
        .buttonStyle(.bordered)
    }

    private func chapterList(_ episode: Episode) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Chapters").font(.headline)
            VStack(spacing: 0) {
                ForEach(episode.allChapters) { chapter in
                    ChapterRow(episode: episode, chapter: chapter)
                }
            }
            .background(.background.secondary, in: .rect(cornerRadius: 20))
        }
        .padding(.top, 8)
    }
}
