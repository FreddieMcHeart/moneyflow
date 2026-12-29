import Foundation
@testable import MoneyFlowKit
import Testing

/// Answers in place of the network: a 302 from `/redirect`, a 200 from anything else.
private final class StubProtocol: URLProtocol, @unchecked Sendable {
    private static let lock = NSLock()
    nonisolated(unsafe) private static var paths: [String] = []

    static var seen: [String] { lock.withLock { paths } }

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        let url = request.url!
        Self.lock.withLock { Self.paths.append(url.path()) }
        if url.path() == "/redirect" {
            let target = URL(string: "https://other.example.com/followed")!
            let response = HTTPURLResponse(
                url: url, statusCode: 302, httpVersion: "HTTP/1.1",
                headerFields: ["Location": target.absoluteString])!
            client?.urlProtocol(self, wasRedirectedTo: URLRequest(url: target), redirectResponse: response)
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        } else {
            let response = HTTPURLResponse(url: url, statusCode: 200, httpVersion: "HTTP/1.1", headerFields: [:])!
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        }
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}
}

@Suite(.timeLimit(.minutes(1))) struct TransportTests {
    @Test func redirectIsNotFollowed() async {
        let send = makeTransport(extraProtocols: [StubProtocol.self])
        let answer = try? await send(URLRequest(url: URL(string: "https://money.example.com/redirect")!))
        #expect(answer?.1.statusCode == 302)
        #expect(StubProtocol.seen == ["/redirect"])
    }

    @Test func nothingIsCached() {
        #expect(transportConfiguration().urlCache == nil)
    }

    @Test func noCookiesAreKept() {
        #expect(transportConfiguration().httpCookieStorage == nil)
    }

    @Test func oneRequestHasSixtySeconds() {
        #expect(transportConfiguration().timeoutIntervalForRequest == 60)
        #expect(transportConfiguration().timeoutIntervalForResource == 60)
    }
}
