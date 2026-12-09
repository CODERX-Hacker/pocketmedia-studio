import SwiftUI
import UniformTypeIdentifiers

@main
struct YP3PlayerTesterApp: App {
    var body: some Scene {
        WindowGroup("YP3 Player Tester") { TesterView() }
            .windowResizability(.contentSize)
    }
}

struct TesterView: View {
    @State private var showPicker = false
    @State private var checking = false
    @State private var selectedName: String?
    @State private var report: [Check] = []
    @State private var supported = false
    @State private var message = "Choose a video to check its compatibility with the YP3 profile."

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            HStack(spacing: 14) {
                Image(systemName: "play.rectangle.on.rectangle.fill")
                    .font(.system(size: 30)).foregroundStyle(.white)
                    .frame(width: 58, height: 58)
                    .background(LinearGradient(colors: [.indigo, .cyan], startPoint: .topLeading, endPoint: .bottomTrailing), in: RoundedRectangle(cornerRadius: 16))
                VStack(alignment: .leading, spacing: 3) {
                    Text("YP3 Player Tester").font(.title2.bold())
                    Text("Check a video against the PocketMedia YP3 profile").font(.callout).foregroundStyle(.secondary)
                }
            }
            Button { showPicker = true } label: {
                Label("Choose Video…", systemImage: "film")
                    .frame(maxWidth: .infinity).padding(.vertical, 8)
            }.buttonStyle(.borderedProminent).disabled(checking)

            if checking { ProgressView("Checking video streams…") }
            if let selectedName { Text(selectedName).font(.headline).lineLimit(2) }
            if !report.isEmpty {
                VStack(alignment: .leading, spacing: 9) {
                    ForEach(report) { item in
                        Label(item.title, systemImage: item.passed ? "checkmark.circle.fill" : "xmark.circle.fill")
                            .foregroundStyle(item.passed ? Color.green : Color.orange)
                    }
                }.padding(14).frame(maxWidth: .infinity, alignment: .leading)
                    .background(.quaternary.opacity(0.35), in: RoundedRectangle(cornerRadius: 12))
            }
            Text(message).font(.callout.weight(.medium)).foregroundStyle(report.isEmpty ? Color.secondary : (supported ? Color.green : Color.orange))
            HStack {
                Text("MJPEG · 128×160 · 20 fps").font(.caption.monospaced()).foregroundStyle(.secondary)
                Spacer()
                if selectedName != nil, supported, let url = lastURL {
                    Button("Play") { NSWorkspace.shared.open(url) }
                }
            }
        }
        .padding(24).frame(width: 470)
        .fileImporter(isPresented: $showPicker, allowedContentTypes: [.movie, .video, .avi], allowsMultipleSelection: false) { result in
            guard case .success(let urls) = result, let url = urls.first else { return }
            check(url)
        }
    }

    @State private var lastURL: URL?

    private func check(_ url: URL) {
        lastURL = url
        selectedName = url.lastPathComponent
        checking = true
        report = []
        message = "Reading video and audio streams…"
        Task.detached {
            let result = await Task.detached(priority: .userInitiated) { Self.inspect(url) }.value
            await MainActor.run {
                report = result.checks
                supported = result.supported
                message = result.supported ? "This video matches the YP3 profile." : "This video does not match the YP3 profile as-is. Convert it with PocketMedia Studio."
                checking = false
            }
        }
    }

    nonisolated private static func inspect(_ url: URL) -> (checks: [Check], supported: Bool) {
        let candidates = ["/opt/homebrew/bin/ffprobe", "/usr/local/bin/ffprobe", "/usr/bin/ffprobe"]
        guard let executable = candidates.first(where: { FileManager.default.isExecutableFile(atPath: $0) }) else {
            return ([Check(title: "ffprobe not found — install FFmpeg", passed: false)], false)
        }
        let process = Process(); process.executableURL = URL(fileURLWithPath: executable)
        process.arguments = ["-v", "error", "-show_streams", "-of", "json", url.path]
        let pipe = Pipe(); process.standardOutput = pipe; process.standardError = Pipe()
        do {
            try process.run()
            let data = pipe.fileHandleForReading.readDataToEndOfFile()
            process.waitUntilExit()
            guard process.terminationStatus == 0,
                  let root = try JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let streams = root["streams"] as? [[String: Any]] else {
                return ([Check(title: "Could not read this file", passed: false)], false)
            }
            let video = streams.first { $0["codec_type"] as? String == "video" }
            let audio = streams.first { $0["codec_type"] as? String == "audio" }
            let sizeOK = (video?["width"] as? Int) == 128 && (video?["height"] as? Int) == 160
            let fps = video?["r_frame_rate"] as? String
            let fpsOK = fps == "20/1" || fps == "20/1.0"
            let darParts = (video?["display_aspect_ratio"] as? String ?? "").split(separator: ":").compactMap { Double($0) }
            let aspectOK = darParts.count == 2 && darParts[1] > 0 && darParts[0] / darParts[1] > 1
            let checks = [
                Check(title: "Video codec: MJPEG", passed: video?["codec_name"] as? String == "mjpeg"),
                Check(title: "Resolution: 128×160", passed: sizeOK),
                Check(title: "Display aspect matches working landscape profile", passed: aspectOK),
                Check(title: "Frame rate: 20 fps", passed: fpsOK),
                Check(title: "Audio: PCM 16-bit", passed: audio?["codec_name"] as? String == "pcm_s16le"),
                Check(title: "Audio channels: stereo", passed: (audio?["channels"] as? Int) == 2),
                Check(title: "Audio sample rate: 22050 Hz", passed: audio?["sample_rate"] as? String == "22050")
            ]
            return (checks, checks.allSatisfy(\.passed))
        } catch {
            return ([Check(title: "Could not run ffprobe: \(error.localizedDescription)", passed: false)], false)
        }
    }
}

struct Check: Identifiable {
    let id = UUID()
    let title: String
    let passed: Bool
}
