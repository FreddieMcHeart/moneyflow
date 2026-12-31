import Foundation
import Security

public struct StoredSignIn: Codable, Equatable, Sendable, CustomStringConvertible, CustomDebugStringConvertible {
    public let refreshToken: String, date: Date

    public var description: String { "StoredSignIn(date: \(date))" }
    public var debugDescription: String { description }
}

public protocol TokenStore: Sendable {
    func load() throws -> StoredSignIn?
    func save(_: StoredSignIn) throws
    func delete() throws
}

public struct KeychainError: Error, Equatable {
    let status: OSStatus
}

public struct KeychainTokenStore: TokenStore {
    private let service: String

    public init(service: String) {
        self.service = service
    }

    private var itemQuery: [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: "sign-in",
            kSecAttrSynchronizable as String: false,
            kSecUseDataProtectionKeychain as String: true,
        ]
    }

    var addQuery: [String: Any] {
        var query = itemQuery
        query[kSecAttrAccessible as String] = kSecAttrAccessibleWhenPasscodeSetThisDeviceOnly
        return query
    }

    public func load() throws -> StoredSignIn? {
        var query = itemQuery
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var found: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &found)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess else { throw KeychainError(status: status) }
        guard let data = found as? Data, let signIn = try? JSONDecoder().decode(StoredSignIn.self, from: data)
        else {
            // Unreadable for good, so the person signs in again.
            try delete()
            return nil
        }
        return signIn
    }

    public func save(_ signIn: StoredSignIn) throws {
        let data = try JSONEncoder().encode(signIn)
        // Update first: deleting and adding would lose the old item if the add failed.
        var status = SecItemUpdate(itemQuery as CFDictionary, [kSecValueData as String: data] as CFDictionary)
        if status == errSecItemNotFound {
            var query = addQuery
            query[kSecValueData as String] = data
            status = SecItemAdd(query as CFDictionary, nil)
        }
        guard status == errSecSuccess else { throw KeychainError(status: status) }
    }

    public func delete() throws {
        let status = SecItemDelete(itemQuery as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else { throw KeychainError(status: status) }
    }
}
