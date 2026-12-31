import XCTest

/// The native screens for a page that can't open.
final class CardTests: XCTestCase {
    @MainActor
    func testRefusedSignInShowsSignInCard() async throws {
        let app = try await launch("fail=401")
        XCTAssertTrue(app.buttons["Sign in with Google"].waitForExistence(timeout: 10))
    }

    @MainActor
    func testRefusedAccountShowsNoAccess() async throws {
        let app = try await launch("fail=403")
        XCTAssertTrue(app.staticTexts["This account has no access"].waitForExistence(timeout: 10))
    }

    @MainActor
    func testOfflineCardGoesToThePageByItself() async throws {
        let app = try await launch("fail=500")
        let card = app.staticTexts["Can't reach MoneyFlow"]
        XCTAssertTrue(card.waitForExistence(timeout: 10))

        try await Stub.set("fail=0")
        XCTAssertTrue(app.firstPageText.waitForExistence(timeout: 20))
        XCTAssertFalse(card.exists)
    }

    @MainActor
    func testTryAgainOpensThePage() async throws {
        let app = try await launch("fail=500")
        let button = app.buttons["Try again"]
        XCTAssertTrue(button.waitForExistence(timeout: 10))

        try await Stub.set("fail=0")
        button.tap()
        // Sooner than the app's own 10 s retry.
        XCTAssertTrue(app.firstPageText.waitForExistence(timeout: 5))
        XCTAssertFalse(button.exists)
    }

    @MainActor
    func testSlowServerShowsOpeningThenWaking() async throws {
        let app = try await launch("delay=8")
        XCTAssertTrue(app.staticTexts["Opening MoneyFlow…"].waitForExistence(timeout: 5))
        XCTAssertFalse(app.staticTexts["The server is waking up."].exists)
        XCTAssertTrue(app.staticTexts["The server is waking up."].waitForExistence(timeout: 8))

        try await Stub.set("delay=0")
        XCTAssertTrue(app.firstPageText.waitForExistence(timeout: 30))
        XCTAssertFalse(app.staticTexts["Opening MoneyFlow…"].exists)
    }
}
