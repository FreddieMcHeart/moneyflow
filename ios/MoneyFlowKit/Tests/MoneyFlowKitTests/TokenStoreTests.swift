import Foundation
@testable import MoneyFlowKit
import Security
import Testing

@Suite struct TokenStoreTests {
    private let query = KeychainTokenStore(service: "com.example.moneyflow").addQuery

    @Test func itemNeedsAPasscodeAndStaysOnThisDevice() {
        #expect(query[kSecAttrAccessible as String] as? String
            == kSecAttrAccessibleWhenPasscodeSetThisDeviceOnly as String)
    }

    @Test func itemIsNotSynchronized() {
        #expect(query[kSecAttrSynchronizable as String] as? Bool == false)
    }

    @Test func itemIsInTheDataProtectionKeychain() {
        #expect(query[kSecUseDataProtectionKeychain as String] as? Bool == true)
    }

    @Test func storedSignInDoesNotPrintTheToken() {
        let signIn = StoredSignIn(refreshToken: "refresh-secret", date: start)
        for text in ["\(signIn)", String(reflecting: signIn)] {
            #expect(!text.isEmpty)
            #expect(!text.contains("refresh-secret"))
        }
    }
}
