import Foundation

public enum SettingsError: Error, Equatable {
    case missing(String), invalid(String)
}

public struct AppSettings: Equatable, Sendable {
    public let baseURL: URL
    public let clientID: String
    public let stubToken: String?

    public init(info: [String: String], arguments: [String]) throws {
        var localServer: URL?
        var stubToken: String?
        #if DEBUG
        if let flag = arguments.firstIndex(of: "-localServer") {
            guard let port = arguments.dropFirst(flag + 1).first.flatMap({ UInt16($0) }), port > 0 else {
                throw SettingsError.invalid("-localServer")
            }
            localServer = URL(string: "http://127.0.0.1:\(port)")
        }
        if arguments.contains("-stubToken") { stubToken = "stub-token" }
        #endif

        func setting(_ name: String) throws -> String {
            guard let value = info[name], !value.isEmpty else { throw SettingsError.missing(name) }
            return value
        }

        if let localServer {
            baseURL = localServer
        } else {
            let host = try setting("MF_HOST")
            guard host.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "." || $0 == "-") }),
                  let url = URL(string: "https://\(host)")
            else { throw SettingsError.invalid("MF_HOST") }
            baseURL = url
        }

        if stubToken != nil {
            clientID = info["MF_GOOGLE_CLIENT_ID"] ?? ""
        } else {
            clientID = try setting("MF_GOOGLE_CLIENT_ID")
            let suffix = ".apps.googleusercontent.com"
            guard clientID.hasSuffix(suffix), clientID != suffix else {
                throw SettingsError.invalid("MF_GOOGLE_CLIENT_ID")
            }
        }
        self.stubToken = stubToken
    }

    /// For the tests of the types that take settings.
    init(baseURL: URL, clientID: String, stubToken: String?) {
        self.baseURL = baseURL
        self.clientID = clientID
        self.stubToken = stubToken
    }
}
