import SwiftUI

// The look of the logo (logau.png): pale pink paper, a leaf-green blob slightly offset from a
// hand-drawn black ink outline, and a sound wave. Colours are in Assets.xcassets
// (Paper, Card, Ink, Leaf, LeafDeep, Blush), each with a dark-mode variant.

extension View {
    /// Card with an ink outline and a coloured blob offset behind it, like the ear in the logo.
    func inkCard(blob: Color = .blush, radius: CGFloat = 22, offset: CGSize = CGSize(width: 5, height: 6)) -> some View {
        modifier(InkCard(blob: blob, radius: radius, offset: offset))
    }

    /// The page background (the logo's pink paper).
    func paperBackground() -> some View {
        background(Color.paper.ignoresSafeArea())
    }
}

struct InkCard: ViewModifier {
    let blob: Color
    let radius: CGFloat
    let offset: CGSize

    func body(content: Content) -> some View {
        content
            .background {
                RoundedRectangle(cornerRadius: radius, style: .continuous)
                    .fill(Color.card)
                    .overlay {
                        RoundedRectangle(cornerRadius: radius, style: .continuous)
                            .strokeBorder(Color.ink, lineWidth: 1.6)
                    }
                    .background {
                        RoundedRectangle(cornerRadius: radius * 1.15, style: .continuous)
                            .fill(blob)
                            .offset(offset)
                    }
            }
    }
}

/// Leaf-green pill with an ink outline and an ink "print" shadow; presses down when tapped.
struct InkButtonStyle: ButtonStyle {
    var fill: Color = .leaf

    func makeBody(configuration: Configuration) -> some View {
        let pressed = configuration.isPressed
        configuration.label
            .foregroundStyle(Color.ink)
            .background {
                Capsule().fill(fill)
                    .overlay { Capsule().strokeBorder(Color.ink, lineWidth: 2) }
                    .background { Capsule().fill(Color.ink).offset(y: pressed ? 1 : 4) }
            }
            .offset(y: pressed ? 3 : 0)
            .animation(.snappy(duration: 0.15), value: pressed)
    }
}

/// Round version, for the player's play/pause.
struct InkCircleButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        let pressed = configuration.isPressed
        configuration.label
            .foregroundStyle(Color.ink)
            .background {
                Circle().fill(Color.leaf)
                    .overlay { Circle().strokeBorder(Color.ink, lineWidth: 2) }
                    .background { Circle().fill(Color.ink).offset(y: pressed ? 1 : 4) }
            }
            .offset(y: pressed ? 3 : 0)
            .animation(.snappy(duration: 0.15), value: pressed)
    }
}

/// The logo's sound wave: a sine whose amplitude swells and fades, drawn as an ink line.
struct Squiggle: Shape {
    var waves: Double = 6
    var seed: Double = 0

    func path(in rect: CGRect) -> Path {
        var p = Path()
        let steps = max(Int(rect.width / 2), 2)
        for i in 0...steps {
            let t = Double(i) / Double(steps)
            // envelope: bumps of different heights, small at the ends
            let env = sin(.pi * t) * (0.55 + 0.45 * sin(2 * .pi * (t * 1.7 + seed)))
            let y = rect.midY - env * sin(2 * .pi * waves * t + seed * 3) * rect.height / 2
            let pt = CGPoint(x: rect.minX + t * rect.width, y: y)
            i == 0 ? p.move(to: pt) : p.addLine(to: pt)
        }
        return p
    }
}

struct SquiggleLine: View {
    var waves: Double = 6
    var seed: Double = 0
    var height: CGFloat = 14
    var color: Color = .ink

    var body: some View {
        Squiggle(waves: waves, seed: seed)
            .stroke(color, style: StrokeStyle(lineWidth: 2, lineCap: .round, lineJoin: .round))
            .frame(height: height)
    }
}

/// Small rounded tag (source, frequency…).
struct Tag: View {
    let text: String
    var fill: Color = .blush

    var body: some View {
        Text(text)
            .font(.caption.weight(.semibold))
            .foregroundStyle(Color.ink)
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(fill, in: .capsule)
            .overlay { Capsule().strokeBorder(Color.ink, lineWidth: 1) }
    }
}

#Preview {
    VStack(spacing: 30) {
        SquiggleLine(waves: 7, height: 40).padding(.horizontal)
        Text("A card").padding(30).inkCard()
        Button("Play episode") {}
            .font(.headline).padding(.horizontal, 40).padding(.vertical, 14)
            .buttonStyle(InkButtonStyle())
        HStack { Tag(text: "arXiv"); Tag(text: "weekly", fill: .leaf) }
    }
    .frame(maxWidth: .infinity, maxHeight: .infinity)
    .paperBackground()
}
