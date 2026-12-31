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
    private var lock: LockWindow?
    private var page: PageModel?

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options: UIScene.ConnectionOptions) {
        guard let scene = scene as? UIWindowScene else { return }
        let window = UIWindow(windowScene: scene)
        let signOut = options.shortcutItem?.type == PageModel.signOutShortcut
        let app = Self.start(signOutFirst: signOut)
        window.rootViewController = HostingController(rootView: RootView(app: app))
        window.makeKeyAndVisible()
        self.window = window
        page = try? app.get()
        lock = LockWindow(over: window, scene: scene) { [weak page] in page?.unlocked() }
    }

    func sceneDidBecomeActive(_ scene: UIScene) {
        lock?.becameActive()
    }

    func sceneWillResignActive(_ scene: UIScene) {
        lock?.resignedActive()
        // Google may have ended the sign-in while the app was open.
        Task { [page] in await page?.updateShortcut() }
    }

    func sceneDidEnterBackground(_ scene: UIScene) {
        lock?.enteredBackground()
    }

    func windowScene(
        _ windowScene: UIWindowScene, performActionFor shortcutItem: UIApplicationShortcutItem,
        completionHandler: @escaping (Bool) -> Void
    ) {
        guard shortcutItem.type == PageModel.signOutShortcut,
              let page = try? (window?.rootViewController as? HostingController)?.rootView.app.get()
        else { return completionHandler(false) }
        Task { await page.signOut() }
        completionHandler(true)
    }

    private static func start(signOutFirst: Bool) -> Result<PageModel, SettingsError> {
        let names = ["MF_HOST", "MF_GOOGLE_CLIENT_ID"]
        let info = Dictionary(uniqueKeysWithValues: names.map {
            ($0, Bundle.main.object(forInfoDictionaryKey: $0) as? String ?? "")
        })
        do {
            let settings = try AppSettings(info: info, arguments: ProcessInfo.processInfo.arguments)
            return .success(PageModel(settings: settings, signOutFirst: signOutFirst))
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
