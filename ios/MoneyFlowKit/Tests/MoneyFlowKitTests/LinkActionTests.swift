import Foundation
import MoneyFlowKit
import Testing

private func action(_ text: String) throws -> LinkAction {
    linkAction(for: try #require(URL(string: text)))
}

@Suite struct LinkActionTests {
    @Test(arguments: [
        "moneyflow://app", "moneyflow://app/", "moneyflow://app/plan?month=2030-01",
        "MONEYFLOW://APP",
        "moneyflow://app/?x=gcp-iap-mode=DO_SESSION_REFRESH",
        "moneyflow://app/?x=DO_SESSION_REFRESH", "moneyflow://app/?x=CLEAR_LOGIN_COOKIE",
    ])
    func appAddressStays(text: String) throws {
        #expect(try action(text) == .stay)
    }

    @Test func sessionRefreshSignsInAgain() throws {
        #expect(try action("moneyflow://app/?gcp-iap-mode=DO_SESSION_REFRESH") == .signInAgain)
    }

    @Test func sessionRefreshWinsOverClearLoginCookie() throws {
        let both = "moneyflow://app/?gcp-iap-mode=CLEAR_LOGIN_COOKIE&gcp-iap-mode=DO_SESSION_REFRESH"
        #expect(try action(both) == .signInAgain)
    }

    @Test func clearLoginCookieIsAnotherAccount() throws {
        #expect(try action("moneyflow://app/?gcp-iap-mode=CLEAR_LOGIN_COOKIE") == .anotherAccount)
        // Without this the stub's constant answer passes the line above.
        #expect(try action("moneyflow://app/") == .stay)
    }

    @Test(arguments: [
        "http://example.com", "https://example.com/x", "HTTPS://EXAMPLE.COM",
        "mailto:someone@example.com", "tel:+10000000000",
        "https://example.com/?gcp-iap-mode=DO_SESSION_REFRESH",
    ])
    func outsideLinkGoesToTheBrowser(text: String) throws {
        #expect(try action(text) == .browser)
    }

    @Test(arguments: [
        "moneyflow://app.evil.com", "moneyflow://user@app", "moneyflow://:secret@app", "moneyflow://app:81",
        "moneyflow://other", "javascript:alert(1)", "file:///tmp/x",
        "data:text/html,x", "about:blank", "ftp://example.com/x",
    ])
    func everythingElseIsRefused(text: String) throws {
        #expect(try action(text) == .refuse)
    }
}
