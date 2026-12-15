import SwiftUI

/// The sheet behind the + button: start a new episode, or set up the GitHub token first.
struct GenerateView: View {
    @Environment(Generator.self) private var generator
    @Environment(FeedStore.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var token = ""
    @State private var keychainFailed = false
    @State private var confirmRemoval = false

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 22) {
                    if generator.isBusy || generator.hasToken { generate } else { setUp }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 20)
                .padding(.bottom, 32)
            }
            .paperBackground()
            .navigationTitle("New episode")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close", systemImage: "xmark") { dismiss() }
                }
            }
        }
    }

    private var todayHasOne: Bool {
        store.latest?.date.map { Calendar.current.isDateInToday($0) } ?? false
    }

    private var generate: some View {
        VStack(alignment: .leading, spacing: 22) {
            Text(todayHasOne
                 ? "Today already has an episode. A new one will use today's other papers: everything in today's top 10 is left out."
                 : "Makes today's episode now, from the newest papers.")
                .foregroundStyle(Color.ink)
            Text("It takes about \(Generator.usualMinutes) minutes on GitHub and uses your Claude plan. You can close the app meanwhile.")
                .font(.subheadline)
                .foregroundStyle(.secondary)
            if generator.state == .idle {
                Button {
                    generator.generate()
                } label: {
                    Label("Make an episode", systemImage: "waveform.badge.plus")
                        .font(.headline)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 15)
                }
                .buttonStyle(InkButtonStyle())
            } else {
                GenerationStatus()
            }
            if !generator.isBusy {
                Button("Remove the GitHub token", role: .destructive) { confirmRemoval = true }
                    .font(.footnote)
                    .confirmationDialog("Remove the token from this iPhone?", isPresented: $confirmRemoval,
                                        titleVisibility: .visible) {
                        Button("Remove", role: .destructive) { generator.setToken(nil) }
                    }
            }
        }
    }

    private var setUp: some View {
        VStack(alignment: .leading, spacing: 18) {
            Text("Episodes are made by GitHub. To start one from here, the app needs a token for your repository.")
                .foregroundStyle(Color.ink)
            VStack(alignment: .leading, spacing: 12) {
                step(1, "Open GitHub's token page and name the token “ausculta iPhone”.")
                step(2, "Repository access: only \(Repo.name).")
                step(3, "Permissions: “Actions”, set to Read and write.")
                step(4, "Generate the token, copy it and paste it here.")
            }
            .padding(16)
            .frame(maxWidth: .infinity, alignment: .leading)
            .inkCard(blob: .leaf)
            Link(destination: Repo.newTokenURL) {
                Label("Open the token page", systemImage: "arrow.up.right.square")
            }
            .font(.subheadline.weight(.semibold))
            .tint(Color.leafDeep)
            SecureField("github_pat_…", text: $token)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .padding(14)
                .background(Color.card, in: .rect(cornerRadius: 14))
                .overlay { RoundedRectangle(cornerRadius: 14).strokeBorder(Color.ink, lineWidth: 1.4) }
            Button {
                keychainFailed = !generator.setToken(token)
                if !keychainFailed { token = "" }
            } label: {
                Text("Save the token")
                    .font(.headline)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 15)
            }
            .buttonStyle(InkButtonStyle())
            .disabled(token.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            Text(keychainFailed ? "The iPhone's Keychain refused the token. Try again."
                                : "It stays in this iPhone's Keychain and is only sent to GitHub.")
                .font(.footnote)
                .foregroundStyle(keychainFailed ? Color.plum : .secondary)
        }
    }

    private func step(_ n: Int, _ text: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Text("\(n).").font(.subheadline.weight(.heavy).monospacedDigit())
            Text(text).font(.subheadline)
        }
        .foregroundStyle(Color.ink)
    }
}

/// How the current run is going, or how the last one ended. Also shown on the Today page.
struct GenerationStatus: View {
    @Environment(Generator.self) private var generator

    var body: some View {
        switch generator.state {
        case .idle: EmptyView()
        case .starting: row("Asking GitHub…", busy: true)
        case .running(let step, let since):
            TimelineView(.everyMinute) { context in
                let minutes = max(0, Int(context.date.timeIntervalSince(since) / 60))
                row("Making an episode", busy: true,
                    detail: "\(step) · \(minutes) min, usually about \(Generator.usualMinutes)")
            }
        case .finished(let message): row(message, busy: false)
        case .failed(let message): row(message, busy: false, failed: true)
        }
    }

    private func row(_ title: String, busy: Bool, detail: String? = nil, failed: Bool = false) -> some View {
        HStack(spacing: 12) {
            Image(systemName: busy ? "waveform" : failed ? "exclamationmark.triangle.fill" : "checkmark.circle.fill")
                .symbolEffect(.variableColor.iterative, isActive: busy)
                .font(.title3)
                .foregroundStyle(failed ? Color.plum : Color.leafDeep)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.subheadline.weight(.semibold)).foregroundStyle(Color.ink)
                if let detail { Text(detail).font(.caption).foregroundStyle(.secondary) }
            }
            Spacer(minLength: 0)
            if !busy {
                Button("Dismiss", systemImage: "xmark") { generator.dismissMessage() }
                    .labelStyle(.iconOnly)
                    .font(.footnote.weight(.bold))
                    .foregroundStyle(.secondary)
            }
        }
        .padding(14)
        .inkCard(blob: failed ? .blush : .leaf, radius: 18, offset: CGSize(width: 4, height: 5))
    }
}

#Preview {
    GenerateView()
        .previewEnvironment()
}
