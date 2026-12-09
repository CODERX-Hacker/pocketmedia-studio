import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct MP4RepairView: View {
    @Environment(\.dismiss) private var dismiss
    @State private var source: URL?
    @State private var busy = false
    @State private var status = "Choose an MKV or other video to create an MP4 copy."
    @State private var compatibilityEncode = false

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text("MP4 Repair & Remux").font(.title2.bold())
            Text("Repackage supported streams without quality loss, or encode H.264/AAC for broader MP4 compatibility.").foregroundStyle(.secondary)
            Button("Choose Video…", action: chooseInput).disabled(busy)
            if let source { Label(source.lastPathComponent, systemImage: "film").lineLimit(1) }
            Picker("Method", selection: $compatibilityEncode) {
                Text("Fast remux · no quality loss").tag(false)
                Text("Compatibility encode · H.264 + stereo AAC").tag(true)
            }.pickerStyle(.radioGroup).disabled(busy)
            Text(status).font(.callout).foregroundStyle(.secondary)
            HStack { Spacer(); Button("Close") { dismiss() }; Button(busy ? "Working…" : "Create MP4…", action: makeMP4).buttonStyle(.borderedProminent).disabled(source == nil || busy) }
        }
        .padding(24).frame(width: 540)
    }

    private func chooseInput() {
        let panel = NSOpenPanel(); panel.allowedContentTypes = [.movie, .video]; panel.allowsMultipleSelection = false
        if panel.runModal() == .OK { source = panel.url; status = "Ready to create an MP4 copy." }
    }

    private func makeMP4() {
        guard let source else { return }
        let save = NSSavePanel(); save.nameFieldStringValue = source.deletingPathExtension().lastPathComponent + "_Fixed.mp4"; save.allowedContentTypes = [.mpeg4Movie]
        guard save.runModal() == .OK, let destination = save.url else { return }
        let binary = ["/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/usr/bin/ffmpeg"].first { FileManager.default.isExecutableFile(atPath: $0) }
        guard let binary else { status = "FFmpeg not found. Install FFmpeg to use this tool."; return }
        busy = true; status = "Creating MP4…"
        let encode = compatibilityEncode
        Task.detached(priority: .userInitiated) {
            let process = Process(); process.executableURL = URL(fileURLWithPath: binary)
            if encode {
                process.arguments = ["-y", "-i", source.path, "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac", "2", "-b:a", "192k", "-movflags", "+faststart", destination.path]
            } else {
                process.arguments = ["-y", "-i", source.path, "-map", "0:v:0", "-map", "0:a?", "-c", "copy", "-movflags", "+faststart", destination.path]
            }
            process.standardOutput = FileHandle.nullDevice; process.standardError = FileHandle.nullDevice
            let result: Bool
            do { try process.run(); process.waitUntilExit(); result = process.terminationStatus == 0 } catch { result = false }
            await MainActor.run { busy = false; status = result ? "MP4 saved: \(destination.lastPathComponent)" : "Could not create MP4. Try Compatibility encode for unsupported streams." }
        }
    }
}
