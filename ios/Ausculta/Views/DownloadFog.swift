import SwiftUI

/// The logo as a progress bar: a faded logo, coloured in from left to right as the
/// download advances (like the sound wave being drawn).
struct LogoProgress: View {
    var progress: Double

    var body: some View {
        let logo = Image("LogoMark").resizable().scaledToFit()
        logo
            .saturation(0)
            .opacity(0.25)
            .overlay {
                logo.mask(alignment: .leading) {
                    GeometryReader { geo in
                        Rectangle().frame(width: geo.size.width * progress)
                    }
                }
            }
            .animation(.linear(duration: 0.3), value: progress)
            .accessibilityElement()
            .accessibilityLabel("Downloading")
            .accessibilityValue("\(Int(progress * 100)) percent")
    }
}

/// While an episode downloads: a pink fog over the content, with the logo filling up on top.
/// The content can't be tapped until the fog lifts.
struct DownloadFog: ViewModifier {
    @Environment(Downloads.self) private var downloads
    let episode: Episode
    var logoWidth: CGFloat = 200
    var showsLabel = true

    func body(content: Content) -> some View {
        let progress: Double? = if case .downloading(let p) = downloads.state(of: episode) { p } else { nil }
        content
            .blur(radius: progress == nil ? 0 : 5)
            .allowsHitTesting(progress == nil)
            .overlay {
                if let progress {
                    ZStack {
                        RoundedRectangle(cornerRadius: 24, style: .continuous)
                            .fill(Color.paper.opacity(0.6))
                            .padding(-8)
                        VStack(spacing: 10) {
                            LogoProgress(progress: progress)
                                .frame(width: logoWidth)
                                .padding(.horizontal, 14)
                                .padding(.vertical, 10)
                                // the logo's own pink, so its black lines show in dark mode too
                                .background(Color(red: 1, green: 0.925, blue: 0.969), in: .rect(cornerRadius: 18))
                                .overlay { RoundedRectangle(cornerRadius: 18).strokeBorder(Color.ink, lineWidth: 1.5) }
                            if showsLabel {
                                Text("Downloading · \(Int(progress * 100)) %")
                                    .font(.subheadline.weight(.semibold).monospacedDigit())
                                    .foregroundStyle(Color.ink)
                                    .contentTransition(.numericText())
                            }
                        }
                    }
                    .transition(.opacity.combined(with: .scale(scale: 0.97)))
                }
            }
            .animation(.easeInOut(duration: 0.5), value: progress == nil)
    }
}

extension View {
    func downloadFog(_ episode: Episode, logoWidth: CGFloat = 200, showsLabel: Bool = true) -> some View {
        modifier(DownloadFog(episode: episode, logoWidth: logoWidth, showsLabel: showsLabel))
    }
}

/// Small download status for lists: logo progress while downloading, a mark when on the phone.
struct DownloadBadge: View {
    @Environment(Downloads.self) private var downloads
    let episode: Episode

    var body: some View {
        switch downloads.state(of: episode) {
        case .downloading(let p):
            LogoProgress(progress: p).frame(width: 34)
        case .done:
            Image(systemName: "arrow.down.circle.fill")
                .foregroundStyle(Color.leafDeep)
                .accessibilityLabel("Downloaded")
        case .failed, .none:
            EmptyView()
        }
    }
}

#Preview("Logo progress") {
    @Previewable @State var p = 0.0
    VStack(spacing: 30) {
        LogoProgress(progress: p).frame(width: 260)
        Slider(value: $p)
    }
    .padding(30)
    .paperBackground()
}
