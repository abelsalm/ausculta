import Foundation
import Security

/// The GitHub token, in the iPhone's Keychain (this device only, never in a backup or the repo).
/// Readable while the phone is locked, so that a morning automation works.
enum TokenStore {
    private static let query: [String: Any] = [
        kSecClass as String: kSecClassGenericPassword,
        kSecAttrService as String: "com.abelsalmona.ausculta.github",
        kSecAttrAccount as String: "token",
    ]

    static func load() -> String? {
        var q = query
        q[kSecReturnData as String] = true
        var item: CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary, &item) == errSecSuccess, let data = item as? Data
        else { return nil }
        return String(data: data, encoding: .utf8)
    }

    /// Save the token; nil or an empty one removes it. False when the Keychain refused.
    @discardableResult
    static func save(_ token: String?) -> Bool {
        SecItemDelete(query as CFDictionary)
        guard let token, !token.isEmpty else { return true }
        var q = query
        q[kSecValueData as String] = Data(token.utf8)
        q[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        return SecItemAdd(q as CFDictionary, nil) == errSecSuccess
    }
}
