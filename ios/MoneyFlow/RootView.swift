import MoneyFlowKit
import SwiftUI

struct RootView: View {
    let app: Result<PageModel, SettingsError>

    var body: some View {
        switch app {
        case .success(let page):
            PageScreen(page: page)
        case .failure(let error):
            SetupScreen(error: error)
        }
    }
}

/// The web view stays where it is; the cards only cover it.
private struct PageScreen: View {
    let page: PageModel

    var body: some View {
        ZStack {
            (page.stripColor.map(Color.init(uiColor:)) ?? Color("Page")).ignoresSafeArea()
            // The web view makes room for the keyboard by itself.
            PageView(page: page, covered: page.screen != .page)
                .id(ObjectIdentifier(page.webView)) // a new web view needs a new SwiftUI view
                .ignoresSafeArea(.keyboard)
                // The page keeps its text clear of the clock and the home bar itself.
                .ignoresSafeArea(.container, edges: .vertical)
            switch page.screen {
            case .page: EmptyView()
            case .opening: OpeningScreen(waking: false)
            case .waking: OpeningScreen(waking: true)
            case .offline: OfflineScreen { page.tryNow() }
            case .noAccess: NoAccessScreen { page.anotherAccount() }
            case .signIn: SignInScreen { Task { await page.signInAndLoad() } }
            }
        }
    }
}
