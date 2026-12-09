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
    var outputBaseName: String
    var preset: ConversionPreset
    var audioBitrate: AudioBitrate
    var quality: VideoQuality
    var yp3Detail: YP3DetailMode
    var rotation: VideoRotation
    var frameRate: VideoFrameRate
    var trimMode: VideoTrimMode
    var trimStartMinute: Int
    var trimStartSecond: Int
    var trimEndMinute: Int
    var trimEndSecond: Int

    init(
        id: UUID = UUID(),
        inputURL: URL,
        inputSizeBytes: Int64,
        durationSeconds: Double? = nil,
        status: JobStatus = .pending,
        logOutput: String = "",
        outputBaseName: String? = nil,
        preset: ConversionPreset = .yp3,
        audioBitrate: AudioBitrate = .k192,
        quality: VideoQuality = .high,
        yp3Detail: YP3DetailMode = .standard,
        rotation: VideoRotation = .none,
        frameRate: VideoFrameRate = .original,
        trimMode: VideoTrimMode = .fullVideo,
        trimStartMinute: Int = 0,
        trimStartSecond: Int = 0,
        trimEndMinute: Int = 0,
        trimEndSecond: Int = 30
    ) {
        self.id = id
        self.inputURL = inputURL
        self.inputSizeBytes = inputSizeBytes
        self.durationSeconds = durationSeconds
        self.status = status
        self.logOutput = logOutput
        self.outputBaseName = outputBaseName ?? inputURL.deletingPathExtension().lastPathComponent
        self.preset = preset
        self.audioBitrate = audioBitrate
        self.quality = quality
        self.yp3Detail = yp3Detail
        self.rotation = rotation
        self.frameRate = frameRate
        self.trimMode = trimMode
        self.trimStartMinute = trimStartMinute
        self.trimStartSecond = trimStartSecond
        self.trimEndMinute = trimEndMinute
        self.trimEndSecond = trimEndSecond
    }

    var fileName: String {
        inputURL.lastPathComponent
    }

    var baseName: String {
        inputURL.deletingPathExtension().lastPathComponent
    }

    var outputFileName: String {
        let cleanedName = outputBaseName
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .replacingOccurrences(of: "[/\\\\:*?\"<>|]", with: "_", options: .regularExpression)
        let safeName = cleanedName.isEmpty ? baseName : cleanedName
        let clipSuffix = trimMode == .fullVideo ? "" : "_clip"
        return preset.outputFileName(forBaseName: safeName + clipSuffix)
    }

    var trimBounds: (start: Double?, end: Double?)? {
        let start = Double(trimStartMinute * 60 + trimStartSecond)
        let end = Double(trimEndMinute * 60 + trimEndSecond)
        let validStart = trimStartMinute >= 0 && (0..<60).contains(trimStartSecond)
        let validEnd = trimEndMinute >= 0 && (0..<60).contains(trimEndSecond)
        switch trimMode {
        case .fullVideo:
            return (nil, nil)
        case .betweenTimes:
            guard validStart, validEnd, end > start else { return nil }
            return (start, end)
        case .fromTimeToEnd:
            guard validStart else { return nil }
            return (start, nil)
        case .startToTime:
            guard validEnd, end > 0 else { return nil }
            return (0, end)
        }
    }

    var trimSummary: String {
        let start = Double(trimStartMinute * 60 + trimStartSecond)
        let end = Double(trimEndMinute * 60 + trimEndSecond)
        switch trimMode {
        case .fullVideo: return "Full video"
        case .betweenTimes: return "\(VideoFormatSupport.formatDuration(start)) → \(VideoFormatSupport.formatDuration(end))"
        case .fromTimeToEnd: return "\(VideoFormatSupport.formatDuration(start)) → End"
        case .startToTime: return "Start → \(VideoFormatSupport.formatDuration(end))"
        }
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
