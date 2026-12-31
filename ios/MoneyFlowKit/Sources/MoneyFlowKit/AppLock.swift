/// What covers the pages.
public enum LockScreen: Equatable, Sendable { case open, cover, locked, noPasscode }

/// What the system said to the question.
public enum UnlockAnswer: Equatable, Sendable { case unlocked, refused, noPasscode, interrupted }

public struct AppLock: Sendable {
    private enum State: Equatable {
        case waiting, refused, noPasscode, unlocked  // waiting: the question is due
        case asking(void: Bool)  // void: asked before the app went to the background
    }

    private var state = State.waiting
    private var isActive = false
    private var awaySince: ContinuousClock.Instant?

    public private(set) var mayLoad = false  // the pages may load

    public init() {}

    public mutating func becameActive(at now: ContinuousClock.Instant) {
        isActive = true
        guard let since = awaySince else { return }
        awaySince = nil
        switch state {
        case .refused, .noPasscode: state = .waiting
        case .unlocked where since.duration(to: now) > .seconds(60): state = .waiting
        default: break
        }
    }

    public mutating func resignedActive() {
        isActive = false
    }

    public mutating func enteredBackground(at now: ContinuousClock.Instant) {
        isActive = false
        awaySince = awaySince ?? now
        if case .asking = state { state = .asking(void: true) }
    }

    public mutating func askStarted() {
        state = .asking(void: false)
    }

    public mutating func answered(_ answer: UnlockAnswer) {
        guard case .asking(let void) = state else { return }
        if void {
            state = .waiting
            return
        }
        switch answer {
        case .unlocked:
            state = .unlocked
            mayLoad = true
        case .refused: state = .refused
        // Closed by the app switcher: asked again on the return. While active it waits for the button, so it can't loop.
        case .interrupted: state = isActive ? .refused : .waiting
        case .noPasscode: state = .noPasscode
        }
    }

    public var screen: LockScreen {
        switch state {
        case .unlocked: return isActive ? .open : .cover
        case .noPasscode: return .noPasscode
        case .waiting, .refused, .asking: return .locked
        }
    }

    public var shouldAsk: Bool { isActive && state == .waiting }  // ask now, by itself

    public var canAsk: Bool {  // the button works
        switch state {
        case .waiting, .refused, .noPasscode: return true
        case .unlocked, .asking: return false
        }
    }
}
