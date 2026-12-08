import Foundation

enum ConversionPreset: String, CaseIterable, Identifiable, Sendable {
    case yp3 = "YP3 (128×160 AVI)"
    case p360 = "360p (MP4)"
    case p480 = "480p (MP4)"
    case p720 = "720p HD (MP4)"
    case p1080 = "1080p Full HD (MP4)"
    case p2160 = "4K UHD (2160p MP4)"
    case originalMP4 = "Original (MP4)"
    case mp3 = "Audio Only (MP3)"
    case m4a = "Audio Only (M4A/AAC)"
    case wav = "Audio Only (WAV)"

    var id: String { rawValue }

    var isAudioOnly: Bool {
        switch self {
        case .mp3, .m4a, .wav:
            return true
        default:
            return false
        }
    }

    var supportsAudioBitrate: Bool {
        switch self {
        case .yp3, .wav:
            return false
        default:
            return true
        }
    }

    var fileExtension: String {
        switch self {
        case .yp3: return "avi"
        case .p360, .p480, .p720, .p1080, .p2160, .originalMP4: return "mp4"
        case .mp3: return "mp3"
        case .m4a: return "m4a"
        case .wav: return "wav"
        }
    }

    var fileSuffix: String {
        switch self {
        case .yp3: return "_yp3"
        case .p360: return "_360p"
        case .p480: return "_480p"
        case .p720: return "_720p"
        case .p1080: return "_1080p"
        case .p2160: return "_4K"
        case .originalMP4: return "_converted"
        case .mp3, .m4a, .wav: return ""
        }
    }

    func outputFileName(forBaseName baseName: String) -> String {
        "\(baseName)\(fileSuffix).\(fileExtension)"
    }
}

enum AudioBitrate: String, CaseIterable, Identifiable, Sendable {
    case k96 = "96k"
    case k128 = "128k"
    case k192 = "192k"
    case k256 = "256k"
    case k320 = "320k"

    var id: String { rawValue }

    var displayName: String {
        switch self {
        case .k96: return "96 kbps"
        case .k128: return "128 kbps"
        case .k192: return "192 kbps"
        case .k256: return "256 kbps"
        case .k320: return "320 kbps"
        }
    }
}

enum VideoQuality: String, CaseIterable, Identifiable, Sendable {
    case high = "High"
    case balanced = "Balanced"
    case compact = "Compact"

    var id: String { rawValue }

    var crfValue: String {
        switch self {
        case .high: return "18"
        case .balanced: return "23"
        case .compact: return "28"
        }
    }
}

enum YP3DetailMode: String, CaseIterable, Identifiable, Sendable {
    case standard = "Standard"
    case enhanced = "Enhanced Detail"

    var id: String { rawValue }
}

enum VideoRotation: String, CaseIterable, Identifiable, Sendable {
    case none = "No Rotation"
    case cw90 = "90° CW"
    case ccw90 = "90° CCW"
    case r180 = "180°"

    var id: String { rawValue }

    var vfFilter: String? {
        switch self {
        case .none: return nil
        case .cw90: return "transpose=1"
        case .ccw90: return "transpose=2"
        case .r180: return "transpose=1,transpose=1"
        }
    }
}

enum VideoFrameRate: String, CaseIterable, Identifiable, Sendable {
    case original = "Original FPS"
    case fps30 = "30 FPS"
    case fps60 = "60 FPS"

    var id: String { rawValue }

    var ffmpegValue: String? {
        switch self {
        case .original: return nil
        case .fps30: return "30"
        case .fps60: return "60"
        }
    }
}
