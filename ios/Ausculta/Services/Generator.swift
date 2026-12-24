import Foundation
import Observation

/// Starts a new episode on GitHub and follows it while the app is open.
@Observable
final class Generator {
    enum State: Equatable {
        case idle
        case starting
        case running(step: String, since: Date)
        case finished(String)       // ended without a problem; the message to show
        case failed(String)
    }

    static let usualMinutes = 45

    private(set) var state = State.idle
    private(set) var hasToken = TokenStore.load() != nil
    /// Goes up when a run has ended well: the feed is worth reloading.
    private(set) var completedRuns = 0

    @ObservationIgnored private var following: Task<Void, Never>?

    var isBusy: Bool {
        switch state {
        case .starting, .running: true
        default: false
        }
    }

    @discardableResult
    func setToken(_ token: String?) -> Bool {
        let saved = TokenStore.save(token?.trimmingCharacters(in: .whitespacesAndNewlines))
        hasToken = TokenStore.load() != nil
        if case .failed = state { state = .idle }
        return saved
    }

    func dismissMessage() { if !isBusy { state = .idle } }

    /// The button: a new episode, with other papers if today already has one.
    func generate() {
        guard !isBusy, let token = TokenStore.load() else { return }
        state = .starting
        following = Task {
            let github = GitHubActions(token: token)
            do {
                // A run may already be going (the morning one): follow it, don't start a second.
                let before = try await github.runs()
                if let active = before.first(where: \.isActive) {
                    await follow(active, github)
                    return
                }
                try await github.startEpisode(onlyIfMissing: false)
                let known = Set(before.map(\.id))
                for _ in 0..<15 {       // GitHub takes a few seconds to list the new run
                    try await Task.sleep(for: .seconds(2))
                    if let new = try await github.runs().first(where: { !known.contains($0.id) }) {
                        await follow(new, github)
                        return
                    }
                }
                state = .failed("The request was sent, but the run doesn't show up on GitHub yet. Come back in a few minutes.")
            } catch {
                state = .failed(error.localizedDescription)
            }
        }
    }

    /// When the app opens: pick up a run that is already going.
    func followActiveRun() async {
        guard !isBusy, let token = TokenStore.load() else { return }
        let github = GitHubActions(token: token)
        guard let active = try? await github.runs().first(where: \.isActive), !isBusy else { return }
        state = .running(step: "Waiting for a machine", since: active.createdAt)
        following = Task { await follow(active, github) }
    }

    private func follow(_ first: GitHubActions.Run, _ github: GitHubActions) async {
        var run = first
        var step = "Waiting for a machine"
        while run.isActive {
            if let jobs = try? await github.jobs(of: run.id) { step = Self.describe(jobs) ?? step }
            state = .running(step: step, since: first.createdAt)
            try? await Task.sleep(for: .seconds(10))
            // A lost connection is not a failed run: keep asking.
            if let latest = try? await github.run(run.id) { run = latest }
        }
        switch run.conclusion {
        case "success":
            let made = (try? await github.jobs(of: run.id))?.contains { $0.name == "episode" && $0.conclusion == "success" }
            completedRuns += 1
            state = .finished(made == false ? "Today already had its episode: nothing new was made."
                                            : "Done. If no new episode shows up, no paper was worth one.")
        case "cancelled":
            state = .failed("The run was cancelled on GitHub.")
        default:
            state = .failed("The run failed on GitHub. Its log says why.")
        }
    }

    /// Where the run is, in plain words (job names of daily.yml).
    private static func describe(_ jobs: [GitHubActions.Job]) -> String? {
        let voices = jobs.filter { $0.name.hasPrefix("voice") }
        if jobs.contains(where: { $0.name == "episode" && $0.status == "in_progress" }) { return "Publishing" }
        if voices.contains(where: { $0.status != "completed" }) {
            let done = voices.filter { $0.status == "completed" }.count
            return "Recording the voices (\(done)/\(voices.count) parts done)"
        }
        if jobs.contains(where: { $0.name == "write" && $0.status == "in_progress" }) {
            return "Choosing the papers and writing the script"
        }
        return nil
    }

    #if DEBUG
    /// Screenshots and previews.
    func simulate(_ state: State, hasToken: Bool = true) {
        self.state = state
        self.hasToken = hasToken
    }
    #endif
}
