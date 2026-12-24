import Foundation

/// The few GitHub calls needed to start the episode workflow and follow it.
struct GitHubActions {
    let token: String

    struct Run: Decodable, Equatable {
        var id: Int
        var status: String          // queued | in_progress | completed | …
        var conclusion: String?     // success | failure | cancelled | …
        var createdAt: Date
        var htmlUrl: URL

        var isActive: Bool { status != "completed" }
    }

    struct Job: Decodable {
        struct Step: Decodable {
            var name: String
            var status: String
        }
        var name: String
        var status: String
        var conclusion: String?
        var steps: [Step]?
    }

    /// Ask for a new episode. `onlyIfMissing`: nothing happens if today already has one.
    func startEpisode(onlyIfMissing: Bool) async throws {
        let body: [String: Any] = ["ref": Repo.branch,
                                   "inputs": ["only_if_missing": onlyIfMissing ? "true" : "false"]]
        _ = try await send("actions/workflows/\(Repo.workflow)/dispatches",
                           body: JSONSerialization.data(withJSONObject: body))
    }

    /// Save the top 10 ratings: paper id → "under", "over", anything else = taken back.
    func saveRatings(_ ratings: [String: String]) async throws {
        let changes = ratings.mapValues { ["under", "over"].contains($0) ? $0 as Any : NSNull() }
        let text = String(decoding: try JSONSerialization.data(withJSONObject: changes), as: UTF8.self)
        let body: [String: Any] = ["ref": Repo.branch, "inputs": ["changes": text]]
        _ = try await send("actions/workflows/\(Repo.ratingsWorkflow)/dispatches",
                           body: JSONSerialization.data(withJSONObject: body))
    }

    /// The latest runs, newest first.
    func runs() async throws -> [Run] {
        struct Answer: Decodable { var workflowRuns: [Run] }
        let data = try await send("actions/workflows/\(Repo.workflow)/runs?per_page=5")
        return try Self.decoder.decode(Answer.self, from: data).workflowRuns
    }

    func run(_ id: Int) async throws -> Run {
        try Self.decoder.decode(Run.self, from: await send("actions/runs/\(id)"))
    }

    func jobs(of run: Int) async throws -> [Job] {
        struct Answer: Decodable { var jobs: [Job] }
        return try Self.decoder.decode(Answer.self, from: await send("actions/runs/\(run)/jobs")).jobs
    }

    private static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        d.dateDecodingStrategy = .iso8601
        return d
    }()

    /// GET, or POST when there is a body.
    private func send(_ path: String, body: Data? = nil) async throws -> Data {
        var request = URLRequest(url: URL(string: "https://api.github.com/repos/\(Repo.name)/\(path)")!,
                                 cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 20)
        request.httpMethod = body == nil ? "GET" : "POST"
        request.httpBody = body
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept")
        request.setValue("2022-11-28", forHTTPHeaderField: "X-GitHub-Api-Version")
        let (data, response) = try await URLSession.shared.data(for: request)
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(status) else { throw GitHubError(status: status) }
        return data
    }
}

struct GitHubError: LocalizedError {
    let status: Int

    var errorDescription: String? {
        switch status {
        case 401: "GitHub refused the token: it is wrong or has expired. Enter a new one."
        case 403, 404: "The token can't start the workflow. It needs access to \(Repo.name) with “Actions: Read and write”."
        case 422: "GitHub refused the request: the workflow on \(Repo.branch) may be out of date."
        default: "GitHub answered with an error (\(status)). Try again in a moment."
        }
    }
}
