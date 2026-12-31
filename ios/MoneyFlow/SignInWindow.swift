import AuthenticationServices
import MoneyFlowKit
import UIKit

/// The system's sign-in window.
@MainActor
final class SignInWindow: NSObject, ASWebAuthenticationPresentationContextProviding {
    static var appWindow: UIWindow? {
        UIApplication.shared.connectedScenes.compactMap { ($0 as? UIWindowScene)?.keyWindow }.first
    }

    private var anchor: ASPresentationAnchor?

    /// The address Google comes back to, or nil when the person closes the window.
    func open(_ request: SignInRequest) async throws -> URL? {
        anchor = Self.appWindow
        guard anchor != nil else { throw ASWebAuthenticationSessionError(.presentationContextNotProvided) }

        // A stream, because a second answer is ignored where a continuation would crash.
        let (answers, answer) = AsyncStream.makeStream(of: Result<URL, any Error>.self)
        // @Sendable: it may be called off the main thread.
        let session = ASWebAuthenticationSession(
            url: request.url, callbackURLScheme: request.callbackScheme
        ) { @Sendable url, error in
            answer.yield(url.map { .success($0) } ?? .failure(error ?? URLError(.badServerResponse)))
            answer.finish()
        }
        session.presentationContextProvider = self
        // Also closes the window when the caller is cancelled.
        defer { session.cancel() }
        guard session.start() else { throw ASWebAuthenticationSessionError(.presentationContextInvalid) }

        for await result in answers {
            do {
                return try result.get()
            } catch ASWebAuthenticationSessionError.canceledLogin {
                return nil
            }
        }
        return nil
    }

    func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
        anchor! // set before start()
    }
}
