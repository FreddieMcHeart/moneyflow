import Foundation

public enum SessionError: Error, Equatable {
    case signInNeeded
}

public actor TokenSession {
    private let google: GoogleTokens
    private let store: TokenStore
    private let stubToken: String?
    private let now: @Sendable () -> Date
    private var token: IDToken?
    private var renewal: Task<IDToken, any Error>?
    /// Every token of the present sign-in, so a request sent under another one is never repeated under this one.
    private var issued: Set<String> = []
    /// Goes up on every sign out and sign-in. An answer asked for under an older number changes nothing.
    private var generation = 0

    public init(google: GoogleTokens, store: TokenStore, stubToken: String?, now: @escaping @Sendable () -> Date) {
        self.google = google
        self.store = store
        self.stubToken = stubToken
        self.now = now
    }

    public var signedInAt: Date? { (try? store.load())?.date }

    public func finishSignIn(code: String, request: SignInRequest) async throws {
        let started = generation
        let result = try await google.exchange(code: code, request: request)
        guard started == generation else { throw SessionError.signInNeeded }
        try store.save(StoredSignIn(refreshToken: result.refreshToken, date: now()))
        generation += 1
        token = result.idToken
        issued = [result.idToken.raw]
        renewal = nil
    }

    public func bearer() async throws -> String {
        if let stubToken { return stubToken }
        if let token, token.isFresh(at: now()) { return token.raw }

        let started = generation
        let task: Task<IDToken, any Error>
        if let renewal {
            task = renewal
        } else {
            guard let signIn = try store.load() else { throw SessionError.signInNeeded }
            // Unstructured, so a caller that is cancelled doesn't cancel it for the others.
            task = Task { try await renew(signIn.refreshToken, generation: started) }
            renewal = task
        }
        let renewed = try await task.value
        guard started == generation else { throw SessionError.signInNeeded }
        return renewed.raw
    }

    public func bearer(insteadOf rejected: String) async throws -> String {
        guard stubToken == nil, issued.contains(rejected) else { throw SessionError.signInNeeded }
        if token?.raw == rejected { token = nil }
        return try await bearer()
    }

    /// Done here when it returns. The task is Google's cancel: nobody has to wait for it, and its failure changes nothing.
    @discardableResult
    public func signOut() -> Task<Void, Never> {
        let signIn = try? store.load()
        generation += 1
        token = nil
        renewal = nil
        try? store.delete()
        return Task { [google] in
            if let signIn { await google.revoke(refreshToken: signIn.refreshToken) }
        }
    }

    private func renew(_ refreshToken: String, generation started: Int) async throws -> IDToken {
        let result: Result<IDToken, any Error>
        do {
            result = .success(try await google.renew(refreshToken: refreshToken))
        } catch {
            result = .failure(error)
        }
        guard started == generation else { throw SessionError.signInNeeded }
        renewal = nil
        do {
            let renewed = try result.get()
            token = renewed
            issued.insert(renewed.raw)
            return renewed
        } catch GoogleError.invalidGrant {
            token = nil
            try? store.delete()
            throw SessionError.signInNeeded
        }
    }
}
