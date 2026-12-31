import XCTest

/// A 401 on the page's own requests.
final class SessionTests: XCTestCase {
    @MainActor
    func testRefusedCallShowsThatTheSessionEnded() async throws {
        let app = try await launch()
        XCTAssertTrue(app.firstPageText.waitForExistence(timeout: 30))
        try await Stub.set("fail=401&once=1&path=/api")
        app.tapLink(startingWith: "Months")
        // The stub token is never renewed, so this 401 can't be retried and the page gets it.
        // The retry with a renewed token is tested in MoneyFlowKit.
        XCTAssertTrue(app.webViews.staticTexts["Your session ended"].waitForExistence(timeout: 10))
    }
}
