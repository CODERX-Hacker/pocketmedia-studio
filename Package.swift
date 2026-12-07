// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "YP3VideoConverter",
    platforms: [
        .macOS(.v14)
    ],
    products: [
        .executable(
            name: "YP3VideoConverter",
            targets: ["YP3VideoConverter"]
        )
    ],
    targets: [
        .executableTarget(
            name: "YP3VideoConverter",
            path: "Sources/YP3VideoConverter"
        )
    ]
)
