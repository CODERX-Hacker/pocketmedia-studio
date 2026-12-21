import AppKit
import AVKit
import SwiftUI
import UniformTypeIdentifiers

struct ContentView: View {
    @Bindable var viewModel: ConverterViewModel
    @State private var isDropTargeted = false
    @State private var showGuideSheet = false
    @State private var showMusicCleanup = false
    @State private var showMP4Repair = false
    @State private var isLaunchScreenVisible = true
    @State private var editingVideo: VideoJob?
    @AppStorage("hasSeenQuickStartGuide") private var hasSeenQuickStartGuide = false

    var body: some View {
        VStack(spacing: 0) {
            headerView
            Divider()
            Group {
                if viewModel.mainMode == .fromComputer {
                    presetBar
                    Divider()
                    perVideoSettingsBar
                    Divider()
                    controlsBar
                    Divider()
                    queueToolbar
                    Divider()
                    queueArea
                    Divider()
                    footerBar
                } else {
                    OnlineSearchView(viewModel: viewModel)
                }
            }
            .transition(.opacity)
            attributionFooter
        }
        .frame(minWidth: 1120, minHeight: 720)
        .animation(.spring(response: 0.38, dampingFraction: 0.86), value: viewModel.mainMode)
        .animation(.easeInOut(duration: 0.32), value: isLaunchScreenVisible)
        .overlay {
            if isLaunchScreenVisible {
                LaunchScreenView()
                    .transition(.opacity)
                    .zIndex(5)
            }
        }
        .onDrop(of: [UTType.fileURL], isTargeted: $isDropTargeted) { providers in
            guard viewModel.mainMode == .fromComputer else { return false }
            return handleDrop(providers: providers)
        }
        .sheet(item: $viewModel.selectedLogJob) { job in
            LogSheetView(job: job)
        }
        .sheet(item: $editingVideo) { job in
            JobOptionsSheet(job: job) { updatedJob in
                viewModel.updateJob(updatedJob)
            }
        }
        .sheet(item: $viewModel.previewItem) { item in
            VideoPreviewSheet(item: item)
        }
        .sheet(item: $viewModel.downloadPickerResult) { result in
            DownloadOptionsSheet(result: result, viewModel: viewModel)
        }
        .sheet(isPresented: $showGuideSheet) {
            QuickStartGuideSheet(hasSeenGuide: $hasSeenQuickStartGuide)
        }
        .sheet(isPresented: $showMusicCleanup) {
            MusicLibraryCleanupView()
        }
        .sheet(isPresented: $showMP4Repair) { MP4RepairView() }
        .onAppear {
            Task { @MainActor in
                try? await Task.sleep(nanoseconds: 950_000_000)
                withAnimation(.easeInOut(duration: 0.32)) {
                    isLaunchScreenVisible = false
                }
                if !hasSeenQuickStartGuide {
                    showGuideSheet = true
                }
            }
        }
    }

    private var presetBar: some View {
        HStack(spacing: 14) {
            HStack(spacing: 6) {
                Text("Format:")
                    .font(.caption.weight(.medium))
                    .foregroundStyle(.secondary)
                Picker("Format", selection: $viewModel.selectedPreset) {
                    ForEach(ConversionPreset.allCases) { preset in
                        Text(preset.rawValue).tag(preset)
                    }
                }
                .labelsHidden()
                .frame(width: 195)
                .disabled(viewModel.isConverting)
            }

            if viewModel.selectedPreset == .yp3 {
                HStack(spacing: 6) {
                    Text("YP3 Detail:")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(.secondary)
                    Picker("YP3 Detail", selection: $viewModel.selectedYP3Detail) {
                        ForEach(YP3DetailMode.allCases) { mode in
                            Text(mode.rawValue).tag(mode)
                        }
                    }
                    .labelsHidden()
                    .frame(width: 145)
                    .help("Enhanced Detail uses Lanczos scaling and gentle sharpening for the 128×160 output.")
                    .disabled(viewModel.isConverting)
                }
            }

            if viewModel.selectedPreset.supportsAudioBitrate {
                HStack(spacing: 6) {
                    Text("Audio:")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(.secondary)
                    Picker("Audio Bitrate", selection: $viewModel.selectedAudioBitrate) {
                        ForEach(AudioBitrate.allCases) { rate in
                            Text(rate.displayName).tag(rate)
                        }
                    }
                    .labelsHidden()
                    .frame(width: 105)
                    .disabled(viewModel.isConverting)
                }
            }

            if !viewModel.selectedPreset.isAudioOnly && viewModel.selectedPreset != .yp3 {
                HStack(spacing: 6) {
                    Text("FPS:")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(.secondary)
                    Picker("FPS", selection: $viewModel.selectedFrameRate) {
                        ForEach(VideoFrameRate.allCases) { fps in
                            Text(fps.rawValue).tag(fps)
                        }
                    }
                    .labelsHidden()
                    .frame(width: 115)
                    .disabled(viewModel.isConverting)
                }

                HStack(spacing: 6) {
                    Text("Quality:")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(.secondary)
                    Picker("Quality", selection: $viewModel.selectedQuality) {
                        ForEach(VideoQuality.allCases) { q in
                            Text(q.rawValue).tag(q)
                        }
                    }
                    .labelsHidden()
                    .frame(width: 100)
                    .disabled(viewModel.isConverting)
                }

                HStack(spacing: 6) {
                    Text("Rotate:")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(.secondary)
                    Picker("Rotate", selection: $viewModel.selectedRotation) {
                        ForEach(VideoRotation.allCases) { rot in
                            Text(rot.rawValue).tag(rot)
                        }
                    }
                    .labelsHidden()
                    .frame(width: 115)
                    .disabled(viewModel.isConverting)
                }
            }

            Spacer()
        }
        .padding(.horizontal, 18)
        .padding(.vertical, 8)
        .background(Color(nsColor: .controlBackgroundColor).opacity(0.35))
    }

    private var perVideoSettingsBar: some View {
        HStack(spacing: 9) {
            Image(systemName: "slider.horizontal.3")
                .foregroundStyle(Color.accentColor)
            Text("Set defaults above; choose Options beside a video to set its own format, trim range, and output name.")
                .font(.caption)
                .foregroundStyle(.secondary)
            Spacer()
            Label("Up to 10 at once", systemImage: "square.stack.3d.up")
                .font(.caption.weight(.medium))
                .foregroundStyle(Color.accentColor)
        }
        .padding(.horizontal, 18)
        .padding(.vertical, 8)
        .background(Color.accentColor.opacity(0.045))
    }

    private func launchMP3NameFixer() {
        guard let script = Bundle.main.resourceURL?.appendingPathComponent("MP3-Name-Fixer/web_ui.py") else { return }
        let python = ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"].first { FileManager.default.isExecutableFile(atPath: $0) }
        guard let python else {
            NSWorkspace.shared.open(Bundle.main.resourceURL!.appendingPathComponent("MP3-Name-Fixer/README.md"))
            return
        }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: python)
        process.arguments = ["-u", script.path]
        process.currentDirectoryURL = script.deletingLastPathComponent()
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        do { try process.run() } catch {
            NSWorkspace.shared.open(Bundle.main.resourceURL!.appendingPathComponent("MP3-Name-Fixer/README.md"))
        }
    }

    private var headerView: some View {
        HStack(spacing: 14) {
            if let logoURL = Bundle.main.url(forResource: "logo", withExtension: "png"),
               let nsLogo = NSImage(contentsOf: logoURL) {
                Image(nsImage: nsLogo)
                    .resizable()
                    .interpolation(.high)
                    .aspectRatio(contentMode: .fit)
                    .frame(width: 44, height: 44)
            } else {
                ZStack {
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .fill(Color.accentColor.opacity(0.14))
                        .frame(width: 44, height: 44)
                    Image(systemName: "film.stack")
                        .font(.system(size: 20, weight: .semibold))
                        .foregroundStyle(Color.accentColor)
                }
            }

            VStack(alignment: .leading, spacing: 3) {
                Text("PocketMedia Studio")
                    .font(.title3.weight(.bold))
                Text(activePresetSummary)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }

            Spacer()

            modeSwitcher

            Menu {
                Button {
                    showMusicCleanup = true
                } label: {
                    Label("Music Library Cleanup…", systemImage: "music.note.list")
                }

                Button {
                    launchMP3NameFixer()
                } label: {
                    Label("MP3 Name Fixer (Web UI)…", systemImage: "textformat.abc")
                }

                Button {
                    showMP4Repair = true
                } label: {
                    Label("MP4 Repair & Remux…", systemImage: "arrow.triangle.2.circlepath.video")
                }

                Divider()

                Button {
                    showGuideSheet = true
                } label: {
                    Label("Quick Start Guide", systemImage: "book.closed")
                }
            } label: {
                Label("Tools", systemImage: "wrench.and.screwdriver")
            }
            .menuStyle(.borderedButton)
            .fixedSize()
            .help("Cleanup, MP4 Repair, MP3 Name Fixer & Guide")

            ffmpegStatusBadge
        }
        .padding(.horizontal, 18)
        .padding(.vertical, 12)
        .background {
            LinearGradient(
                colors: [Color.accentColor.opacity(0.12), Color(nsColor: .windowBackgroundColor).opacity(0.94)],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )
            .overlay(alignment: .bottom) {
                Rectangle().fill(Color.primary.opacity(0.06)).frame(height: 1)
            }
        }
    }

    private var attributionFooter: some View {
        HStack(spacing: 5) {
            Text("Built by Krishna")
                .foregroundStyle(.secondary)
            Text("·")
                .foregroundStyle(.tertiary)
            Link("@krishna_shade", destination: URL(string: "https://www.instagram.com/krishna_shade/")!)
                .foregroundStyle(Color.accentColor)
        }
        .font(.caption2)
        .frame(maxWidth: .infinity)
        .padding(.vertical, 7)
        .background(Color(nsColor: .controlBackgroundColor).opacity(0.45))
    }

    private var modeSwitcher: some View {
        HStack(spacing: 4) {
            ForEach(MainMode.allCases) { mode in
                let isSelected = viewModel.mainMode == mode
                Button {
                    withAnimation(.spring(response: 0.32, dampingFraction: 0.78)) {
                        viewModel.mainMode = mode
                    }
                } label: {
                    Label(mode.rawValue, systemImage: modeIcon(for: mode))
                        .font(.system(size: 12, weight: isSelected ? .semibold : .medium))
                        .labelStyle(.titleAndIcon)
                        .foregroundStyle(isSelected ? Color.accentColor : Color.secondary)
                        .frame(maxWidth: .infinity)
                        .padding(.horizontal, 9)
                        .padding(.vertical, 8)
                        .background {
                            if isSelected {
                                RoundedRectangle(cornerRadius: 9, style: .continuous)
                                    .fill(Color(nsColor: .windowBackgroundColor))
                                    .shadow(color: .black.opacity(0.09), radius: 5, y: 2)
                                    .matchedGeometryEffect(id: "active-mode-pill", in: modeSwitcherNamespace)
                            }
                        }
                        .contentShape(RoundedRectangle(cornerRadius: 9, style: .continuous))
                }
                .buttonStyle(.plain)
                .help("Switch to \(mode.rawValue)")
            }
        }
        .padding(4)
        .background(Color.primary.opacity(0.055), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .frame(width: 342)
    }

    @Namespace private var modeSwitcherNamespace

    private func modeIcon(for mode: MainMode) -> String {
        switch mode {
        case .fromComputer: "folder"
        case .youtube: "play.rectangle"
        case .spotify: "music.note.list"
        }
    }

    private var activePresetSummary: String {
        switch viewModel.selectedPreset {
        case .yp3:
            return "128×160 • MJPEG (q=1) • \(viewModel.selectedYP3Detail.rawValue) • 20 fps • PCM 22.05 kHz"
        case .mp3, .m4a:
            return "\(viewModel.selectedPreset.rawValue) • \(viewModel.selectedAudioBitrate.displayName)"
        case .wav:
            return "WAV Lossless PCM • 44.1 kHz"
        default:
            return "\(viewModel.selectedPreset.rawValue) • \(viewModel.selectedQuality.rawValue) • Audio \(viewModel.selectedAudioBitrate.displayName)"
        }
    }

    @ViewBuilder
    private var ffmpegStatusBadge: some View {
        if let ffmpegURL = viewModel.ffmpegURL {
            HStack(spacing: 6) {
                Circle()
                    .fill(Color.green)
                    .frame(width: 8, height: 8)
                Text(FFmpegService.isUsingBundledTools ? "All Tools Built-In" : "FFmpeg Ready")
                    .font(.caption.weight(.medium))
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .background(Color.green.opacity(0.12))
            .clipShape(Capsule())
            .help(ffmpegURL.path)
        } else {
            Button {
                viewModel.chooseCustomFFmpeg()
            } label: {
                HStack(spacing: 6) {
                    Circle()
                        .fill(Color.red)
                        .frame(width: 8, height: 8)
                    Text("Locate FFmpeg…")
                        .font(.caption.weight(.medium))
                }
            }
            .buttonStyle(.bordered)
        }
    }

    private var controlsBar: some View {
        HStack(spacing: 12) {
            Button {
                viewModel.openVideoPicker()
            } label: {
                Label("Add Videos…", systemImage: "plus")
            }
            .buttonStyle(.borderedProminent)
            .disabled(viewModel.isConverting)

            Button {
                viewModel.openFolderPicker()
            } label: {
                Label("Add Folder…", systemImage: "folder.badge.plus")
            }
            .disabled(viewModel.isConverting)

            Divider()
                .frame(height: 20)

            HStack(spacing: 6) {
                Text("Output:")
                    .font(.caption)
                    .foregroundStyle(.secondary)

                Picker("Output", selection: $viewModel.outputMode) {
                    Text("Same Folder").tag(OutputDestinationMode.sameAsSource)
                    Text(outputFolderLabel).tag(OutputDestinationMode.customFolder)
                }
                .labelsHidden()
                .frame(width: 170)
                .disabled(viewModel.isConverting)

                if viewModel.outputMode == .customFolder {
                    Button("Choose…") {
                        viewModel.chooseOutputFolder()
                    }
                    .disabled(viewModel.isConverting)
                }
            }

            HStack(spacing: 6) {
                Text("If Exists:")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                Picker("If Exists", selection: $viewModel.existingFileBehavior) {
                    ForEach(ExistingFileBehavior.allCases) { behavior in
                        Text(behavior.rawValue).tag(behavior)
                    }
                }
                .labelsHidden()
                .frame(width: 115)
                .disabled(viewModel.isConverting)
            }

            Spacer()

            HStack(spacing: 6) {
                Text("Parallel:")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                Picker("Parallel", selection: $viewModel.maxConcurrentJobs) {
                    Text("1").tag(1)
                    Text("2").tag(2)
                    Text("4").tag(4)
                    Text("6").tag(6)
                    Text("8").tag(8)
                    Text("10").tag(10)
                }
                .labelsHidden()
                .frame(width: 64)
                .disabled(viewModel.isConverting)
            }

            if !viewModel.jobs.isEmpty {
                Menu {
                    Button("Clear Completed", action: viewModel.clearCompleted)
                        .disabled(viewModel.completedCount == 0 || viewModel.isConverting)
                    Button("Clear All", role: .destructive, action: viewModel.clearAll)
                        .disabled(viewModel.isConverting)
                } label: {
                    Image(systemName: "trash")
                }
                .menuStyle(.borderlessButton)
                .frame(width: 30)
                .disabled(viewModel.isConverting)
            }
        }
        .padding(.horizontal, 18)
        .padding(.vertical, 10)
        .background(Color(nsColor: .controlBackgroundColor).opacity(0.6))
    }

    private var queueToolbar: some View {
        HStack(spacing: 10) {
            Image(systemName: "square.stack.3d.up.fill")
                .font(.system(size: 14, weight: .semibold))
                .foregroundStyle(Color.accentColor)
            Text("Conversion Queue")
                .font(.callout.weight(.semibold))

            Text("\(viewModel.jobs.count) items")
                .font(.caption.weight(.medium))
                .foregroundStyle(.secondary)
                .contentTransition(.numericText())

            Spacer()

            queueCountBadge(title: "Pending", count: viewModel.pendingCount, color: .blue, icon: "clock")
            queueCountBadge(title: "Done", count: viewModel.completedCount, color: .green, icon: "checkmark.circle.fill")
            if viewModel.failedCount > 0 {
                queueCountBadge(title: "Issues", count: viewModel.failedCount, color: .red, icon: "exclamationmark.circle.fill")
            }
        }
        .padding(.horizontal, 18)
        .padding(.vertical, 9)
        .background(Color(nsColor: .controlBackgroundColor).opacity(0.42))
    }

    private func queueCountBadge(title: String, count: Int, color: Color, icon: String) -> some View {
        HStack(spacing: 5) {
            Image(systemName: icon).font(.caption2.weight(.bold))
            Text("\(count)").font(.caption.weight(.bold)).contentTransition(.numericText())
            Text(title).font(.caption)
        }
        .foregroundStyle(color)
        .padding(.horizontal, 9)
        .padding(.vertical, 5)
        .background(color.opacity(0.095), in: Capsule())
        .animation(.snappy(duration: 0.24), value: count)
    }

    private var outputFolderLabel: String {
        if let custom = viewModel.customOutputFolder {
            return custom.lastPathComponent
        }
        return "Custom Folder…"
    }

    private var queueArea: some View {
        ZStack {
            if viewModel.jobs.isEmpty {
                emptyDropZone
            } else {
                ScrollView {
                    LazyVStack(spacing: 8) {
                        ForEach(viewModel.jobs) { job in
                            JobRowView(
                                job: job,
                                destinationURL: viewModel.previewOutputURL(for: job),
                                onEdit: { editingVideo = job },
                                onPreview: {
                                    viewModel.previewItem = PreviewItem(title: job.fileName, url: job.inputURL)
                                },
                                onReveal: { url in viewModel.revealInFinder(url) },
                                onShowLog: { viewModel.selectedLogJob = job },
                                onRemove: { viewModel.removeJob(job) }
                            )
                            .padding(.horizontal, 14)
                            .padding(.vertical, 10)
                            .background(
                                RoundedRectangle(cornerRadius: 12, style: .continuous)
                                    .fill(Color(nsColor: .controlBackgroundColor).opacity(0.65))
                            )
                            .overlay(
                                RoundedRectangle(cornerRadius: 12, style: .continuous)
                                    .strokeBorder(Color.primary.opacity(0.07), lineWidth: 1)
                            )
                            .transition(.asymmetric(
                                insertion: .move(edge: .bottom).combined(with: .opacity),
                                removal: .scale(scale: 0.96).combined(with: .opacity)
                            ))
                        }
                    }
                    .padding(16)
                    .animation(.snappy(duration: 0.28), value: viewModel.jobs.map(\.id))
                }
            }

            if isDropTargeted {
                RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .strokeBorder(Color.accentColor, style: StrokeStyle(lineWidth: 2.5, dash: [8, 6]))
                    .background(Color.accentColor.opacity(0.08).clipShape(RoundedRectangle(cornerRadius: 14)))
                    .overlay {
                        VStack(spacing: 8) {
                            Image(systemName: "arrow.down.doc.fill")
                                .font(.system(size: 34))
                                .foregroundStyle(Color.accentColor)
                            Text("Drop Videos or Folders to Add")
                                .font(.headline)
                        }
                    }
                    .padding(12)
                    .allowsHitTesting(false)
            }
        }
    }

    private var emptyDropZone: some View {
        VStack(spacing: 16) {
            ZStack {
                Circle()
                    .fill(Color.accentColor.opacity(0.12))
                    .frame(width: 84, height: 84)
                Image(systemName: "video.badge.plus")
                    .font(.system(size: 36, weight: .medium))
                    .foregroundStyle(Color.accentColor)
                    .scaleEffect(isDropTargeted ? 1.12 : 1)
                    .symbolEffect(.bounce, value: isDropTargeted)
                    .animation(.spring(response: 0.3, dampingFraction: 0.58), value: isDropTargeted)
            }

            VStack(spacing: 6) {
                Text("Drop MP4 or Any Video Files Here")
                    .font(.title3.weight(.semibold))

                Text("Supports MP4, MOV, MKV, AVI, WebM, M4V, FLV, WMV, TS, 3GP, MPG, and folders.")
                    .font(.callout)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: 460)
            }

            HStack(spacing: 12) {
                Button {
                    viewModel.openVideoPicker()
                } label: {
                    Label("Select Videos…", systemImage: "plus.circle.fill")
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)

                Button {
                    viewModel.openFolderPicker()
                } label: {
                    Label("Select Folder…", systemImage: "folder")
                }
                .buttonStyle(.bordered)
                .controlSize(.large)
            }
            .padding(.top, 4)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .padding(32)
        .background(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .strokeBorder(Color.secondary.opacity(0.22), style: StrokeStyle(lineWidth: 1.5, dash: [7, 5]))
                .background(Color(nsColor: .controlBackgroundColor).opacity(0.25).clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous)))
        )
        .padding(20)
    }

    private var footerBar: some View {
        HStack(spacing: 14) {
            if viewModel.isConverting {
                ProgressView(value: viewModel.overallProgress)
                    .progressViewStyle(.linear)
                    .frame(width: 180)
            }

            VStack(alignment: .leading, spacing: 2) {
                Text(viewModel.statusMessage ?? queueSummaryText)
                    .font(.callout)
                    .lineLimit(1)
                if !viewModel.jobs.isEmpty && viewModel.statusMessage != nil {
                    Text(queueSummaryText)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }

            Spacer()

            if viewModel.isConverting {
                Button(role: .destructive) {
                    viewModel.cancelConversion()
                } label: {
                    Label("Cancel", systemImage: "stop.fill")
                }
                .buttonStyle(.bordered)
                .controlSize(.large)
            } else {
                Button {
                    viewModel.startConversion()
                } label: {
                    Label(
                        viewModel.pendingCount > 0 ? "Convert \(viewModel.pendingCount) Video\(viewModel.pendingCount == 1 ? "" : "s")" : "Convert All",
                        systemImage: "play.fill"
                    )
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .disabled(viewModel.pendingCount == 0 || viewModel.ffmpegURL == nil)
            }
        }
        .padding(.horizontal, 18)
        .padding(.vertical, 12)
        .background(Color(nsColor: .windowBackgroundColor))
    }

    private var queueSummaryText: String {
        if viewModel.jobs.isEmpty {
            return "Ready — add videos, then configure each one in the queue"
        }
        return "\(viewModel.jobs.count) total • \(viewModel.completedCount) completed • \(viewModel.pendingCount) pending"
            + (viewModel.failedCount > 0 ? " • \(viewModel.failedCount) failed" : "")
    }

    private func handleDrop(providers: [NSItemProvider]) -> Bool {
        let fileURLType = UTType.fileURL.identifier
        var matched = false

        for provider in providers where provider.hasItemConformingToTypeIdentifier(fileURLType) {
            matched = true
            provider.loadItem(forTypeIdentifier: fileURLType, options: nil) { item, _ in
                let url: URL?
                if let data = item as? Data {
                    url = URL(dataRepresentation: data, relativeTo: nil)
                } else if let directURL = item as? URL {
                    url = directURL
                } else if let nsURL = item as? NSURL {
                    url = nsURL as URL
                } else {
                    url = nil
                }

                if let url {
                    Task { @MainActor in
                        viewModel.addURLs([url])
                    }
                }
            }
        }
        return matched
    }
}

private struct LaunchScreenView: View {
    @State private var logoFloats = false

    var body: some View {
        ZStack {
            LinearGradient(
                colors: [Color(red: 0.055, green: 0.09, blue: 0.17), Color(red: 0.09, green: 0.14, blue: 0.27)],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )

            Circle()
                .fill(Color.accentColor.opacity(0.22))
                .frame(width: 360, height: 360)
                .blur(radius: 90)
                .offset(x: 260, y: -190)

            VStack(spacing: 16) {
                if let logoURL = Bundle.main.url(forResource: "logo", withExtension: "png"),
                   let nsLogo = NSImage(contentsOf: logoURL) {
                    Image(nsImage: nsLogo)
                        .resizable()
                        .interpolation(.high)
                        .scaledToFit()
                        .frame(width: 138, height: 138)
                        .shadow(color: .black.opacity(0.28), radius: 24, y: 12)
                        .scaleEffect(logoFloats ? 1.0 : 0.94)
                        .offset(y: logoFloats ? -4 : 4)
                } else {
                    Image(systemName: "film.stack.fill")
                        .font(.system(size: 84))
                        .foregroundStyle(.white)
                }

                Text("PocketMedia Studio")
                    .font(.system(size: 28, weight: .bold, design: .rounded))
                    .foregroundStyle(.white)

                Text("Getting your media workspace ready")
                    .font(.system(size: 14, weight: .medium))
                    .foregroundStyle(.white.opacity(0.7))

                HStack(spacing: 5) {
                    Text("Built by Krishna")
                        .foregroundStyle(.white.opacity(0.6))
                    Text("·")
                        .foregroundStyle(.white.opacity(0.4))
                    Link("@krishna_shade", destination: URL(string: "https://www.instagram.com/krishna_shade/")!)
                        .foregroundStyle(.white.opacity(0.82))
                }
                .font(.system(size: 12, weight: .medium))

                ProgressView()
                    .controlSize(.small)
                    .tint(.white.opacity(0.88))
                    .padding(.top, 4)
            }
            .multilineTextAlignment(.center)
            .padding(48)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Color(red: 0.055, green: 0.09, blue: 0.17))
        .onAppear {
            withAnimation(.easeInOut(duration: 0.7).repeatForever(autoreverses: true)) {
                logoFloats = true
            }
        }
    }
}

private struct JobRowView: View {
    let job: VideoJob
    let destinationURL: URL
    let onEdit: () -> Void
    let onPreview: () -> Void
    let onReveal: (URL) -> Void
    let onShowLog: () -> Void
    let onRemove: () -> Void

    var body: some View {
        HStack(spacing: 12) {
            statusIcon

            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    Text(job.fileName)
                        .font(.body.weight(.medium))
                        .lineLimit(1)
                    Image(systemName: "arrow.right")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                    Text(destinationURL.lastPathComponent)
                        .font(.body)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }

                HStack(spacing: 10) {
                    Text(VideoFormatSupport.formatBytes(job.inputSizeBytes))
                    Text("•")
                    Text(VideoFormatSupport.formatDuration(job.durationSeconds))
                    Text("•")
                    Text(job.trimSummary)
                    Text("•")
                    Text(job.preset.rawValue)
                    Text("•")
                    Text(destinationURL.deletingLastPathComponent().path)
                        .lineLimit(1)
                        .truncationMode(.middle)
                }
                .font(.caption)
                .foregroundStyle(.secondary)

                if case .failed(let message) = job.status {
                    Text(message)
                        .font(.caption)
                        .foregroundStyle(.red)
                        .lineLimit(2)
                }
            }

            Spacer()

            statusAccessory

            Button {
                onEdit()
            } label: {
                Label("Options", systemImage: "slider.horizontal.3")
                    .font(.caption)
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .disabled(job.status.isConverting)
            .help("Set this video's format, trim range and output name")

            Button {
                onPreview()
            } label: {
                Image(systemName: "play.rectangle")
            }
            .buttonStyle(.borderless)
            .help("Preview Video")

            if !job.logOutput.isEmpty {
                Button {
                    onShowLog()
                } label: {
                    Image(systemName: "doc.text")
                }
                .buttonStyle(.borderless)
                .help("View FFmpeg Log")
            }

            if !job.status.isConverting {
                Button {
                    onRemove()
                } label: {
                    Image(systemName: "xmark.circle.fill")
                        .foregroundStyle(.secondary)
                }
                .buttonStyle(.borderless)
                .help("Remove from Queue")
            }
        }
        .padding(.vertical, 5)
    }

    @ViewBuilder
    private var statusIcon: some View {
        switch job.status {
        case .pending:
            Image(systemName: "clock")
                .foregroundStyle(.secondary)
                .frame(width: 22)
        case .converting:
            ProgressView()
                .controlSize(.small)
                .frame(width: 22)
        case .completed:
            Image(systemName: "checkmark.circle.fill")
                .foregroundStyle(.green)
                .frame(width: 22)
        case .failed:
            Image(systemName: "exclamationmark.triangle.fill")
                .foregroundStyle(.red)
                .frame(width: 22)
        case .cancelled:
            Image(systemName: "nosign")
                .foregroundStyle(.orange)
                .frame(width: 22)
        }
    }

    @ViewBuilder
    private var statusAccessory: some View {
        switch job.status {
        case .pending:
            Text("Pending")
                .font(.caption)
                .foregroundStyle(.secondary)
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(Color.secondary.opacity(0.12))
                .clipShape(Capsule())
        case .converting(let progress):
            HStack(spacing: 8) {
                ProgressView(value: progress)
                    .progressViewStyle(.linear)
                    .frame(width: 100)
                Text("\(Int((progress * 100).rounded()))%")
                    .font(.caption.monospacedDigit())
                    .frame(width: 36, alignment: .trailing)
            }
        case .completed(let outputURL, let outputSize):
            HStack(spacing: 8) {
                Text(VideoFormatSupport.formatBytes(outputSize))
                    .font(.caption)
                    .foregroundStyle(.secondary)
                Button {
                    onReveal(outputURL)
                } label: {
                    Label("Finder", systemImage: "magnifyingglass")
                        .font(.caption)
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
            }
        case .failed:
            Text("Failed")
                .font(.caption.weight(.medium))
                .foregroundStyle(.red)
        case .cancelled:
            Text("Cancelled")
                .font(.caption.weight(.medium))
                .foregroundStyle(.orange)
        }
    }
}

private struct JobOptionsSheet: View {
    @Environment(\.dismiss) private var dismiss
    @State private var job: VideoJob
    let onSave: (VideoJob) -> Void

    init(job: VideoJob, onSave: @escaping (VideoJob) -> Void) {
        _job = State(initialValue: job)
        self.onSave = onSave
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                Image(systemName: "film.stack")
                    .font(.title2)
                    .foregroundStyle(Color.accentColor)
                VStack(alignment: .leading, spacing: 3) {
                    Text("Video Options")
                        .font(.headline)
                    Text(job.fileName)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
                Spacer()
            }
            .padding(18)
            Divider()

            Form {
                Section("Output") {
                    TextField("Save as (name only)", text: $job.outputBaseName)
                    Picker("Format", selection: $job.preset) {
                        ForEach(ConversionPreset.allCases) { preset in
                            Text(preset.rawValue).tag(preset)
                        }
                    }
                    Text("Extension will be added automatically: \(job.preset.fileExtension)")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }

                Section("Clip Range") {
                    Picker("Range", selection: $job.trimMode) {
                        ForEach(VideoTrimMode.allCases) { mode in
                            Text(mode.rawValue).tag(mode)
                        }
                    }
                    if job.trimMode == .betweenTimes || job.trimMode == .fromTimeToEnd {
                        timeFields("From", minute: $job.trimStartMinute, second: $job.trimStartSecond)
                    }
                    if job.trimMode == .betweenTimes || job.trimMode == .startToTime {
                        timeFields("To", minute: $job.trimEndMinute, second: $job.trimEndSecond)
                    } else if job.trimMode == .fromTimeToEnd {
                        LabeledContent("End", value: "End of video")
                    }
                    Text("Enter minutes and seconds separately. Seconds must be 0–59.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }

                if job.preset == .yp3 {
                    Section("YP3 Detail") {
                        Picker("Detail", selection: $job.yp3Detail) {
                            ForEach(YP3DetailMode.allCases) { mode in
                                Text(mode.rawValue).tag(mode)
                            }
                        }
                    }
                } else if job.preset.isAudioOnly {
                    if job.preset.supportsAudioBitrate {
                        Section("Audio") {
                            Picker("Bitrate", selection: $job.audioBitrate) {
                                ForEach(AudioBitrate.allCases) { rate in
                                    Text(rate.displayName).tag(rate)
                                }
                            }
                        }
                    }
                } else {
                    Section("Video") {
                        Picker("Quality", selection: $job.quality) {
                            ForEach(VideoQuality.allCases) { quality in
                                Text(quality.rawValue).tag(quality)
                            }
                        }
                        Picker("Frame Rate", selection: $job.frameRate) {
                            ForEach(VideoFrameRate.allCases) { fps in
                                Text(fps.rawValue).tag(fps)
                            }
                        }
                        Picker("Rotation", selection: $job.rotation) {
                            ForEach(VideoRotation.allCases) { rotation in
                                Text(rotation.rawValue).tag(rotation)
                            }
                        }
                        if job.preset.supportsAudioBitrate {
                            Picker("Audio Bitrate", selection: $job.audioBitrate) {
                                ForEach(AudioBitrate.allCases) { rate in
                                    Text(rate.displayName).tag(rate)
                                }
                            }
                        }
                    }
                }

                Section("File Preview") {
                    LabeledContent("Output name", value: job.outputFileName)
                    LabeledContent("Clip", value: job.trimSummary)
                }
            }
            .formStyle(.grouped)

            Divider()
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }
                    .keyboardShortcut(.cancelAction)
                Button("Save Options") {
                    onSave(job)
                    dismiss()
                }
                .buttonStyle(.borderedProminent)
                .keyboardShortcut(.defaultAction)
            }
            .padding(16)
        }
        .frame(width: 570, height: 660)
    }

    private func timeFields(_ label: String, minute: Binding<Int>, second: Binding<Int>) -> some View {
        HStack(spacing: 7) {
            Text(label)
                .frame(width: 48, alignment: .leading)
            TextField("min", value: minute, format: .number)
                .textFieldStyle(.roundedBorder)
                .frame(width: 70)
            Text("min")
                .foregroundStyle(.secondary)
            TextField("sec", value: second, format: .number)
                .textFieldStyle(.roundedBorder)
                .frame(width: 70)
            Text("sec")
                .foregroundStyle(.secondary)
        }
    }
}

private struct LogSheetView: View {
    let job: VideoJob
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("FFmpeg Log — \(job.fileName)")
                    .font(.headline)
                Spacer()
                Button("Close") {
                    dismiss()
                }
                .keyboardShortcut(.cancelAction)
            }

            ScrollView {
                Text(job.logOutput.isEmpty ? "No log output captured." : job.logOutput)
                    .font(.system(.caption, design: .monospaced))
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(10)
            }
            .background(Color(nsColor: .textBackgroundColor))
            .clipShape(RoundedRectangle(cornerRadius: 8))
        }
        .padding(18)
        .frame(width: 640, height: 400)
    }
}

private struct OnlineSearchView: View {
    @Bindable var viewModel: ConverterViewModel

    private var searchPlaceholder: String {
        switch viewModel.onlineSource {
        case .youtube:
            return viewModel.searchFilter == .playlist
                ? "Enter playlist name or paste YouTube playlist URL…"
                : "Search YouTube or paste a YouTube playlist/video URL…"
        case .spotify:
            return "Paste a Spotify playlist link…"
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            // Toolbar: Active Platform + Filter + Save folder + Queue toggle
            HStack(spacing: 12) {
                Label(
                    viewModel.onlineSource == .youtube ? "YouTube Search & Playlists" : "Spotify Playlist Downloader",
                    systemImage: viewModel.onlineSource == .youtube ? "play.rectangle.fill" : "music.note.list"
                )
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(viewModel.onlineSource == .youtube ? Color.red : Color.green)

                Divider()
                    .frame(height: 18)

                if viewModel.onlineSource == .youtube {
                    HStack(spacing: 6) {
                        Text("Filter:")
                            .font(.caption.weight(.medium))
                            .foregroundStyle(.secondary)
                        Picker("Filter", selection: $viewModel.searchFilter) {
                            ForEach(SearchFilter.allCases) { f in
                                Text(f.rawValue).tag(f)
                            }
                        }
                        .pickerStyle(.segmented)
                        .frame(width: 260)
                    }
                }

                Spacer()

                HStack(spacing: 6) {
                    Text("Save to:")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                    Button {
                        viewModel.chooseYouTubeOutputFolder()
                    } label: {
                        Label(viewModel.youtubeOutputFolder.lastPathComponent, systemImage: "folder")
                    }
                    .buttonStyle(.bordered)
                    .help(viewModel.youtubeOutputFolder.path)
                }

                Button {
                    viewModel.showDownloadSidebar.toggle()
                } label: {
                    Label("Queue (\(viewModel.youtubeQueue.count))", systemImage: "sidebar.right")
                }
                .buttonStyle(.bordered)
            }
            .padding(.horizontal, 18)
            .padding(.vertical, 10)
            .background(Color(nsColor: .controlBackgroundColor).opacity(0.6))

            Divider()

            // Search input bar
            HStack(spacing: 10) {
                TextField(searchPlaceholder, text: $viewModel.youtubeQuery)
                    .textFieldStyle(.roundedBorder)
                    .onSubmit {
                        viewModel.searchYouTube()
                    }

                Button {
                    viewModel.searchYouTube()
                } label: {
                    if viewModel.isSearchingYouTube {
                        ProgressView()
                            .controlSize(.small)
                            .frame(width: 72)
                    } else {
                        Label(viewModel.onlineSource == .spotify ? "Load Playlist" : "Search",
                              systemImage: viewModel.onlineSource == .spotify ? "arrow.down.to.line" : "magnifyingglass")
                    }
                }
                .buttonStyle(.borderedProminent)
                .disabled(viewModel.isSearchingYouTube || viewModel.youtubeQuery.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
            .padding(.horizontal, 18)
            .padding(.vertical, 10)
            .background(Color(nsColor: .controlBackgroundColor).opacity(0.35))

            Divider()

            HStack(spacing: 0) {
                VStack(spacing: 0) {
                    if viewModel.isLoadingPreview {
                        HStack(spacing: 8) {
                            ProgressView()
                                .controlSize(.small)
                            Text("Preparing video preview…")
                                .font(.callout)
                            Spacer()
                        }
                        .padding(.horizontal, 18)
                        .padding(.vertical, 8)
                        .background(Color.accentColor.opacity(0.08))
                        Divider()
                    }

                    if let error = viewModel.youtubeErrorMessage {
                        HStack(spacing: 8) {
                            Image(systemName: "exclamationmark.triangle.fill")
                                .foregroundStyle(.orange)
                            Text(error)
                                .font(.callout)
                            Spacer()
                        }
                        .padding(.horizontal, 18)
                        .padding(.vertical, 10)
                        .background(Color.orange.opacity(0.1))
                        Divider()
                    } else if let notice = viewModel.youtubeInfoNotice {
                        HStack(spacing: 8) {
                            Image(systemName: "info.circle.fill")
                                .foregroundStyle(Color.accentColor)
                            Text(notice)
                                .font(.callout)
                            Spacer()
                        }
                        .padding(.horizontal, 18)
                        .padding(.vertical, 8)
                        .background(Color.accentColor.opacity(0.08))
                        Divider()
                    }

                    if !viewModel.youtubeResults.isEmpty && (viewModel.loadedPlaylistTitle != nil || viewModel.isDownloadingPlaylistZip || viewModel.completedPlaylistZipURL != nil) {
                        HStack(spacing: 12) {
                            Image(systemName: "archivebox.fill")
                                .foregroundStyle(Color.accentColor)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(viewModel.loadedPlaylistTitle ?? "Playlist")
                                    .font(.callout.weight(.semibold))
                                    .lineLimit(1)
                                if let status = viewModel.playlistZipStatus {
                                    Text(status)
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                        .lineLimit(1)
                                } else {
                                    Text("\(viewModel.youtubeResults.count) songs ready to download into \(YouTubeSearchResult.sanitizeFileName(viewModel.loadedPlaylistTitle ?? "Playlist")).zip")
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                }
                            }

                            Spacer()

                            if viewModel.isDownloadingPlaylistZip {
                                ProgressView(value: viewModel.playlistZipProgress)
                                    .progressViewStyle(.linear)
                                    .frame(width: 110)
                                Button("Cancel", role: .destructive) {
                                    viewModel.cancelPlaylistZip()
                                }
                                .buttonStyle(.bordered)
                            } else if let zipURL = viewModel.completedPlaylistZipURL {
                                Button {
                                    viewModel.revealInFinder(zipURL)
                                } label: {
                                    Label("Reveal ZIP", systemImage: "magnifyingglass")
                                }
                                .buttonStyle(.borderedProminent)
                            } else {
                                Button {
                                    viewModel.downloadLoadedPlaylistAsZip()
                                } label: {
                                    Label("Download All as ZIP", systemImage: "arrow.down.doc.fill")
                                }
                                .buttonStyle(.borderedProminent)
                            }
                        }
                        .padding(.horizontal, 18)
                        .padding(.vertical, 10)
                        .background(Color.accentColor.opacity(0.08))
                        Divider()
                    }

                    if viewModel.youtubeResults.isEmpty && !viewModel.isSearchingYouTube {
                        VStack(spacing: 14) {
                            ZStack {
                                Circle()
                                    .fill((viewModel.onlineSource == .spotify ? Color.green : Color.accentColor).opacity(0.12))
                                    .frame(width: 78, height: 78)
                                Image(systemName: viewModel.onlineSource == .spotify ? "music.note.list" : "play.rectangle.on.rectangle")
                                    .font(.system(size: 32, weight: .medium))
                                    .foregroundStyle(viewModel.onlineSource == .spotify ? Color.green : Color.accentColor)
                            }
                            if viewModel.onlineSource == .spotify {
                                Text("Download a Spotify Playlist")
                                    .font(.title3.weight(.semibold))
                                VStack(alignment: .leading, spacing: 6) {
                                    Label("Copy a public playlist link from Spotify.", systemImage: "1.circle.fill")
                                    Label("Paste it above and choose Load Playlist.", systemImage: "2.circle.fill")
                                    Label("Download Playlist ZIP to save tracks in order.", systemImage: "3.circle.fill")
                                }
                                .font(.callout)
                                .padding(14)
                                .background(
                                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                                        .fill(Color(nsColor: .controlBackgroundColor).opacity(0.75))
                                )
                                .overlay(
                                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                                        .strokeBorder(Color.green.opacity(0.25), lineWidth: 1)
                                )
                            } else {
                                Text("Search YouTube Videos, Artists & Playlists")
                                    .font(.title3.weight(.semibold))
                                Text("Pick a filter (All, Artist, Videos, Playlist) or paste a YouTube playlist link to download tracks or a full .zip archive.")
                                    .font(.callout)
                                    .foregroundStyle(.secondary)
                                    .multilineTextAlignment(.center)
                                    .frame(maxWidth: 500)
                            }
                        }
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                        .padding(32)
                    } else {
                        ScrollView {
                            LazyVStack(spacing: 8) {
                                ForEach(Array(viewModel.youtubeResults.enumerated()), id: \.element.id) { index, result in
                                    HStack(spacing: 8) {
                                        if viewModel.onlineSource == .spotify {
                                            Text(String(format: "%02d", index + 1))
                                                .font(.caption.monospacedDigit().weight(.semibold))
                                                .foregroundStyle(.secondary)
                                                .frame(width: 28, alignment: .trailing)
                                        }
                                        YouTubeResultRow(
                                            result: result,
                                            state: viewModel.youtubeStates[result.id] ?? .idle,
                                            isLoadingPreview: viewModel.isLoadingPreview,
                                            onPreview: { viewModel.previewYouTubeResult(result) },
                                            onOpenPlaylist: { viewModel.openPlaylist(result) },
                                            onDownload: { viewModel.downloadPickerResult = result },
                                            onReveal: { url in viewModel.revealInFinder(url) }
                                        )
                                    }
                                    .padding(.horizontal, 14)
                                    .padding(.vertical, 10)
                                    .background(
                                        RoundedRectangle(cornerRadius: 12, style: .continuous)
                                            .fill(Color(nsColor: .controlBackgroundColor).opacity(0.65))
                                    )
                                    .overlay(
                                        RoundedRectangle(cornerRadius: 12, style: .continuous)
                                            .strokeBorder(Color.primary.opacity(0.07), lineWidth: 1)
                                    )
                                }

                                HStack {
                                    Text("Showing \(viewModel.youtubeResults.count) results")
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                    Spacer()
                                    if viewModel.canLoadMoreResults {
                                        Button {
                                            viewModel.loadMoreSearchResults()
                                        } label: {
                                            if viewModel.isLoadingMoreResults {
                                                ProgressView()
                                                    .controlSize(.small)
                                                    .frame(width: 90)
                                            } else {
                                                Label("Load More (+100)", systemImage: "plus.circle")
                                            }
                                        }
                                        .buttonStyle(.borderedProminent)
                                        .disabled(viewModel.isLoadingMoreResults)
                                    }
                                }
                                .padding(.top, 6)
                            }
                            .padding(14)
                        }
                    }
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)

                if viewModel.showDownloadSidebar {
                    Divider()
                    YouTubeDownloadSidebar(viewModel: viewModel)
                        .frame(width: 280)
                }
            }
        }
    }
}

private struct YouTubeDownloadSidebar: View {
    @Bindable var viewModel: ConverterViewModel

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Label("Downloads", systemImage: "arrow.down.circle")
                    .font(.headline)
                Spacer()
                if !viewModel.youtubeQueue.isEmpty {
                    Button("Clear Done") {
                        viewModel.clearCompletedYouTubeDownloads()
                    }
                    .buttonStyle(.borderless)
                    .font(.caption)
                }
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 10)
            .background(Color(nsColor: .controlBackgroundColor).opacity(0.5))

            Divider()

            if viewModel.youtubeQueue.isEmpty {
                VStack(spacing: 8) {
                    Image(systemName: "tray")
                        .font(.system(size: 28, weight: .light))
                        .foregroundStyle(.secondary)
                    Text("No downloads yet")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                    Text("Click Download on any video to queue it here.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .padding(16)
            } else {
                List {
                    ForEach(viewModel.youtubeQueue) { job in
                        VStack(alignment: .leading, spacing: 6) {
                            HStack(alignment: .top, spacing: 6) {
                                Text(job.result.title)
                                    .font(.caption.weight(.medium))
                                    .lineLimit(2)
                                Spacer()
                                Button {
                                    viewModel.cancelYouTubeDownload(id: job.id)
                                } label: {
                                    Image(systemName: "xmark.circle.fill")
                                        .foregroundStyle(.secondary)
                                }
                                .buttonStyle(.borderless)
                                .help("Remove / Cancel")
                            }

                            switch job.state {
                            case .idle, .queued:
                                Text("Queued")
                                    .font(.caption2)
                                    .foregroundStyle(.secondary)
                            case .downloading(let p):
                                ProgressView(value: p)
                                    .progressViewStyle(.linear)
                                Text("Downloading \(Int((p * 100).rounded()))%")
                                    .font(.caption2.monospacedDigit())
                                    .foregroundStyle(.secondary)
                            case .converting(let p):
                                ProgressView(value: p)
                                    .progressViewStyle(.linear)
                                Text("Converting \(Int((p * 100).rounded()))%")
                                    .font(.caption2.monospacedDigit())
                                    .foregroundStyle(.secondary)
                            case .completed(let url, let size):
                                HStack {
                                    Label(VideoFormatSupport.formatBytes(size), systemImage: "checkmark.circle.fill")
                                        .font(.caption2)
                                        .foregroundStyle(.green)
                                    Spacer()
                                    Button("Finder") {
                                        viewModel.revealInFinder(url)
                                    }
                                    .buttonStyle(.bordered)
                                    .controlSize(.mini)
                                }
                            case .failed(let msg):
                                Text(msg)
                                    .font(.caption2)
                                    .foregroundStyle(.red)
                                    .lineLimit(2)
                            }
                        }
                        .padding(.vertical, 4)
                    }
                }
                .listStyle(.plain)
            }
        }
        .background(Color(nsColor: .windowBackgroundColor))
    }
}

private struct YouTubeResultRow: View {
    let result: YouTubeSearchResult
    let state: YouTubeDownloadState
    let isLoadingPreview: Bool
    let onPreview: () -> Void
    let onOpenPlaylist: () -> Void
    let onDownload: () -> Void
    let onReveal: (URL) -> Void

    var body: some View {
        HStack(spacing: 14) {
            ZStack(alignment: .bottomTrailing) {
                AsyncImage(url: result.thumbnailURL) { phase in
                    switch phase {
                    case .success(let image):
                        image
                            .resizable()
                            .aspectRatio(contentMode: .fill)
                    case .failure:
                        Rectangle()
                            .fill(Color.secondary.opacity(0.15))
                            .overlay {
                                Image(systemName: result.isPlaylist ? "music.note.list" : "film")
                                    .foregroundStyle(.secondary)
                            }
                    default:
                        Rectangle()
                            .fill(Color.secondary.opacity(0.1))
                            .overlay {
                                ProgressView()
                                    .controlSize(.small)
                            }
                    }
                }
                .frame(width: 128, height: 72)
                .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))

                if result.isPlaylist {
                    Text("PLAYLIST")
                        .font(.caption2.weight(.bold))
                        .foregroundStyle(.white)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Color.accentColor.opacity(0.9))
                        .clipShape(RoundedRectangle(cornerRadius: 4))
                        .padding(4)
                } else if let duration = result.durationSeconds {
                    Text(VideoFormatSupport.formatDuration(duration))
                        .font(.caption2.monospacedDigit().weight(.semibold))
                        .foregroundStyle(.white)
                        .padding(.horizontal, 5)
                        .padding(.vertical, 2)
                        .background(Color.black.opacity(0.75))
                        .clipShape(RoundedRectangle(cornerRadius: 4))
                        .padding(4)
                }
            }

            VStack(alignment: .leading, spacing: 4) {
                Text(result.title)
                    .font(.body.weight(.medium))
                    .lineLimit(2)

                Text(result.channel)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }

            Spacer()

            if result.isPlaylist {
                Button {
                    onOpenPlaylist()
                } label: {
                    Label("Open Playlist", systemImage: "list.bullet.rectangle")
                }
                .buttonStyle(.borderedProminent)
            } else {
                Button {
                    onPreview()
                } label: {
                    Label("Preview", systemImage: "play.rectangle")
                }
                .buttonStyle(.bordered)
                .disabled(isLoadingPreview)
                .help("Preview before downloading")

                actionView
            }
        }
        .padding(.vertical, 6)
    }

    @ViewBuilder
    private var actionView: some View {
        switch state {
        case .idle:
            Button {
                onDownload()
            } label: {
                Label("Download", systemImage: "arrow.down.circle.fill")
            }
            .buttonStyle(.borderedProminent)
        case .queued:
            Text("Queued")
                .font(.caption.weight(.medium))
                .foregroundStyle(.secondary)
                .padding(.horizontal, 10)
                .padding(.vertical, 4)
                .background(Color.secondary.opacity(0.12))
                .clipShape(Capsule())
        case .downloading(let progress):
            VStack(alignment: .trailing, spacing: 4) {
                ProgressView(value: progress)
                    .progressViewStyle(.linear)
                    .frame(width: 110)
                Text("Downloading \(Int((progress * 100).rounded()))%")
                    .font(.caption2.monospacedDigit())
                    .foregroundStyle(.secondary)
            }
        case .converting(let progress):
            VStack(alignment: .trailing, spacing: 4) {
                ProgressView(value: progress)
                    .progressViewStyle(.linear)
                    .frame(width: 110)
                Text("Converting \(Int((progress * 100).rounded()))%")
                    .font(.caption2.monospacedDigit())
                    .foregroundStyle(.secondary)
            }
        case .completed(let outputURL, let outputSize):
            HStack(spacing: 8) {
                VStack(alignment: .trailing, spacing: 2) {
                    Label("Ready", systemImage: "checkmark.circle.fill")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(.green)
                    Text(VideoFormatSupport.formatBytes(outputSize))
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                }
                Button {
                    onReveal(outputURL)
                } label: {
                    Label("Finder", systemImage: "magnifyingglass")
                        .font(.caption)
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
            }
        case .failed(let message):
            VStack(alignment: .trailing, spacing: 4) {
                Button {
                    onDownload()
                } label: {
                    Label("Retry", systemImage: "arrow.clockwise")
                        .font(.caption)
                }
                .buttonStyle(.bordered)
                Text(message)
                    .font(.caption2)
                    .foregroundStyle(.red)
                    .lineLimit(2)
                    .frame(maxWidth: 160, alignment: .trailing)
            }
        }
    }
}

private struct DownloadOptionsSheet: View {
    let result: YouTubeSearchResult
    @Bindable var viewModel: ConverterViewModel
    @Environment(\.dismiss) private var dismiss

    @State private var preset: ConversionPreset
    @State private var bitrate: AudioBitrate
    @State private var frameRate: VideoFrameRate

    init(result: YouTubeSearchResult, viewModel: ConverterViewModel) {
        self.result = result
        self.viewModel = viewModel
        _preset = State(initialValue: viewModel.selectedPreset)
        _bitrate = State(initialValue: viewModel.selectedAudioBitrate)
        _frameRate = State(initialValue: viewModel.selectedFrameRate)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(spacing: 12) {
                AsyncImage(url: result.thumbnailURL) { phase in
                    if case .success(let image) = phase {
                        image.resizable().aspectRatio(contentMode: .fill)
                    } else {
                        Color.secondary.opacity(0.15)
                    }
                }
                .frame(width: 96, height: 54)
                .clipShape(RoundedRectangle(cornerRadius: 8))

                VStack(alignment: .leading, spacing: 4) {
                    Text("Download Options")
                        .font(.headline)
                    Text(result.title)
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .lineLimit(2)
                }
            }

            Divider()

            Form {
                Picker("Format & Resolution:", selection: $preset) {
                    ForEach(ConversionPreset.allCases) { p in
                        Text(p.rawValue).tag(p)
                    }
                }

                if !preset.isAudioOnly && preset != .yp3 {
                    Picker("Frame Rate (FPS):", selection: $frameRate) {
                        ForEach(VideoFrameRate.allCases) { fps in
                            Text(fps.rawValue).tag(fps)
                        }
                    }
                }

                if preset.supportsAudioBitrate {
                    Picker("Audio Bitrate:", selection: $bitrate) {
                        ForEach(AudioBitrate.allCases) { rate in
                            Text(rate.displayName).tag(rate)
                        }
                    }
                }
            }
            .formStyle(.grouped)

            HStack {
                Text("Output: \(preset.outputFileName(forBaseName: result.sanitizedFileBaseName))")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                Spacer()
                Button("Cancel") {
                    dismiss()
                }
                .keyboardShortcut(.cancelAction)

                Button {
                    viewModel.selectedPreset = preset
                    viewModel.selectedAudioBitrate = bitrate
                    viewModel.selectedFrameRate = frameRate
                    viewModel.downloadYouTubeItem(result, preset: preset, bitrate: bitrate, frameRate: frameRate)
                    dismiss()
                } label: {
                    Label("Start Download", systemImage: "arrow.down.circle.fill")
                }
                .buttonStyle(.borderedProminent)
                .keyboardShortcut(.defaultAction)
            }
        }
        .padding(20)
        .frame(width: 480)
    }
}

private struct VideoPreviewSheet: View {
    let item: PreviewItem
    @Environment(\.dismiss) private var dismiss
    @State private var player: AVPlayer
    @State private var videoSize: CGSize = CGSize(width: 720, height: 480)
    @State private var resolutionLabel: String = ""
    @State private var fpsLabel: String = ""

    init(item: PreviewItem) {
        self.item = item
        _player = State(initialValue: AVPlayer(url: item.url))
    }

    private var displaySize: CGSize {
        let screenFrame = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let maxWidth = max(480, screenFrame.width - 120)
        let maxHeight = max(360, screenFrame.height - 160)

        let w = max(videoSize.width, 320)
        let h = max(videoSize.height, 240)
        let scale = min(1.0, min(maxWidth / w, maxHeight / h))
        return CGSize(width: (w * scale).rounded(), height: (h * scale).rounded())
    }

    private func skip(seconds: Double) {
        let current = player.currentTime().seconds
        guard current.isFinite else { return }
        let target = CMTime(seconds: max(0, current + seconds), preferredTimescale: 600)
        player.seek(to: target, toleranceBefore: .zero, toleranceAfter: .zero)
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 10) {
                Text(item.title)
                    .font(.headline)
                    .lineLimit(1)
                if !resolutionLabel.isEmpty {
                    Text(resolutionLabel)
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(.secondary)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 2)
                        .background(Color.secondary.opacity(0.12))
                        .clipShape(Capsule())
                }
                if !fpsLabel.isEmpty {
                    Text(fpsLabel)
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(.secondary)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 2)
                        .background(Color.secondary.opacity(0.12))
                        .clipShape(Capsule())
                }
                Spacer()
                Button {
                    skip(seconds: -10)
                } label: {
                    Label("10s", systemImage: "gobackward.10")
                }
                .buttonStyle(.bordered)
                .controlSize(.small)

                Button {
                    skip(seconds: 10)
                } label: {
                    Label("10s", systemImage: "goforward.10")
                }
                .buttonStyle(.bordered)
                .controlSize(.small)

                Button("Done") {
                    player.pause()
                    dismiss()
                }
                .keyboardShortcut(.cancelAction)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 12)

            Divider()

            NativeAVPlayerView(player: player)
                .frame(width: displaySize.width, height: displaySize.height)
                .onAppear {
                    player.play()
                }
                .onDisappear {
                    player.pause()
                }
        }
        .task {
            let asset = AVURLAsset(url: item.url)
            if let track = try? await asset.loadTracks(withMediaType: .video).first {
                if let natural = try? await track.load(.naturalSize),
                   let transform = try? await track.load(.preferredTransform) {
                    let transformed = natural.applying(transform)
                    let actual = CGSize(width: abs(transformed.width), height: abs(transformed.height))
                    if actual.width > 0 && actual.height > 0 {
                        videoSize = actual
                        resolutionLabel = "\(Int(actual.width)) × \(Int(actual.height))"
                    }
                }
                if let fps = try? await track.load(.nominalFrameRate), fps > 0 {
                    fpsLabel = "\(Int(fps.rounded())) FPS"
                }
            }
        }
    }
}

private struct NativeAVPlayerView: NSViewRepresentable {
    let player: AVPlayer

    func makeNSView(context: Context) -> AVPlayerView {
        let view = AVPlayerView()
        view.controlsStyle = .inline
        view.showsFullScreenToggleButton = true
        view.player = player
        return view
    }

    func updateNSView(_ nsView: AVPlayerView, context: Context) {
        if nsView.player !== player {
            nsView.player = player
        }
    }
}

private struct QuickStartGuideSheet: View {
    @Binding var hasSeenGuide: Bool
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(spacing: 12) {
                if let logoURL = Bundle.main.url(forResource: "logo", withExtension: "png"),
                   let nsLogo = NSImage(contentsOf: logoURL) {
                    Image(nsImage: nsLogo)
                        .resizable()
                        .interpolation(.high)
                        .aspectRatio(contentMode: .fit)
                        .frame(width: 48, height: 48)
                }
                VStack(alignment: .leading, spacing: 2) {
                    Text("Welcome to PocketMedia Studio")
                        .font(.title2.weight(.bold))
                    Text("Quick Start Guide for YP3, HD/4K Video & Playlist Downloads")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                }
                Spacer()
            }

            Divider()

            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    guideCard(
                        icon: "desktopcomputer",
                        color: .blue,
                        title: "1. From Computer",
                        body: "Drag & drop videos or folders (MP4, MOV, MKV, AVI, WebM, etc.). Pick your output format (YP3 128×160 AVI, 360p–4K MP4, 30/60 FPS, or MP3/M4A/WAV) and click Convert."
                    )
                    guideCard(
                        icon: "play.rectangle.fill",
                        color: .red,
                        title: "2. YouTube Tab",
                        body: "Search videos, artists, or playlists using the Filter bar (All, Artist, Videos, Playlist) and load 100+ results with Load More. Preview any video at original resolution or paste a YouTube playlist URL to download all songs into a .zip."
                    )
                    guideCard(
                        icon: "music.note.list",
                        color: .green,
                        title: "3. Spotify Tab",
                        body: "Paste a public Spotify playlist link to fetch all tracks in order and download them into a named .zip archive."
                    )
                    guideCard(
                        icon: "slider.horizontal.3",
                        color: .purple,
                        title: "4. Format Picker & Side Queue",
                        body: "Click Download on any search result to pick YP3, 360p–4K, 60 FPS, or Audio-Only bitrates (96–320 kbps). Keep adding items while the right-hand Downloads bar converts them in the background."
                    )
                }
            }

            Divider()

            HStack {
                Toggle("Show guide on startup", isOn: Binding(
                    get: { !hasSeenGuide },
                    set: { hasSeenGuide = !$0 }
                ))
                Spacer()
                Button("Get Started") {
                    hasSeenGuide = true
                    dismiss()
                }
                .buttonStyle(.borderedProminent)
                .keyboardShortcut(.defaultAction)
            }
        }
        .padding(22)
        .frame(width: 620, height: 500)
    }

    private func guideCard(icon: String, color: Color, title: String, body: String) -> some View {
        HStack(alignment: .top, spacing: 12) {
            ZStack {
                RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .fill(color.opacity(0.14))
                    .frame(width: 38, height: 38)
                Image(systemName: icon)
                    .font(.system(size: 17, weight: .semibold))
                    .foregroundStyle(color)
            }
            VStack(alignment: .leading, spacing: 4) {
                Text(title)
                    .font(.headline)
                Text(body)
                    .font(.callout)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .fill(Color(nsColor: .controlBackgroundColor).opacity(0.65))
        )
    }
}
