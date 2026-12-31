import Foundation
import MoneyFlowKit
import Testing

private func time(_ seconds: Double) -> Date {
    Date(timeIntervalSinceReferenceDate: seconds)
}

/// A first load that started at 0.
private func loading() -> FirstPage {
    var first = FirstPage()
    first.started(at: time(0))
    return first
}

/// A first load that started at 0 and failed.
private func offline() -> FirstPage {
    var first = loading()
    first.failed()
    return first
}

@Suite struct FirstPageTests {
    @Test func pageBeforeStarted() {
        let first = FirstPage()
        #expect(first.screen(at: time(0)) == .page)
        #expect(first.screen(at: time(100)) == .page)
    }

    @Test func pageUnderOneSecond() {
        let first = loading()
        #expect(first.screen(at: time(0)) == .page)
        #expect(first.screen(at: time(0.99)) == .page)
    }

    @Test func openingFromOneSecond() {
        let first = loading()
        #expect(first.screen(at: time(1)) == .opening)
    }

    @Test func openingUnderFiveSeconds() {
        #expect(loading().screen(at: time(4.99)) == .opening)
    }

    @Test func wakingFromFiveSeconds() {
        let first = loading()
        #expect(first.screen(at: time(5)) == .waking)
        #expect(first.screen(at: time(60)) == .waking)
    }

    @Test(arguments: [200, 399, 400, 404, 499])
    func statusLeavesTheLoadRunningUntilLoaded(status: Int) {
        var first = loading()
        first.answered(status: status)
        #expect(first.screen(at: time(0.5)) == .page)
        #expect(first.screen(at: time(2)) == .opening)
        #expect(first.screen(at: time(6)) == .waking)
        first.loaded()
        #expect(first.screen(at: time(6)) == .page)
    }

    @Test func status401IsSignIn() {
        var first = loading()
        #expect(first.screen(at: time(0.5)) == .page)
        first.answered(status: 401)
        #expect(first.screen(at: time(0.5)) == .signIn)
        #expect(first.screen(at: time(6)) == .signIn)
    }

    @Test func status403IsNoAccess() {
        var first = loading()
        first.answered(status: 403)
        #expect(first.screen(at: time(0.5)) == .noAccess)
        #expect(first.screen(at: time(6)) == .noAccess)
    }

    @Test(arguments: [199, 500, 599, 600])
    func serverErrorIsOffline(status: Int) {
        var first = loading()
        first.answered(status: status)
        #expect(first.screen(at: time(0.5)) == .offline)
        #expect(first.screen(at: time(6)) == .offline)
        #expect(first.canTryNow)
    }

    @Test func failedIsOffline() {
        let first = offline()
        #expect(first.screen(at: time(0.5)) == .offline)
        #expect(first.screen(at: time(6)) == .offline)
    }

    // The page cancels a load the app refused, and the late error arrives after the answer.
    @Test(arguments: [
        (401, Screen.signIn), (403, Screen.noAccess), (500, Screen.offline), (599, Screen.offline),
    ])
    func lateFailedChangesNothing(status: Int, expected: Screen) {
        var first = loading()
        #expect(first.screen(at: time(2)) == .opening)
        first.answered(status: status)
        first.failed()
        #expect(first.screen(at: time(2)) == expected)
    }

    @Test(arguments: [
        (401, Screen.signIn), (403, Screen.noAccess), (500, Screen.offline), (599, Screen.offline),
    ])
    func lateLoadedChangesNothing(status: Int, expected: Screen) {
        var first = loading()
        #expect(first.screen(at: time(2)) == .opening)
        first.answered(status: status)
        first.loaded()
        #expect(first.screen(at: time(2)) == expected)
    }

    @Test func retryStaysOfflineUntilLoaded() {
        var first = offline()
        first.started(at: time(20))
        #expect(first.screen(at: time(20)) == .offline)
        #expect(first.screen(at: time(21)) == .offline)
        #expect(first.screen(at: time(25)) == .offline)
        #expect(first.screen(at: time(60)) == .offline)
        first.answered(status: 200)
        #expect(first.screen(at: time(60)) == .offline)
        first.loaded()
        #expect(first.screen(at: time(60)) == .page)
    }

    @Test(arguments: [(401, Screen.signIn), (403, Screen.noAccess)])
    func retryLeavesOfflineOnRefusal(status: Int, expected: Screen) {
        var first = offline()
        first.started(at: time(20))
        #expect(first.screen(at: time(26)) == .offline)
        first.answered(status: status)
        #expect(first.screen(at: time(26)) == expected)
    }

    @Test(arguments: [401, 403])
    func newLoadAfterRefusalBeginsFromTheFirstRow(status: Int) {
        var first = loading()
        first.answered(status: status)
        first.started(at: time(20))
        #expect(first.screen(at: time(20.99)) == .page)
        #expect(first.screen(at: time(21)) == .opening)
        #expect(first.screen(at: time(25)) == .waking)
        first.loaded()
        #expect(first.screen(at: time(25)) == .page)
    }

    @Test func newLoadAfterPageBeginsFromTheFirstRow() {
        var first = loading()
        first.loaded()
        first.started(at: time(20))
        #expect(first.screen(at: time(20.99)) == .page)
        #expect(first.screen(at: time(21)) == .opening)
        #expect(first.screen(at: time(25)) == .waking)
    }

    @Test func secondRetryStaysOffline() {
        var first = offline()
        first.started(at: time(20))
        first.started(at: time(21))
        #expect(first.screen(at: time(21)) == .offline)
        #expect(first.screen(at: time(30)) == .offline)
    }

    @Test func newLoadDuringALoadRestartsTheClock() {
        var first = loading()
        first.started(at: time(10))
        #expect(first.screen(at: time(10.99)) == .page)
        #expect(first.screen(at: time(11)) == .opening)
    }

    @Test(arguments: [401, 403, 500])
    func answerWithNoLoadChangesNothing(status: Int) {
        var first = loading()
        first.loaded()
        first.answered(status: status)
        #expect(first.screen(at: time(1)) == .page)
    }

    @Test func canTryNowWhenOfflineAndIdle() {
        var first = FirstPage()
        #expect(!first.canTryNow)
        first.started(at: time(0))
        #expect(!first.canTryNow)
        first.failed()
        #expect(first.canTryNow)
    }

    @Test(arguments: [200, 401, 403])
    func canNotTryNowWhenNotOffline(status: Int) {
        var first = offline()
        #expect(first.canTryNow)
        first.started(at: time(20))
        first.answered(status: status)
        first.loaded()
        #expect(!first.canTryNow)
        #expect(!first.shouldTry(at: time(100)))
    }

    @Test func nothingToTryWhileRetryRuns() {
        var first = offline()
        #expect(first.canTryNow)
        #expect(first.shouldTry(at: time(10)))
        first.started(at: time(20))
        #expect(!first.canTryNow)
        #expect(!first.shouldTry(at: time(30)))
        #expect(!first.shouldTry(at: time(100)))
        first.failed()
        #expect(first.canTryNow)
    }

    @Test func shouldTryFromTenSeconds() {
        let first = offline()
        #expect(!first.shouldTry(at: time(9.99)))
        #expect(first.shouldTry(at: time(10)))
    }

    @Test(arguments: [200, 403, 500])
    func signedOutIsSignIn(status: Int) {
        var first = loading()
        first.answered(status: status)
        first.signedOut()
        #expect(first.screen(at: time(2)) == .signIn)
        #expect(!first.canTryNow)
    }

    @Test(arguments: [200, 403, 500])
    func lateAnswerAfterSignedOutChangesNothing(status: Int) {
        var first = loading()
        first.signedOut()
        first.answered(status: status)
        #expect(first.screen(at: time(2)) == .signIn)
    }

    @Test func lateLoadedAfterSignedOutDoesNotBringThePageBack() {
        var first = loading()
        first.signedOut()
        first.loaded()
        #expect(first.screen(at: time(2)) == .signIn)
    }

    @Test func lateFailedAfterSignedOutChangesNothing() {
        var first = loading()
        first.signedOut()
        first.failed()
        #expect(first.screen(at: time(2)) == .signIn)
        #expect(!first.canTryNow)
    }

    @Test func startedAfterSignedOutBeginsANewLoad() {
        var first = offline()
        first.signedOut()
        #expect(first.screen(at: time(2)) == .signIn)
        first.started(at: time(20))
        #expect(first.screen(at: time(20.99)) == .page)
        #expect(first.screen(at: time(21)) == .opening)
        #expect(first.screen(at: time(25)) == .waking)
        first.loaded()
        #expect(first.screen(at: time(25)) == .page)
    }

    @Test func tenSecondsCountFromTheLastStarted() {
        var first = offline()
        first.started(at: time(20))
        first.failed()
        #expect(!first.shouldTry(at: time(29.99)))
        #expect(first.shouldTry(at: time(30)))
    }
}
