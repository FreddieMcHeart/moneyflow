import MoneyFlowKit
import WebKit

/// Sends each request of the page to the server through PageProxy. Nothing is logged.
@MainActor
final class SchemeHandler: NSObject, WKURLSchemeHandler {
    private let proxy: PageProxy
    private var live: [ObjectIdentifier: Task<Void, Never>] = [:]
    private var closed = false
    // WebKit gives the navigation delegate no status for a custom scheme, so it is kept here.
    private var document: (url: URL?, status: Int)?

    init(proxy: PageProxy) {
        self.proxy = proxy
    }

    /// The page is dropped: nothing more is sent or answered for it.
    func close() {
        closed = true
        live.values.forEach { $0.cancel() }
        live = [:]
    }

    /// The status of the answer to the last main document.
    func status(ofDocument url: URL?) -> Int? {
        document?.url == url ? document?.status : nil
    }

    func webView(_ webView: WKWebView, start task: any WKURLSchemeTask) {
        guard !closed else { return }
        let id = ObjectIdentifier(task)
        let request = task.request
        live[id] = Task {
            let answer: Result<(Data, HTTPURLResponse), any Error>
            do {
                answer = .success(try await proxy.answer(request))
            } catch {
                answer = .failure(error)
            }
            // Calling a stopped task crashes the app.
            guard !Task.isCancelled, live.removeValue(forKey: id) != nil else { return }
            switch answer {
            case .success(let (data, response)):
                if request.url == request.mainDocumentURL {
                    document = (request.url, response.statusCode)
                }
                task.didReceive(response)
                task.didReceive(data)
                task.didFinish()
            case .failure(let error):
                task.didFailWithError(error)
            }
        }
    }

    func webView(_ webView: WKWebView, stop task: any WKURLSchemeTask) {
        live.removeValue(forKey: ObjectIdentifier(task))?.cancel()
    }
}
