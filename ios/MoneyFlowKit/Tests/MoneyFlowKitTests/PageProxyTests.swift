import Foundation
@testable import MoneyFlowKit
import Testing

/// Google and the server behind one `Send`. Google gives token number 0, 1 and so on.
private struct World {
    let google: Recorder
    let server: Recorder
    let proxy: PageProxy

    init(
        signedIn: Bool = true,
        google: @escaping Recorder.Answer = { index, _ in json(200, ["id_token": token(index)]) },
        server: @escaping Recorder.Answer = { _, _ in reply(200) }
    ) {
        let googleSide = Recorder(google)
        let serverSide = Recorder(server)
        let send: Send = { request in
            request.url?.host() == "oauth2.googleapis.com"
                ? try await googleSide.send(request) : try await serverSide.send(request)
        }
        self.google = googleSide
        self.server = serverSide
        let store = MemoryStore(signedIn ? StoredSignIn(refreshToken: "refresh-secret", date: start) : nil)
        let session = TokenSession(
            google: GoogleTokens(clientID: clientID, send: send), store: store, stubToken: nil, now: { start })
        let settings = AppSettings(
            baseURL: URL(string: "https://money.example.com")!, clientID: clientID, stubToken: nil)
        proxy = PageProxy(settings: settings, session: session, send: send)
    }
}

private func token(_ index: Int) -> String { makeIDToken(subject: "\(index)") }

private func page(_ address: String = "moneyflow://app/api/x", method: String = "GET") -> URLRequest {
    var request = URLRequest(url: URL(string: address)!)
    request.httpMethod = method
    return request
}

private func headers(_ request: URLRequest) -> [String: String] {
    Dictionary(
        (request.allHTTPHeaderFields ?? [:]).map { ($0.key.lowercased(), $0.value) },
        uniquingKeysWith: { first, _ in first })
}

private func headers(_ response: HTTPURLResponse) -> [String: String] {
    Dictionary(
        response.allHeaderFields.map { ("\($0.key)".lowercased(), "\($0.value)") },
        uniquingKeysWith: { first, _ in first })
}

private func authorizations(_ recorder: Recorder) -> [String?] {
    recorder.requests.map { $0.request.value(forHTTPHeaderField: "Authorization") }
}

private let payload = Data((0..<300_000).map { UInt8($0 % 251) })

@Suite(.timeLimit(.minutes(1))) struct PageProxyTests {
    @Test func pathAndQueryGoByteForByte() async throws {
        let world = World()
        _ = try? await world.proxy.answer(page("moneyflow://app/api/x/c%2Fd?a=1%2F2&b="))
        let sent = try #require(world.server.requests.first)
        #expect(sent.request.url?.absoluteString == "https://money.example.com/api/x/c%2Fd?a=1%2F2&b=")
    }

    @Test func methodBodyAndOtherHeadersPass() async throws {
        let world = World()
        var request = page(method: "PATCH")
        request.httpBody = Data("{}".utf8)
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue("yes", forHTTPHeaderField: "X-Page")
        _ = try? await world.proxy.answer(request)
        let sent = try #require(world.server.requests.first)
        #expect(sent.request.httpMethod == "PATCH")
        #expect(sent.body == Data("{}".utf8))
        #expect(headers(sent.request)["content-type"] == "application/json")
        #expect(headers(sent.request)["x-page"] == "yes")
    }

    @Test(arguments: [
        ["Origin", "Cookie", "Host", "Authorization"],
        ["origin", "cookie", "host", "authorization"],
        ["ORIGIN", "COOKIE", "HOST", "AUTHORIZATION"],
    ])
    func pagesOwnIdentityHeadersAreReplaced(names: [String]) async throws {
        let world = World()
        var request = page()
        for name in names { request.setValue("from-the-page", forHTTPHeaderField: name) }
        _ = try? await world.proxy.answer(request)
        let sent = try #require(world.server.requests.first)
        let result = headers(sent.request)
        #expect(result["origin"] == nil)
        #expect(result["cookie"] == nil)
        #expect(result["host"] == nil)
        #expect(result["authorization"] == "Bearer \(token(0))")
    }

    @Test(arguments: [
        "https://app/api/x",
        "https://money.example.com/api/x",
        "other://app/api/x",
        "moneyflow://evil.example.com/api/x",
        "moneyflow://app.evil.example.com/api/x",
    ])
    func otherSchemeOrHostSendsNothing(address: String) async {
        let world = World()
        await #expect(throws: PageError.wrongAddress) { try await world.proxy.answer(page(address)) }
        #expect(world.server.requests.isEmpty)
    }

    @Test func doubleSlashPathStaysOnTheHost() async throws {
        let world = World()
        _ = try? await world.proxy.answer(page("moneyflow://app//evil.example.com/x"))
        let sent = try #require(world.server.requests.first)
        #expect(sent.request.url?.host() == "money.example.com")
        #expect(sent.request.url?.absoluteString == "https://money.example.com//evil.example.com/x")
    }

    @Test func streamBodyIsSentWhole() async throws {
        let world = World()
        var request = page(method: "POST")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBodyStream = InputStream(data: payload)
        _ = try? await world.proxy.answer(request)
        let sent = try #require(world.server.requests.first)
        #expect(sent.body == payload)
    }

    @Test(arguments: ["no body", "empty data", "empty stream"])
    func contentTypeWithNoBytesIsALostBody(kind: String) async {
        let world = World()
        var request = page(method: "POST")
        request.setValue("multipart/form-data; boundary=x", forHTTPHeaderField: "Content-Type")
        if kind == "empty data" { request.httpBody = Data() }
        if kind == "empty stream" { request.httpBodyStream = InputStream(data: Data()) }
        await #expect(throws: PageError.bodyLost) { try await world.proxy.answer(request) }
        #expect(world.server.requests.isEmpty)
    }

    @Test func writeWithNoContentTypeAndNoBodyGoesThrough() async {
        let world = World()
        let answer = try? await world.proxy.answer(page("moneyflow://app/api/bank-load", method: "POST"))
        #expect(answer?.1.statusCode == 200)
        #expect(world.server.requests.count == 1)
    }

    @Test(arguments: [false, true])
    func after401TheSameRequestGoesOnceMoreWithANewToken(streamed: Bool) async {
        let world = World(server: { index, _ in reply(index == 0 ? 401 : 200) })
        var request = page(method: "POST")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if streamed { request.httpBodyStream = InputStream(data: payload) } else { request.httpBody = payload }
        let answer = try? await world.proxy.answer(request)
        #expect(answer?.1.statusCode == 200)
        #expect(authorizations(world.server) == ["Bearer \(token(0))", "Bearer \(token(1))"])
        #expect(world.server.requests.map(\.body) == [payload, payload])
        #expect(world.server.requests.map { $0.request.httpMethod } == ["POST", "POST"])
    }

    @Test func second401IsTheAnswer() async {
        let world = World(server: { _, _ in reply(401) })
        let answer = try? await world.proxy.answer(page(method: "DELETE"))
        #expect(answer?.1.statusCode == 401)
        #expect(world.server.requests.count == 2)
    }

    @Test(arguments: [403, 500])
    func otherStatusIsNotSentAgain(status: Int) async {
        let world = World(server: { _, _ in reply(status) })
        let answer = try? await world.proxy.answer(page(method: "POST"))
        #expect(answer?.1.statusCode == status)
        #expect(world.server.requests.count == 1)
    }

    @Test func writeWithADroppedConnectionIsNotSentAgain() async {
        let world = World(server: { _, _ in throw URLError(.networkConnectionLost) })
        await #expect(throws: URLError(.networkConnectionLost)) {
            try await world.proxy.answer(page(method: "POST"))
        }
        #expect(world.server.requests.count == 1)
    }

    @Test(arguments: ["https://accounts.google.com/o/oauth2/v2/auth", "//evil.example.com/x"])
    func redirectToAnotherHostCountsAs401(location: String) async {
        let world = World(server: { index, _ in
            index == 0 ? reply(302, headers: ["Location": location]) : reply(200)
        })
        let answer = try? await world.proxy.answer(page())
        #expect(answer?.1.statusCode == 200)
        #expect(authorizations(world.server) == ["Bearer \(token(0))", "Bearer \(token(1))"])
        #expect(world.server.requests.allSatisfy { $0.request.url?.host() == "money.example.com" })
    }

    @Test func secondRedirectToAnotherHostGivesA401() async {
        let world = World(server: { _, _ in
            reply(302, headers: ["Location": "https://accounts.google.com/o/oauth2/v2/auth"])
        })
        let answer = try? await world.proxy.answer(page())
        #expect(answer?.1.statusCode == 401)
        #expect(world.server.requests.count == 2)
    }

    @Test(arguments: ["/elsewhere", "https://money.example.com/elsewhere"])
    func redirectOnTheSameHostIsGivenBack(location: String) async {
        let world = World(server: { _, _ in reply(302, headers: ["Location": location]) })
        let answer = try? await world.proxy.answer(page())
        #expect(answer?.1.statusCode == 302)
        #expect(answer.flatMap { headers($0.1)["location"] } == location)
        #expect(world.server.requests.count == 1)
    }

    @Test func noValidTokenGivesTheAppsOwn401() async {
        let world = World(signedIn: false)
        let answer = try? await world.proxy.answer(page())
        #expect(answer?.1.statusCode == 401)
        #expect(answer?.1.url?.absoluteString == "moneyflow://app/api/x")
        #expect(world.server.requests.isEmpty)
    }

    @Test func networkErrorInTheRenewalIsNotA401() async {
        let world = World(google: { _, _ in throw URLError(.notConnectedToInternet) })
        await #expect(throws: URLError(.notConnectedToInternet)) { try await world.proxy.answer(page()) }
        #expect(world.server.requests.isEmpty)
    }

    @Test func answerHasThePagesAddressAndNoCookieOrEncodingHeaders() async throws {
        let body = Data("unpacked".utf8)
        let world = World(server: { _, _ in
            reply(201, body, headers: [
                "Content-Type": "application/json", "X-Server": "yes", "Set-Cookie": "a=1",
                "Content-Encoding": "gzip", "Content-Length": "3",
            ])
        })
        let answered = try? await world.proxy.answer(page("moneyflow://app/api/x?a=1"))
        let (data, response) = try #require(answered)
        #expect(data == body)
        #expect(response.url?.absoluteString == "moneyflow://app/api/x?a=1")
        #expect(response.statusCode == 201)
        let result = headers(response)
        #expect(result["content-type"] == "application/json")
        #expect(result["x-server"] == "yes")
        #expect(result["set-cookie"] == nil)
        #expect(result["content-encoding"] == nil)
        #expect(result["content-length"] == nil)
    }

    @Test func errorsDoNotContainATokenText() async {
        let dropped = World(server: { _, _ in throw URLError(.networkConnectionLost) })
        let refused = World(google: { _, _ in json(500, ["error": "refresh-secret"]) })
        var lost = page(method: "POST")
        lost.setValue("text/plain", forHTTPHeaderField: "Content-Type")
        let cases: [(World, URLRequest)] = [
            (dropped, page()), (dropped, lost),
            (dropped, page("https://money.example.com/api/x")), (refused, page()),
        ]

        var texts: [String] = []
        for (world, request) in cases {
            do { _ = try await world.proxy.answer(request) } catch {
                texts += ["\(error)", String(reflecting: error), error.localizedDescription]
            }
        }

        // All four have thrown, the first one with a token already taken.
        #expect(texts.count == 12)
        #expect(dropped.google.requests.count == 1)
        #expect(texts.contains("bodyLost"))
        #expect(texts.contains("wrongAddress"))
        #expect(texts.contains("refused(500)"))
        for text in texts {
            #expect(!text.contains("refresh-secret"))
            #expect(!text.contains(token(0)))
        }
    }
}
