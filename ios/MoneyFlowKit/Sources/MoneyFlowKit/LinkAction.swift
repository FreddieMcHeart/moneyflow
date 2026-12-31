import Foundation

public enum LinkAction: Equatable, Sendable { case stay, browser, signInAgain, anotherAccount, refuse }

public func linkAction(for url: URL) -> LinkAction {
    switch url.scheme?.lowercased() {
    case "http", "https", "mailto", "tel": return .browser
    case "moneyflow": break
    default: return .refuse
    }
    guard let parts = URLComponents(url: url, resolvingAgainstBaseURL: true),
          parts.host?.lowercased() == "app",
          parts.port == nil, parts.user == nil    else { return .refuse }
    let modes = (parts.queryItems ?? []).filter { $0.name == "gcp-iap-mode" }.map(\.value)
    if modes.contains("DO_SESSION_REFRESH") { return .signInAgain }
    if modes.contains("CLEAR_LOGIN_COOKIE") { return .anotherAccount }
    return .stay
}
