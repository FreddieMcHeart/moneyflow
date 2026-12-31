import Foundation

public enum Screen: Equatable, Sendable { case page, opening, waking, offline, noAccess, signIn }

/// The main document only. The pages' own requests never reach it.
public struct FirstPage: Sendable {
    private enum State {
        case idle, loading, offline, retrying, noAccess, signIn
    }

    private var state = State.idle
    private var startedAt = Date.distantPast

    private var isLoading: Bool { state == .loading || state == .retrying }

    public init() {}

    public mutating func signedOut() {
        state = .signIn
    }

    public mutating func started(at now: Date) {
        startedAt = now
        // A retry keeps the offline card until the page is there.
        state = state == .offline || state == .retrying ? .retrying : .loading
    }

    public mutating func answered(status: Int) {
        guard isLoading else { return }
        switch status {
        case 401: state = .signIn
        case 403: state = .noAccess
        case 200..<500: break
        default: state = .offline
        }
    }

    public mutating func loaded() {
        if isLoading { state = .idle }
    }

    public mutating func failed() {
        if isLoading { state = .offline }
    }

    public func screen(at now: Date) -> Screen {
        switch state {
        case .idle: return .page
        case .offline, .retrying: return .offline
        case .noAccess: return .noAccess
        case .signIn: return .signIn
        case .loading:
            let waited = now.timeIntervalSince(startedAt)
            return waited < 1 ? .page : waited < 5 ? .opening : .waking
        }
    }

    public var canTryNow: Bool { state == .offline }  // the network is back, or the button

    public func shouldTry(at now: Date) -> Bool {     // the 10 s timer
        canTryNow && now.timeIntervalSince(startedAt) >= 10
    }
}
