import AppKit
import SwiftUI

private struct MusicRename: Identifiable, Sendable {
    let id: URL
    let url: URL
    let proposedName: String
    let note: String
}

struct MusicLibraryCleanupView: View {
    @Environment(\.dismiss) private var dismiss
    @State private var root: URL?
    @State private var rows: [MusicRename] = []
    @State private var scanning = false
    @State private var applying = false
    @State private var status = "Choose the music volume or SD card to scan every folder."
    @State private var scopedRoot: URL?

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Music Library Cleanup").font(.title2.bold())
                    Text("Preview names as Song — Singer; remove downloader marks from filenames.")
                        .foregroundStyle(.secondary)
                }
                Spacer()
                Button("Choose Volume…", action: chooseVolume)
                    .buttonStyle(.borderedProminent)
                    .disabled(scanning || applying)
            }
            if let root { Label(root.path, systemImage: "externaldrive").font(.caption).foregroundStyle(.secondary).lineLimit(1) }
            HStack(spacing: 10) {
                if scanning || applying { ProgressView().controlSize(.small) }
                Text(status).font(.callout.weight(.medium))
            }
            Table(rows) {
                TableColumn("Current filename") { Text($0.url.lastPathComponent).lineLimit(1) }
                    .width(min: 220, ideal: 320)
                TableColumn("Proposed filename") { Text($0.proposedName).lineLimit(1) }
                    .width(min: 220, ideal: 320)
            }
            .overlay { if rows.isEmpty { ContentUnavailableView("No scan results", systemImage: "music.note.list") } }
            HStack {
                Text("Scans MP3, M4A, AAC, WAV and FLAC. Audio contents and tags are preserved.")
                    .font(.caption).foregroundStyle(.secondary)
                Spacer()
                Button("Close") { dismiss() }
                    .disabled(scanning || applying)
                Button("Rename Previewed Files") { applyRenames() }
                    .buttonStyle(.borderedProminent)
                    .disabled(rows.isEmpty || applying || scanning)
            }
        }
        .padding(20).frame(minWidth: 850, minHeight: 520)
        .onDisappear(perform: stopAccessingRoot)
    }

    private func chooseVolume() {
        let panel = NSOpenPanel()
        panel.title = "Choose music volume or SD card"
        panel.message = "Select the mounted volume, such as “mp3 disk”. All folders will be scanned."
        panel.canChooseDirectories = true; panel.canChooseFiles = false; panel.allowsMultipleSelection = false
        guard panel.runModal() == .OK, let url = panel.url else { return }
        stopAccessingRoot()
        if url.startAccessingSecurityScopedResource() { scopedRoot = url }
        root = url; rows = []; scanning = true; status = "Scanning audio files and reading song tags…"
        Task {
            let results = await Task.detached(priority: .userInitiated) { MusicLibraryScanner.scan(url) }.value
            await MainActor.run {
                rows = results
                scanning = false
                status = results.isEmpty
                    ? "No supported audio files found. Scan MP3, M4A, AAC, WAV and FLAC files."
                    : "Found \(results.count) audio files. Review the names, then apply the rename."
            }
        }
    }

    private func applyRenames() {
        applying = true
        var renamed = 0, skipped = 0
        for row in rows where row.url.lastPathComponent != row.proposedName {
            let destination = row.url.deletingLastPathComponent().appendingPathComponent(row.proposedName)
            guard !FileManager.default.fileExists(atPath: destination.path) else { skipped += 1; continue }
            do { try FileManager.default.moveItem(at: row.url, to: destination); renamed += 1 } catch { skipped += 1 }
        }
        rows = []; applying = false
        status = "Renamed \(renamed) files. \(skipped) skipped (name conflict or file error)."
    }

    private func stopAccessingRoot() {
        scopedRoot?.stopAccessingSecurityScopedResource()
        scopedRoot = nil
    }
}

private enum MusicLibraryScanner {
    static func scan(_ root: URL) -> [MusicRename] {
        let ffprobe = FFmpegService.findExecutable(named: "ffprobe")?.path
        let extensions: Set<String> = ["mp3", "m4a", "aac", "wav", "flac"]
        let keys: [URLResourceKey] = [.isRegularFileKey, .isHiddenKey]
        guard let enumerator = FileManager.default.enumerator(
            at: root,
            includingPropertiesForKeys: keys,
            options: [.skipsHiddenFiles, .skipsPackageDescendants]
        ) else { return [] }
        var files: [URL] = []
        while let url = enumerator.nextObject() as? URL {
            if extensions.contains(url.pathExtension.lowercased()) { files.append(url) }
        }
        return files.compactMap { url in
            let tags = ffprobe.flatMap { readTags(url, ffprobe: $0) } ?? [:]
            let title = clean(tags["title"] ?? fallbackTitle(url.deletingPathExtension().lastPathComponent))
            let artist = clean(tags["artist"] ?? "")
            let base = artist.isEmpty ? title : "\(title) - \(artist)"
            guard !base.isEmpty else { return nil }
            return MusicRename(id: url, url: url, proposedName: "\(base).\(url.pathExtension)", note: "")
        }.sorted { $0.url.path.localizedStandardCompare($1.url.path) == .orderedAscending }
    }

    private static func readTags(_ url: URL, ffprobe: String) -> [String: String]? {
        let process = Process(); process.executableURL = URL(fileURLWithPath: ffprobe)
        process.arguments = ["-v", "error", "-show_entries", "format_tags=title,artist", "-of", "json", url.path]
        let pipe = Pipe(); process.standardOutput = pipe; process.standardError = FileHandle.nullDevice
        do {
            try process.run(); let data = pipe.fileHandleForReading.readDataToEndOfFile(); process.waitUntilExit()
            guard process.terminationStatus == 0,
                  let json = try JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let format = json["format"] as? [String: Any],
                  let tags = format["tags"] as? [String: String] else { return nil }
            return Dictionary(uniqueKeysWithValues: tags.map { ($0.key.lowercased(), $0.value) })
        } catch { return nil }
    }

    private static func fallbackTitle(_ raw: String) -> String {
        let stripped = clean(raw)
        if let range = stripped.range(of: " - ") {
            return String(stripped[range.upperBound...]) + " - " + String(stripped[..<range.lowerBound])
        }
        return stripped
    }

    private static func clean(_ raw: String) -> String {
        var value = raw
        for pattern in ["(?i)[ _.-]*(spotidost|spotdown(?:\\.org)?|spotifydown(?:loader)?|spotify[ _-]?downloader|y2mate|yt1s)(?:[ _.-]*\\w*)?", "(?i)^\\d{1,4}[ _.-]+"] {
            value = value.replacingOccurrences(of: pattern, with: "", options: .regularExpression)
        }
        value = value.replacingOccurrences(of: "_", with: " ")
        value = value.replacingOccurrences(of: "/", with: "／")
        value = value.replacingOccurrences(of: "\\", with: "＼")
        value = value.replacingOccurrences(of: ":", with: " - ")
        value = value.replacingOccurrences(of: #"[\p{Cc}]"#, with: "", options: .regularExpression)
        value = value.replacingOccurrences(of: #"\s+"#, with: " ", options: .regularExpression)
        return value.trimmingCharacters(in: .whitespacesAndNewlines.union(CharacterSet(charactersIn: "-_. ")))
    }
}
