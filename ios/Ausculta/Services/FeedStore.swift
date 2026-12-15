import Foundation
import Observation

/// Downloads `feed.json` from GitHub, keeps the last copy on disk for offline use.
@Observable
final class FeedStore {
    /// Rolling "feed" release of the repo; every run replaces its feed.json asset.
    static let feedURL = URL(string: "https://github.com/\(Repo.name)/releases/download/feed/feed.json")!

    private(set) var feed: Feed?
    private(set) var isLoading = false
    private(set) var errorMessage: String?
    /// Debug builds show the bundled sample episode while no feed is published yet.
    private(set) var usingSample = false

    var episodes: [Episode] {
        (feed?.episodes ?? []).sorted { Episode.isNewer($0, $1) }
    }
    var latest: Episode? { episodes.first }

    /// Topics in display order. When the feed lists none, one per podcast id seen in the episodes.
    var podcasts: [Podcast] {
        if let listed = feed?.podcasts, !listed.isEmpty {
            return listed.sorted { ($0.sortKey, $0.name) < ($1.sortKey, $1.name) }
        }
        var seen: [String] = []
        for e in episodes where !seen.contains(e.podcast ?? "default") { seen.append(e.podcast ?? "default") }
        return seen.map { Podcast(id: $0, name: $0 == "default" ? "Ausculta" : $0.capitalized) }
    }

    /// More than one topic: the app shows foldable sections.
    var hasSections: Bool { podcasts.count > 1 }

    func episodes(of podcast: Podcast) -> [Episode] {
        episodes.filter { ($0.podcast ?? "default") == podcast.id }
    }

    func latest(of podcast: Podcast) -> Episode? { episodes(of: podcast).first }

    func podcast(of episode: Episode) -> Podcast? {
        podcasts.first { $0.id == (episode.podcast ?? "default") }
    }

    init(feed: Feed? = nil) {
        if let feed {
            self.feed = feed
        } else {
            self.feed = Self.loadCache()
        }
    }

    func refresh() async {
        isLoading = true
        defer { isLoading = false }
        do {
            let request = URLRequest(url: Self.feedURL, cachePolicy: .reloadIgnoringLocalCacheData)
            let (data, response) = try await URLSession.shared.data(for: request)
            guard let http = response as? HTTPURLResponse, http.statusCode == 200 else {
                throw FeedError.http((response as? HTTPURLResponse)?.statusCode ?? 0)
            }
            feed = try JSONDecoder.ausculta.decode(Feed.self, from: data)
            usingSample = false
            errorMessage = nil
            try? data.write(to: Self.cacheURL, options: .atomic)
        } catch {
            errorMessage = (error as? FeedError)?.message ?? error.localizedDescription
            #if DEBUG
            if feed == nil || usingSample, let sample = Sample.feed {
                feed = sample
                usingSample = true
            }
            #endif
        }
    }

    func transcript(for episode: Episode) async throws -> Transcript {
        #if DEBUG
        if usingSample || episode.transcriptUrl == nil, let t = Sample.transcript { return t }
        #endif
        guard let url = episode.transcriptUrl else { throw FeedError.noTranscript }
        let request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData)
        let (data, _) = try await URLSession.shared.data(for: request)
        return try JSONDecoder.ausculta.decode(Transcript.self, from: data)
    }

    // MARK: cache

    private static var cacheURL: URL {
        URL.cachesDirectory.appending(path: "feed.json")
    }

    private static func loadCache() -> Feed? {
        guard let data = try? Data(contentsOf: cacheURL) else { return nil }
        return try? JSONDecoder.ausculta.decode(Feed.self, from: data)
    }
}

enum FeedError: Error {
    case http(Int)
    case noTranscript

    var message: String {
        switch self {
        case .http(404): "No feed published yet."
        case .http(let code): "The feed could not be downloaded (HTTP \(code))."
        case .noTranscript: "No transcript for this episode."
        }
    }
}

/// Sample data bundled from "Preview Content" (debug builds and Xcode previews only).
enum Sample {
    static var feed: Feed? {
        guard var feed: Feed = load("sample-feed") else { return nil }
        // "sample-episode.m4a" → the file bundled next to the JSON.
        for i in feed.episodes.indices {
            if let name = feed.episodes[i].audioUrl?.relativeString, feed.episodes[i].audioUrl?.scheme == nil {
                feed.episodes[i].audioUrl = Bundle.main.url(forResource: name, withExtension: nil)
            }
        }
        return feed
    }
    static var transcript: Transcript? { load("sample-transcript") }
    static var episode: Episode { feed!.episodes[0] }

    private static func load<T: Decodable>(_ name: String) -> T? {
        guard let url = Bundle.main.url(forResource: name, withExtension: "json"),
              let data = try? Data(contentsOf: url) else { return nil }
        do {
            return try JSONDecoder.ausculta.decode(T.self, from: data)
        } catch {
            print("Sample \(name).json does not decode: \(error)")
            return nil
        }
    }
}
