import Foundation
import Observation

/// Downloads episode MP3s to the phone (Application Support/episodes), with progress, so they
/// play offline. As soon as the feed shows them, the latest episode of every topic is downloaded,
/// and the recent ones not played yet (days when the app was not opened); older files are
/// removed (`keepPerPodcast`).
@Observable
final class Downloads {
    enum State: Equatable {
        case none
        case downloading(Double)    // 0…1
        case done
        case failed
    }

    static let keepPerPodcast = 5

    private(set) var states: [String: State] = [:]

    @ObservationIgnored private var session: URLSession!
    @ObservationIgnored private let delegate = Delegate()
    @ObservationIgnored private var tasks: [Int: Episode] = [:]

    init() {
        session = URLSession(configuration: .default, delegate: delegate, delegateQueue: .main)
        delegate.owner = self
    }

    // MARK: files

    static var folder: URL {
        URL.applicationSupportDirectory.appending(path: "episodes", directoryHint: .isDirectory)
    }

    static func fileURL(for episode: Episode) -> URL {
        let ext = episode.audioUrl?.pathExtension.isEmpty == false ? episode.audioUrl!.pathExtension : "mp3"
        let version = episode.audioVersion.map { "_\($0)" } ?? ""
        return folder.appending(path: "\(episode.podcast ?? "default")_\(episode.episode)\(version).\(ext)")
    }

    /// The downloaded file, if any (bundled sample audio counts as downloaded).
    static func localFile(for episode: Episode) -> URL? {
        if let url = episode.audioUrl, url.isFileURL { return url }
        let file = fileURL(for: episode)
        return FileManager.default.fileExists(atPath: file.path) ? file : nil
    }

    func state(of episode: Episode) -> State {
        if let s = states[episode.audioId], s != .none { return s }
        return Self.localFile(for: episode) != nil ? .done : .none
    }

    var isDownloadingAnything: Bool {
        states.values.contains { if case .downloading = $0 { true } else { false } }
    }

    // MARK: actions

    func download(_ episode: Episode) {
        guard let url = episode.audioUrl, !url.isFileURL else { return }
        switch state(of: episode) {
        case .downloading, .done: return
        case .none, .failed: break
        }
        let task = session.downloadTask(with: URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData))
        tasks[task.taskIdentifier] = episode
        states[episode.audioId] = .downloading(0)
        task.resume()
    }

    /// Among the recent episodes (newest first), those before the latest that were not played to the end.
    static func missed(in episodes: [Episode]) -> [Episode] {
        episodes.prefix(keepPerPodcast).dropFirst().filter { !ListeningProgress.isFinished($0) }
    }

    /// Download the newest episode of each topic and the missed ones, and delete old files.
    func sync(with store: FeedStore) {
        var keep = Set<String>()
        for podcast in store.podcasts {
            let episodes = store.episodes(of: podcast)
            if let latest = episodes.first { download(latest) }
            Self.missed(in: episodes).forEach(download)
            keep.formUnion(episodes.prefix(Self.keepPerPodcast).map { Self.fileURL(for: $0).lastPathComponent })
        }
        guard let files = try? FileManager.default.contentsOfDirectory(atPath: Self.folder.path) else { return }
        for name in files where !keep.contains(name) && !name.hasSuffix(".part") {
            try? FileManager.default.removeItem(at: Self.folder.appending(path: name))
        }
    }

    #if DEBUG
    /// Screenshots: show an episode as downloading at a fixed progress.
    func simulateDownloading(_ episode: Episode, progress: Double) {
        states[episode.audioId] = .downloading(progress)
    }
    #endif

    // MARK: delegate callbacks (main queue)

    fileprivate func progress(task: Int, written: Int64, expected: Int64) {
        guard let episode = tasks[task], expected > 0 else { return }
        states[episode.audioId] = .downloading(min(Double(written) / Double(expected), 1))
    }

    fileprivate func finished(task: URLSessionDownloadTask, location: URL) {
        guard let episode = tasks[task.taskIdentifier] else { return }
        let status = (task.response as? HTTPURLResponse)?.statusCode ?? 0
        guard status == 200 else { return }   // failure reported by `completed`
        let fm = FileManager.default
        var dest = Self.fileURL(for: episode)
        do {
            try fm.createDirectory(at: Self.folder, withIntermediateDirectories: true)
            try? fm.removeItem(at: dest)
            try fm.moveItem(at: location, to: dest)
            var values = URLResourceValues()
            values.isExcludedFromBackup = true
            try? dest.setResourceValues(values)
            states[episode.audioId] = .done
        } catch {
            states[episode.audioId] = .failed
        }
    }

    fileprivate func completed(task: URLSessionTask, error: Error?) {
        guard let episode = tasks.removeValue(forKey: task.taskIdentifier) else { return }
        if states[episode.audioId] != .done { states[episode.audioId] = .failed }
    }

    /// URLSession's delegate, forwarding to Downloads on the main queue.
    private final class Delegate: NSObject, URLSessionDownloadDelegate {
        weak var owner: Downloads?

        nonisolated func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask,
                                    didWriteData bytesWritten: Int64, totalBytesWritten: Int64,
                                    totalBytesExpectedToWrite: Int64) {
            let id = downloadTask.taskIdentifier
            MainActor.assumeIsolated {
                owner?.progress(task: id, written: totalBytesWritten, expected: totalBytesExpectedToWrite)
            }
        }

        nonisolated func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask,
                                    didFinishDownloadingTo location: URL) {
            // The file at `location` is deleted when this returns: move it now.
            MainActor.assumeIsolated { owner?.finished(task: downloadTask, location: location) }
        }

        nonisolated func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
            MainActor.assumeIsolated { owner?.completed(task: task, error: error) }
        }
    }
}
