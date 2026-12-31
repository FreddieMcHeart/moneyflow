import MoneyFlowKit
import Network
import SwiftUI
import WebKit

struct PageView: UIViewRepresentable {
    let page: PageModel
    let covered: Bool

    func makeUIView(context: Context) -> WKWebView { page.webView }

    func updateUIView(_ view: WKWebView, context: Context) {
        // Until there is a page, the screen's own colour shows, not a white web view.
        view.alpha = page.hasLoaded ? 1 : 0
        view.accessibilityElementsHidden = covered
        if covered { view.endEditing(true) }
    }
}

/// The one web view and what decides which screen is on top of it.
@MainActor @Observable
final class PageModel: NSObject {
    private(set) var screen = Screen.page
    private var pageColor: UIColor?
    private(set) var hasLoaded = false

    @ObservationIgnored let webView: WKWebView
    @ObservationIgnored private let settings: AppSettings
    @ObservationIgnored private let handler: SchemeHandler
    @ObservationIgnored private var firstPage = FirstPage()
    @ObservationIgnored private var loading = false
    @ObservationIgnored private var clock: Task<Void, Never>?
    @ObservationIgnored private var target = URL(string: "moneyflow://app/")!
    /// The window the page opens to sign in again. Never shown.
    @ObservationIgnored private var hiddenWindow: WKWebView?
    @ObservationIgnored private var colorWatch: NSKeyValueObservation?
    @ObservationIgnored private let network = NWPathMonitor()

    init(settings: AppSettings) {
        self.settings = settings
        let google = GoogleTokens(clientID: settings.clientID, send: makeTransport())
        let store = KeychainTokenStore(service: Bundle.main.bundleIdentifier ?? "moneyflow")
        let session = TokenSession(google: google, store: store, stubToken: settings.stubToken, now: { Date() })
        let proxy = PageProxy(settings: settings, session: session, send: makeTransport())

        let configuration = WKWebViewConfiguration()
        handler = SchemeHandler(proxy: proxy)
        configuration.setURLSchemeHandler(handler, forURLScheme: "moneyflow")
        // The default store keeps localStorage, where the page has its theme.
        configuration.websiteDataStore = .default()
        // Text fields under 16 px would zoom the page in on focus.
        configuration.userContentController.addUserScript(WKUserScript(source: """
            const viewport = document.querySelector('meta[name=viewport]');
            if (viewport) viewport.content += ', maximum-scale=1';
            """, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        webView = WKWebView(frame: .zero, configuration: configuration)
        super.init()

        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.allowsBackForwardNavigationGestures = true
        webView.allowsLinkPreview = false
        #if DEBUG
        webView.isInspectable = true
        #endif
        colorWatch = webView.observe(\.underPageBackgroundColor) { [weak self] _, _ in
            MainActor.assumeIsolated { self?.readPageColor() }
        }
        network.pathUpdateHandler = { [weak self] path in
            guard path.status == .satisfied else { return }
            Task { @MainActor in self?.tryNow() }
        }
        network.start(queue: .global())
        load()
    }

    /// The page's background, once there is a page to take it from.
    var stripColor: UIColor? { screen == .page && hasLoaded ? pageColor : nil }

    var statusBarStyle: UIStatusBarStyle {
        var red: CGFloat = 0, green: CGFloat = 0, blue: CGFloat = 0
        guard let stripColor, stripColor.getRed(&red, green: &green, blue: &blue, alpha: nil) else { return .default }
        return 0.299 * red + 0.587 * green + 0.114 * blue < 0.5 ? .lightContent : .darkContent
    }

    /// The network is back, or the button.
    func tryNow() {
        if firstPage.canTryNow { load() }
    }

    func signIn() async -> Bool { settings.stubToken != nil } // BRIDGE T2-B1

    func anotherAccount() {} // BRIDGE T2-B2

    private func load() {
        webView.load(URLRequest(url: target))
    }

    private func readPageColor() {
        pageColor = webView.underPageBackgroundColor
    }

    private func refresh() {
        let next = firstPage.screen(at: Date())
        if screen != next { screen = next }
        if !loading && screen != .offline {
            clock?.cancel()
            clock = nil
        } else if clock == nil {
            startClock()
        }
    }

    private func startClock() {
        clock?.cancel()
        clock = Task { [weak self] in
            while (try? await Task.sleep(for: .seconds(1))) != nil {
                self?.tick()
            }
        }
    }

    private func tick() {
        if firstPage.shouldTry(at: Date()) { load() }
        refresh()
    }
}

extension PageModel: WKNavigationDelegate {
    func webView(
        _ view: WKWebView, decidePolicyFor action: WKNavigationAction
    ) async -> WKNavigationActionPolicy {
        // The hidden window loads nothing.
        guard view === webView, let url = action.request.url else { return .cancel }
        let link = linkAction(for: url)
        // A new window is dealt with where it is created.
        if action.targetFrame == nil { return link == .refuse ? .cancel : .allow }
        switch link {
        case .stay:
            if action.targetFrame?.isMainFrame == true { target = url }
            return .allow
        case .browser:
            if action.navigationType == .linkActivated { _ = await UIApplication.shared.open(url) }
        case .anotherAccount:
            anotherAccount()
        case .signInAgain, .refuse:
            break
        }
        return .cancel
    }

    func webView(_ view: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        guard view === webView else { return }
        loading = true
        firstPage.started(at: Date())
        startClock()
        refresh()
    }

    func webView(
        _ view: WKWebView, decidePolicyFor response: WKNavigationResponse,
        decisionHandler: @escaping @MainActor @Sendable (WKNavigationResponsePolicy) -> Void
    ) {
        guard view === webView, response.isForMainFrame,
              let status = handler.status(ofDocument: response.response.url)
        else { return decisionHandler(.allow) }
        firstPage.answered(status: status)
        let refused = status == 401 || status == 403 || (500..<600).contains(status)
        if refused { loading = false }
        refresh()
        decisionHandler(refused ? .cancel : .allow)
    }

    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
        guard view === webView else { return }
        loading = false
        firstPage.loaded()
        refresh()
        Task { await revealWhenPainted() }
    }

    /// A finished load isn't painted yet, and until it is the web view is white, also in the dark theme.
    private func revealWhenPainted() async {
        _ = try? await webView.callAsyncJavaScript(
            "await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))",
            contentWorld: .defaultClient)
        hasLoaded = true
        readPageColor()
    }

    func webView(_ view: WKWebView, didFail navigation: WKNavigation!, withError error: any Error) {
        failed(view, error)
    }

    func webView(_ view: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: any Error) {
        failed(view, error)
    }

    private func failed(_ view: WKWebView, _ error: any Error) {
        // A load replaced by another one is not a failure.
        guard view === webView, (error as? URLError)?.code != .cancelled else { return }
        loading = false
        firstPage.failed()
        refresh()
    }

    func webViewWebContentProcessDidTerminate(_ view: WKWebView) {
        guard view === webView else { return }
        // The pages change the address without a load, so the last load isn't where the person is.
        target = view.url ?? target
        hasLoaded = false
        load()
    }
}

extension PageModel: WKUIDelegate {
    func webView(
        _ view: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
        for action: WKNavigationAction, windowFeatures: WKWindowFeatures
    ) -> WKWebView? {
        guard view === webView, let url = action.request.url else { return nil }
        switch linkAction(for: url) {
        case .stay:
            webView.load(action.request)
        case .browser:
            UIApplication.shared.open(url)
        case .signInAgain:
            return openHiddenWindow(configuration)
        case .anotherAccount:
            anotherAccount()
        case .refuse:
            break
        }
        return nil
    }

    func webViewDidClose(_ view: WKWebView) {
        if view === hiddenWindow { hiddenWindow = nil }
    }

    private func openHiddenWindow(_ configuration: WKWebViewConfiguration) -> WKWebView {
        let window = WKWebView(frame: .zero, configuration: configuration)
        window.navigationDelegate = self
        window.uiDelegate = self
        hiddenWindow = window
        Task {
            if await signIn() == false { close(window) }
        }
        return window
    }

    /// The page watches window.closed, to offer "Sign in" again.
    private func close(_ window: WKWebView) {
        window.evaluateJavaScript("window.close()") { [weak self] _, _ in
            self?.webViewDidClose(window)
        }
    }
}
