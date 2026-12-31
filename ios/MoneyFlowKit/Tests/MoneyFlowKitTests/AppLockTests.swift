import MoneyFlowKit
import Testing

private let origin = ContinuousClock.now

private func instant(_ seconds: Double) -> ContinuousClock.Instant {
    origin.advanced(by: .seconds(seconds))
}

/// Active and locked, nothing asked yet.
private func active() -> AppLock {
    var lock = AppLock()
    lock.becameActive(at: instant(0))
    return lock
}

/// The question is on screen.
private func asking() -> AppLock {
    var lock = active()
    lock.askStarted()
    return lock
}

/// Active and unlocked.
private func unlocked() -> AppLock {
    var lock = asking()
    lock.answered(.unlocked)
    return lock
}

/// Unlocked, then home at 10 and back after `away` seconds.
private func back(after away: Double) -> AppLock {
    var lock = unlocked()
    lock.resignedActive()
    lock.enteredBackground(at: instant(10))
    lock.becameActive(at: instant(10 + away))
    return lock
}

@Suite struct AppLockTests {
    @Test func atStartLockedAndNothingAskedOrLoaded() {
        var lock = AppLock()
        #expect(lock.screen == .locked)
        #expect(!lock.shouldAsk)
        #expect(!lock.mayLoad)
        // Then it does ask once it is active.
        lock.becameActive(at: instant(0))
        #expect(lock.shouldAsk)
    }

    @Test func activeAndLockedAsksByItself() {
        let lock = active()
        #expect(lock.screen == .locked)
        #expect(lock.shouldAsk)
        #expect(lock.canAsk)
        #expect(!lock.mayLoad)
    }

    @Test func nothingToAskWhileTheQuestionIsOnScreen() {
        var lock = active()
        #expect(lock.shouldAsk)
        #expect(lock.canAsk)
        lock.askStarted()
        #expect(!lock.shouldAsk)
        #expect(!lock.canAsk)
        #expect(lock.screen == .locked)
    }

    @Test func unlockedWhenActiveIsOpenAndLoads() {
        let lock = unlocked()
        #expect(lock.screen == .open)
        #expect(lock.mayLoad)
        #expect(!lock.shouldAsk)
    }

    @Test func unlockedWhenNotActiveIsTheCover() {
        var lock = asking()
        lock.resignedActive()
        lock.answered(.unlocked)
        #expect(lock.screen == .cover)
        #expect(lock.mayLoad)
        #expect(!lock.shouldAsk)
    }

    @Test func pagesMayStillLoadAfterALaterLock() {
        let lock = back(after: 120)
        #expect(lock.screen == .locked)
        #expect(lock.mayLoad)
    }

    @Test func refusedStaysLockedWithTheButton() {
        var lock = asking()
        #expect(!lock.canAsk)
        lock.answered(.refused)
        #expect(lock.screen == .locked)
        #expect(!lock.shouldAsk)
        #expect(lock.canAsk)
        #expect(!lock.mayLoad)
    }

    @Test func noPasscodeHasItsOwnScreenAndTheButton() {
        var lock = asking()
        lock.answered(.noPasscode)
        #expect(lock.screen == .noPasscode)
        #expect(lock.canAsk)
        #expect(!lock.shouldAsk)
        #expect(!lock.mayLoad)
    }

    @Test func noPasscodeIsAskedAgainAfterTheNextReturn() {
        var lock = asking()
        lock.answered(.noPasscode)
        #expect(!lock.shouldAsk)
        lock.resignedActive()
        lock.enteredBackground(at: instant(10))
        lock.becameActive(at: instant(15))
        #expect(lock.shouldAsk)
        #expect(lock.canAsk)
    }

    @Test func resignedActiveWhileOpenIsTheCover() {
        var lock = unlocked()
        #expect(lock.screen == .open)
        lock.resignedActive()
        #expect(lock.screen == .cover)
    }

    @Test func resignedActiveWhileLockedStaysLockedAndStartsNoTime() {
        var lock = asking()
        lock.answered(.refused)
        lock.resignedActive()
        #expect(lock.screen == .locked)
        #expect(!lock.shouldAsk)
        // No time was started, so a late return is not a new question.
        lock.becameActive(at: instant(1000))
        #expect(lock.screen == .locked)
        #expect(!lock.shouldAsk)
        #expect(lock.canAsk)
    }

    // Review focus 1: the Face ID sheet makes the app inactive.
    @Test func theSystemSheetStartsNoNewLockAndNoSecondQuestion() {
        var lock = asking()
        lock.resignedActive()
        #expect(lock.screen == .locked)
        #expect(!lock.shouldAsk)
        lock.answered(.unlocked)
        lock.becameActive(at: instant(1000))
        #expect(lock.screen == .open)
        #expect(!lock.shouldAsk)
    }

    // Review focus 1: the same, with the answer after the app is active again.
    @Test func activeAgainBeforeTheAnswerIsNoSecondQuestion() {
        var lock = asking()
        lock.resignedActive()
        lock.becameActive(at: instant(1000))
        #expect(!lock.shouldAsk)
        #expect(!lock.canAsk)
        lock.answered(.unlocked)
        #expect(lock.screen == .open)
        #expect(!lock.shouldAsk)
    }

    @Test func inactiveWithNoBackgroundOpensAgainHoweverLong() {
        var lock = unlocked()
        lock.resignedActive()
        #expect(lock.screen == .cover)
        lock.becameActive(at: instant(3600))
        #expect(lock.screen == .open)
        #expect(!lock.shouldAsk)
    }

    @Test func aSecondBackgroundDoesNotMoveTheTimeAway() {
        var lock = unlocked()
        lock.resignedActive()
        lock.enteredBackground(at: instant(10))
        lock.enteredBackground(at: instant(60))
        lock.becameActive(at: instant(80))
        #expect(lock.screen == .locked)
        #expect(lock.shouldAsk)
    }

    @Test func theTimeAwayDoesNotOutliveTheReturn() {
        var lock = back(after: 5)
        #expect(lock.screen == .open)
        lock.resignedActive()
        lock.becameActive(at: instant(1000))
        #expect(lock.screen == .open)
        #expect(!lock.shouldAsk)
    }

    @Test(arguments: [0, 59, 60])
    func backWithinAMinuteIsOpenAndNotAsked(away: Double) {
        let lock = back(after: away)
        #expect(lock.screen == .open)
        #expect(!lock.shouldAsk)
    }

    @Test(arguments: [60.001, 3600])
    func backAfterMoreThanAMinuteIsLockedAndAsked(away: Double) {
        let lock = back(after: away)
        #expect(lock.screen == .locked)
        #expect(lock.shouldAsk)
        #expect(lock.canAsk)
    }

    // Review focus 2: home with the question on screen, and back.
    @Test(arguments: [5.0, 120])
    func homeWhileAskingIsAskedAgainOnce(away: Double) {
        var lock = asking()
        lock.resignedActive()
        lock.enteredBackground(at: instant(10))
        #expect(lock.screen == .locked)
        lock.becameActive(at: instant(10 + away))
        // The old question ends only now.
        lock.answered(.refused)
        #expect(lock.screen == .locked)
        #expect(lock.shouldAsk)
        lock.askStarted()
        #expect(!lock.shouldAsk)
        lock.answered(.refused)
        #expect(!lock.shouldAsk)
        #expect(lock.canAsk)
    }

    // Review focus 2: the old answer comes before the return.
    @Test func theOldAnswerInTheBackgroundIsAskedAgainOnReturn() {
        var lock = asking()
        lock.resignedActive()
        lock.enteredBackground(at: instant(10))
        lock.answered(.refused)
        lock.becameActive(at: instant(15))
        #expect(lock.screen == .locked)
        #expect(lock.shouldAsk)
    }

    @Test func homeAfterARefusalIsAskedAgain() {
        var lock = asking()
        lock.answered(.refused)
        #expect(!lock.shouldAsk)
        lock.resignedActive()
        lock.enteredBackground(at: instant(10))
        #expect(lock.screen == .locked)
        lock.becameActive(at: instant(15))
        #expect(lock.screen == .locked)
        #expect(lock.shouldAsk)
    }

    // An answer to a question asked before the app went home opens nothing.
    @Test(arguments: [true, false])
    func anOldUnlockAfterGoingHomeOpensNothing(beforeTheReturn: Bool) {
        var lock = asking()
        lock.resignedActive()
        lock.enteredBackground(at: instant(10))
        if beforeTheReturn { lock.answered(.unlocked) }
        lock.becameActive(at: instant(15))
        if !beforeTheReturn { lock.answered(.unlocked) }
        #expect(lock.screen == .locked)
        #expect(!lock.mayLoad)
        #expect(lock.shouldAsk)
    }

    @Test func noPasscodeStaysOnScreenWhenNotActive() {
        var lock = asking()
        lock.answered(.noPasscode)
        lock.resignedActive()
        #expect(lock.screen == .noPasscode)
        lock.becameActive(at: instant(1000))
        #expect(lock.screen == .noPasscode)
        #expect(!lock.shouldAsk)
        #expect(lock.canAsk)
    }

    // Review focus 2: no loop of questions after a refusal.
    @Test func aQuestionTheAppSwitcherClosedIsAskedAgainOnReturn() {
        var lock = asking()
        lock.resignedActive()
        lock.answered(.interrupted)
        #expect(lock.screen == .locked)
        #expect(!lock.shouldAsk)
        lock.becameActive(at: instant(2))
        #expect(lock.shouldAsk)
    }

    @Test func aQuestionClosedWhileActiveWaitsForTheButton() {
        var lock = asking()
        lock.becameActive(at: instant(1))
        lock.answered(.interrupted)
        #expect(lock.screen == .locked)
        #expect(!lock.shouldAsk)
        #expect(lock.canAsk)
    }

    @Test func theSheetClosingAfterARefusalAsksNothing() {
        var lock = asking()
        lock.resignedActive()
        lock.answered(.refused)
        lock.becameActive(at: instant(1000))
        #expect(lock.screen == .locked)
        #expect(!lock.shouldAsk)
        #expect(lock.canAsk)
    }
}
