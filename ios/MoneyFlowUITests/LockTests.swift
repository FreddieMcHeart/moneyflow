import XCTest

/// The lock and the cover. The 60 s rule is tested in MoneyFlowKit, no test here waits that long.
final class LockTests: XCTestCase {
    @MainActor
    func testNothingLoadsBeforeUnlock() async throws {
        // The first request uses the switch up, so it stays only if none came.
        let app = try await launch("fail=500&once=1", locked: true)
        try await Task.sleep(for: .seconds(5))
        let state = try await Stub.set("")
        XCTAssertEqual(state.fail, 500, "a request left the app before the unlock")
        XCTAssertTrue(app.question.exists, "no question at start")
        XCTAssertTrue(app.lockedCard.exists)
        XCTAssertTrue(app.staticTexts["Use Face ID or your passcode to open it."].exists)
        XCTAssertFalse(app.firstPageText.exists, "page text behind the lock")

        try await Stub.reset()
        app.unlock()
        XCTAssertTrue(app.firstPageText.waitForExistence(timeout: 30))
        XCTAssertFalse(app.lockedCard.exists)
    }

    @MainActor
    func testAfterCancelTheCardStaysUntilUnlock() async throws {
        let app = try await launch("fail=500&once=1", locked: true)
        guard app.lockedCard.waitForExistence(timeout: 5) else { return XCTFail("no Locked card at start") }
        guard app.question.waitForExistence(timeout: 10) else { return XCTFail("no question at start") }

        Biometrics.nonMatch()
        let cancel = XCUIApplication.springboard.buttons["com.apple.localauthentication.ax.authentication.button.cancel"]
            .firstMatch
        try await Task.sleep(for: .seconds(2))
        XCTAssertTrue(cancel.waitForExistence(timeout: 5))
        cancel.tap()
        XCTAssertTrue(app.question.waitForNonExistence(timeout: 5))
        XCTAssertFalse(app.question.waitForExistence(timeout: 5), "asked again by itself")
        XCTAssertTrue(app.lockedCard.exists)
        XCTAssertFalse(app.firstPageText.exists, "page text behind the lock")
        let state = try await Stub.set("")
        XCTAssertEqual(state.fail, 500, "a request left the app before the unlock")

        try await Stub.reset()
        app.buttons["Unlock"].tap()
        XCTAssertTrue(app.question.waitForExistence(timeout: 10), "Unlock didn't ask")
        app.unlock()
        XCTAssertTrue(app.firstPageText.waitForExistence(timeout: 30))
    }

    @MainActor
    func testBackWithinAMinuteAsksNothing() async throws {
        let app = try await launch(locked: true)
        guard app.question.waitForExistence(timeout: 10) else { return XCTFail("no question at start") }
        app.unlock()
        let search = try openSearch(app)

        XCUIDevice.shared.press(.home)
        try await Task.sleep(for: .seconds(3))
        XCTAssertNotEqual(app.state, .runningForeground)
        app.activate()

        XCTAssertFalse(app.question.waitForExistence(timeout: 3), "asked again")
        XCTAssertFalse(app.lockedCard.exists)
        XCTAssertFalse(app.cover.exists, "the cover stayed")
        XCTAssertTrue(search.waitForExistence(timeout: 5))
        XCTAssertEqual(search.value as? String, "abc")
    }

    @MainActor
    func testQuestionComesAgainAfterHome() async throws {
        try XCTSkipIf(Biometrics.isTouch, "Home doesn't leave the app while the Touch ID sheet is up")
        let app = try await launch(locked: true)
        guard app.question.waitForExistence(timeout: 10) else { return XCTFail("no question at start") }

        XCUIDevice.shared.press(.home)
        try await Task.sleep(for: .seconds(3))
        XCTAssertNotEqual(app.state, .runningForeground)
        XCTAssertFalse(app.question.exists)
        app.activate()

        XCTAssertTrue(app.question.waitForExistence(timeout: 10), "not asked again")
        app.unlock()
        XCTAssertTrue(app.firstPageText.waitForExistence(timeout: 30))
    }

    @MainActor
    func testQuestionComesAgainAfterTheSwitcher() async throws {
        try XCTSkipIf(Biometrics.isTouch, "The switcher doesn't open while the Touch ID sheet is up")
        let app = try await launch(locked: true)
        guard app.question.waitForExistence(timeout: 10) else { return XCTFail("no question at start") }

        openSwitcher(app)
        XCTAssertTrue(app.question.waitForNonExistence(timeout: 5), "the switcher didn't close the question")
        app.activate()

        XCTAssertTrue(app.question.waitForExistence(timeout: 10), "not asked again")
        app.unlock()
        XCTAssertTrue(app.firstPageText.waitForExistence(timeout: 30))
    }

    @MainActor
    func testSwitcherShowsNoPage() async throws {
        let app = try await launch()
        XCTAssertTrue(app.firstPageText.waitForExistence(timeout: 30))
        try checkSwitcher(app, name: "switcher")
    }

    @MainActor
    func testSwitcherShowsNoKeyboard() async throws {
        let app = try await launch()
        XCTAssertTrue(app.firstPageText.waitForExistence(timeout: 30))
        _ = try openSearch(app)
        XCTAssertTrue(app.keyboards.firstMatch.waitForExistence(timeout: 5), "no keyboard to hide")
        try checkSwitcher(app, name: "switcher-keyboard")
    }

    // Sign out from the icon's quick action needs a stored sign-in, which a stub run doesn't have.
    // It is checked by hand.

    /// Goes to Transactions and types in its search field.
    @MainActor
    private func openSearch(_ app: XCUIApplication) throws -> XCUIElement {
        XCTAssertTrue(app.firstPageText.waitForExistence(timeout: 30))
        app.tapLink(startingWith: "Transactions")
        let search = app.webViews.searchFields["Search"]
        XCTAssertTrue(search.waitForExistence(timeout: 10))
        search.tap()
        search.typeText("abc")
        return search
    }

    @MainActor
    private func openSwitcher(_ app: XCUIApplication) {
        let from = app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.999))
        let to = app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.6))
        from.press(forDuration: 0.05, thenDragTo: to, withVelocity: .slow, thenHoldForDuration: 1.5)
    }

    /// Checks that the app's card in the switcher is one colour, and comes back.
    @MainActor
    private func checkSwitcher(_ app: XCUIApplication, name: String) throws {
        openSwitcher(app)
        let springboard = XCUIApplication.springboard
        let card = springboard.otherElements
            .matching(NSPredicate(format: "identifier BEGINSWITH 'card:' AND label == 'MoneyFlow'")).firstMatch
        XCTAssertTrue(card.waitForExistence(timeout: 5), "not in the app switcher")
        sleep(2) // the card is still moving
        let screenshot = XCUIScreen.main.screenshot()
        let attachment = XCTAttachment(screenshot: screenshot)
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)

        let share = try oneColourShare(of: screenshot.image, card: card.frame)
        XCTAssertGreaterThan(share, 0.995, "something of the page shows in the app switcher")

        app.activate()
        XCTAssertTrue(app.webViews.firstMatch.waitForExistence(timeout: 10))
        XCTAssertTrue(app.cover.waitForNonExistence(timeout: 5), "the cover stayed")
        XCTAssertFalse(app.question.exists, "asked again")
    }

    /// The share of the card's pixels close to its commonest colour. The edges and the middle,
    /// where the cover has its logo, are left out.
    private func oneColourShare(of image: UIImage, card: CGRect) throws -> Double {
        let source = try XCTUnwrap(image.cgImage)
        let width = source.width, height = source.height
        var pixels = [UInt8](repeating: 0, count: width * height * 4)
        let context = try XCTUnwrap(CGContext(
            data: &pixels, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4,
            space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
        context.draw(source, in: CGRect(x: 0, y: 0, width: width, height: height))

        let scale = image.size.width > 0 ? CGFloat(width) / image.size.width : 1
        let screen = CGRect(origin: .zero, size: image.size)
        let area = card.insetBy(dx: card.width * 0.12, dy: card.height * 0.08).intersection(screen)
        XCTAssertGreaterThan(area.width, 40, "too little of the card on the screen")
        let logo = card.insetBy(dx: card.width * 0.3, dy: card.height * 0.38)

        var colours: [[UInt8]] = []
        for y in stride(from: area.minY, to: area.maxY, by: 1) {
            for x in stride(from: area.minX, to: area.maxX, by: 1) where !logo.contains(CGPoint(x: x, y: y)) {
                let at = (Int(y * scale) * width + Int(x * scale)) * 4
                colours.append(Array(pixels[at..<at + 3]))
            }
        }
        let counts = Dictionary(colours.map { ($0, 1) }, uniquingKeysWith: +)
        let common = try XCTUnwrap(counts.max { $0.value < $1.value }).key
        let close = colours.filter { colour in zip(colour, common).allSatisfy { abs(Int($0) - Int($1)) <= 6 } }
        return Double(close.count) / Double(colours.count)
    }
}
