import Foundation

struct SpotifyService: Sendable {
    private static func directSession(timeout: TimeInterval = 12) -> URLSession {
        let config = URLSessionConfiguration.ephemeral
        config.connectionProxyDictionary = [:]
        config.timeoutIntervalForRequest = timeout
        config.timeoutIntervalForResource = timeout + 5
        return URLSession(configuration: config)
    }

    private static func extractPlaylistID(from input: String) -> String? {
        let value = input.trimmingCharacters(in: .whitespacesAndNewlines)
        if value.lowercased().hasPrefix("spotify:playlist:") {
            let id = String(value.dropFirst("spotify:playlist:".count)).split(separator: "?").first.map(String.init)
            return id.flatMap { $0.range(of: #"^[A-Za-z0-9]+$"#, options: .regularExpression) == nil ? nil : $0 }
        }
        guard let url = URLComponents(string: value),
              url.host?.lowercased() == "open.spotify.com" else { return nil }
        let parts = url.path.split(separator: "/").map(String.init)
        guard parts.count >= 2, parts[0].lowercased() == "playlist" else { return nil }
        return parts[1].range(of: #"^[A-Za-z0-9]+$"#, options: .regularExpression) == nil ? nil : parts[1]
    }

    static func fetchPlaylist(urlOrURI: String) async throws -> PlaylistFetchResult {
        guard let id = extractPlaylistID(from: urlOrURI) else {
            throw YouTubeError.searchFailed("Paste a Spotify playlist link to load its tracks.")
        }
        return try await fetchViaEmbed(id: id)
    }

    private static func fetchViaEmbed(id: String) async throws -> PlaylistFetchResult {
        guard let url = URL(string: "https://open.spotify.com/embed/playlist/\(id)") else {
            throw YouTubeError.searchFailed("Invalid Spotify playlist link.")
        }
        var request = URLRequest(url: url)
        request.setValue("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36", forHTTPHeaderField: "User-Agent")
        let (data, response) = try await directSession().data(for: request)
        guard let http = response as? HTTPURLResponse, http.statusCode == 200,
              let html = String(data: data, encoding: .utf8),
              let startRange = html.range(of: "<script id=\"__NEXT_DATA__\" type=\"application/json\">"),
              let endRange = html.range(of: "</script>", range: startRange.upperBound..<html.endIndex) else {
            throw YouTubeError.searchFailed("Could not load this Spotify playlist. Check the link and make sure it is public.")
        }
        let jsonStr = String(html[startRange.upperBound..<endRange.lowerBound])
        guard let jsonData = jsonStr.data(using: .utf8),
              let root = try? JSONSerialization.jsonObject(with: jsonData) as? [String: Any],
              let props = root["props"] as? [String: Any],
              let pageProps = props["pageProps"] as? [String: Any],
              let state = pageProps["state"] as? [String: Any],
              let dataObj = state["data"] as? [String: Any],
              let entity = dataObj["entity"] as? [String: Any] else {
            throw YouTubeError.searchFailed("Could not read tracks from this Spotify playlist.")
        }
        let title = (entity["name"] as? String) ?? (entity["title"] as? String) ?? "Spotify Playlist"
        var coverURL: URL?
        if let coverArt = entity["coverArt"] as? [String: Any],
           let sources = coverArt["sources"] as? [[String: Any]],
           let urlStr = sources.first?["url"] as? String {
            coverURL = URL(string: urlStr)
        }
        let trackList = (entity["trackList"] as? [[String: Any]]) ?? []
        let items = trackList.enumerated().map { idx, track -> YouTubeSearchResult in
            let name = (track["title"] as? String) ?? "Track \(idx + 1)"
            let artist = (track["subtitle"] as? String) ?? "Spotify"
            let duration = track["duration"] as? Double
            let uri = (track["uri"] as? String) ?? "spotify_playlist_\(id)_\(idx)"
            return YouTubeSearchResult(
                id: "\(uri.replacingOccurrences(of: ":", with: "_"))_\(idx)",
                title: "\(name) — \(artist)", channel: artist,
                durationSeconds: duration.map { $0 / 1000 }, thumbnailURL: coverURL,
                webpageURL: URL(string: "https://open.spotify.com/playlist/\(id)")!,
                searchFallbackQuery: "\(name) \(artist) official audio"
            )
        }
        guard !items.isEmpty else {
            throw YouTubeError.searchFailed("No tracks found. The Spotify playlist may be empty or private.")
        }
        return PlaylistFetchResult(title: title, items: items)
    }

    static func createZipArchive(sourceFolder: URL, destinationZipURL: URL) async throws {
        try await Task.detached(priority: .userInitiated) {
            let parent = destinationZipURL.deletingLastPathComponent()
            try FileManager.default.createDirectory(at: parent, withIntermediateDirectories: true)
            if FileManager.default.fileExists(atPath: destinationZipURL.path) {
                try FileManager.default.removeItem(at: destinationZipURL)
            }
            let process = Process()
            process.executableURL = URL(fileURLWithPath: "/usr/bin/ditto")
            process.arguments = ["-c", "-k", "--sequesterRsrc", "--keepParent", sourceFolder.path, destinationZipURL.path]
            let errPipe = Pipe()
            process.standardError = errPipe
            try process.run()
            process.waitUntilExit()
            if process.terminationStatus != 0 {
                let err = String(data: errPipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
                throw YouTubeError.downloadFailed("ZIP creation failed: \(err)")
            }
        }.value
    }
}
