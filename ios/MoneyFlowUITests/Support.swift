import XCTest
import notify

// The tests need the demo server behind ios/tools/stub_proxy.py on port 8872.

/// The stub's switches, set while the app runs.
enum Stub {
    struct State: Decodable {
        let fail: Int
    }

    @discardableResult
    static func set(_ query: String) async throws -> State {
        let url = URL(string: "http://127.0.0.1:8872/__stub?\(query)")!
        let (data, _) = try await URLSession.shared.data(from: url)
        return try JSONDecoder().decode(State.self, from: data)
    }

    static func reset() async throws {
        try await set("fail=0&once=0&path=&delay=0")
    }
}

/// The simulator's Face ID (iPhone) or Touch ID (iPad), answered from the test.
@MainActor
enum Biometrics {
    static var isTouch: Bool { UIDevice.current.userInterfaceIdiom == .pad }

    static func enrol() {
        var token: Int32 = 0
        let name = "com.apple.BiometricKit.enrollmentChanged"
        notify_register_check(name, &token)
        notify_set_state(token, 1)
        notify_post(name)
    }

    static func match() { post("match") }
    static func nonMatch() { post("nomatch") }

    private static func post(_ answer: String) {
        notify_post("com.apple.BiometricKit_Sim.\(isTouch ? "fingerTouch" : "pearl").\(answer)")
    }
}

extension XCTestCase {
    /// Starts the app against the stub, with these switches set. Unlocks it unless `locked`.
    @MainActor
    func launch(_ switches: String? = nil, locked: Bool = false) async throws -> XCUIApplication {
        try await Stub.reset()
        addTeardownBlock { try await Stub.reset() }
        if let switches { try await Stub.set(switches) }
        let app = XCUIApplication()
        app.launchArguments = ["-localServer", "8872", "-stubToken", "stub-token"]
        Biometrics.enrol()
        app.launch()
        if !locked { app.unlock() }
        return app
    }
}

extension XCUIApplication {
    static var springboard: XCUIApplication { XCUIApplication(bundleIdentifier: "com.apple.springboard") }

    /// The system's Face ID or Touch ID question. It isn't part of the app.
    var question: XCUIElement {
        let ids = ["authentication_ui", "com.apple.localauthentication.ax.authentication.alert"]
        return Self.springboard.descendants(matching: .any)
            .matching(NSPredicate(format: "identifier IN %@", ids)).firstMatch
    }

    var lockedCard: XCUIElement { staticTexts["MoneyFlow is locked"] }
    var cover: XCUIElement { descendants(matching: .any)["cover"] }

    /// Answers the question with a match. Does nothing when the app isn't locked.
    func unlock() {
        if !question.waitForExistence(timeout: 2) && !lockedCard.exists { return }
        XCTAssertTrue(question.waitForExistence(timeout: 10), "locked, but no question")
        Biometrics.match()
        XCTAssertTrue(question.waitForNonExistence(timeout: 10), "the question stayed after a match")
    }

    /// Text that only the first page has.
    var firstPageText: XCUIElement { webViews.staticTexts["LEFT IN PLAN"] }

    func tapLink(startingWith name: String) {
        webViews.links.matching(NSPredicate(format: "label BEGINSWITH %@", name)).firstMatch.tap()
    }
}
