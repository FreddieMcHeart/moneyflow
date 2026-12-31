import MoneyFlowKit
import SwiftUI
import UIKit

// UIKit starts the app: only a view controller can set the status bar from the page's colour.
@main
final class MoneyFlowApp: UIResponder, UIApplicationDelegate {
    func application(
        _ application: UIApplication, configurationForConnecting session: UISceneSession,
        options: UIScene.ConnectionOptions
    ) -> UISceneConfiguration {
        let configuration = UISceneConfiguration(name: nil, sessionRole: session.role)
        configuration.delegateClass = SceneDelegate.self
        return configuration
    }
}

final class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options: UIScene.ConnectionOptions) {
        guard let scene = scene as? UIWindowScene else { return }
        let window = UIWindow(windowScene: scene)
        window.rootViewController = HostingController(rootView: RootView(app: Self.start()))
        window.makeKeyAndVisible()
        self.window = window
    }

    private static func start() -> Result<PageModel, SettingsError> {
        let names = ["MF_HOST", "MF_GOOGLE_CLIENT_ID"]
        let info = Dictionary(uniqueKeysWithValues: names.map {
            ($0, Bundle.main.object(forInfoDictionaryKey: $0) as? String ?? "")
        })
        do {
            let settings = try AppSettings(info: info, arguments: ProcessInfo.processInfo.arguments)
            return .success(PageModel(settings: settings))
        } catch let error as SettingsError {
            return .failure(error)
        } catch {
            fatalError("AppSettings throws SettingsError only")
        }
    }
}

final class HostingController: UIHostingController<RootView> {
    override var preferredStatusBarStyle: UIStatusBarStyle {
        (try? rootView.app.get())?.statusBarStyle ?? .default
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        followPage()
    }

    private func followPage() {
        guard let page = try? rootView.app.get() else { return }
        withObservationTracking {
            _ = page.statusBarStyle
        } onChange: { [weak self] in
            // Runs before the value changes, so look again a turn later.
            Task { @MainActor in
                self?.setNeedsStatusBarAppearanceUpdate()
                self?.followPage()
            }
        }
    }
}
