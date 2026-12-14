import SwiftUI

/// The bar above the tab bar while an episode is loaded. Tap → full player.
struct MiniPlayer: View {
    @Environment(AudioPlayer.self) private var player
    var open: () -> Void

    var body: some View {
        HStack(spacing: 12) {
            Image("Artwork")
                .resizable()
                .frame(width: 32, height: 32)
                .clipShape(.rect(cornerRadius: 8))
                .overlay { RoundedRectangle(cornerRadius: 8).strokeBorder(Color.ink, lineWidth: 1) }
            VStack(alignment: .leading, spacing: 0) {
                Text(player.episode?.title ?? "")
                    .font(.subheadline.weight(.semibold))
                    .lineLimit(1)
                Text(player.currentChapter?.title ?? "")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
            Spacer(minLength: 4)
            Button {
                player.isPlaying ? player.pause() : player.play()
            } label: {
                Image(systemName: player.isPlaying ? "pause.fill" : "play.fill")
                    .font(.title3)
                    .contentTransition(.symbolEffect(.replace))
            }
            Button { player.skip(30) } label: {
                Image(systemName: "goforward.30").font(.title3)
            }
        }
        .buttonStyle(.borderless)
        .foregroundStyle(Color.ink)
        .padding(.horizontal, 16)
        .contentShape(.rect)
        .onTapGesture(perform: open)
    }
}
