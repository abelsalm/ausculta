import AVFoundation
import UIKit
import MediaPlayer
import Observation

/// Plays one episode at a time: background audio, lock-screen controls, chapters,
/// and the listening position of every episode (resumes where you stopped).
@Observable
final class AudioPlayer {
    private(set) var episode: Episode?
    private(set) var isPlaying = false
    private(set) var currentTime: Double = 0
    private(set) var duration: Double = 0
    var rate: Float = 1.0 {
        didSet {
            if isPlaying { player.rate = rate }
            updateNowPlaying()
        }
    }

    static let rates: [Float] = [0.8, 0.9, 1.0, 1.1, 1.25, 1.5]

    @ObservationIgnored private let player = AVPlayer()
    @ObservationIgnored private var timeObserver: Any?
    @ObservationIgnored private var observers: [NSObjectProtocol] = []
    @ObservationIgnored private var lastSaved: Double = 0

    init() {
        try? AVAudioSession.sharedInstance().setCategory(.playback, mode: .spokenAudio)
        setUpRemoteCommands()
        timeObserver = player.addPeriodicTimeObserver(
            forInterval: CMTime(seconds: 0.5, preferredTimescale: 600), queue: .main
        ) { [weak self] time in
            MainActor.assumeIsolated { self?.tick(time.seconds) }
        }
        let center = NotificationCenter.default
        observers.append(center.addObserver(
            forName: AVPlayerItem.didPlayToEndTimeNotification, object: nil, queue: .main
        ) { [weak self] _ in
            MainActor.assumeIsolated { self?.didFinish() }
        })
        observers.append(center.addObserver(
            forName: AVAudioSession.interruptionNotification, object: nil, queue: .main
        ) { [weak self] note in
            let began = (note.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt)
                == AVAudioSession.InterruptionType.began.rawValue
            MainActor.assumeIsolated { if began { self?.pause() } }
        })
    }

    // MARK: playback

    func isCurrent(_ episode: Episode) -> Bool { self.episode?.audioId == episode.audioId }

    /// Play `episode` (from where it was left), or toggle play/pause if it is already loaded.
    func playOrToggle(_ episode: Episode) {
        if isCurrent(episode) {
            isPlaying ? pause() : play()
        } else {
            load(episode, at: ListeningProgress.position(of: episode))
            play()
        }
    }

    /// Start `episode` at a given time (e.g. a chapter).
    func play(_ episode: Episode, from seconds: Double) {
        if isCurrent(episode) {
            seek(to: seconds)
        } else {
            load(episode, at: seconds)
        }
        play()
    }

    /// Load an episode where it was left, without playing.
    func prepare(_ episode: Episode) {
        if !isCurrent(episode) { load(episode, at: ListeningProgress.position(of: episode)) }
    }

    func play() {
        guard player.currentItem != nil else { return }
        try? AVAudioSession.sharedInstance().setActive(true)
        player.playImmediately(atRate: rate)
        isPlaying = true
        updateNowPlaying()
    }

    func pause() {
        player.pause()
        isPlaying = false
        saveProgress()
        updateNowPlaying()
    }

    func seek(to seconds: Double) {
        let t = min(max(0, seconds), max(duration - 1, 0))
        currentTime = t
        player.seek(to: CMTime(seconds: t, preferredTimescale: 600),
                    toleranceBefore: .zero, toleranceAfter: .zero)
        saveProgress()
        updateNowPlaying()
    }

    func skip(_ delta: Double) { seek(to: currentTime + delta) }

    // MARK: chapters

    var currentChapter: Chapter? {
        episode?.allChapters.last { $0.startS <= currentTime + 0.5 }
    }

    func nextChapter() {
        guard let next = episode?.allChapters.first(where: { $0.startS > currentTime + 0.5 }) else { return }
        seek(to: next.startS)
    }

    /// Back to the start of the chapter, or to the previous one if we are at its very start.
    func previousChapter() {
        guard let chapters = episode?.allChapters, let i = chapters.lastIndex(where: { $0.startS <= currentTime + 0.5 })
        else { return seek(to: 0) }
        if currentTime - chapters[i].startS > 3 || i == 0 {
            seek(to: chapters[i].startS)
        } else {
            seek(to: chapters[i - 1].startS)
        }
    }

    // MARK: private

    private func load(_ episode: Episode, at seconds: Double) {
        saveProgress()
        // The downloaded file if there is one (offline), else stream from GitHub.
        guard let url = Downloads.localFile(for: episode) ?? episode.audioUrl else { return }
        self.episode = episode
        duration = episode.durationS
        currentTime = seconds
        lastSaved = seconds
        player.replaceCurrentItem(with: AVPlayerItem(url: url))
        if seconds > 0 {
            player.seek(to: CMTime(seconds: seconds, preferredTimescale: 600))
        }
        updateNowPlaying()
    }

    private func tick(_ seconds: Double) {
        guard seconds.isFinite, episode != nil else { return }
        currentTime = seconds
        if let d = player.currentItem?.duration.seconds, d.isFinite, d > 0 { duration = d }
        if abs(seconds - lastSaved) > 5 { saveProgress() }
    }

    private func didFinish() {
        guard let episode else { return }
        isPlaying = false
        ListeningProgress.markFinished(episode)
        currentTime = 0
        lastSaved = 0
        player.seek(to: .zero)
        updateNowPlaying()
    }

    private func saveProgress() {
        guard let episode else { return }
        ListeningProgress.save(currentTime, of: episode, duration: duration)
        lastSaved = currentTime
    }

    private func updateNowPlaying() {
        guard let episode else {
            MPNowPlayingInfoCenter.default().nowPlayingInfo = nil
            return
        }
        var info: [String: Any] = [
            MPMediaItemPropertyTitle: episode.title,
            MPMediaItemPropertyArtist: "Ausculta",
            MPMediaItemPropertyAlbumTitle: currentChapter?.title ?? episode.episode,
            MPMediaItemPropertyPlaybackDuration: duration,
            MPNowPlayingInfoPropertyElapsedPlaybackTime: currentTime,
            MPNowPlayingInfoPropertyPlaybackRate: isPlaying ? Double(rate) : 0.0,
            MPNowPlayingInfoPropertyDefaultPlaybackRate: Double(rate),
            MPNowPlayingInfoPropertyMediaType: MPNowPlayingInfoMediaType.audio.rawValue,
        ]
        if let image = Self.artworkImage {
            info[MPMediaItemPropertyArtwork] = MPMediaItemArtwork(boundsSize: image.size) { _ in image }
        }
        MPNowPlayingInfoCenter.default().nowPlayingInfo = info
    }

    @ObservationIgnored private static let artworkImage = UIImage(named: "Artwork")

    private func setUpRemoteCommands() {
        let c = MPRemoteCommandCenter.shared()
        c.playCommand.addTarget { [weak self] _ in self?.play(); return .success }
        c.pauseCommand.addTarget { [weak self] _ in self?.pause(); return .success }
        c.togglePlayPauseCommand.addTarget { [weak self] _ in
            guard let self else { return .commandFailed }
            isPlaying ? pause() : play()
            return .success
        }
        c.skipForwardCommand.preferredIntervals = [30]
        c.skipForwardCommand.addTarget { [weak self] _ in self?.skip(30); return .success }
        c.skipBackwardCommand.preferredIntervals = [15]
        c.skipBackwardCommand.addTarget { [weak self] _ in self?.skip(-15); return .success }
        c.changePlaybackPositionCommand.addTarget { [weak self] event in
            guard let e = event as? MPChangePlaybackPositionCommandEvent else { return .commandFailed }
            self?.seek(to: e.positionTime)
            return .success
        }
        c.nextTrackCommand.addTarget { [weak self] _ in self?.nextChapter(); return .success }
        c.previousTrackCommand.addTarget { [weak self] _ in self?.previousChapter(); return .success }
    }
}

/// Listening position and "finished" flag of each episode, in UserDefaults.
enum ListeningProgress {
    private static let positionsKey = "positions"
    private static let finishedKey = "finished"

    static func position(of episode: Episode) -> Double {
        (UserDefaults.standard.dictionary(forKey: positionsKey)?[episode.audioId] as? Double) ?? 0
    }

    static func isFinished(_ episode: Episode) -> Bool {
        (UserDefaults.standard.stringArray(forKey: finishedKey) ?? []).contains(episode.audioId)
    }

    /// 0…1, 1 when finished.
    static func fraction(of episode: Episode) -> Double {
        if isFinished(episode) { return 1 }
        return episode.durationS > 0 ? min(position(of: episode) / episode.durationS, 1) : 0
    }

    static func save(_ seconds: Double, of episode: Episode, duration: Double) {
        var all = UserDefaults.standard.dictionary(forKey: positionsKey) ?? [:]
        all[episode.audioId] = seconds
        UserDefaults.standard.set(all, forKey: positionsKey)
        if duration > 0, seconds > duration - 20 { markFinished(episode) }
    }

    static func markFinished(_ episode: Episode) {
        var done = UserDefaults.standard.stringArray(forKey: finishedKey) ?? []
        if !done.contains(episode.audioId) { done.append(episode.audioId) }
        UserDefaults.standard.set(done, forKey: finishedKey)
        var all = UserDefaults.standard.dictionary(forKey: positionsKey) ?? [:]
        all[episode.audioId] = 0.0
        UserDefaults.standard.set(all, forKey: positionsKey)
    }
}
