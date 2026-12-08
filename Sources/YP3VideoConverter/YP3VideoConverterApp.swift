import AppKit
import SwiftUI

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    weak var viewModel: ConverterViewModel?

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        if let logoURL = Bundle.main.url(forResource: "logo", withExtension: "png"),
           let icon = NSImage(contentsOf: logoURL) {
            NSApp.applicationIconImage = icon
        }
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }

    func application(_ sender: NSApplication, open urls: [URL]) {
        viewModel?.addURLs(urls)
    }
}

@main
struct YP3VideoConverterApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @State private var viewModel = ConverterViewModel()

    var body: some Scene {
        WindowGroup("PocketMedia Studio") {
            ContentView(viewModel: viewModel)
                .onAppear {
                    appDelegate.viewModel = viewModel
                }
        }
        .defaultSize(width: 1280, height: 820)
        .commands {
            CommandGroup(replacing: .newItem) {
                Button("Add Videos…") {
                    viewModel.openVideoPicker()
                }
                .keyboardShortcut("o", modifiers: [.command])
                .disabled(viewModel.isConverting)

                Button("Add Folder…") {
                    viewModel.openFolderPicker()
                }
                .keyboardShortcut("o", modifiers: [.command, .shift])
                .disabled(viewModel.isConverting)
            }

            CommandMenu("Convert") {
                Button("Start Conversion") {
                    viewModel.startConversion()
                }
                .keyboardShortcut(.return, modifiers: [.command])
                .disabled(viewModel.isConverting || viewModel.pendingCount == 0 || viewModel.ffmpegURL == nil)

                Button("Cancel Conversion") {
                    viewModel.cancelConversion()
                }
                .keyboardShortcut(".", modifiers: [.command])
                .disabled(!viewModel.isConverting)
            }
        }
    }
}
