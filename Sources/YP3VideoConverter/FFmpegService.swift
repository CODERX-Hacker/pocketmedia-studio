import Foundation

enum FFmpegError: LocalizedError, Sendable {
    case ffmpegNotFound
    case conversionFailed(exitCode: Int32, details: String)
    case cancelled

    var errorDescription: String? {
        switch self {
        case .ffmpegNotFound:
            return "FFmpeg executable not found. Install FFmpeg (e.g. `brew install ffmpeg`) or set its path."
        case .conversionFailed(let exitCode, let details):
            let trimmed = details.trimmingCharacters(in: .whitespacesAndNewlines)
            if trimmed.isEmpty {
                return "FFmpeg exited with code \(exitCode)."
            }
            let lastLines = trimmed.components(separatedBy: .newlines).suffix(4).joined(separator: "\n")
            return "FFmpeg error (\(exitCode)): \(lastLines)"
        case .cancelled:
            return "Conversion cancelled."
        }
    }
}

final class LockedBuffer: @unchecked Sendable {
    private let lock = NSLock()
    private var data = Data()
    private var textBuffer = ""

    func append(_ chunk: Data) -> [String] {
        lock.lock()
        defer { lock.unlock() }
        data.append(chunk)
        guard let decoded = String(data: chunk, encoding: .utf8) else {
            return []
        }
        textBuffer.append(decoded)
        var lines: [String] = []
        while let range = textBuffer.range(of: "\n") {
            let line = String(textBuffer[..<range.lowerBound]).trimmingCharacters(in: .whitespacesAndNewlines)
            textBuffer.removeSubrange(..<range.upperBound)
            if !line.isEmpty {
                lines.append(line)
            }
        }
        return lines
    }

    func fullText() -> String {
        lock.lock()
        defer { lock.unlock() }
        return String(data: data, encoding: .utf8) ?? ""
    }
}

final class ProcessBox: @unchecked Sendable {
    private let lock = NSLock()
    private var process: Process?
    private var isCancelled = false

    func set(_ process: Process) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        if isCancelled {
            return false
        }
        self.process = process
        return true
    }

    func cancel() {
        lock.lock()
        isCancelled = true
        let proc = process
        lock.unlock()
        if let proc, proc.isRunning {
            proc.terminate()
        }
    }

    var cancelled: Bool {
        lock.lock()
        defer { lock.unlock() }
        return isCancelled
    }
}

struct FFmpegService: Sendable {
    static func findExecutable(named name: String) -> URL? {
        let fm = FileManager.default
        // 1. Prefer binaries bundled inside the app bundle (zero external setup required)
        let bundleCandidates: [URL?] = [
            Bundle.main.bundleURL.appendingPathComponent("Contents/Helpers/\(name)"),
            Bundle.main.resourceURL?.appendingPathComponent("bin/\(name)"),
            Bundle.main.resourceURL?.appendingPathComponent(name),
            Bundle.main.url(forAuxiliaryExecutable: name)
        ]
        for case let candidate? in bundleCandidates where fm.isExecutableFile(atPath: candidate.path) {
            return candidate
        }

        // 2. Fallback to standard system/Homebrew locations
        let candidatePaths = [
            "/opt/homebrew/bin/\(name)",
            "/usr/local/bin/\(name)",
            "/opt/local/bin/\(name)",
            "/usr/bin/\(name)"
        ]
        for path in candidatePaths where fm.isExecutableFile(atPath: path) {
            return URL(fileURLWithPath: path)
        }
        if let pathEnv = ProcessInfo.processInfo.environment["PATH"] {
            for dir in pathEnv.split(separator: ":") {
                let candidate = "\(dir)/\(name)"
                if fm.isExecutableFile(atPath: candidate) {
                    return URL(fileURLWithPath: candidate)
                }
            }
        }
        return nil
    }

    static var isUsingBundledTools: Bool {
        guard let ffmpeg = findExecutable(named: "ffmpeg") else { return false }
        return ffmpeg.path.hasPrefix(Bundle.main.bundleURL.path)
    }

    static func commandArguments(
        inputURL: URL,
        outputURL: URL,
        preset: ConversionPreset = .yp3,
        audioBitrate: AudioBitrate = .k192,
        quality: VideoQuality = .high,
        yp3Detail: YP3DetailMode = .standard,
        rotation: VideoRotation = .none,
        frameRate: VideoFrameRate = .original,
        trimStartSeconds: Double? = nil,
        trimEndSeconds: Double? = nil,
        overwrite: Bool
    ) -> [String] {
        var args: [String] = [overwrite ? "-y" : "-n"]
        args += ["-i", inputURL.path]
        if let trimStartSeconds, trimStartSeconds > 0 {
            // Place -ss after input so FFmpeg decodes up to the exact requested cut.
            args += ["-ss", String(format: "%.3f", trimStartSeconds)]
        }
        if let trimEndSeconds {
            let duration = max(0, trimEndSeconds - (trimStartSeconds ?? 0))
            args += ["-t", String(format: "%.3f", duration)]
        }

        switch preset {
        case .yp3:
            let filter = yp3Detail == .enhanced
                ? "transpose=1,scale=128:160:flags=lanczos+accurate_rnd+full_chroma_int,unsharp=5:5:0.5:3:3:0.25"
                : "transpose=1"
            args.append(contentsOf: [
                "-vf", filter,
                "-sws_flags", "lanczos+accurate_rnd+full_chroma_int",
                "-vcodec", "mjpeg",
                "-q:v", "1",
                "-qmin", "1",
                "-qmax", "1",
                "-r", "20",
                "-acodec", "pcm_s16le",
                "-ac", "2",
                "-ar", "22050"
            ])
            if yp3Detail == .standard {
                args += ["-s", "128x160"]
            }
        case .p360, .p480, .p720, .p1080, .p2160, .originalMP4:
            var filters: [String] = []
            if let rot = rotation.vfFilter {
                filters.append(rot)
            }
            let targetHeight: Int? = switch preset {
            case .p360: 360
            case .p480: 480
            case .p720: 720
            case .p1080: 1080
            case .p2160: 2160
            default: nil
            }
            if let h = targetHeight {
                filters.append("scale=-2:\(h)")
            }
            if !filters.isEmpty {
                args.append(contentsOf: ["-vf", filters.joined(separator: ",")])
            }
            if let fps = frameRate.ffmpegValue {
                args.append(contentsOf: ["-r", fps])
            }
            args.append(contentsOf: [
                "-sws_flags", "lanczos+accurate_rnd+full_chroma_int",
                "-c:v", "libx264",
                "-preset", "medium",
                "-crf", quality.crfValue,
                "-pix_fmt", "yuv420p",
                "-c:a", "aac",
                "-b:a", audioBitrate.rawValue,
                "-movflags", "+faststart"
            ])
        case .mp3:
            args.append(contentsOf: [
                "-vn",
                "-c:a", "libmp3lame",
                "-b:a", audioBitrate.rawValue
            ])
        case .m4a:
            args.append(contentsOf: [
                "-vn",
                "-c:a", "aac",
                "-b:a", audioBitrate.rawValue
            ])
        case .wav:
            args.append(contentsOf: [
                "-vn",
                "-c:a", "pcm_s16le",
                "-ar", "44100"
            ])
        }

        args.append(outputURL.path)
        return args
    }

    static func displayCommandString(inputName: String = "h2.mp4", outputName: String = "h2_yp3.avi") -> String {
        "ffmpeg -i \(inputName) -vf \"transpose=1\" -vcodec mjpeg -q:v 1 -s 128x160 -r 20 -acodec pcm_s16le -ar 22050 \(outputName)"
    }

    static func probeDuration(ffprobeURL: URL?, inputURL: URL) async -> Double? {
        guard let ffprobeURL else { return nil }
        return await Task.detached(priority: .utility) {
            let process = Process()
            process.executableURL = ffprobeURL
            process.arguments = [
                "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                inputURL.path
            ]
            let pipe = Pipe()
            process.standardOutput = pipe
            process.standardError = FileHandle.nullDevice
            do {
                try process.run()
                process.waitUntilExit()
                guard process.terminationStatus == 0 else { return nil }
                let data = pipe.fileHandleForReading.readDataToEndOfFile()
                guard let str = String(data: data, encoding: .utf8)?
                    .trimmingCharacters(in: .whitespacesAndNewlines),
                    let value = Double(str),
                    value.isFinite,
                    value > 0
                else {
                    return nil
                }
                return value
            } catch {
                return nil
            }
        }.value
    }

    static func convert(
        ffmpegURL: URL,
        inputURL: URL,
        outputURL: URL,
        preset: ConversionPreset = .yp3,
        audioBitrate: AudioBitrate = .k192,
        quality: VideoQuality = .high,
        yp3Detail: YP3DetailMode = .standard,
        rotation: VideoRotation = .none,
        frameRate: VideoFrameRate = .original,
        trimStartSeconds: Double? = nil,
        trimEndSeconds: Double? = nil,
        durationSeconds: Double?,
        overwrite: Bool,
        onProgress: @escaping @Sendable (Double) -> Void,
        onLogUpdate: @escaping @Sendable (String) -> Void
    ) async throws -> Int64 {
        let box = ProcessBox()

        return try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { continuation in
                DispatchQueue.global(qos: .userInitiated).async {
                    if box.cancelled {
                        continuation.resume(throwing: FFmpegError.cancelled)
                        return
                    }

                    let parentDir = outputURL.deletingLastPathComponent()
                    try? FileManager.default.createDirectory(at: parentDir, withIntermediateDirectories: true)

                    let process = Process()
                    process.executableURL = ffmpegURL
                    var args = commandArguments(
                        inputURL: inputURL,
                        outputURL: outputURL,
                        preset: preset,
                        audioBitrate: audioBitrate,
                        quality: quality,
                        yp3Detail: yp3Detail,
                        rotation: rotation,
                        frameRate: frameRate,
                        trimStartSeconds: trimStartSeconds,
                        trimEndSeconds: trimEndSeconds,
                        overwrite: overwrite
                    )
                    // Insert progress flags right before output path
                    let outPath = args.removeLast()
                    args.append(contentsOf: ["-progress", "pipe:1", "-nostats", outPath])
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
                            let clipDuration: Double? = {
                                guard let durationSeconds else {
                                    guard let trimEndSeconds else { return nil }
                                    return max(0, trimEndSeconds - (trimStartSeconds ?? 0))
                                }
                                let start = trimStartSeconds ?? 0
                                let end = min(trimEndSeconds ?? durationSeconds, durationSeconds)
                                return max(0, end - start)
                            }()
                            if let clipDuration, clipDuration > 0,
                               let seconds = parseProgressSeconds(from: line) {
                                let ratio = min(max(seconds / clipDuration, 0.0), 0.99)
                                onProgress(ratio)
                            } else if line == "progress=end" {
                                onProgress(1.0)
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

                        let remainingOut = stdoutPipe.fileHandleForReading.readDataToEndOfFile()
                        if !remainingOut.isEmpty {
                            _ = stdoutBuffer.append(remainingOut)
                        }
                        let remainingErr = stderrPipe.fileHandleForReading.readDataToEndOfFile()
                        if !remainingErr.isEmpty {
                            _ = stderrBuffer.append(remainingErr)
                        }

                        let logText = stderrBuffer.fullText()
                        onLogUpdate(logText)

                        if box.cancelled {
                            try? FileManager.default.removeItem(at: outputURL)
                            continuation.resume(throwing: FFmpegError.cancelled)
                            return
                        }

                        if proc.terminationStatus == 0 {
                            let attrs = try? FileManager.default.attributesOfItem(atPath: outputURL.path)
                            let fileSize = (attrs?[.size] as? NSNumber)?.int64Value ?? 0
                            continuation.resume(returning: fileSize)
                        } else {
                            continuation.resume(
                                throwing: FFmpegError.conversionFailed(
                                    exitCode: proc.terminationStatus,
                                    details: logText
                                )
                            )
                        }
                    }

                    guard box.set(process) else {
                        continuation.resume(throwing: FFmpegError.cancelled)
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

    private static func parseProgressSeconds(from line: String) -> Double? {
        if line.hasPrefix("out_time_us=") {
            let raw = line.dropFirst("out_time_us=".count)
            if let us = Double(raw), us >= 0 {
                return us / 1_000_000.0
            }
        }
        if line.hasPrefix("out_time=") {
            let raw = String(line.dropFirst("out_time=".count))
            let parts = raw.split(separator: ":")
            if parts.count == 3,
               let h = Double(parts[0]),
               let m = Double(parts[1]),
               let s = Double(parts[2]) {
                return h * 3600 + m * 60 + s
            }
        }
        return nil
    }
}
