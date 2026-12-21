import Foundation

enum SearchFilter: String, CaseIterable, Identifiable, Sendable {
    case all = "All"
    case artist = "Artist"
    case videos = "Videos"
    case playlist = "Playlist"

    var id: String { rawValue }
}

struct YouTubeSearchResult: Identifiable, Equatable, Sendable {
    let id: String
    let title: String
    let channel: String
    let durationSeconds: Double?
    let thumbnailURL: URL?
    let webpageURL: URL
    let searchFallbackQuery: String?
    let directPreviewURL: URL?
    let isPlaylist: Bool

    init(
        id: String,
        title: String,
        channel: String,
        durationSeconds: Double?,
        thumbnailURL: URL?,
        webpageURL: URL,
        searchFallbackQuery: String? = nil,
        directPreviewURL: URL? = nil,
        isPlaylist: Bool = false
    ) {
        self.id = id
        self.title = title
        self.channel = channel
        self.durationSeconds = durationSeconds
        self.thumbnailURL = thumbnailURL
        self.webpageURL = webpageURL
        self.searchFallbackQuery = searchFallbackQuery
        self.directPreviewURL = directPreviewURL
        self.isPlaylist = isPlaylist
    }

    var sanitizedFileBaseName: String {
        Self.sanitizeFileName(title, fallback: id)
    }

    static func sanitizeFileName(_ raw: String, fallback: String = "video") -> String {
        let invalid = CharacterSet(charactersIn: "/:\\?%*|\"<>")
        let cleaned = raw
            .components(separatedBy: invalid)
            .joined(separator: "_")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        return cleaned.isEmpty ? fallback : String(cleaned.prefix(80))
    }
}

struct PlaylistFetchResult: Sendable {
    let title: String
    let items: [YouTubeSearchResult]
}

struct YtDlpRunner: Sendable {
    let executableURL: URL
    let prefixArguments: [String]

    func arguments(_ arguments: [String]) -> [String] {
        prefixArguments + arguments
    }
}

enum YouTubeDownloadState: Equatable, Sendable {
    case idle
    case queued
    case downloading(progress: Double)
    case converting(progress: Double)
    case completed(outputURL: URL, outputSizeBytes: Int64)
    case failed(message: String)
}

struct YouTubeDownloadJob: Identifiable, Equatable, Sendable {
    let id: String
    let result: YouTubeSearchResult
    let outputFileName: String
    let preset: ConversionPreset
    let audioBitrate: AudioBitrate
    let frameRate: VideoFrameRate
    var state: YouTubeDownloadState
}

enum YouTubeError: LocalizedError, Sendable {
    case ytDlpNotFound
    case searchFailed(String)
    case downloadFailed(String)
    case cancelled

    var errorDescription: String? {
        switch self {
        case .ytDlpNotFound:
            return "yt-dlp executable not found. Install it with `brew install yt-dlp`."
        case .searchFailed(let msg):
            return "Search failed: \(msg)"
        case .downloadFailed(let msg):
            return "Download failed: \(msg)"
        case .cancelled:
            return "Download cancelled."
        }
    }
}

struct YouTubeService: Sendable {
    static func findYtDlp() -> YtDlpRunner? {
        if let standard = FFmpegService.findExecutable(named: "yt-dlp") {
            return YtDlpRunner(executableURL: standard, prefixArguments: [])
        }
        let fm = FileManager.default
        let home = fm.homeDirectoryForCurrentUser.path
        let localBin = "\(home)/.local/bin/yt-dlp"
        if fm.isExecutableFile(atPath: localBin) {
            return YtDlpRunner(executableURL: URL(fileURLWithPath: localBin), prefixArguments: [])
        }
        let pyRoot = "\(home)/Library/Python"
        if let versions = try? fm.contentsOfDirectory(atPath: pyRoot) {
            for version in versions.sorted().reversed() {
                let candidate = "\(pyRoot)/\(version)/bin/yt-dlp"
                if fm.isExecutableFile(atPath: candidate) {
                    return YtDlpRunner(executableURL: URL(fileURLWithPath: candidate), prefixArguments: [])
                }
            }
        }
        if let python = FFmpegService.findExecutable(named: "python3"),
           canRunYtDlpModule(with: python) {
            return YtDlpRunner(executableURL: python, prefixArguments: ["-m", "yt_dlp"])
        }
        return nil
    }

    private static func canRunYtDlpModule(with python: URL) -> Bool {
        let process = Process()
        process.executableURL = python
        process.arguments = ["-m", "yt_dlp", "--version"]
        process.environment = enrichedEnvironment()
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        process.standardInput = FileHandle.nullDevice
        do {
            try process.run()
            process.waitUntilExit()
            return process.terminationStatus == 0
        } catch {
            return false
        }
    }

    static func enrichedEnvironment() -> [String: String] {
        var env = ProcessInfo.processInfo.environment
        let helpersPath = Bundle.main.bundleURL.appendingPathComponent("Contents/Helpers").path
        let resourcesBinPath = Bundle.main.resourceURL?.appendingPathComponent("bin").path
        var extraParts: [String] = [helpersPath]
        if let resourcesBinPath { extraParts.append(resourcesBinPath) }
        extraParts.append("/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin")
        let extraPaths = extraParts.joined(separator: ":")
        if let existing = env["PATH"], !existing.isEmpty {
            env["PATH"] = "\(extraPaths):\(existing)"
        } else {
            env["PATH"] = extraPaths
        }
        return env
    }

    static func jsRuntimeArgs() -> [String] {
        if let node = FFmpegService.findExecutable(named: "node") {
            return ["--js-runtimes", "node:\(node.path)"]
        }
        return []
    }

    static func isYouTubePlaylistURL(_ input: String) -> Bool {
        let lower = input.lowercased()
        return (lower.contains("youtube.com/") || lower.contains("youtu.be/")) && lower.contains("list=")
    }

    static func search(
        ytDlpRunner: YtDlpRunner,
        query: String,
        filter: SearchFilter = .all,
        start: Int = 1,
        end: Int = 100
    ) async throws -> [YouTubeSearchResult] {
        let trimmed = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return [] }

        if trimmed.hasPrefix("http://") || trimmed.hasPrefix("https://") {
            return try await runFlatDump(ytDlpRunner: ytDlpRunner, target: trimmed).items
        }

        let searchText = filter == .artist ? "\(trimmed) songs" : trimmed
        let encoded = searchText.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? searchText

        let searchURL: String
        switch filter {
        case .all, .artist:
            searchURL = "https://www.youtube.com/results?search_query=\(encoded)"
        case .videos:
            searchURL = "https://www.youtube.com/results?search_query=\(encoded)&sp=EgIQAQ%253D%253D"
        case .playlist:
            searchURL = "https://www.youtube.com/results?search_query=\(encoded)&sp=EgIQAw%253D%253D"
        }

        return try await runFlatDump(
            ytDlpRunner: ytDlpRunner,
            target: searchURL,
            playlistStart: start,
            playlistEnd: end
        ).items
    }

    static func fetchPlaylist(ytDlpRunner: YtDlpRunner, playlistURL: String) async throws -> PlaylistFetchResult {
        try await runFlatDump(ytDlpRunner: ytDlpRunner, target: playlistURL.trimmingCharacters(in: .whitespacesAndNewlines))
    }

    private static func runFlatDump(
        ytDlpRunner: YtDlpRunner,
        target: String,
        playlistStart: Int? = nil,
        playlistEnd: Int? = nil
    ) async throws -> PlaylistFetchResult {
        try await Task.detached(priority: .userInitiated) {
            let process = Process()
            process.executableURL = ytDlpRunner.executableURL
            process.environment = enrichedEnvironment()
            var args = ytDlpRunner.arguments([
                target,
                "--proxy", "",
                "--dump-json",
                "--flat-playlist",
                "--no-warnings",
                "--no-color",
                "--ignore-errors"
            ])
            if let playlistStart {
                args.append(contentsOf: ["--playlist-start", "\(playlistStart)"])
            }
            if let playlistEnd {
                args.append(contentsOf: ["--playlist-end", "\(playlistEnd)"])
            }
            args.append(contentsOf: jsRuntimeArgs())
            process.arguments = args

            let stdoutPipe = Pipe()
            let stderrPipe = Pipe()
            process.standardOutput = stdoutPipe
            process.standardError = stderrPipe
            process.standardInput = FileHandle.nullDevice

            try process.run()
            let outData = stdoutPipe.fileHandleForReading.readDataToEndOfFile()
            let errData = stderrPipe.fileHandleForReading.readDataToEndOfFile()
            process.waitUntilExit()

            let outputStr = String(data: outData, encoding: .utf8) ?? ""
            let errStr = String(data: errData, encoding: .utf8) ?? ""

            var results: [YouTubeSearchResult] = []
            var playlistTitle: String?

            for line in outputStr.components(separatedBy: .newlines) where !line.trimmingCharacters(in: .whitespaces).isEmpty {
                guard let lineData = line.data(using: .utf8),
                      let json = try? JSONSerialization.jsonObject(with: lineData) as? [String: Any],
                      let id = json["id"] as? String else {
                    continue
                }

                if playlistTitle == nil {
                    playlistTitle = (json["playlist_title"] as? String)
                        ?? (json["playlist"] as? String)
                }

                let title = (json["title"] as? String) ?? "Untitled Video"
                if title == "[Deleted video]" || title == "[Private video]" {
                    continue
                }
                let channel = (json["channel"] as? String)
                    ?? (json["uploader"] as? String)
                    ?? (json["playlist_uploader"] as? String)
                    ?? "YouTube"
                let duration = json["duration"] as? Double

                var thumbURL: URL?
                if let thumbs = json["thumbnails"] as? [[String: Any]],
                   let best = thumbs.last,
                   let urlStr = best["url"] as? String {
                    thumbURL = URL(string: urlStr)
                } else if let thumbStr = json["thumbnail"] as? String {
                    thumbURL = URL(string: thumbStr)
                }
                if thumbURL == nil {
                    thumbURL = URL(string: "https://i.ytimg.com/vi/\(id)/hqdefault.jpg")
                }

                let webpageStr = (json["webpage_url"] as? String)
                    ?? (json["url"] as? String)
                    ?? "https://www.youtube.com/watch?v=\(id)"
                let webpageURL = URL(string: webpageStr) ?? URL(string: "https://www.youtube.com/watch?v=\(id)")!
                let isPlaylistItem = webpageStr.contains("playlist?list=") || (json["ie_key"] as? String) == "YoutubeTab"

                results.append(
                    YouTubeSearchResult(
                        id: id,
                        title: title,
                        channel: channel,
                        durationSeconds: duration,
                        thumbnailURL: thumbURL,
                        webpageURL: webpageURL,
                        isPlaylist: isPlaylistItem
                    )
                )
            }

            if results.isEmpty && process.terminationStatus != 0 {
                let msg = errStr.trimmingCharacters(in: .whitespacesAndNewlines)
                throw YouTubeError.searchFailed(msg.isEmpty ? "No results" : msg)
            }
            return PlaylistFetchResult(
                title: playlistTitle ?? "YouTube Playlist",
                items: results
            )
        }.value
    }

    static func resolvePlayableURL(ytDlpRunner: YtDlpRunner, result: YouTubeSearchResult) async throws -> URL {
        if let query = result.searchFallbackQuery {
            let found = try await search(ytDlpRunner: ytDlpRunner, query: query, start: 1, end: 1)
            if let first = found.first {
                return first.webpageURL
            }
        }
        return result.webpageURL
    }

    static func downloadTempVideo(
        ytDlpRunner: YtDlpRunner,
        ffmpegURL: URL,
        videoURL: URL,
        tempDirectory: URL,
        fileID: String,
        onProgress: @escaping @Sendable (Double) -> Void
    ) async throws -> URL {
        try FileManager.default.createDirectory(at: tempDirectory, withIntermediateDirectories: true)
        let outputTemplate = tempDirectory.appendingPathComponent("\(fileID).%(ext)s").path
        let box = ProcessBox()

        return try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { continuation in
                DispatchQueue.global(qos: .userInitiated).async {
                    if box.cancelled {
                        continuation.resume(throwing: YouTubeError.cancelled)
                        return
                    }

                    let process = Process()
                    process.executableURL = ytDlpRunner.executableURL
                    process.environment = enrichedEnvironment()
                    var args = [
                        "--proxy", "",
                        "--no-warnings",
                        "--no-color",
                        "-f", "bv*[vcodec^=avc1][ext=mp4]+ba[ext=m4a]/bv*[ext=avc1]+ba/bv*[ext=mp4]+ba/bv*+ba/b",
                        "--merge-output-format", "mp4",
                        "--ffmpeg-location", ffmpegURL.deletingLastPathComponent().path,
                        "--newline",
                        "--no-playlist",
                        "-o", outputTemplate,
                        videoURL.absoluteString
                    ]
                    args = ytDlpRunner.arguments(args)
                    args.append(contentsOf: jsRuntimeArgs())
                    process.arguments = args

                    let stdoutPipe = Pipe()
                    let stderrPipe = Pipe()
                    process.standardOutput = stdoutPipe
                    process.standardError = stderrPipe
                    process.standardInput = FileHandle.nullDevice

                    let stdoutBuffer = LockedBuffer()
                    let stderrBuffer = LockedBuffer()

                    stdoutPipe.fileHandleForReading.readabilityHandler = { handle in
                        let data = handle.availableData
                        if data.isEmpty {
                            handle.readabilityHandler = nil
                            return
                        }
                        let lines = stdoutBuffer.append(data)
                        for line in lines {
                            if let pct = parseDownloadPercent(from: line) {
                                onProgress(pct)
                            }
                        }
                    }

                    stderrPipe.fileHandleForReading.readabilityHandler = { handle in
                        let data = handle.availableData
                        if data.isEmpty {
                            handle.readabilityHandler = nil
                            return
                        }
                        _ = stderrBuffer.append(data)
                    }

                    process.terminationHandler = { proc in
                        stdoutPipe.fileHandleForReading.readabilityHandler = nil
                        stderrPipe.fileHandleForReading.readabilityHandler = nil

                        if box.cancelled {
                            continuation.resume(throwing: YouTubeError.cancelled)
                            return
                        }

                        if proc.terminationStatus == 0 {
                            let contents = (try? FileManager.default.contentsOfDirectory(
                                at: tempDirectory,
                                includingPropertiesForKeys: nil
                            )) ?? []
                            if let downloaded = contents.first(where: { $0.lastPathComponent.hasPrefix("\(fileID).") }) {
                                continuation.resume(returning: downloaded)
                            } else {
                                continuation.resume(throwing: YouTubeError.downloadFailed("Downloaded file not found."))
                            }
                        } else {
                            let rawErr = stderrBuffer.fullText()
                            let errorLines = rawErr
                                .components(separatedBy: .newlines)
                                .filter { $0.contains("ERROR:") }
                                .joined(separator: "\n")
                            let cleanMsg = errorLines.isEmpty ? rawErr.trimmingCharacters(in: .whitespacesAndNewlines) : errorLines
                            continuation.resume(throwing: YouTubeError.downloadFailed(cleanMsg.isEmpty ? "Exit code \(proc.terminationStatus)" : cleanMsg))
                        }
                    }

                    guard box.set(process) else {
                        continuation.resume(throwing: YouTubeError.cancelled)
                        return
                    }

                    do {
                        try process.run()
                    } catch {
                        continuation.resume(throwing: error)
                    }
                }
            }
        } onCancel: {
            box.cancel()
        }
    }

    private static func parseDownloadPercent(from line: String) -> Double? {
        guard line.contains("[download]"), let pctRange = line.range(of: "%") else {
            return nil
        }
        let prefix = line[..<pctRange.lowerBound]
        let token = prefix.split(separator: " ").last.map(String.init) ?? ""
        if let val = Double(token) {
            return min(max(val / 100.0, 0.0), 1.0)
        }
        return nil
    }

    static func resolveStreamURL(ytDlpRunner: YtDlpRunner, ffmpegURL: URL?, videoURL: URL, videoID: String) async throws -> URL {
        // 1. Try direct single-file stream URL first (instant playback)
        let directURL: URL? = try? await Task.detached(priority: .userInitiated) {
            let process = Process()
            process.executableURL = ytDlpRunner.executableURL
            process.environment = enrichedEnvironment()
            var args = ytDlpRunner.arguments([
                "--proxy", "",
                "--no-warnings",
                "--no-color",
                "-f", "b[ext=mp4]/18/22/b",
                "--no-playlist",
                "-g",
                videoURL.absoluteString
            ])
            args.append(contentsOf: jsRuntimeArgs())
            process.arguments = args

            let stdoutPipe = Pipe()
            process.standardOutput = stdoutPipe
            process.standardError = FileHandle.nullDevice
            process.standardInput = FileHandle.nullDevice

            try process.run()
            let outData = stdoutPipe.fileHandleForReading.readDataToEndOfFile()
            process.waitUntilExit()

            let outStr = (String(data: outData, encoding: .utf8) ?? "")
                .components(separatedBy: .newlines)
                .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
                .first { !$0.isEmpty }

            if process.terminationStatus == 0, let urlStr = outStr, let streamURL = URL(string: urlStr) {
                return streamURL
            }
            return nil
        }.value

        if let directURL {
            return directURL
        }

        // 2. Fallback: download and mux a playable MP4 preview locally when YouTube only provides split streams
        guard let ffmpegURL else {
            throw YouTubeError.downloadFailed("Preview requires FFmpeg when no single stream is available.")
        }
        let previewDir = FileManager.default.temporaryDirectory
            .appendingPathComponent("YP3Previews", isDirectory: true)
        let cachedMP4 = previewDir.appendingPathComponent("\(videoID).mp4")
        if FileManager.default.fileExists(atPath: cachedMP4.path) {
            return cachedMP4
        }
        return try await downloadTempVideo(
            ytDlpRunner: ytDlpRunner,
            ffmpegURL: ffmpegURL,
            videoURL: videoURL,
            tempDirectory: previewDir,
            fileID: videoID,
            onProgress: { _ in }
        )
    }
}
