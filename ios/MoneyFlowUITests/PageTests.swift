import XCTest

/// The pages themselves inside the app.
final class PageTests: XCTestCase {
    /// Each page's link, and text that only that page has.
    @MainActor
    private func pages(of app: XCUIApplication) -> [(String, XCUIElement)] {
        let web = app.webViews
        return [
            ("This cycle", app.firstPageText),
            ("Months", web.staticTexts["BALANCE"]),
            ("Transactions", web.searchFields["Search"]),
            ("Plan", web.buttons["Add a plan line"]),
            ("Categories", web.buttons["Add category"]),
            ("Accounts", web.staticTexts["What I have and what people owe me"]),
        ]
    }

    @MainActor
    func testSixPagesAndBack() async throws {
        let app = try await launch()
        let pages = pages(of: app)
        XCTAssertTrue(pages[0].1.waitForExistence(timeout: 30))
        for (name, mark) in pages.dropFirst() {
            app.tapLink(startingWith: name)
            XCTAssertTrue(mark.waitForExistence(timeout: 10), name)
        }
        // Back through the pages' own links. A synthetic touch doesn't start WebKit's edge swipe.
        for (name, mark) in pages.dropLast().reversed() {
            app.tapLink(startingWith: name)
            XCTAssertTrue(mark.waitForExistence(timeout: 10), "back to \(name)")
        }
    }

    @MainActor
    func testThemeIsThereAfterRestart() async throws {
        let app = try await launch()
        let dark = app.webViews.switches["Dark theme"]
        let light = app.webViews.switches["Light theme"]
        XCTAssertTrue(app.firstPageText.waitForExistence(timeout: 30))
        // Start from light, whatever the last run left.
        if light.exists { light.tap() }
        dark.tap()
        XCTAssertTrue(light.waitForExistence(timeout: 5))

        app.terminate()
        app.launch()
        app.unlock()
        XCTAssertTrue(light.waitForExistence(timeout: 30))
        light.tap()
        XCTAssertTrue(dark.waitForExistence(timeout: 5))
    }

    /// The only outside link is on a copy, so mark the demo store first (ios/README.md).
    @MainActor
    func testOutsideLinkLeavesTheApp() async throws {
        let app = try await launch()
        XCTAssertTrue(app.firstPageText.waitForExistence(timeout: 30))
        let link = app.webViews.links["Open the live app"]
        try XCTSkipUnless(link.waitForExistence(timeout: 3), "the store isn't marked as a copy")
        link.tap()
        let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        XCTAssertTrue(safari.wait(for: .runningForeground, timeout: 10))
        app.activate()
        XCTAssertTrue(app.firstPageText.waitForExistence(timeout: 10))
    }
}
