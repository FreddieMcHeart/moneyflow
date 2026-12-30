import Foundation

public enum PageError: Error, Equatable {
    case bodyLost, wrongAddress
}

public struct PageProxy: Sendable {
    private let settings: AppSettings
    private let session: TokenSession
    private let send: Send

    public init(settings: AppSettings, session: TokenSession, send: @escaping Send) {
        self.settings = settings
        self.session = session
        self.send = send
    }

    public func answer(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        guard let page = request.url else { throw PageError.wrongAddress }
        var outgoing = try outgoing(request, from: page)
        do {
            var token = try await session.bearer()
            outgoing.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
            var (data, response) = try await send(outgoing)
            // The only second try, so a write can't happen twice.
            if response.statusCode == 401 || leavesHost(response) {
                token = try await session.bearer(insteadOf: token)
                outgoing.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
                (data, response) = try await send(outgoing)
            }
            if leavesHost(response) { return (Data(), try reply(page, status: 401)) }
            return (data, try reply(page, status: response.statusCode, headers: response.allHeaderFields))
        } catch SessionError.signInNeeded {
            return (Data(), try reply(page, status: 401))
        }
    }

    /// The page's request, addressed to the server, with no token yet.
    private func outgoing(_ request: URLRequest, from page: URL) throws -> URLRequest {
        guard let from = URLComponents(url: page, resolvingAgainstBaseURL: false),
              from.scheme == "moneyflow", from.percentEncodedHost == "app",
              var to = URLComponents(url: settings.baseURL, resolvingAgainstBaseURL: false)
        else { throw PageError.wrongAddress }
        // Encoded parts only: decoding would change what the server gets.
        to.percentEncodedPath = from.percentEncodedPath
        to.percentEncodedQuery = from.percentEncodedQuery
        guard let url = to.url, url.scheme == settings.baseURL.scheme,
              url.host() == settings.baseURL.host(), url.port == settings.baseURL.port
        else { throw PageError.wrongAddress }

        var result = URLRequest(url: url)
        result.httpMethod = request.httpMethod
        let dropped = ["origin", "cookie", "host", "authorization"]
        for (name, value) in request.allHTTPHeaderFields ?? [:] where !dropped.contains(name.lowercased()) {
            result.setValue(value, forHTTPHeaderField: name)
        }
        // A stream can be read once, and a retry needs the bytes again.
        result.httpBody = try request.httpBody ?? request.httpBodyStream.map(read)
        if request.value(forHTTPHeaderField: "Content-Type") != nil, result.httpBody?.isEmpty != false {
            throw PageError.bodyLost
        }
        return result
    }

    private func read(_ stream: InputStream) throws -> Data {
        stream.open()
        defer { stream.close() }
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: 65536)
        while true {
            let count = stream.read(&buffer, maxLength: buffer.count)
            if count == 0 { return data }
            if count < 0 { throw PageError.bodyLost }
            data.append(contentsOf: buffer[..<count])
        }
    }

    private func leavesHost(_ response: HTTPURLResponse) -> Bool {
        guard (300..<400).contains(response.statusCode),
              let location = response.value(forHTTPHeaderField: "Location")
        else { return false }
        let target = URL(string: location, relativeTo: settings.baseURL)?.absoluteURL
        return target?.host()?.lowercased() != settings.baseURL.host()?.lowercased()
    }

    /// An answer to the page, under the page's own address.
    private func reply(_ page: URL, status: Int, headers: [AnyHashable: Any] = [:]) throws -> HTTPURLResponse {
        // The body arrives unpacked, so the server's encoding and length no longer describe it.
        let dropped = ["set-cookie", "content-encoding", "content-length"]
        var kept: [String: String] = [:]
        for (name, value) in headers {
            if let name = name as? String, !dropped.contains(name.lowercased()) { kept[name] = "\(value)" }
        }
        guard let response = HTTPURLResponse(
            url: page, statusCode: status, httpVersion: "HTTP/1.1", headerFields: kept)
        else { throw URLError(.badServerResponse) }
        return response
    }
}
