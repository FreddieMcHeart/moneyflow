import XCTest

/// The page fills the screen to its top and bottom edges.
final class EdgeTests: XCTestCase {
    /// The frames of the window and of the web view, once the page is there.
    @MainActor
    private func frames() async throws -> (window: CGRect, web: CGRect) {
        let app = try await launch()
        XCTAssertTrue(app.firstPageText.waitForExistence(timeout: 30))
        return (app.windows.firstMatch.frame, app.webViews.firstMatch.frame)
    }

    @MainActor
    func testWebViewStartsAtTheTopOfTheWindow() async throws {
        let (window, web) = try await frames()
        XCTAssertEqual(web.minY, window.minY, accuracy: 0.5)
    }

    @MainActor
    func testWebViewEndsAtTheBottomOfTheWindow() async throws {
        let (window, web) = try await frames()
        XCTAssertEqual(web.maxY, window.maxY, accuracy: 0.5)
    }

    /// Upright the side insets are 0, so the web view is as wide as the window.
    @MainActor
    func testWebViewKeepsTheSides() async throws {
        let (window, web) = try await frames()
        XCTAssertEqual(web.minX, window.minX, accuracy: 0.5)
        XCTAssertEqual(web.maxX, window.maxX, accuracy: 0.5)
    }

    /// A guard: it passed before the page got to the edges too.
    /// The card's background has no element of its own, so the screen's pixels are read: the corners
    /// show the same colour as the margin beside the card.
    @MainActor
    func testOfflineCardCoversTheWholeWindow() async throws {
        let app = try await launch("fail=500")
        XCTAssertTrue(app.staticTexts["Can't reach MoneyFlow"].waitForExistence(timeout: 10))

        let image = try XCTUnwrap(app.screenshot().image.cgImage)
        let (right, bottom) = (image.width - 5, image.height - 5)
        let margin = try pixel(image, 4, image.height / 2)
        for (x, y) in [(4, 4), (right, 4), (4, bottom), (right, bottom)] {
            XCTAssertEqual(try pixel(image, x, y), margin, "at \(x), \(y)")
        }
    }

    /// One pixel as RGBA bytes, counted from the top left.
    private func pixel(_ image: CGImage, _ x: Int, _ y: Int) throws -> [UInt8] {
        let one = try XCTUnwrap(image.cropping(to: CGRect(x: x, y: y, width: 1, height: 1)))
        var bytes = [UInt8](repeating: 0, count: 4)
        try bytes.withUnsafeMutableBytes { buffer in
            let context = try XCTUnwrap(CGContext(
                data: buffer.baseAddress, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
                space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
            context.draw(one, in: CGRect(x: 0, y: 0, width: 1, height: 1))
        }
        return bytes
    }
}
