import Foundation

public typealias Send = @Sendable (URLRequest) async throws -> (Data, HTTPURLResponse)

public enum GoogleError: Error, Equatable {
    case invalidGrant, refused(Int)
}

public struct GoogleTokens: Sendable {
    private let clientID: String
    private let send: Send

    public init(clientID: String, send: @escaping Send) {
        self.clientID = clientID
        self.send = send
    }

    public func exchange(code: String, request: SignInRequest) async throws -> (idToken: IDToken, refreshToken: String) {
        let answer = try await token([
            "grant_type": "authorization_code", "code": code, "code_verifier": request.verifier,
            "redirect_uri": request.redirect, "client_id": clientID,
        ])
        let idToken = try IDToken(raw: answer.id_token, clientID: clientID, nonce: request.nonce)
        guard let refreshToken = answer.refresh_token else { throw SignInError.noRefreshToken }
        return (idToken, refreshToken)
    }

    public func renew(refreshToken: String) async throws -> IDToken {
        let answer = try await token([
            "grant_type": "refresh_token", "refresh_token": refreshToken, "client_id": clientID,
        ])
        return try IDToken(raw: answer.id_token, clientID: clientID, nonce: nil)
    }

    /// A failure is ignored.
    public func revoke(refreshToken: String) async {
        _ = try? await post("https://oauth2.googleapis.com/revoke", ["token": refreshToken])
    }

    private struct Answer: Decodable {
        let id_token: String, refresh_token: String?
    }

    private func token(_ fields: [String: String]) async throws -> Answer {
        let (data, response) = try await post("https://oauth2.googleapis.com/token", fields)
        guard response.statusCode == 200 else {
            let error = (try? JSONDecoder().decode([String: String].self, from: data))?["error"]
            if response.statusCode == 400, error == "invalid_grant" { throw GoogleError.invalidGrant }
            throw GoogleError.refused(response.statusCode)
        }
        // A decoding error can quote the server's text, so it isn't passed on.
        guard let answer = try? JSONDecoder().decode(Answer.self, from: data) else { throw SignInError.badToken }
        return answer
    }

    private func post(_ address: String, _ fields: [String: String]) async throws -> (Data, HTTPURLResponse) {
        let plain = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~")
        var request = URLRequest(url: URL(string: address)!)
        request.httpMethod = "POST"
        request.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
        request.httpBody = Data(fields.map { name, value in
            "\(name)=\(value.addingPercentEncoding(withAllowedCharacters: plain)!)"
        }.joined(separator: "&").utf8)
        return try await send(request)
    }
}
