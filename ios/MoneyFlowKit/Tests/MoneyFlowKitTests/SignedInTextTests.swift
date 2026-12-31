import Foundation
import MoneyFlowKit
import Testing

/// A time in UTC.
private func utc(_ month: Int, _ day: Int, _ hour: Int, _ minute: Int) -> Date {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = TimeZone(secondsFromGMT: 0)!
    let parts = DateComponents(year: 2026, month: month, day: day, hour: hour, minute: minute)
    return calendar.date(from: parts)!
}

/// Five and a half or more hours from the Mac's zone on any Mac used here.
private let zone = TimeZone(identifier: "Asia/Kolkata")!  // UTC+5:30
private let other = TimeZone(identifier: "Pacific/Marquesas")!  // UTC-9:30

@Suite struct SignedInTextTests {
    @Test func saysTheDayMonthAndTimeInTheGivenZone() {
        #expect(signedInText(utc(12, 29, 4, 45), timeZone: zone) == "Signed in 29 Dec, 10:15")
    }

    @Test func theZoneDecidesTheDay() {
        #expect(signedInText(utc(12, 29, 4, 45), timeZone: other) == "Signed in 28 Dec, 19:15")
    }

    @Test func aOneDigitDayHasNoZero() {
        #expect(signedInText(utc(3, 5, 8, 0), timeZone: zone) == "Signed in 5 Mar, 13:30")
    }

    @Test func anHourBeforeTenHasTwoDigits() {
        #expect(signedInText(utc(7, 14, 3, 35), timeZone: zone) == "Signed in 14 Jul, 09:05")
    }

    @Test func anAfternoonHourIsOf24() {
        #expect(signedInText(utc(9, 21, 12, 10), timeZone: zone) == "Signed in 21 Sep, 17:40")
    }

    @Test func midnightIsZeroHours() {
        #expect(signedInText(utc(5, 9, 18, 30), timeZone: zone) == "Signed in 10 May, 00:00")
    }
}
