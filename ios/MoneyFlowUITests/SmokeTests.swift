import XCTest

final class SmokeTests: XCTestCase {
    /// With no Local.xcconfig, so no settings.
    @MainActor
    func testMissingSettingIsNamed() {
        let app = XCUIApplication()
        app.launch()
        app.unlock()
        XCTAssertTrue(app.staticTexts["The app isn't set up"].waitForExistence(timeout: 10))
        XCTAssertTrue(app.staticTexts["A setting is missing: MF_HOST"].exists)
    }
}
