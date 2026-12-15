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
        return d.formatted(.dateTime.weekday(.wide).day().month(.wide)) + numberSuffix(episode)
    }

    /// "13 Dec".
    static func shortDay(_ episode: Episode) -> String {
        guard let d = episode.date else { return episode.episode }
        return d.formatted(.dateTime.day().month(.abbreviated)) + numberSuffix(episode)
    }

    /// " · no. 2" for the second episode of a day, nothing for the first.
    static func numberSuffix(_ episode: Episode) -> String {
        episode.number > 1 ? " · no. \(episode.number)" : ""
    }
}

extension Fmt {
    /// "Today", "Yesterday", "3 days ago", else "13 Dec".
    static func relativeDay(_ episode: Episode, now: Date = .now) -> String {
        guard let d = episode.date else { return episode.episode }
        let cal = Calendar.current
        let days = cal.dateComponents([.day], from: cal.startOfDay(for: d), to: cal.startOfDay(for: now)).day ?? 0
        switch days {
        case 0: return "Today" + numberSuffix(episode)
        case 1: return "Yesterday" + numberSuffix(episode)
        case 2...6: return "\(days) days ago" + numberSuffix(episode)
        default: return shortDay(episode)
        }
    }
}
