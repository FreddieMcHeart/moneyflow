// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "MoneyFlowKit",
    platforms: [.iOS(.v17), .macOS(.v14)],
    products: [.library(name: "MoneyFlowKit", targets: ["MoneyFlowKit"])],
    targets: [
        .target(name: "MoneyFlowKit"),
        .testTarget(name: "MoneyFlowKitTests", dependencies: ["MoneyFlowKit"]),
    ]
)
