import Foundation
import MoneyFlowKit
import Testing

private let info = ["MF_HOST": "money.example.com", "MF_GOOGLE_CLIENT_ID": clientID]

private func info(_ key: String, _ value: String?) -> [String: String] {
    var copy = info
    copy[key] = value
    return copy
}

@Suite struct AppSettingsTests {
    @Test func hostBecomesHTTPSAddress() throws {
        let settings = try #require(try? AppSettings(info: info, arguments: []))
        #expect(settings.baseURL.absoluteString == "https://money.example.com")
        #expect(settings.clientID == clientID)
        #expect(settings.stubToken == nil)
    }

    @Test(arguments: ["MF_HOST", "MF_GOOGLE_CLIENT_ID"])
    func absentSettingIsNamed(name: String) {
        #expect(throws: SettingsError.missing(name)) {
            try AppSettings(info: info(name, nil), arguments: [])
        }
    }

    @Test(arguments: ["MF_HOST", "MF_GOOGLE_CLIENT_ID"])
    func emptySettingIsNamed(name: String) {
        #expect(throws: SettingsError.missing(name)) {
            try AppSettings(info: info(name, ""), arguments: [])
        }
    }

    @Test(arguments: ["https://money.example.com", "money.example.com/x", "a b"])
    func hostThatIsNotAHostIsRefused(host: String) {
        #expect(throws: SettingsError.invalid("MF_HOST")) {
            try AppSettings(info: info("MF_HOST", host), arguments: [])
        }
    }

    @Test func clientIDWithoutGoogleSuffixIsRefused() {
        #expect(throws: SettingsError.invalid("MF_GOOGLE_CLIENT_ID")) {
            try AppSettings(info: info("MF_GOOGLE_CLIENT_ID", "123-abc"), arguments: [])
        }
    }

    #if DEBUG
    @Test func localServerReplacesTheHost() throws {
        let settings = try #require(try? AppSettings(
            info: info("MF_HOST", nil), arguments: ["app", "-localServer", "8899"]))
        #expect(settings.baseURL.absoluteString == "http://127.0.0.1:8899")
    }

    @Test(arguments: ["0", "99999", "x"])
    func badLocalServerPortIsRefused(port: String) {
        #expect(throws: SettingsError.invalid("-localServer")) {
            try AppSettings(info: info, arguments: ["app", "-localServer", port])
        }
    }

    @Test func stubTokenNeedsNoClientID() throws {
        let settings = try #require(try? AppSettings(
            info: info("MF_GOOGLE_CLIENT_ID", nil), arguments: ["app", "-stubToken"]))
        #expect(settings.stubToken == "stub-token")
    }
    #else
    @Test func testArgumentsChangeNothingInRelease() throws {
        let arguments = ["app", "-localServer", "8899", "-stubToken"]
        let settings = try #require(try? AppSettings(info: info, arguments: arguments))
        #expect(settings.baseURL.absoluteString == "https://money.example.com")
        #expect(settings.stubToken == nil)
        #expect(throws: SettingsError.missing("MF_HOST")) {
            try AppSettings(info: info("MF_HOST", nil), arguments: arguments)
        }
        #expect(throws: SettingsError.missing("MF_GOOGLE_CLIENT_ID")) {
            try AppSettings(info: info("MF_GOOGLE_CLIENT_ID", nil), arguments: arguments)
        }
    }
    #endif
}
