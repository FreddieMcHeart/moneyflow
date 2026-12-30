import CryptoKit
import Foundation

public enum SignInError: Error, Equatable {
    case cancelled(String), wrongState, noCode, wrongAudience, wrongIssuer, wrongNonce, badToken, noRefreshToken
}

public struct SignInRequest: Sendable {
    public let url: URL, callbackScheme: String, redirect: String, verifier: String, state: String, nonce: String

    public init(clientID: String) {
        callbackScheme = clientID.split(separator: ".").reversed().joined(separator: ".")
        redirect = callbackScheme + ":/oauth2redirect"
        verifier = Self.random()
        state = Self.random()
        nonce = Self.random()

        var components = URLComponents(string: "https://accounts.google.com/o/oauth2/v2/auth")!
        components.queryItems = [
            "response_type": "code",
            "client_id": clientID,
            "redirect_uri": redirect,
            "scope": "openid email",
            "prompt": "select_account",
            "state": state,
            "nonce": nonce,
            "code_challenge": Data(SHA256.hash(data: Data(verifier.utf8))).base64URL,
            "code_challenge_method": "S256",
        ].map { URLQueryItem(name: $0.key, value: $0.value) }
        url = components.url!
    }

    public func code(from callback: URL) throws -> String {
        let items = URLComponents(url: callback, resolvingAgainstBaseURL: false)?.queryItems ?? []
        func value(_ name: String) -> String? { items.first { $0.name == name }?.value }

        guard value("state") == state else { throw SignInError.wrongState }
        if let error = value("error") { throw SignInError.cancelled(error) }
        guard let code = value("code"), !code.isEmpty else { throw SignInError.noCode }
        return code
    }

    /// 32 bytes from the system's secure generator: 43 characters, the least PKCE allows.
    private static func random() -> String {
        Data((0..<32).map { _ in UInt8.random(in: .min ... .max) }).base64URL
    }
}

private extension Data {
    var base64URL: String {
        base64EncodedString()
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }
}
