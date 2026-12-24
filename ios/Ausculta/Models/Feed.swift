import Foundation

// The app's data contract: `feed.json`, published by the daily GitHub Actions run.
// JSON keys are snake_case (Python side); the decoder converts them, so `duration_s`
// becomes `durationS`, `audio_url` becomes `audioUrl`, etc.

struct Feed: Codable, Hashable {
    var podcasts: [Podcast]?        // the topics; if absent, derived from the episodes
    var updated: String?            // ISO 8601, when the feed was last written
    var episodes: [Episode]
}

/// One podcast = one topic, with its own sources, frequency and length
/// (e.g. the PhD topics daily, economics weekly).
struct Podcast: Codable, Hashable, Identifiable {
    var id: String                  // "phd", "economics"
    var name: String                // "Spatial biology"
    var frequency: String?          // daily | weekly | monthly…
    var description: String?
    var order: Int?                 // position in the app (smaller = higher); default 100
    var collapsed: Bool?            // folded by default in the app (less important topics)

    var sortKey: Int { order ?? 100 }
}

/// One episode: `episode.json` of the pipeline + its audio URL, chapters and top 10.
struct Episode: Codable, Hashable, Identifiable {
    var podcast: String?            // the Podcast id; nil = the single default podcast
    var episode: String             // "2026-12-13", then "2026-12-13-2"… the same day (unique within a podcast)
    var title: String
    var summary: String
    var durationS: Double
    var audioUrl: URL?
    var audioVersion: String?       // changes when the episode is remade with new audio
    var transcriptUrl: URL?
    var chapters: [Chapter]?
    var papers: [Paper]
    var top10: [TopEntry]?

    var id: String { "\(podcast ?? "default")/\(episode)" }
    var allChapters: [Chapter] { chapters ?? [] }
    var allTop10: [TopEntry] { top10 ?? [] }

    /// Identifies the audio itself: downloads and listening positions are kept under this key,
    /// so an episode that was remade is downloaded again and starts from the beginning.
    var audioId: String { audioVersion.map { "\(id)@\($0)" } ?? id }

    var date: Date? { Episode.dayFormatter.date(from: String(episode.prefix(10))) }

    /// 1 for the first episode of the day, 2 for "2026-12-13-2"…
    var number: Int { Int(episode.dropFirst(11)) ?? 1 }

    /// Newest first: by day, then by number ("-10" after "-9").
    static func isNewer(_ a: Episode, _ b: Episode) -> Bool {
        (String(a.episode.prefix(10)), a.number) > (String(b.episode.prefix(10)), b.number)
    }

    static let dayFormatter: DateFormatter = {
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    /// The chapter that starts the segment about this paper.
    func chapter(for paper: Paper) -> Chapter? {
        allChapters.first { $0.paperId == paper.id }
    }
}

struct Chapter: Codable, Hashable, Identifiable {
    var title: String
    var paperId: String?
    var startS: Double
    var id: Double { startS }
}

struct Paper: Codable, Hashable, Identifiable {
    var id: String                  // arXiv id or bioRxiv DOI
    var source: String              // arxiv | biorxiv | doi
    var title: String
    var why: String                 // why it matters to the listener
    var url: URL?
    var pdfUrl: URL?
    var authors: [String]
    var zoteroAnchor: ZoteroAnchor?
    var textRead: String?           // what the script writer read: full | shortened | abstract

    var sourceLabel: String {
        switch source {
        case "arxiv": "arXiv"
        case "biorxiv": "bioRxiv"
        default: source.uppercased()
        }
    }

    /// "Gregor, Tank et al." style.
    var shortAuthors: String { Paper.shortAuthors(authors) }

    static func shortAuthors(_ authors: [String]) -> String {
        let last = authors.map { $0.split(separator: " ").last.map(String.init) ?? $0 }
        switch last.count {
        case 0: return ""
        case 1: return last[0]
        case 2: return "\(last[0]) & \(last[1])"
        default: return "\(last[0]), \(last[1]) et al."
        }
    }
}

/// The paper of the user's Zotero library the hosts linked a pick to.
struct ZoteroAnchor: Codable, Hashable {
    var zoteroKey: String
    var title: String
    var firstAuthor: String?
    var year: String?
    var similarity: Double
    var samePaper: Bool?

    var citation: String {
        [firstAuthor, year].compactMap { $0 }.joined(separator: " ")
    }
}

/// One of the day's 10 best-scored candidates (picked or not).
struct TopEntry: Codable, Hashable, Identifiable {
    var id: String
    var title: String
    var score: Double               // reranker score, 0–10
    var picked: Bool
    var summary: String
    var reason: String
    var url: URL?
    var source: String?
    var topic: String?              // the topic of your profile it serves best
}

/// The script, as published for the transcript view (speech markup already removed).
struct Transcript: Codable, Hashable {
    var segments: [Segment]

    struct Segment: Codable, Hashable, Identifiable {
        var title: String
        var paperId: String?
        var turns: [Turn]
        var id: String { title + (paperId ?? "") }
    }

    struct Turn: Codable, Hashable {
        var speaker: String
        var text: String
    }
}

extension JSONDecoder {
    static let ausculta: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        return d
    }()
}
