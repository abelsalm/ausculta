import Foundation

enum Fmt {
    /// 754 → "12:34", 3723 → "1:02:03".
    static func clock(_ seconds: Double) -> String {
        let s = Int(max(0, seconds.isFinite ? seconds : 0))
        let h = s / 3600, m = (s % 3600) / 60, sec = s % 60
        return h > 0 ? String(format: "%d:%02d:%02d", h, m, sec) : String(format: "%d:%02d", m, sec)
    }

    /// 1050 → "18 min".
    static func minutes(_ seconds: Double) -> String {
        "\(max(1, Int((seconds / 60).rounded()))) min"
    }

    /// "Sunday 13 December".
    static func longDay(_ episode: Episode) -> String {
        guard let d = episode.date else { return episode.episode }
        return d.formatted(.dateTime.weekday(.wide).day().month(.wide))
    }

    /// "13 Dec".
    static func shortDay(_ episode: Episode) -> String {
        guard let d = episode.date else { return episode.episode }
        return d.formatted(.dateTime.day().month(.abbreviated))
    }
}
