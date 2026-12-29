import CryptoKit
import Foundation
import MoneyFlowKit
import Testing

private func items(_ url: URL) -> [String: String] {
    let list = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
    return Dictionary(list.map { ($0.name, $0.value ?? "") }, uniquingKeysWith: { first, _ in first })
}

private func callback(_ query: String) -> URL {
    URL(string: "com.googleusercontent.apps.123-abc:/oauth2redirect?\(query)")!
}

@Suite struct SignInRequestTests {
    private let request = SignInRequest(clientID: clientID)

    @Test func addressIsGooglesAuthorizationPage() {
        let url = request.url
        #expect(url.scheme == "https")
        #expect(url.host() == "accounts.google.com")
        #expect(url.path() == "/o/oauth2/v2/auth")
        let query = items(url)
        #expect(query["response_type"] == "code")
        #expect(query["client_id"] == clientID)
        #expect(query["scope"] == "openid email")
        #expect(query["prompt"] == "select_account")
        #expect(query["code_challenge_method"] == "S256")
    }

    @Test func challengeIsTheHashOfTheVerifier() {
        let expected = base64URL(Data(SHA256.hash(data: Data(request.verifier.utf8))))
        #expect(items(request.url)["code_challenge"] == expected)
        #expect(request.verifier.count >= 43)
    }

    @Test func stateAndNonceAreInTheAddress() {
        #expect(!request.state.isEmpty)
        #expect(!request.nonce.isEmpty)
        #expect(items(request.url)["state"] == request.state)
        #expect(items(request.url)["nonce"] == request.nonce)
    }

    @Test func redirectIsTheReversedClientID() {
        #expect(request.callbackScheme == "com.googleusercontent.apps.123-abc")
        #expect(request.redirect == "com.googleusercontent.apps.123-abc:/oauth2redirect")
        #expect(items(request.url)["redirect_uri"] == "com.googleusercontent.apps.123-abc:/oauth2redirect")
    }

    @Test func twoRequestsShareNoSecret() {
        let other = SignInRequest(clientID: clientID)
        #expect(request.verifier != other.verifier)
        #expect(request.state != other.state)
        #expect(request.nonce != other.nonce)
    }

    @Test func rightStateGivesTheCode() {
        #expect(throws: Never.self) {
            let code = try request.code(from: callback("state=\(request.state)&code=abc"))
            #expect(code == "abc")
        }
    }

    @Test func otherStateIsRefused() {
        #expect(throws: SignInError.wrongState) {
            try request.code(from: callback("state=other&code=abc"))
        }
    }

    @Test func errorAnswerIsACancel() {
        #expect(throws: SignInError.cancelled("access_denied")) {
            try request.code(from: callback("state=\(request.state)&error=access_denied"))
        }
    }

    @Test func answerWithNoCodeIsRefused() {
        #expect(throws: SignInError.noCode) {
            try request.code(from: callback("state=\(request.state)"))
        }
    }
}
