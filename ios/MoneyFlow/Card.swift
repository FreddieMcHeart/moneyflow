import MoneyFlowKit
import SwiftUI

/// The layout of the web's sign-in card, over the page's background.
struct Card<Content: View>: View {
    @ViewBuilder let content: Content

    var body: some View {
        GeometryReader { space in
            ScrollView {
                VStack(spacing: 0) { content }
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 16)
                    .padding(.top, 28)
                    .padding(.bottom, 24)
                    .frame(maxWidth: 420)
                    .background(Color("Bg"), in: RoundedRectangle(cornerRadius: 14))
                    .overlay(RoundedRectangle(cornerRadius: 14).strokeBorder(Color("Line")))
                    .padding(16)
                    .frame(maxWidth: .infinity, minHeight: space.size.height)
            }
            .scrollBounceBehavior(.basedOnSize)
        }
        .background(Color("Page").ignoresSafeArea())
    }
}

private extension Font {
    static let cardTitle = Font.custom("Inter-SemiBold", size: 14, relativeTo: .headline)
    static let cardText = Font.custom("Inter-Regular", size: 12.5, relativeTo: .body)
    static let cardButton = Font.custom("Inter-SemiBold", size: 12.5, relativeTo: .body)
}

struct Logo: View {
    var body: some View {
        Text("MF")
            .font(.custom("Inter-Bold", fixedSize: 25))
            .foregroundStyle(Color("OnFillStrong"))
            .frame(width: 56, height: 56)
            .background(Color("LogoMark"), in: RoundedRectangle(cornerRadius: 14))
            .accessibilityHidden(true)
    }
}

struct Icon: View {
    let name: String

    var body: some View {
        Image(name)
            .resizable()
            .frame(width: 24, height: 24)
            .foregroundStyle(Color("Ink2"))
            .frame(width: 56, height: 56)
            .background(Color("ChipBg"), in: Circle())
            .accessibilityHidden(true)
    }
}

struct Texts: View {
    let title: String
    var lines: [String] = []

    var body: some View {
        VStack(spacing: 2) {
            Text(title)
                .font(.cardTitle)
                .foregroundStyle(Color("Ink"))
                .padding(.bottom, lines.isEmpty ? 0 : 6)
                .accessibilityAddTraits(.isHeader)
            ForEach(lines, id: \.self) { line in
                Text(line)
                    .font(.cardText)
                    .foregroundStyle(Color("Ink2"))
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .padding(.top, 18)
    }
}

struct CardButton: View {
    let title: String
    var minWidth: CGFloat = 120
    var sidePadding: CGFloat = 33
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text(title)
                .font(.cardButton)
                .foregroundStyle(Color("OnFillStrong"))
                .padding(.horizontal, sidePadding)
                .padding(.vertical, 10)
                .frame(minWidth: minWidth, minHeight: 44)
                .background(Color("FillStrong"), in: RoundedRectangle(cornerRadius: 9))
        }
        .padding(.top, 30)
    }
}

struct OpeningScreen: View {
    let waking: Bool

    var body: some View {
        Card {
            Logo()
            Texts(
                title: "Opening MoneyFlow…",
                lines: waking ? ["The server is waking up.", "The first time takes a bit longer."] : [])
        }
    }
}

struct OfflineScreen: View {
    let tryAgain: () -> Void

    var body: some View {
        Card {
            Icon(name: "Offline")
            Texts(
                title: "Can't reach MoneyFlow",
                lines: ["The internet or the server doesn't answer.", "The app keeps trying by itself."])
            CardButton(title: "Try again", action: tryAgain)
        }
    }
}

struct NoAccessScreen: View {
    let useAnother: () -> Void

    var body: some View {
        Card {
            Icon(name: "Lock")
            Texts(
                title: "This account has no access",
                lines: ["You signed in with a Google account", "that isn't on the list for MoneyFlow."])
            CardButton(title: "Use another account", action: useAnother)
        }
    }
}

struct SignInScreen: View {
    let signIn: () -> Void

    var body: some View {
        Card {
            Logo()
            Texts(title: "MoneyFlow", lines: ["Sign in with the Google account", "you use for MoneyFlow."])
            CardButton(title: "Sign in with Google", action: signIn)
        }
    }
}

struct SetupScreen: View {
    let error: SettingsError

    private var problem: String {
        switch error {
        case .missing(let name): "A setting is missing: \(name)"
        case .invalid(let name): "A setting is wrong: \(name)"
        }
    }

    var body: some View {
        Card {
            Icon(name: "Alert")
            Texts(title: "The app isn't set up", lines: [problem, "Add it as ios/README.md says, then build again."])
        }
    }
}
