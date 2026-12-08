import AppKit
import Foundation
import Observation

struct PreviewItem: Identifiable, Equatable {
    let id = UUID()
    let title: String
    let url: URL
}

enum MainMode: String, CaseIterable, Identifiable {
    case fromComputer = "From Computer"
    case youtube = "YouTube"
    case spotify = "Spotify"

    var id: String { rawValue }
}

enum OnlineSource: String, CaseIterable, Identifiable {
    case youtube = "YouTube"
    case spotify = "Spotify"

    var id: String { rawValue }
}

enum OutputDestinationMode: Equatable {
    case sameAsSource
    case customFolder
}

enum ExistingFileBehavior: String, CaseIterable, Identifiable {
    case overwrite = "Overwrite"
    case rename = "Auto-rename"
    case skip = "Skip"

    var id: String { rawValue }
}

enum VideoTrimMode: String, CaseIterable, Identifiable {
    case fullVideo = "Full video"
    case betweenTimes = "From time to time"
    case fromTimeToEnd = "From time to end"
    case startToTime = "Start to time"

    var id: String { rawValue }
}

@MainActor
@Observable
final class ConverterViewModel {
    var jobs: [VideoJob] = []
    var ffmpegURL: URL?
    var ffprobeURL: URL?
    var ytDlpRunner: YtDlpRunner?
    var mainMode: MainMode = .fromComputer {
        didSet {
            guard oldValue != mainMode else { return }
            if mainMode == .youtube {
                onlineSource = .youtube
                clearSearchState()
            } else if mainMode == .spotify {
                onlineSource = .spotify
                clearSearchState()
            }
        }
    }

    private func clearSearchState() {
        youtubeQuery = ""
        youtubeResults = []
        youtubeErrorMessage = nil
        youtubeInfoNotice = nil
        loadedPlaylistTitle = nil
        completedPlaylistZipURL = nil
        canLoadMoreResults = false
    }
    var onlineSource: OnlineSource = .youtube
    var searchFilter: SearchFilter = .all
    var outputMode: OutputDestinationMode = .sameAsSource
    var customOutputFolder: URL?
    var existingFileBehavior: ExistingFileBehavior = .overwrite
    var trimMode: VideoTrimMode = .fullVideo
    var trimStartMinute = 0
    var trimStartSecond = 0
    var trimEndMinute = 0
    var trimEndSecond = 30
    var maxConcurrentJobs: Int = 2
    var isConverting: Bool = false
    var selectedLogJob: VideoJob?
    var previewItem: PreviewItem?
    var downloadPickerResult: YouTubeSearchResult?
    var isLoadingPreview: Bool = false
    var statusMessage: String?

    // Format / Resolution / Audio Bitrate / FPS Presets
    var selectedPreset: ConversionPreset = .yp3
    var selectedYP3Detail: YP3DetailMode = .standard
    var selectedAudioBitrate: AudioBitrate = .k192
    var selectedQuality: VideoQuality = .high
    var selectedRotation: VideoRotation = .none
    var selectedFrameRate: VideoFrameRate = .original

    // Online Search & Direct Download
    var youtubeQuery: String = ""
    var youtubeResults: [YouTubeSearchResult] = []
    var youtubeStates: [String: YouTubeDownloadState] = [:]
    var youtubeQueue: [YouTubeDownloadJob] = []
    var showDownloadSidebar: Bool = true
    var isSearchingYouTube: Bool = false
    var isLoadingMoreResults: Bool = false
    var canLoadMoreResults: Bool = false
    var searchCurrentEnd: Int = 100
    var youtubeErrorMessage: String?
    var youtubeInfoNotice: String?
    var loadedPlaylistTitle: String?
    var isDownloadingPlaylistZip: Bool = false
    var playlistZipStatus: String?
    var playlistZipProgress: Double = 0
    var completedPlaylistZipURL: URL?
    var youtubeOutputFolder: URL = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first!
        .appendingPathComponent("YP3 Videos")

    private var batchTask: Task<Void, Never>?
    private var youtubeDownloadTasks: [String: Task<Void, Never>] = [:]
    private var playlistZipTask: Task<Void, Never>?

    init() {
        refreshFFmpegPaths()
    }

    func refreshFFmpegPaths() {
        ffmpegURL = FFmpegService.findExecutable(named: "ffmpeg")
        ffprobeURL = FFmpegService.findExecutable(named: "ffprobe")
        ytDlpRunner = YouTubeService.findYtDlp()
    }

    var pendingCount: Int {
        jobs.filter {
            switch $0.status {
            case .pending, .failed, .cancelled:
                return true
            case .converting, .completed:
                return false
            }
        }.count
    }

    var completedCount: Int {
        jobs.filter {
            if case .completed = $0.status { return true }
            return false
        }.count
    }

    var failedCount: Int {
        jobs.filter {
            if case .failed = $0.status { return true }
            return false
        }.count
    }

    var overallProgress: Double {
        guard !jobs.isEmpty else { return 0 }
        let total = jobs.reduce(0.0) { partial, job in
            switch job.status {
            case .pending, .cancelled, .failed:
                return partial
            case .converting(let p):
                return partial + p
            case .completed:
                return partial + 1.0
            }
        }
        return total / Double(jobs.count)
    }

    func openVideoPicker() {
        let panel = NSOpenPanel()
        panel.title = "Select Video Files"
        panel.message = "Choose one or more MP4 or other video files to convert for your MP3 player."
        panel.allowsMultipleSelection = true
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowedContentTypes = VideoFormatSupport.allowedContentTypes
        panel.allowsOtherFileTypes = true

        if panel.runModal() == .OK {
            addURLs(panel.urls)
        }
    }

    func openFolderPicker() {
        let panel = NSOpenPanel()
        panel.title = "Select Folder of Videos"
        panel.message = "All supported video files inside the selected folder(s) will be added."
        panel.allowsMultipleSelection = true
        panel.canChooseFiles = false
        panel.canChooseDirectories = true

        if panel.runModal() == .OK {
            addURLs(panel.urls)
        }
    }

    func chooseOutputFolder() {
        let panel = NSOpenPanel()
        panel.title = "Choose Output Folder"
        panel.message = "Select where converted *_yp3.avi files should be saved."
        panel.allowsMultipleSelection = false
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.canCreateDirectories = true

        if panel.runModal() == .OK, let folder = panel.url {
            customOutputFolder = folder
            outputMode = .customFolder
        }
    }

    func chooseCustomFFmpeg() {
        let panel = NSOpenPanel()
        panel.title = "Locate ffmpeg Executable"
        panel.allowsMultipleSelection = false
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.directoryURL = URL(fileURLWithPath: "/opt/homebrew/bin")

        if panel.runModal() == .OK, let url = panel.url {
            ffmpegURL = url
            let siblingProbe = url.deletingLastPathComponent().appendingPathComponent("ffprobe")
            if FileManager.default.isExecutableFile(atPath: siblingProbe.path) {
                ffprobeURL = siblingProbe
            }
        }
    }

    func addURLs(_ urls: [URL]) {
        let expanded = collectVideoURLs(from: urls)
        guard !expanded.isEmpty else {
            statusMessage = "No supported video files found in selection."
            return
        }

        let existingPaths = Set(jobs.map { $0.inputURL.standardizedFileURL.path })
        var newlyAdded: [VideoJob] = []

        for url in expanded {
            let normalized = url.standardizedFileURL
            if existingPaths.contains(normalized.path) {
                continue
            }
            let attrs = try? FileManager.default.attributesOfItem(atPath: normalized.path)
            let size = (attrs?[.size] as? NSNumber)?.int64Value ?? 0
            let job = VideoJob(inputURL: normalized, inputSizeBytes: size)
            jobs.append(job)
            newlyAdded.append(job)
        }

        if newlyAdded.isEmpty {
            statusMessage = "Selected videos are already in the queue."
        } else {
            statusMessage = "Added \(newlyAdded.count) video\(newlyAdded.count == 1 ? "" : "s")."
            let probeURL = ffprobeURL
            for job in newlyAdded {
                Task {
                    let duration = await FFmpegService.probeDuration(
                        ffprobeURL: probeURL,
                        inputURL: job.inputURL
                    )
                    if let duration, let idx = self.jobs.firstIndex(where: { $0.id == job.id }) {
                        self.jobs[idx].durationSeconds = duration
                    }
                }
            }
        }
    }

    func removeJob(_ job: VideoJob) {
        guard !job.status.isConverting else { return }
        jobs.removeAll { $0.id == job.id }
    }

    func clearCompleted() {
        jobs.removeAll {
            if case .completed = $0.status { return true }
            return false
        }
    }

    func clearAll() {
        guard !isConverting else { return }
        jobs.removeAll()
        statusMessage = nil
    }

    func startConversion() {
        guard !isConverting else { return }
        guard let ffmpegURL else {
            statusMessage = "FFmpeg was not found. Install it with Homebrew or locate it manually."
            return
        }
        guard let trimBounds = selectedTrimBounds() else {
            statusMessage = "Enter valid times (seconds 0–59). The end time must be after the start time."
            return
        }

        if outputMode == .customFolder && customOutputFolder == nil {
            chooseOutputFolder()
            if customOutputFolder == nil { return }
        }

        // Reset failed/cancelled jobs back to pending so clicking Convert processes them
        for index in jobs.indices {
            switch jobs[index].status {
            case .failed, .cancelled:
                jobs[index].status = .pending
                jobs[index].logOutput = ""
            case .pending, .converting, .completed:
                break
            }
        }

        let jobIDsToRun = jobs.filter { $0.status == .pending }.map(\.id)
        guard !jobIDsToRun.isEmpty else {
            statusMessage = "No pending videos to convert."
            return
        }

        isConverting = true
        statusMessage = "Converting \(jobIDsToRun.count) video\(jobIDsToRun.count == 1 ? "" : "s")…"

        let concurrency = max(1, min(maxConcurrentJobs, 4))
        let trimStartSeconds = trimBounds.start
        let trimEndSeconds = trimBounds.end

        batchTask = Task { [weak self] in
            guard let self else { return }
            await withTaskGroup(of: Void.self) { group in
                var iterator = jobIDsToRun.makeIterator()

                func enqueueNext() {
                    guard !Task.isCancelled, let nextID = iterator.next() else { return }
                    group.addTask {
                        await self.runSingleJob(
                            id: nextID,
                            ffmpegURL: ffmpegURL,
                            trimStartSeconds: trimStartSeconds,
                            trimEndSeconds: trimEndSeconds
                        )
                    }
                }

                for _ in 0..<concurrency {
                    enqueueNext()
                }

                while await group.next() != nil {
                    enqueueNext()
                }
            }

            if Task.isCancelled {
                for index in self.jobs.indices {
                    if case .converting = self.jobs[index].status {
                        self.jobs[index].status = .cancelled
                    }
                }
                self.statusMessage = "Conversion cancelled."
            } else {
                let done = self.completedCount
                let failed = self.failedCount
                if failed > 0 {
                    self.statusMessage = "Finished with \(done) converted and \(failed) failed."
                } else {
                    self.statusMessage = "All \(done) video\(done == 1 ? "" : "s") converted successfully."
                }
            }
            self.isConverting = false
            self.batchTask = nil
        }
    }

    func cancelConversion() {
        batchTask?.cancel()
    }

    private func selectedTrimBounds() -> (start: Double?, end: Double?)? {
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

    func revealInFinder(_ url: URL) {
        NSWorkspace.shared.activateFileViewerSelecting([url])
    }

    private func runSingleJob(
        id: UUID,
        ffmpegURL: URL,
        trimStartSeconds: Double?,
        trimEndSeconds: Double?
    ) async {
        guard let job = jobs.first(where: { $0.id == id }) else { return }

        let targetURL = resolveOutputURL(for: job)
        if FileManager.default.fileExists(atPath: targetURL.path),
           existingFileBehavior == .skip {
            let attrs = try? FileManager.default.attributesOfItem(atPath: targetURL.path)
            let size = (attrs?[.size] as? NSNumber)?.int64Value ?? 0
            if let idx = jobs.firstIndex(where: { $0.id == id }) {
                jobs[idx].status = .completed(outputURL: targetURL, outputSizeBytes: size)
            }
            return
        }

        if let idx = jobs.firstIndex(where: { $0.id == id }) {
            jobs[idx].status = .converting(progress: 0)
        }

        var duration = job.durationSeconds
        if duration == nil {
            duration = await FFmpegService.probeDuration(ffprobeURL: ffprobeURL, inputURL: job.inputURL)
            if let duration, let idx = jobs.firstIndex(where: { $0.id == id }) {
                jobs[idx].durationSeconds = duration
            }
        }
        if let duration, let trimStartSeconds, trimStartSeconds >= duration {
            if let idx = jobs.firstIndex(where: { $0.id == id }) {
                jobs[idx].status = .failed(message: "Trim start is past the end of this video.")
            }
            return
        }

        let preset = selectedPreset
        let bitrate = selectedAudioBitrate
        let quality = selectedQuality
        let yp3Detail = selectedYP3Detail
        let rotation = selectedRotation
        let frameRate = selectedFrameRate

        do {
            let outputSize = try await FFmpegService.convert(
                ffmpegURL: ffmpegURL,
                inputURL: job.inputURL,
                outputURL: targetURL,
                preset: preset,
                audioBitrate: bitrate,
                quality: quality,
                yp3Detail: yp3Detail,
                rotation: rotation,
                frameRate: frameRate,
                trimStartSeconds: trimStartSeconds,
                trimEndSeconds: trimEndSeconds,
                durationSeconds: duration,
                overwrite: existingFileBehavior == .overwrite || existingFileBehavior == .rename,
                onProgress: { [weak self] progress in
                    Task { @MainActor in
                        guard let self,
                              let idx = self.jobs.firstIndex(where: { $0.id == id }),
                              self.jobs[idx].status.isConverting else { return }
                        self.jobs[idx].status = .converting(progress: progress)
                    }
                },
                onLogUpdate: { [weak self] log in
                    Task { @MainActor in
                        guard let self,
                              let idx = self.jobs.firstIndex(where: { $0.id == id }) else { return }
                        self.jobs[idx].logOutput = log
                    }
                }
            )

            if let idx = jobs.firstIndex(where: { $0.id == id }) {
                jobs[idx].status = .completed(outputURL: targetURL, outputSizeBytes: outputSize)
            }
        } catch is CancellationError {
            if let idx = jobs.firstIndex(where: { $0.id == id }) {
                jobs[idx].status = .cancelled
            }
        } catch FFmpegError.cancelled {
            if let idx = jobs.firstIndex(where: { $0.id == id }) {
                jobs[idx].status = .cancelled
            }
        } catch {
            if let idx = jobs.firstIndex(where: { $0.id == id }) {
                jobs[idx].status = .failed(message: error.localizedDescription)
            }
        }
    }

    func previewOutputURL(for job: VideoJob) -> URL {
        let directory: URL = switch outputMode {
        case .sameAsSource:
            job.inputURL.deletingLastPathComponent()
        case .customFolder:
            customOutputFolder ?? job.inputURL.deletingLastPathComponent()
        }
        let clipSuffix = trimMode == .fullVideo ? "" : "_clip"
        return directory.appendingPathComponent(selectedPreset.outputFileName(forBaseName: job.baseName + clipSuffix))
    }

    private func resolveOutputURL(for job: VideoJob) -> URL {
        let baseURL = previewOutputURL(for: job)
        guard existingFileBehavior == .rename else {
            return baseURL
        }

        let fm = FileManager.default
        if !fm.fileExists(atPath: baseURL.path) {
            return baseURL
        }

        let folder = baseURL.deletingLastPathComponent()
        let stem = baseURL.deletingPathExtension().lastPathComponent
        let ext = selectedPreset.fileExtension
        var counter = 2
        while true {
            let candidate = folder.appendingPathComponent("\(stem)_\(counter).\(ext)")
            if !fm.fileExists(atPath: candidate.path) {
                return candidate
            }
            counter += 1
        }
    }

    private func collectVideoURLs(from urls: [URL]) -> [URL] {
        let fm = FileManager.default
        var collected: [URL] = []

        for url in urls {
            var isDir: ObjCBool = false
            guard fm.fileExists(atPath: url.path, isDirectory: &isDir) else { continue }

            if isDir.boolValue {
                if let enumerator = fm.enumerator(
                    at: url,
                    includingPropertiesForKeys: [.isRegularFileKey],
                    options: [.skipsHiddenFiles, .skipsPackageDescendants]
                ) {
                    for case let fileURL as URL in enumerator {
                        let isRegular = (try? fileURL.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) ?? false
                        if isRegular && VideoFormatSupport.isSupportedVideoURL(fileURL) {
                            collected.append(fileURL)
                        }
                    }
                }
            } else if VideoFormatSupport.isSupportedVideoURL(url) {
                collected.append(url)
            }
        }

        return collected.sorted {
            $0.lastPathComponent.localizedStandardCompare($1.lastPathComponent) == .orderedAscending
        }
    }

    // MARK: - YouTube Search & Direct YP3 Download

    func chooseYouTubeOutputFolder() {
        let panel = NSOpenPanel()
        panel.title = "Choose YouTube YP3 Output Folder"
        panel.message = "Select where downloaded *_yp3.avi videos should be saved."
        panel.allowsMultipleSelection = false
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.canCreateDirectories = true

        if panel.runModal() == .OK, let folder = panel.url {
            youtubeOutputFolder = folder
        }
    }

    func searchYouTube() {
        let query = youtubeQuery.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !query.isEmpty else { return }

        isSearchingYouTube = true
        isLoadingMoreResults = false
        canLoadMoreResults = false
        searchCurrentEnd = 100
        youtubeErrorMessage = nil
        youtubeInfoNotice = nil
        loadedPlaylistTitle = nil
        completedPlaylistZipURL = nil

        let ytURL = ytDlpRunner
        let source = onlineSource
        let filter = searchFilter

        Task { [weak self] in
            guard let self else { return }
            do {
                if source == .spotify {
                    let playlist = try await SpotifyService.fetchPlaylist(urlOrURI: query)
                    self.mainMode = .spotify
                    self.onlineSource = .spotify
                    self.loadedPlaylistTitle = playlist.title
                    self.youtubeResults = playlist.items
                } else if YouTubeService.isYouTubePlaylistURL(query) {
                    guard let ytURL else { throw YouTubeError.ytDlpNotFound }
                    let playlist = try await YouTubeService.fetchPlaylist(ytDlpRunner: ytURL, playlistURL: query)
                    self.mainMode = .youtube
                    self.onlineSource = .youtube
                    self.loadedPlaylistTitle = playlist.title
                    self.youtubeResults = playlist.items
                } else {
                    switch source {
                    case .youtube:
                        guard let ytURL else { throw YouTubeError.ytDlpNotFound }
                        let results = try await YouTubeService.search(
                            ytDlpRunner: ytURL,
                            query: query,
                            filter: filter,
                            start: 1,
                            end: 100
                        )
                        self.youtubeResults = results
                        self.canLoadMoreResults = !results.isEmpty
                        if results.isEmpty {
                            self.youtubeErrorMessage = "No YouTube results found for \"\(query)\"."
                        }
                    case .spotify:
                        self.youtubeErrorMessage = "Paste a Spotify playlist link to load its tracks."
                    }
                }
            } catch {
                self.youtubeErrorMessage = error.localizedDescription
            }
            self.isSearchingYouTube = false
        }
    }

    func loadMoreSearchResults() {
        let query = youtubeQuery.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !query.isEmpty, !isLoadingMoreResults, let ytDlpRunner else { return }

        isLoadingMoreResults = true
        let nextStart = searchCurrentEnd + 1
        let nextEnd = searchCurrentEnd + 100
        let filter = searchFilter
        Task { [weak self] in
            guard let self else { return }
            do {
                let more: [YouTubeSearchResult]
                more = try await YouTubeService.search(
                    ytDlpRunner: ytDlpRunner,
                    query: query,
                    filter: filter,
                    start: nextStart,
                    end: nextEnd
                )
                let existingIDs = Set(self.youtubeResults.map(\.id))
                let uniqueNew = more.filter { !existingIDs.contains($0.id) }
                self.youtubeResults.append(contentsOf: uniqueNew)
                self.searchCurrentEnd = nextEnd
                self.canLoadMoreResults = !uniqueNew.isEmpty
            } catch {
                self.canLoadMoreResults = false
            }
            self.isLoadingMoreResults = false
        }
    }

    func openPlaylist(_ result: YouTubeSearchResult) {
        isSearchingYouTube = true
        youtubeErrorMessage = nil
        youtubeInfoNotice = nil
        completedPlaylistZipURL = nil

        let ytURL = ytDlpRunner
        Task { [weak self] in
            guard let self else { return }
            do {
                guard let ytURL else { throw YouTubeError.ytDlpNotFound }
                let playlist = try await YouTubeService.fetchPlaylist(ytDlpRunner: ytURL, playlistURL: result.webpageURL.absoluteString)
                self.loadedPlaylistTitle = playlist.title == "YouTube Playlist" ? result.title : playlist.title
                self.youtubeResults = playlist.items
            } catch {
                self.youtubeErrorMessage = error.localizedDescription
            }
            self.isSearchingYouTube = false
        }
    }

    func downloadLoadedPlaylistAsZip() {
        guard !isDownloadingPlaylistZip else { return }
        guard !youtubeResults.isEmpty else { return }
        guard let ytDlpRunner else {
            youtubeErrorMessage = "yt-dlp not found."
            return
        }
        guard let ffmpegURL else {
            youtubeErrorMessage = "FFmpeg not found."
            return
        }

        let playlistName = YouTubeSearchResult.sanitizeFileName(
            loadedPlaylistTitle ?? youtubeQuery,
            fallback: "Playlist"
        )
        let items = youtubeResults
        let preset = selectedPreset
        let bitrate = selectedAudioBitrate
        let quality = selectedQuality
        let yp3Detail = selectedYP3Detail
        let rotation = selectedRotation
        let frameRate = selectedFrameRate
        let outputFolder = youtubeOutputFolder
        let probeURL = ffprobeURL

        isDownloadingPlaylistZip = true
        completedPlaylistZipURL = nil
        youtubeErrorMessage = nil
        playlistZipProgress = 0
        playlistZipStatus = "Starting \(playlistName) (\(items.count) tracks)…"

        playlistZipTask = Task { [weak self] in
            guard let self else { return }
            let stagingRoot = FileManager.default.temporaryDirectory
                .appendingPathComponent("YP3Playlist_\(UUID().uuidString)", isDirectory: true)
            let playlistFolder = stagingRoot.appendingPathComponent(playlistName, isDirectory: true)
            let tempDownloadDir = stagingRoot.appendingPathComponent("_raw", isDirectory: true)

            do {
                try FileManager.default.createDirectory(at: playlistFolder, withIntermediateDirectories: true)
                try FileManager.default.createDirectory(at: tempDownloadDir, withIntermediateDirectories: true)

                var succeededCount = 0
                for (index, item) in items.enumerated() {
                    if Task.isCancelled { break }
                    self.playlistZipStatus = "Downloading \(index + 1)/\(items.count): \(item.title)"
                    self.playlistZipProgress = Double(index) / Double(items.count)

                    do {
                        let targetURL = try await YouTubeService.resolvePlayableURL(ytDlpRunner: ytDlpRunner, result: item)
                        let rawFile = try await YouTubeService.downloadTempVideo(
                            ytDlpRunner: ytDlpRunner,
                            ffmpegURL: ffmpegURL,
                            videoURL: targetURL,
                            tempDirectory: tempDownloadDir,
                            fileID: "track_\(index)_\(item.id)",
                            onProgress: { _ in }
                        )

                        self.playlistZipStatus = "Converting \(index + 1)/\(items.count): \(item.title)"
                        let outName = preset.outputFileName(forBaseName: "\(String(format: "%02d", index + 1)) - \(item.sanitizedFileBaseName)")
                        let outFile = playlistFolder.appendingPathComponent(outName)
                        var duration = item.durationSeconds
                        if duration == nil {
                            duration = await FFmpegService.probeDuration(ffprobeURL: probeURL, inputURL: rawFile)
                        }

                        _ = try await FFmpegService.convert(
                            ffmpegURL: ffmpegURL,
                            inputURL: rawFile,
                            outputURL: outFile,
                            preset: preset,
                            audioBitrate: bitrate,
                            quality: quality,
                            yp3Detail: yp3Detail,
                            rotation: rotation,
                            frameRate: frameRate,
                            durationSeconds: duration,
                            overwrite: true,
                            onProgress: { _ in },
                            onLogUpdate: { _ in }
                        )
                        try? FileManager.default.removeItem(at: rawFile)
                        succeededCount += 1
                    } catch is CancellationError {
                        throw CancellationError()
                    } catch {
                        // Continue with remaining tracks if one track is unavailable
                        continue
                    }
                }

                if Task.isCancelled {
                    throw CancellationError()
                }
                if succeededCount == 0 {
                    throw YouTubeError.downloadFailed("None of the playlist tracks could be downloaded.")
                }

                self.playlistZipStatus = "Creating \(playlistName).zip (\(succeededCount) tracks)…"
                self.playlistZipProgress = 0.96

                let zipURL = outputFolder.appendingPathComponent("\(playlistName).zip")
                try await SpotifyService.createZipArchive(sourceFolder: playlistFolder, destinationZipURL: zipURL)

                try? FileManager.default.removeItem(at: stagingRoot)
                self.playlistZipProgress = 1.0
                self.playlistZipStatus = "Saved \(playlistName).zip (\(succeededCount)/\(items.count) tracks)"
                self.completedPlaylistZipURL = zipURL
            } catch is CancellationError {
                try? FileManager.default.removeItem(at: stagingRoot)
                self.playlistZipStatus = "Playlist download cancelled."
            } catch {
                try? FileManager.default.removeItem(at: stagingRoot)
                self.youtubeErrorMessage = error.localizedDescription
                self.playlistZipStatus = nil
            }

            self.isDownloadingPlaylistZip = false
            self.playlistZipTask = nil
        }
    }

    func cancelPlaylistZip() {
        playlistZipTask?.cancel()
    }

    func downloadYouTubeAsYP3(_ result: YouTubeSearchResult) {
        downloadYouTubeItem(
            result,
            preset: selectedPreset,
            bitrate: selectedAudioBitrate,
            frameRate: selectedFrameRate
        )
    }

    func downloadYouTubeItem(
        _ result: YouTubeSearchResult,
        preset: ConversionPreset,
        bitrate: AudioBitrate,
        frameRate: VideoFrameRate
    ) {
        guard ytDlpRunner != nil else {
            updateYouTubeState(for: result.id, state: .failed(message: "yt-dlp not found."))
            return
        }
        guard ffmpegURL != nil else {
            updateYouTubeState(for: result.id, state: .failed(message: "FFmpeg not found."))
            return
        }

        showDownloadSidebar = true
        let fileName = preset.outputFileName(forBaseName: result.sanitizedFileBaseName)

        if let existingIdx = youtubeQueue.firstIndex(where: { $0.id == result.id }) {
            switch youtubeQueue[existingIdx].state {
            case .queued, .downloading, .converting:
                return
            case .idle, .completed, .failed:
                youtubeQueue[existingIdx] = YouTubeDownloadJob(
                    id: result.id,
                    result: result,
                    outputFileName: fileName,
                    preset: preset,
                    audioBitrate: bitrate,
                    frameRate: frameRate,
                    state: .queued
                )
            }
        } else {
            youtubeQueue.append(
                YouTubeDownloadJob(
                    id: result.id,
                    result: result,
                    outputFileName: fileName,
                    preset: preset,
                    audioBitrate: bitrate,
                    frameRate: frameRate,
                    state: .queued
                )
            )
        }
        youtubeStates[result.id] = .queued
        processYouTubeQueue()
    }

    func cancelYouTubeDownload(id: String) {
        youtubeDownloadTasks[id]?.cancel()
        youtubeDownloadTasks[id] = nil
        youtubeQueue.removeAll { $0.id == id }
        youtubeStates[id] = .idle
        processYouTubeQueue()
    }

    func clearCompletedYouTubeDownloads() {
        for job in youtubeQueue {
            if case .completed = job.state {
                youtubeStates[job.id] = .idle
            }
        }
        youtubeQueue.removeAll {
            if case .completed = $0.state { return true }
            return false
        }
    }

    private func updateYouTubeState(for id: String, state: YouTubeDownloadState) {
        youtubeStates[id] = state
        if let idx = youtubeQueue.firstIndex(where: { $0.id == id }) {
            youtubeQueue[idx].state = state
        }
    }

    private func processYouTubeQueue() {
        let activeCount = youtubeDownloadTasks.count
        let maxConcurrent = 2
        guard activeCount < maxConcurrent else { return }

        let availableSlots = maxConcurrent - activeCount
        let queuedJobs = youtubeQueue.filter {
            if case .queued = $0.state { return true }
            return false
        }.prefix(availableSlots)

        for job in queuedJobs {
            startYouTubeJob(job)
        }
    }

    private func startYouTubeJob(_ job: YouTubeDownloadJob) {
        guard let ytDlpRunner, let ffmpegURL else { return }
        let result = job.result
        let preset = job.preset
        let bitrate = job.audioBitrate
        let quality = self.selectedQuality
        let yp3Detail = self.selectedYP3Detail
        let rotation = self.selectedRotation
        let frameRate = job.frameRate
        let outputFolder = self.youtubeOutputFolder

        updateYouTubeState(for: result.id, state: .downloading(progress: 0))

        let task = Task { [weak self] in
            guard let self else { return }
            let tempDir = FileManager.default.temporaryDirectory
                .appendingPathComponent("YP3YouTubeDownloads", isDirectory: true)
            var tempFile: URL?

            do {
                let targetURL = try await YouTubeService.resolvePlayableURL(ytDlpRunner: ytDlpRunner, result: result)
                let downloadedURL = try await YouTubeService.downloadTempVideo(
                    ytDlpRunner: ytDlpRunner,
                    ffmpegURL: ffmpegURL,
                    videoURL: targetURL,
                    tempDirectory: tempDir,
                    fileID: result.id,
                    onProgress: { [weak self] progress in
                        Task { @MainActor in
                            self?.updateYouTubeState(for: result.id, state: .downloading(progress: progress))
                        }
                    }
                )
                tempFile = downloadedURL

                self.updateYouTubeState(for: result.id, state: .converting(progress: 0))

                let outputURL = outputFolder
                    .appendingPathComponent(preset.outputFileName(forBaseName: result.sanitizedFileBaseName))

                let duration: Double?
                if let d = result.durationSeconds, d > 0 {
                    duration = d
                } else {
                    duration = await FFmpegService.probeDuration(ffprobeURL: self.ffprobeURL, inputURL: downloadedURL)
                }

                let outputSize = try await FFmpegService.convert(
                    ffmpegURL: ffmpegURL,
                    inputURL: downloadedURL,
                    outputURL: outputURL,
                    preset: preset,
                    audioBitrate: bitrate,
                    quality: quality,
                    yp3Detail: yp3Detail,
                    rotation: rotation,
                    frameRate: frameRate,
                    durationSeconds: duration,
                    overwrite: true,
                    onProgress: { [weak self] progress in
                        Task { @MainActor in
                            self?.updateYouTubeState(for: result.id, state: .converting(progress: progress))
                        }
                    },
                    onLogUpdate: { _ in }
                )

                try? FileManager.default.removeItem(at: downloadedURL)
                self.updateYouTubeState(for: result.id, state: .completed(outputURL: outputURL, outputSizeBytes: outputSize))
            } catch is CancellationError {
                if let tempFile { try? FileManager.default.removeItem(at: tempFile) }
                self.updateYouTubeState(for: result.id, state: .idle)
            } catch {
                if let tempFile { try? FileManager.default.removeItem(at: tempFile) }
                self.updateYouTubeState(for: result.id, state: .failed(message: error.localizedDescription))
            }

            self.youtubeDownloadTasks[result.id] = nil
            self.processYouTubeQueue()
        }

        youtubeDownloadTasks[result.id] = task
    }

    func previewYouTubeResult(_ result: YouTubeSearchResult) {
        if let directPreview = result.directPreviewURL {
            self.previewItem = PreviewItem(title: result.title, url: directPreview)
            return
        }
        guard let ytDlpRunner else {
            youtubeErrorMessage = "yt-dlp not found."
            return
        }
        isLoadingPreview = true
        youtubeErrorMessage = nil
        let ffURL = ffmpegURL

        Task { [weak self] in
            guard let self else { return }
            do {
                let playableURL = try await YouTubeService.resolvePlayableURL(ytDlpRunner: ytDlpRunner, result: result)
                let streamURL = try await YouTubeService.resolveStreamURL(
                    ytDlpRunner: ytDlpRunner,
                    ffmpegURL: ffURL,
                    videoURL: playableURL,
                    videoID: result.id
                )
                self.previewItem = PreviewItem(title: result.title, url: streamURL)
            } catch {
                self.youtubeErrorMessage = error.localizedDescription
            }
            self.isLoadingPreview = false
        }
    }
}
