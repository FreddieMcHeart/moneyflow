import Foundation

/// No redirects, no cache, no cookies, 60 s.
public func makeTransport(extraProtocols: [AnyClass] = []) -> Send {
    let session = URLSession(
        configuration: transportConfiguration(extraProtocols: extraProtocols),
        delegate: RefuseRedirects(), delegateQueue: nil)
    return { request in
        let (data, response) = try await session.data(for: request)
        guard let response = response as? HTTPURLResponse else { throw URLError(.badServerResponse) }
        return (data, response)
    }
}

/// The session settings behind `makeTransport`, apart so a test can read them.
func transportConfiguration(extraProtocols: [AnyClass] = []) -> URLSessionConfiguration {
    let configuration = URLSessionConfiguration.ephemeral
    configuration.urlCache = nil
    configuration.httpCookieStorage = nil
    configuration.httpShouldSetCookies = false
    configuration.timeoutIntervalForRequest = 60
    // The one above restarts with every packet; this one is the whole request.
    configuration.timeoutIntervalForResource = 60
    configuration.protocolClasses = extraProtocols + (configuration.protocolClasses ?? [])
    return configuration
}

private final class RefuseRedirects: NSObject, URLSessionTaskDelegate {
    func urlSession(
        _ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
        newRequest request: URLRequest, completionHandler: @escaping @Sendable (URLRequest?) -> Void
    ) {
        completionHandler(nil)
    }
}
