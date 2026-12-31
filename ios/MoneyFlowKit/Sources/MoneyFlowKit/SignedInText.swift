import Foundation

public func signedInText(_ date: Date, timeZone: TimeZone) -> String {
    let formatter = DateFormatter()
    // Fixed, so the device's language and 12-hour setting change nothing.
    formatter.locale = Locale(identifier: "en_US_POSIX")
    formatter.calendar = Calendar(identifier: .gregorian)
    formatter.timeZone = timeZone
    formatter.dateFormat = "'Signed in' d MMM, HH:mm"
    return formatter.string(from: date)
}
