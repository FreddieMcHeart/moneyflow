import Foundation
@testable import MoneyFlowKit
import Testing

private let tokenPath = "/token"
private let revokePath = "/revoke"

/// Google that gives token number 0, 1, 2 and so on.
private func googleAnswers(_ journal: Journal = Journal()) -> Recorder {
    Recorder { index, request in
        if request.url?.path() == revokePath {
            journal.add("revoke")
            return reply(200)
        }
        return json(200, ["id_token": issued(index)])
    }
}

private func issued(_ index: Int) -> String {
    makeIDToken(subject: "\(index)")
}

private func signedIn(journal: Journal = Journal()) -> MemoryStore {
    MemoryStore(StoredSignIn(refreshToken: "refresh-1", date: start), journal: journal)
}

private func makeSession(
    _ recorder: Recorder, _ store: MemoryStore, stubToken: String? = nil, clock: TestClock = TestClock()
) -> TokenSession {
    TokenSession(
        google: GoogleTokens(clientID: clientID, send: recorder.send), store: store,
        stubToken: stubToken, now: { clock.now })
}

/// The tasks start on the session's own executor, so each has reached its first wait
/// before a later call to the session runs.
private func startBearers(
    _ count: Int, on session: isolated TokenSession, gate: Gate
) -> [Task<String?, Never>] {
    (0..<count).map { _ in
        Task {
            _ = session.unownedExecutor
            let token = try? await session.bearer()
            await gate.finish()
            return token
        }
    }
}

@Suite(.timeLimit(.minutes(1))) struct TokenSessionTests {
    @Test func nothingStoredNeedsSignInAndAsksGoogleNothing() async {
        let google = googleAnswers()
        let session = makeSession(google, MemoryStore())
        await #expect(throws: SessionError.signInNeeded) { try await session.bearer() }
        #expect(google.requests.isEmpty)
    }

    @Test func freshTokenIsUsedAgain() async {
        let google = googleAnswers()
        let session = makeSession(google, signedIn())
        let first = try? await session.bearer()
        let second = try? await session.bearer()
        #expect(first == issued(0))
        #expect(second == issued(0))
        #expect(google.requests.count == 1)
    }

    @Test func oldTokenIsRenewed() async {
        let google = googleAnswers()
        let clock = TestClock()
        let session = makeSession(google, signedIn(), clock: clock)
        let first = try? await session.bearer()
        clock.advance(3300)
        let second = try? await session.bearer()
        #expect(first == issued(0))
        #expect(second == issued(1))
        #expect(google.requests.count == 2)
    }

    @Test func tenCallsAtOnceMakeOneRenewal() async {
        let gate = Gate()
        let google = Recorder { index, _ in
            await gate.pass()
            return json(200, ["id_token": issued(index)])
        }
        let session = makeSession(google, signedIn())

        let tasks = await startBearers(10, on: session, gate: gate)
        _ = await session.signedInAt
        let arrived = await gate.waitForArrival()
        #expect(arrived)
        await gate.open()

        for task in tasks {
            let token = await task.value
            #expect(token == issued(0))
        }
        #expect(google.requests.count == 1)
    }

    @Test func rejectedCurrentTokenIsRenewed() async {
        let google = googleAnswers()
        let session = makeSession(google, signedIn())
        let first = try? await session.bearer()
        let second = try? await session.bearer(insteadOf: issued(0))
        #expect(first == issued(0))
        #expect(second == issued(1))
        #expect(google.requests.count == 2)
    }

    @Test func rejectedOldTokenGivesTheCurrentOne() async {
        let renewed = makeIDToken(expires: start.addingTimeInterval(7200))
        let google = Recorder { index, _ in json(200, ["id_token": index == 0 ? issued(0) : renewed]) }
        let clock = TestClock()
        let session = makeSession(google, signedIn(), clock: clock)
        _ = try? await session.bearer()
        clock.advance(3300)
        _ = try? await session.bearer()
        let token = try? await session.bearer(insteadOf: issued(0))
        #expect(token == renewed)
        #expect(google.requests.count == 2)
    }

    @Test func invalidGrantDeletesTheSignIn() async {
        let google = Recorder { _, _ in json(400, ["error": "invalid_grant"]) }
        let store = signedIn()
        let session = makeSession(google, store)
        await #expect(throws: SessionError.signInNeeded) { try await session.bearer() }
        #expect(store.stored == nil)
        #expect(google.requests.count == 1)
    }

    @Test func networkErrorDeletesNothing() async {
        let google = Recorder { _, _ in throw URLError(.timedOut) }
        let store = signedIn()
        let session = makeSession(google, store)
        await #expect(throws: URLError(.timedOut)) { try await session.bearer() }
        #expect(store.stored?.refreshToken == "refresh-1")
        #expect(store.journal.all.isEmpty)
    }

    @Test func serverErrorDeletesNothing() async {
        let google = Recorder { _, _ in json(500, [:]) }
        let store = signedIn()
        let session = makeSession(google, store)
        await #expect(throws: GoogleError.refused(500)) { try await session.bearer() }
        #expect(store.stored?.refreshToken == "refresh-1")
        #expect(store.journal.all.isEmpty)
    }

    @Test func finishedSignInIsSavedAndNeedsNoRenewal() async {
        let request = SignInRequest(clientID: clientID)
        let idToken = makeIDToken(nonce: request.nonce)
        let google = Recorder { _, _ in json(200, ["id_token": idToken, "refresh_token": "refresh-2"]) }
        let store = MemoryStore()
        let session = makeSession(google, store)

        await #expect(throws: Never.self) { try await session.finishSignIn(code: "code-1", request: request) }

        #expect(store.stored == StoredSignIn(refreshToken: "refresh-2", date: start))
        let date = await session.signedInAt
        #expect(date == start)
        let token = try? await session.bearer()
        #expect(token == idToken)
        #expect(google.requests.count == 1)
    }

    @Test func failedSaveLeavesThePersonSignedOut() async {
        let request = SignInRequest(clientID: clientID)
        let idToken = makeIDToken(nonce: request.nonce)
        let google = Recorder { _, _ in json(200, ["id_token": idToken, "refresh_token": "refresh-2"]) }
        let store = MemoryStore(saveFails: true)
        let session = makeSession(google, store)

        await #expect(throws: (any Error).self) {
            try await session.finishSignIn(code: "code-1", request: request)
        }

        #expect(store.saves == 1)
        await #expect(throws: SessionError.signInNeeded) { try await session.bearer() }
        let date = await session.signedInAt
        #expect(date == nil)
    }

    @Test func signOutDeletesFirstThenCancelsAtGoogle() async {
        let journal = Journal()
        let google = googleAnswers(journal)
        let store = signedIn(journal: journal)
        let session = makeSession(google, store)

        await session.signOut().value

        #expect(journal.all == ["delete", "revoke"])
        #expect(google.requests.last.map { form($0.body)["token"] } == "refresh-1")
        #expect(store.stored == nil)
    }

    @Test func failedCancelChangesNothing() async {
        let google = Recorder { index, request in
            if request.url?.path() == revokePath { throw URLError(.notConnectedToInternet) }
            return json(200, ["id_token": issued(index)])
        }
        let store = signedIn()
        let session = makeSession(google, store)
        _ = try? await session.bearer()

        await session.signOut().value

        #expect(google.requests.map { $0.request.url?.path() } == [tokenPath, revokePath])
        #expect(store.stored == nil)
        let date = await session.signedInAt
        #expect(date == nil)
        await #expect(throws: SessionError.signInNeeded) { try await session.bearer() }
    }

    @Test func signOutDoesNotWaitForGoogle() async {
        let gate = Gate(), journal = Journal()
        let google = Recorder { _, _ in
            await gate.pass()
            return reply(200)
        }
        let session = makeSession(google, signedIn(journal: journal))

        let signOut = Task {
            await session.signOut()
            journal.add("signed out")
        }
        _ = await gate.waitForArrival()
        for _ in 0..<1000 where !journal.all.contains("signed out") { await Task.yield() }
        #expect(journal.all == ["delete", "signed out"])
        await gate.open()
        await signOut.value
    }

    @Test func renewalRunningDuringSignOutSavesNothing() async {
        let gate = Gate()
        let google = Recorder { index, request in
            if request.url?.path() == revokePath { return reply(200) }
            await gate.pass()
            return json(200, ["id_token": issued(index), "refresh_token": "refresh-new"])
        }
        let store = signedIn()
        let session = makeSession(google, store)

        let renewal = Task { () -> Result<String, any Error> in
            let result: Result<String, any Error>
            do { result = .success(try await session.bearer()) } catch { result = .failure(error) }
            await gate.finish()
            return result
        }
        let arrived = await gate.waitForArrival()
        #expect(arrived)
        // Not awaited before the gate opens: sign out may wait for the renewal to end.
        let signOut = Task { await session.signOut().value }
        while arrived && !Task.isCancelled && !store.journal.all.contains("delete") { await Task.yield() }
        await gate.open()
        await signOut.value

        let result = await renewal.value
        #expect(throws: SessionError.signInNeeded) { try result.get() }
        #expect(store.saves == 0)
        #expect(store.stored == nil)
        await #expect(throws: SessionError.signInNeeded) { try await session.bearer() }
    }

    @Test func rejectedTokenOfAnotherSignInIsNotReplaced() async {
        let request = SignInRequest(clientID: clientID)
        let other = makeIDToken(nonce: request.nonce, subject: "other")
        let google = Recorder { _, sent in
            let isSignIn = form(sent.httpBody ?? Data())["grant_type"] == "authorization_code"
            return json(200, isSignIn ? ["id_token": other, "refresh_token": "refresh-2"] : ["id_token": issued(0)])
        }
        let session = makeSession(google, signedIn())
        let first = try? await session.bearer()
        #expect(first == issued(0))
        await session.signOut()
        await #expect(throws: Never.self) { try await session.finishSignIn(code: "code-1", request: request) }

        // Or a write of the first person would be sent again as the second one.
        await #expect(throws: SessionError.signInNeeded) { try await session.bearer(insteadOf: issued(0)) }
        let current = try? await session.bearer()
        #expect(current == other)
    }

    @Test func failedRenewalIsForgotten() async {
        let google = Recorder { index, _ in
            if index == 0 { throw URLError(.timedOut) }
            return json(200, ["id_token": issued(index)])
        }
        let session = makeSession(google, signedIn())
        await #expect(throws: URLError(.timedOut)) { try await session.bearer() }
        let token = try? await session.bearer()
        #expect(token == issued(1))
        #expect(google.requests.count == 2)
    }

    @Test func cancelledCallerDoesNotStopTheRenewalForOthers() async {
        let gate = Gate()
        let google = Recorder { index, _ in
            await gate.pass()
            try Task.checkCancellation()
            return json(200, ["id_token": issued(index)])
        }
        let session = makeSession(google, signedIn())
        let first = Task { try? await session.bearer() }
        #expect(await gate.waitForArrival())
        let second = Task { try? await session.bearer() }
        first.cancel()
        await gate.open()
        _ = await first.value
        #expect(await second.value == issued(0))
        #expect(google.requests.count == 1)
    }

    @Test func signOutDuringTheCodeExchangeSavesNothing() async {
        let request = SignInRequest(clientID: clientID)
        let idToken = makeIDToken(nonce: request.nonce)
        let gate = Gate()
        let google = Recorder { _, _ in
            await gate.pass()
            return json(200, ["id_token": idToken, "refresh_token": "refresh-2"])
        }
        let store = MemoryStore()
        let session = makeSession(google, store)
        let signIn = Task { try await session.finishSignIn(code: "code-1", request: request) }
        #expect(await gate.waitForArrival())
        await session.signOut()
        await gate.open()
        await #expect(throws: SessionError.signInNeeded) { try await signIn.value }
        #expect(store.saves == 0)
        #expect(store.stored == nil)
    }

    @Test func oldRenewalsInvalidGrantKeepsTheNewSignIn() async {
        let request = SignInRequest(clientID: clientID)
        let idToken = makeIDToken(nonce: request.nonce)
        let gate = Gate()
        let google = Recorder { _, sent in
            if form(sent.httpBody ?? Data())["grant_type"] == "authorization_code" {
                return json(200, ["id_token": idToken, "refresh_token": "refresh-2"])
            }
            await gate.pass()
            return json(400, ["error": "invalid_grant"])
        }
        let store = signedIn()
        let session = makeSession(google, store)
        let renewal = Task { try await session.bearer() }
        #expect(await gate.waitForArrival())
        await #expect(throws: Never.self) { try await session.finishSignIn(code: "code-1", request: request) }
        await gate.open()
        await #expect(throws: SessionError.signInNeeded) { try await renewal.value }
        #expect(store.stored?.refreshToken == "refresh-2")
        let token = try? await session.bearer()
        #expect(token == idToken)
    }

    @Test func stubTokenIsGivenWithNoRequest() async {
        let google = googleAnswers()
        let session = makeSession(google, MemoryStore(), stubToken: "stub-token")
        let token = try? await session.bearer()
        #expect(token == "stub-token")
        await #expect(throws: SessionError.signInNeeded) {
            try await session.bearer(insteadOf: "stub-token")
        }
        #expect(google.requests.isEmpty)
    }
}
