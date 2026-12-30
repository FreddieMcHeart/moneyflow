import Foundation
import MoneyFlowKit

let clientID = "123-abc.apps.googleusercontent.com"
let start = Date(timeIntervalSince1970: 1_800_000_000)

func base64URL(_ data: Data) -> String {
    data.base64EncodedString()
        .replacingOccurrences(of: "+", with: "-")
        .replacingOccurrences(of: "/", with: "_")
        .replacingOccurrences(of: "=", with: "")
}

/// An ID token with no real signature.
func makeIDToken(
    issuer: String = "https://accounts.google.com",
    audience: String = clientID,
    nonce: String? = nil,
    expires: Date = start.addingTimeInterval(3600),
    subject: String = "1"
) -> String {
    var claims: [String: Any] = [
        "iss": issuer, "aud": audience, "sub": subject, "email": "person@example.com",
        "exp": Int(expires.timeIntervalSince1970),
    ]
    if let nonce { claims["nonce"] = nonce }
    let header = try! JSONSerialization.data(withJSONObject: ["alg": "RS256", "typ": "JWT"], options: .sortedKeys)
    let payload = try! JSONSerialization.data(withJSONObject: claims, options: .sortedKeys)
    return [base64URL(header), base64URL(payload), base64URL(Data("signature".utf8))].joined(separator: ".")
}

func reply(
    _ status: Int, _ body: Data = Data(), headers: [String: String] = [:],
    to url: URL = URL(string: "https://money.example.com/")!
) -> (Data, HTTPURLResponse) {
    (body, HTTPURLResponse(url: url, statusCode: status, httpVersion: "HTTP/1.1", headerFields: headers)!)
}

/// An answer of Google's token address.
func json(_ status: Int, _ object: [String: Any]) -> (Data, HTTPURLResponse) {
    reply(status, try! JSONSerialization.data(withJSONObject: object, options: .sortedKeys),
          headers: ["Content-Type": "application/json"],
          to: URL(string: "https://oauth2.googleapis.com/token")!)
}

func bodyData(_ request: URLRequest) -> Data {
    if let body = request.httpBody { return body }
    guard let stream = request.httpBodyStream else { return Data() }
    stream.open()
    defer { stream.close() }
    var data = Data()
    var buffer = [UInt8](repeating: 0, count: 4096)
    while true {
        let count = stream.read(&buffer, maxLength: buffer.count)
        if count <= 0 { return data }
        data.append(buffer, count: count)
    }
}

/// The fields of an `application/x-www-form-urlencoded` body.
func form(_ body: Data) -> [String: String] {
    var fields: [String: String] = [:]
    for pair in String(decoding: body, as: UTF8.self).split(separator: "&") {
        let parts = pair.split(separator: "=", maxSplits: 1, omittingEmptySubsequences: false).map {
            String($0).replacingOccurrences(of: "+", with: " ").removingPercentEncoding ?? ""
        }
        fields[parts[0]] = parts.count > 1 ? parts[1] : ""
    }
    return fields
}

struct Recorded: Sendable {
    let request: URLRequest
    let body: Data
}

/// A `Send` that records each request and answers with a closure; the number is the request's index.
final class Recorder: @unchecked Sendable {
    typealias Answer = @Sendable (Int, URLRequest) async throws -> (Data, HTTPURLResponse)
    private let lock = NSLock()
    private var recorded: [Recorded] = []
    private let answer: Answer

    init(_ answer: @escaping Answer) { self.answer = answer }

    var requests: [Recorded] { lock.withLock { recorded } }

    private func record(_ item: Recorded) -> Int {
        lock.withLock {
            recorded.append(item)
            return recorded.count - 1
        }
    }

    var send: Send {
        { request in
            let body = bodyData(request)
            let index = self.record(Recorded(request: request, body: body))
            return try await self.answer(index, request)
        }
    }
}

/// Order of things that happened.
final class Journal: @unchecked Sendable {
    private let lock = NSLock()
    private var entries: [String] = []
    func add(_ entry: String) { lock.withLock { entries.append(entry) } }
    var all: [String] { lock.withLock { entries } }
}

struct StoreFailure: Error, Equatable {}

final class MemoryStore: TokenStore, @unchecked Sendable {
    private let lock = NSLock()
    private var value: StoredSignIn?
    private var saveCount = 0
    private let saveFails: Bool
    let journal: Journal

    init(_ value: StoredSignIn? = nil, saveFails: Bool = false, journal: Journal = Journal()) {
        self.value = value
        self.saveFails = saveFails
        self.journal = journal
    }

    var stored: StoredSignIn? { lock.withLock { value } }
    var saves: Int { lock.withLock { saveCount } }

    func load() throws -> StoredSignIn? { stored }

    func save(_ signIn: StoredSignIn) throws {
        try lock.withLock {
            saveCount += 1
            if saveFails { throw StoreFailure() }
            value = signIn
        }
    }

    func delete() throws {
        lock.withLock { value = nil }
        journal.add("delete")
    }
}

final class TestClock: @unchecked Sendable {
    private let lock = NSLock()
    private var time = start
    var now: Date { lock.withLock { time } }
    func advance(_ seconds: TimeInterval) { lock.withLock { time += seconds } }
}

/// Holds a request until the test opens it.
actor Gate {
    private var arrived = false
    private var finished = false
    private var opened = false
    private var arrivalWaiters: [CheckedContinuation<Bool, Never>] = []
    private var openWaiters: [CheckedContinuation<Void, Never>] = []

    /// Called by the request.
    func pass() async {
        arrived = true
        wake(true)
        if !opened { await withCheckedContinuation { openWaiters.append($0) } }
    }

    /// True when a request reached the gate, false when the caller ended with no request.
    func waitForArrival() async -> Bool {
        if arrived { return true }
        if finished { return false }
        return await withCheckedContinuation { arrivalWaiters.append($0) }
    }

    /// Called by the caller when it ends, so that a test never waits for a request that won't come.
    func finish() {
        finished = true
        wake(arrived)
    }

    func open() {
        opened = true
        openWaiters.forEach { $0.resume() }
        openWaiters = []
    }

    private func wake(_ value: Bool) {
        arrivalWaiters.forEach { $0.resume(returning: value) }
        arrivalWaiters = []
    }
}
