import Foundation

/// The GitHub repository that makes the podcast. Change this in your own fork.
enum Repo {
    static let name = "abelsalm/ausculta"
    static let workflow = "daily.yml"
    static let ratingsWorkflow = "ratings.yml"
    static let branch = "main"

    /// GitHub's page to create a token limited to chosen repositories.
    static let newTokenURL = URL(string: "https://github.com/settings/personal-access-tokens/new")!
}
