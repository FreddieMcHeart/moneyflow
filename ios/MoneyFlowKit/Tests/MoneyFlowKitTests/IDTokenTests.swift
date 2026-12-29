import Foundation
import MoneyFlowKit
import Testing

@Suite struct IDTokenTests {
    @Test(arguments: ["https://accounts.google.com", "accounts.google.com"])
    func bothGoogleIssuersAreAccepted(issuer: String) throws {
        let raw = makeIDToken(issuer: issuer, nonce: "n-1")
        let token = try #require(try? IDToken(raw: raw, clientID: clientID, nonce: "n-1"))
        #expect(token.raw == raw)
        #expect(token.expires == start.addingTimeInterval(3600))
    }

    @Test func otherAudienceIsRefusedWithoutShowingTheToken() {
        let raw = makeIDToken(audience: "999-zzz.apps.googleusercontent.com")
        #expect(throws: SignInError.wrongAudience) {
            try IDToken(raw: raw, clientID: clientID, nonce: nil)
        }
        do {
            _ = try IDToken(raw: raw, clientID: clientID, nonce: nil)
        } catch {
            #expect(!String(reflecting: error).contains(raw))
        }
    }

    @Test func otherIssuerIsRefused() {
        #expect(throws: SignInError.wrongIssuer) {
            try IDToken(raw: makeIDToken(issuer: "https://money.example.com"), clientID: clientID, nonce: nil)
        }
    }

    @Test(arguments: ["other", nil] as [String?])
    func otherOrAbsentNonceIsRefused(nonce: String?) {
        #expect(throws: SignInError.wrongNonce) {
            try IDToken(raw: makeIDToken(nonce: nonce), clientID: clientID, nonce: "n-1")
        }
    }

    @Test(arguments: ["one.two", "one.two.three.four", "aGVhZGVy.bm90IGpzb24.c2ln"])
    func somethingElseThanATokenIsRefused(raw: String) {
        #expect(throws: SignInError.badToken) {
            try IDToken(raw: raw, clientID: clientID, nonce: nil)
        }
    }

    @Test func freshWith301SecondsLeft() throws {
        let raw = makeIDToken(expires: start.addingTimeInterval(301))
        let token = try #require(try? IDToken(raw: raw, clientID: clientID, nonce: nil))
        #expect(token.isFresh(at: start))
    }

    @Test func notFreshWith300SecondsLeft() throws {
        let raw = makeIDToken(expires: start.addingTimeInterval(300))
        let token = try #require(try? IDToken(raw: raw, clientID: clientID, nonce: nil))
        #expect(!token.isFresh(at: start))
    }

    @Test func descriptionsDoNotContainTheToken() throws {
        let raw = makeIDToken()
        let token = try #require(try? IDToken(raw: raw, clientID: clientID, nonce: nil))
        #expect(!"\(token)".contains(raw))
        #expect(!String(reflecting: token).contains(raw))
    }
}
