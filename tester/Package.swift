// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "YP3PlayerTester",
    platforms: [.macOS(.v14)],
    products: [.executable(name: "YP3PlayerTester", targets: ["YP3PlayerTester"])],
    targets: [.executableTarget(name: "YP3PlayerTester", path: "Sources")]
)
