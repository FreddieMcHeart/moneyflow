import Foundation

public struct IDToken: Sendable, Equatable, CustomStringConvertible, CustomDebugStringConvertible {
    public let raw: String, expires: Date

    /// `nonce` nil: not compared.
    public init(raw: String, clientID: String, nonce: String?) throws {
        struct Claims: Decodable {
            let iss: String, aud: String, exp: Double, nonce: String?
        }

        let parts = raw.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 3 else { throw SignInError.badToken }
        var payload = parts[1]
            .replacingOccurrences(of: "-", with: "+")
            .replacingOccurrences(of: "_", with: "/")
        payload += String(repeating: "=", count: (4 - payload.count % 4) % 4)
        guard let data = Data(base64Encoded: payload),
              let claims = try? JSONDecoder().decode(Claims.self, from: data)
        else { throw SignInError.badToken }

        guard ["https://accounts.google.com", "accounts.google.com"].contains(claims.iss) else {
            throw SignInError.wrongIssuer
        }
        guard claims.aud == clientID else { throw SignInError.wrongAudience }
        if let nonce, claims.nonce != nonce { throw SignInError.wrongNonce }

        self.raw = raw
        expires = Date(timeIntervalSince1970: claims.exp)
    }

    /// More than 5 minutes left.
    public func isFresh(at now: Date) -> Bool {
        expires.timeIntervalSince(now) > 300
    }

    public var description: String { "IDToken(expires: \(expires))" }
    public var debugDescription: String { description }
}
