import XCTest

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

extension XCTestCase {
    /// Starts the app against the stub, with these switches set.
    @MainActor
    func launch(_ switches: String? = nil) async throws -> XCUIApplication {
        try await Stub.reset()
        addTeardownBlock { try await Stub.reset() }
        if let switches { try await Stub.set(switches) }
        let app = XCUIApplication()
        app.launchArguments = ["-localServer", "8872", "-stubToken", "stub-token"]
        app.launch()
        return app
    }
}

extension XCUIApplication {
    /// Text that only the first page has.
    var firstPageText: XCUIElement { webViews.staticTexts["LEFT IN PLAN"] }

    func tapLink(startingWith name: String) {
        webViews.links.matching(NSPredicate(format: "label BEGINSWITH %@", name)).firstMatch.tap()
    }
}
