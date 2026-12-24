import Foundation
import Observation

/// Your opinion on the scores of the top 10: "underrated" or "overrated". Kept on the phone and
/// sent to the repository (`ratings` workflow), where the next rankings take it into account.
/// The repository is public, so the ratings are too.
@Observable
final class Ratings {
    enum Value: String {
        case under, over
    }

    /// Paper id → "under", "over", or "none" for a rating taken back.
    private var values: [String: String]
    /// Some ratings have not reached GitHub yet.
    private(set) var unsent: Bool
    private(set) var errorMessage: String?

    @ObservationIgnored private var sending: Task<Void, Never>?

    private static let valuesKey = "ratings.values"
    private static let unsentKey = "ratings.unsent"

    init() {
        values = UserDefaults.standard.dictionary(forKey: Self.valuesKey) as? [String: String] ?? [:]
        unsent = UserDefaults.standard.bool(forKey: Self.unsentKey)
    }

    func value(for paper: String) -> Value? {
        values[paper].flatMap(Value.init(rawValue:))
    }

    /// Tapping the current rating again takes it back.
    func toggle(_ value: Value, for paper: String) {
        values[paper] = self.value(for: paper) == value ? "none" : value.rawValue
        UserDefaults.standard.set(values, forKey: Self.valuesKey)
        setUnsent(true)
        sending?.cancel()
        sending = Task {        // several ratings in a row are sent together
            try? await Task.sleep(for: .seconds(4))
            if !Task.isCancelled { await send() }
        }
    }

    /// Send all the ratings: the repository merges them, so sending one twice changes nothing.
    func send() async {
        guard unsent else { return }
        guard let token = TokenStore.load() else {
            errorMessage = "Saved on this iPhone. To use them for the next rankings, tap + on the Today page and add your GitHub token."
            return
        }
        let sent = values
        do {
            try await GitHubActions(token: token).saveRatings(sent)
            errorMessage = nil
            if values == sent { setUnsent(false) }
        } catch {
            errorMessage = "Saved on this iPhone, not sent yet: \(error.localizedDescription)"
        }
    }

    private func setUnsent(_ value: Bool) {
        unsent = value
        UserDefaults.standard.set(value, forKey: Self.unsentKey)
    }
}
