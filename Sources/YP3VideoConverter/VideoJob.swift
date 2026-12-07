import Foundation
import UniformTypeIdentifiers

enum JobStatus: Equatable, Sendable {
    case pending
    case converting(progress: Double)
    case completed(outputURL: URL, outputSizeBytes: Int64)
    case failed(message: String)
    case cancelled

    var isFinished: Bool {
        switch self {
        case .completed, .failed, .cancelled:
            return true
        case .pending, .converting:
            return false
        }
    }

    var isConverting: Bool {
        if case .converting = self { return true }
        return false
    }
}

struct VideoJob: Identifiable, Equatable, Sendable {
    let id: UUID
    let inputURL: URL
    let inputSizeBytes: Int64
    var durationSeconds: Double?
    var status: JobStatus
    var logOutput: String

    init(
        id: UUID = UUID(),
        inputURL: URL,
        inputSizeBytes: Int64,
        durationSeconds: Double? = nil,
        status: JobStatus = .pending,
        logOutput: String = ""
    ) {
        self.id = id
        self.inputURL = inputURL
        self.inputSizeBytes = inputSizeBytes
        self.durationSeconds = durationSeconds
        self.status = status
        self.logOutput = logOutput
    }

    var fileName: String {
        inputURL.lastPathComponent
    }

    var baseName: String {
        inputURL.deletingPathExtension().lastPathComponent
    }

    var outputFileName: String {
        "\(baseName)_yp3.avi"
    }
}

enum VideoFormatSupport {
    static let supportedExtensions: Set<String> = [
        "mp4", "m4v", "mov", "mkv", "avi", "webm", "flv", "wmv",
        "ts", "mts", "m2ts", "3gp", "3g2", "ogv", "mpg", "mpeg",
        "vob", "divx", "asf", "rm", "rmvb", "f4v", "mpeg4", "dv", "wtv"
    ]

    static let allowedContentTypes: [UTType] = {
        var types: [UTType] = [
            .movie,
            .video,
            .mpeg4Movie,
            .quickTimeMovie,
            .avi,
            .mpeg,
            .mpeg2TransportStream
        ]
        for ext in supportedExtensions {
            if let ut = UTType(filenameExtension: ext), !types.contains(ut) {
                types.append(ut)
            }
        }
        return types
    }()

    static func isSupportedVideoURL(_ url: URL) -> Bool {
        let ext = url.pathExtension.lowercased()
        if supportedExtensions.contains(ext) {
            return true
        }
        if let type = try? url.resourceValues(forKeys: [.contentTypeKey]).contentType {
            return type.conforms(to: .movie) || type.conforms(to: .video)
        }
        return false
    }

    static func formatBytes(_ bytes: Int64) -> String {
        ByteCountFormatter.string(fromByteCount: bytes, countStyle: .file)
    }

    static func formatDuration(_ seconds: Double?) -> String {
        guard let seconds, seconds.isFinite, seconds >= 0 else { return "--:--" }
        let total = Int(seconds.rounded())
        let h = total / 3600
        let m = (total % 3600) / 60
        let s = total % 60
        if h > 0 {
            return String(format: "%d:%02d:%02d", h, m, s)
        }
        return String(format: "%02d:%02d", m, s)
    }
}
