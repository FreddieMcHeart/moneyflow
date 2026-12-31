import LocalAuthentication
import MoneyFlowKit
import SwiftUI
import UIKit

/// The lock and the cover, in a window over the app's. AppLock decides, this carries it out.
@MainActor
final class LockWindow {
    private var lock = AppLock()
    private let window: Window
    private let host = UIHostingController(rootView: LockView(screen: .locked, ask: {}))
    private let app: UIWindow
    private let mayLoad: () -> Void
    private var context: LAContext?
    private var questions = 0

    init(over app: UIWindow, scene: UIWindowScene, mayLoad: @escaping () -> Void) {
        self.app = app
        self.mayLoad = mayLoad
        window = Window(windowScene: scene)
        window.windowLevel = .alert + 1
        // Nothing shows through before SwiftUI has drawn.
        window.backgroundColor = UIColor(named: "Page")
        window.rootViewController = host
        show()
    }

    func becameActive() {
        lock.becameActive(at: .now)
        update()
    }

    /// The picture for the app switcher comes next: no animation, and no keyboard, which would be drawn over the cover.
    func resignedActive() {
        lock.resignedActive()
        UIView.performWithoutAnimation {
            // Every window, for the sign-in window's keyboard too.
            for other in window.windowScene?.windows ?? [] where other !== window { other.endEditing(true) }
            show()
        }
    }

    func enteredBackground() {
        lock.enteredBackground(at: .now)
        update()
    }

    private func update() {
        if lock.shouldAsk { ask() } else { show() }
    }

    private func show() {
        let screen = lock.screen
        host.rootView = LockView(screen: screen) { [weak self] in self?.ask() }
        window.isHidden = screen == .open
        app.accessibilityElementsHidden = screen != .open
        window.layoutIfNeeded()
    }

    private func ask() {
        guard lock.canAsk else { return }
        lock.askStarted()
        show()
        questions += 1
        let asked = questions
        // A used context answers again without asking.
        let context = LAContext()
        self.context = context
        context.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: "Open MoneyFlow.") { @Sendable [weak self] passed, error in
            let answer: UnlockAnswer = passed ? .unlocked
                : (error as? LAError)?.code == .passcodeNotSet ? .noPasscode : .refused
            Task { @MainActor [weak self] in self?.answered(answer, to: asked) }
        }
    }

    private func answered(_ answer: UnlockAnswer, to question: Int) {
        guard question == questions else { return }
        lock.answered(answer)
        if lock.mayLoad { mayLoad() }
        update()
    }

    /// Never the key window: the Google window takes that one as its anchor.
    private final class Window: UIWindow {
        override var canBecomeKey: Bool { false }
    }
}

private struct LockView: View {
    let screen: LockScreen
    let ask: () -> Void

    var body: some View {
        switch screen {
        case .open:
            EmptyView()
        case .cover:
            ZStack {
                Color("Page")
                Logo()
            }
            .ignoresSafeArea()
            .accessibilityElement()
            .accessibilityIdentifier("cover")
        case .locked:
            Card {
                Icon(name: "Lock")
                Texts(title: "MoneyFlow is locked", lines: ["Use Face ID or your passcode to open it."])
                CardButton(title: "Unlock", action: ask)
            }
        case .noPasscode:
            Card {
                Icon(name: "Lock")
                Texts(
                    title: "Set a passcode first",
                    lines: ["MoneyFlow opens only on a device", "that has a passcode. Set one in Settings."])
                CardButton(title: "Check again", minWidth: 130, sidePadding: 16, action: ask)
            }
        }
    }
}
