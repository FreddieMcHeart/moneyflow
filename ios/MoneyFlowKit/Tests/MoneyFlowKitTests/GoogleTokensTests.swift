import Foundation
import MoneyFlowKit
import Testing

private let tokenAddress = "https://oauth2.googleapis.com/token"

private func google(_ recorder: Recorder) -> GoogleTokens {
    GoogleTokens(clientID: clientID, send: recorder.send)
}

@Suite struct GoogleTokensTests {
    @Test func exchangePostsTheCodeWithNoSecret() async throws {
        let request = SignInRequest(clientID: clientID)
        let idToken = makeIDToken(nonce: request.nonce)
        let recorder = Recorder { _, _ in json(200, ["id_token": idToken, "refresh_token": "refresh-1"]) }

        let result = try? await google(recorder).exchange(code: "code-1", request: request)

        let sent = try #require(recorder.requests.first)
        #expect(recorder.requests.count == 1)
        #expect(sent.request.url?.absoluteString == tokenAddress)
        #expect(sent.request.httpMethod == "POST")
        #expect(sent.request.value(forHTTPHeaderField: "Content-Type") == "application/x-www-form-urlencoded")
        #expect(form(sent.body) == [
            "grant_type": "authorization_code", "code": "code-1", "code_verifier": request.verifier,
            "redirect_uri": request.redirect, "client_id": clientID,
        ])
        #expect(result?.idToken.raw == idToken)
        #expect(result?.refreshToken == "refresh-1")
    }

    @Test func exchangeWithNoRefreshTokenIsRefused() async {
        let request = SignInRequest(clientID: clientID)
        let idToken = makeIDToken(nonce: request.nonce)
        let recorder = Recorder { _, _ in json(200, ["id_token": idToken]) }
        await #expect(throws: SignInError.noRefreshToken) {
            try await google(recorder).exchange(code: "code-1", request: request)
        }
    }

    @Test func exchangeComparesTheNonce() async {
        let recorder = Recorder { _, _ in
            json(200, ["id_token": makeIDToken(nonce: "someone-else"), "refresh_token": "refresh-1"])
        }
        await #expect(throws: SignInError.wrongNonce) {
            try await google(recorder).exchange(code: "code-1", request: SignInRequest(clientID: clientID))
        }
    }

    @Test func renewPostsTheRefreshToken() async throws {
        let idToken = makeIDToken()
        let recorder = Recorder { _, _ in json(200, ["id_token": idToken]) }

        let result = try? await google(recorder).renew(refreshToken: "refresh-1")

        let sent = try #require(recorder.requests.first)
        #expect(sent.request.url?.absoluteString == tokenAddress)
        #expect(sent.request.httpMethod == "POST")
        #expect(form(sent.body) == [
            "grant_type": "refresh_token", "refresh_token": "refresh-1", "client_id": clientID,
        ])
        #expect(result?.raw == idToken)
    }

    @Test func renewedTokenWithNoNonceIsAccepted() async {
        let idToken = makeIDToken(nonce: nil)
        let recorder = Recorder { _, _ in json(200, ["id_token": idToken]) }
        await #expect(throws: Never.self) {
            let token = try await google(recorder).renew(refreshToken: "refresh-1")
            #expect(token.raw == idToken)
        }
    }

    @Test func renewedTokenForAnotherAudienceIsRefused() async {
        let recorder = Recorder { _, _ in
            json(200, ["id_token": makeIDToken(audience: "999-zzz.apps.googleusercontent.com")])
        }
        await #expect(throws: SignInError.wrongAudience) {
            try await google(recorder).renew(refreshToken: "refresh-1")
        }
    }

    @Test func invalidGrantIsNamed() async {
        let recorder = Recorder { _, _ in json(400, ["error": "invalid_grant"]) }
        await #expect(throws: GoogleError.invalidGrant) {
            try await google(recorder).renew(refreshToken: "refresh-1")
        }
    }

    @Test func serverErrorIsARefusal() async {
        let recorder = Recorder { _, _ in json(500, ["error": "internal_failure"]) }
        await #expect(throws: GoogleError.refused(500)) {
            try await google(recorder).renew(refreshToken: "refresh-1")
        }
    }

    @Test func networkErrorComesThrough() async {
        let recorder = Recorder { _, _ in throw URLError(.notConnectedToInternet) }
        await #expect(throws: URLError(.notConnectedToInternet)) {
            try await google(recorder).renew(refreshToken: "refresh-1")
        }
    }

    @Test func valuesAreFormEncoded() async throws {
        let recorder = Recorder { _, _ in json(400, ["error": "invalid_grant"]) }
        _ = try? await google(recorder).exchange(code: "4/a+b&c", request: SignInRequest(clientID: clientID))
        let sent = try #require(recorder.requests.first)
        #expect(form(sent.body)["code"] == "4/a+b&c")
    }

    @Test func revokePostsTheTokenAndIgnoresAFailure() async throws {
        let recorder = Recorder { _, _ in throw URLError(.notConnectedToInternet) }
        await google(recorder).revoke(refreshToken: "refresh-1")
        let sent = try #require(recorder.requests.first)
        #expect(recorder.requests.count == 1)
        #expect(sent.request.url?.absoluteString == "https://oauth2.googleapis.com/revoke")
        #expect(sent.request.httpMethod == "POST")
        #expect(form(sent.body)["token"] == "refresh-1")
    }
}
