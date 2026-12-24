import AppIntents

/// "Make today's episode" in the Shortcuts app, for a morning automation: GitHub's own schedule
/// is often late. It uses the token saved in the app and works while the phone is locked.
struct GenerateEpisodeIntent: AppIntent {
    static let title: LocalizedStringResource = "Make Today's Episode"
    static let description = IntentDescription(
        "Starts today's episode on GitHub. It is ready about 45 minutes later.")
    static let openAppWhenRun = false
    static let authenticationPolicy = IntentAuthenticationPolicy.alwaysAllowed

    @Parameter(title: "Even If Today Has One",
               description: "Also make an episode when today already has one, with other papers.",
               default: false)
    var evenIfTodayHasOne: Bool

    static var parameterSummary: some ParameterSummary {
        Summary("Make today's episode") { \.$evenIfTodayHasOne }
    }

    @MainActor
    func perform() async throws -> some IntentResult & ProvidesDialog {
        guard let token = TokenStore.load() else { throw MissingToken() }
        let github = GitHubActions(token: token)
        // If this check fails, start anyway: GitHub queues runs one after the other.
        if let runs = try? await github.runs(), runs.contains(where: { $0.isActive }) {
            return .result(dialog: "An episode is already being made.")
        }
        try await github.startEpisode(onlyIfMissing: !evenIfTodayHasOne)
        return .result(dialog: "Asked for today's episode. It takes about 45 minutes.")
    }

    struct MissingToken: Error, CustomLocalizedStringResourceConvertible {
        var localizedStringResource: LocalizedStringResource {
            "Open ausculta, tap the + button and save your GitHub token first."
        }
    }
}

struct AuscultaShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent: GenerateEpisodeIntent(),
                    phrases: ["Make today's episode with \(.applicationName)"],
                    shortTitle: "Make Today's Episode", systemImageName: "waveform.badge.plus")
    }
}
