import Foundation

struct SpotifyService: Sendable {
    private static func directSession(timeout: TimeInterval = 12) -> URLSession {
        let config = URLSessionConfiguration.ephemeral
        config.connectionProxyDictionary = [:]
        config.timeoutIntervalForRequest = timeout
        config.timeoutIntervalForResource = timeout + 5
        return URLSession(configuration: config)
    }

    static func isSpotifyURL(_ input: String) -> Bool {
        let lower = input.lowercased()
        return lower.contains("open.spotify.com/") || lower.hasPrefix("spotify:")
    }

    static func isDeezerPlaylistURL(_ input: String) -> Bool {
        input.lowercased().contains("deezer.com/playlist/")
    }

    static func extractSpotifyResource(from input: String) -> (kind: String, id: String)? {
        let trimmed = input.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.lowercased().hasPrefix("spotify:") {
            let parts = trimmed.split(separator: ":").map(String.init)
            if parts.count >= 3 {
                return (parts[1].lowercased(), parts[2])
            }
        }
        guard let url = URL(string: trimmed) else { return nil }
        let pathComponents = url.pathComponents.filter { $0 != "/" }
        for idx in 0..<pathComponents.count {
            let segment = pathComponents[idx].lowercased()
            if (segment == "playlist" || segment == "album" || segment == "track"),
               idx + 1 < pathComponents.count {
                return (segment, pathComponents[idx + 1])
            }
        }
        return nil
    }

    static func fetchPlaylistOrAlbum(urlOrURI: String) async throws -> PlaylistFetchResult {
        if isDeezerPlaylistURL(urlOrURI),
           let id = URL(string: urlOrURI)?.lastPathComponent {
            return try await fetchDeezerPlaylist(id: id)
        }

        guard let resource = extractSpotifyResource(from: urlOrURI),
              resource.kind == "playlist" || resource.kind == "album" else {
            throw YouTubeError.searchFailed("Unsupported playlist URL. Paste a Spotify playlist or album link.")
        }

        return try await fetchViaEmbed(kind: resource.kind, id: resource.id)
    }

    static func searchTracks(
        query: String,
        filter: SearchFilter = .all,
        ytDlpURL: URL?,
        index: Int = 0
    ) async throws -> (items: [YouTubeSearchResult], notice: String?) {
        let trimmed = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return ([], nil) }

        if filter == .playlist {
            if isSpotifyURL(trimmed) || isDeezerPlaylistURL(trimmed) {
                let pl = try await fetchPlaylistOrAlbum(urlOrURI: trimmed)
                return (pl.items, nil)
            }
            let playlists = (try? await searchDeezerPlaylists(query: trimmed, index: index)) ?? []
            if !playlists.isEmpty {
                return (playlists, nil)
            }
            if let ytDlpURL {
                let ytPlaylists = try await YouTubeService.search(
                    ytDlpURL: ytDlpURL,
                    query: trimmed,
                    filter: .playlist,
                    start: index + 1,
                    end: index + 100
                )
                return (ytPlaylists, nil)
            }
            throw YouTubeError.searchFailed("No playlists found for \"\(trimmed)\".")
        }

        if filter == .videos {
            if let ytDlpURL {
                let ytVideos = try await YouTubeService.search(
                    ytDlpURL: ytDlpURL,
                    query: "\(trimmed) official music video",
                    filter: .videos,
                    start: index + 1,
                    end: index + 100
                )
                return (ytVideos, nil)
            }
        }

        // 1. Key-free Deezer Public Music Catalog (100 results per page + pagination)
        let deezerQuery = filter == .artist ? "artist:\"\(trimmed)\"" : trimmed
        let deezerTracks = (try? await searchDeezerTracks(query: deezerQuery, index: index)) ?? []
        if !deezerTracks.isEmpty {
            return (deezerTracks, nil)
        }

        // 2. Fallback to iTunes Music Catalog Search (first page)
        if index == 0 {
            let itunesTracks = (try? await searchITunesMusic(query: trimmed)) ?? []
            if !itunesTracks.isEmpty {
                return (itunesTracks, nil)
            }
        }

        // 3. Fallback to YouTube Music / yt-dlp search
        if let ytDlpURL {
            let ytItems = try await YouTubeService.search(
                ytDlpURL: ytDlpURL,
                query: "\(trimmed) audio",
                filter: filter,
                start: index + 1,
                end: index + 100
            )
            if !ytItems.isEmpty {
                return (ytItems, nil)
            }
        }

        throw YouTubeError.searchFailed("No results found for \"\(trimmed)\".")
    }

    // MARK: - Deezer Public Music API (No API key required)

    private static func searchDeezerTracks(query: String, index: Int) async throws -> [YouTubeSearchResult] {
        var components = URLComponents(string: "https://api.deezer.com/search")
        components?.queryItems = [
            URLQueryItem(name: "q", value: query),
            URLQueryItem(name: "limit", value: "100"),
            URLQueryItem(name: "index", value: "\(index)")
        ]
        guard let url = components?.url else { return [] }
        let (data, response) = try await directSession(timeout: 10).data(from: url)
        guard let http = response as? HTTPURLResponse, http.statusCode == 200,
              let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let rows = json["data"] as? [[String: Any]] else {
            return []
        }
        return rows.compactMap { parseDeezerTrack($0) }
    }

    private static func searchDeezerPlaylists(query: String, index: Int) async throws -> [YouTubeSearchResult] {
        var components = URLComponents(string: "https://api.deezer.com/search/playlist")
        components?.queryItems = [
            URLQueryItem(name: "q", value: query),
            URLQueryItem(name: "limit", value: "100"),
            URLQueryItem(name: "index", value: "\(index)")
        ]
        guard let url = components?.url else { return [] }
        let (data, response) = try await directSession(timeout: 10).data(from: url)
        guard let http = response as? HTTPURLResponse, http.statusCode == 200,
              let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let rows = json["data"] as? [[String: Any]] else {
            return []
        }
        return rows.compactMap { pl -> YouTubeSearchResult? in
            guard let id = pl["id"] as? Int,
                  let title = pl["title"] as? String else { return nil }
            let user = (pl["user"] as? [String: Any])?["name"] as? String ?? "Music Playlist"
            let nbTracks = pl["nb_tracks"] as? Int
            let channelLabel = nbTracks != nil ? "\(user) • \(nbTracks!) tracks" : user
            let picStr = (pl["picture_medium"] as? String) ?? (pl["picture"] as? String)
            let linkStr = (pl["link"] as? String) ?? "https://www.deezer.com/playlist/\(id)"
            return YouTubeSearchResult(
                id: "dz_pl_\(id)",
                title: title,
                channel: channelLabel,
                durationSeconds: nil,
                thumbnailURL: picStr.flatMap { URL(string: $0) },
                webpageURL: URL(string: linkStr) ?? URL(string: "https://www.deezer.com/playlist/\(id)")!,
                isPlaylist: true
            )
        }
    }

    private static func fetchDeezerPlaylist(id: String) async throws -> PlaylistFetchResult {
        guard let url = URL(string: "https://api.deezer.com/playlist/\(id)") else {
            throw YouTubeError.searchFailed("Invalid playlist ID.")
        }
        let (data, response) = try await directSession(timeout: 12).data(from: url)
        guard let http = response as? HTTPURLResponse, http.statusCode == 200,
              let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw YouTubeError.searchFailed("Could not fetch playlist tracks.")
        }
        let title = (json["title"] as? String) ?? "Playlist"
        let tracksData = ((json["tracks"] as? [String: Any])?["data"] as? [[String: Any]]) ?? []
        let items = tracksData.compactMap { parseDeezerTrack($0) }
        if items.isEmpty {
            throw YouTubeError.searchFailed("No tracks found in this playlist.")
        }
        return PlaylistFetchResult(title: title, items: items)
    }

    private static func parseDeezerTrack(_ track: [String: Any]) -> YouTubeSearchResult? {
        guard let id = track["id"] as? Int,
              let title = track["title"] as? String else { return nil }
        let artist = ((track["artist"] as? [String: Any])?["name"] as? String) ?? "Artist"
        let duration = track["duration"] as? Double
        let album = track["album"] as? [String: Any]
        let thumbStr = (album?["cover_medium"] as? String) ?? (album?["cover"] as? String)
        let previewStr = track["preview"] as? String
        let linkStr = (track["link"] as? String) ?? "https://www.deezer.com/track/\(id)"
        return YouTubeSearchResult(
            id: "dz_\(id)",
            title: "\(title) — \(artist)",
            channel: artist,
            durationSeconds: duration,
            thumbnailURL: thumbStr.flatMap { URL(string: $0) },
            webpageURL: URL(string: linkStr) ?? URL(string: "https://www.deezer.com/track/\(id)")!,
            searchFallbackQuery: "\(title) \(artist) official audio",
            directPreviewURL: previewStr.flatMap { $0.isEmpty ? nil : URL(string: $0) }
        )
    }

    // MARK: - Spotify Embed Playlist Extraction (No API key required)

    private static func fetchViaEmbed(kind: String, id: String) async throws -> PlaylistFetchResult {
        guard let url = URL(string: "https://open.spotify.com/embed/\(kind)/\(id)") else {
            throw YouTubeError.searchFailed("Invalid Spotify URL.")
        }
        var request = URLRequest(url: url)
        request.setValue("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36", forHTTPHeaderField: "User-Agent")

        let (data, _) = try await directSession().data(for: request)
        guard let html = String(data: data, encoding: .utf8),
              let startRange = html.range(of: "<script id=\"__NEXT_DATA__\" type=\"application/json\">"),
              let endRange = html.range(of: "</script>", range: startRange.upperBound..<html.endIndex) else {
            throw YouTubeError.searchFailed("Could not read Spotify \(kind) page. Verify your network allows open.spotify.com and the playlist is public.")
        }

        let jsonStr = String(html[startRange.upperBound..<endRange.lowerBound])
        guard let jsonData = jsonStr.data(using: .utf8),
              let root = try? JSONSerialization.jsonObject(with: jsonData) as? [String: Any],
              let props = root["props"] as? [String: Any],
              let pageProps = props["pageProps"] as? [String: Any],
              let state = pageProps["state"] as? [String: Any],
              let dataObj = state["data"] as? [String: Any],
              let entity = dataObj["entity"] as? [String: Any] else {
            throw YouTubeError.searchFailed("Could not parse Spotify \(kind) tracks.")
        }

        let playlistName = (entity["name"] as? String)
            ?? (entity["title"] as? String)
            ?? "Spotify \(kind.capitalized)"

        var coverURL: URL?
        if let coverArt = entity["coverArt"] as? [String: Any],
           let sources = coverArt["sources"] as? [[String: Any]],
           let urlStr = sources.first?["url"] as? String {
            coverURL = URL(string: urlStr)
        }

        let trackList = (entity["trackList"] as? [[String: Any]]) ?? []
        var items: [YouTubeSearchResult] = []
        for (idx, track) in trackList.enumerated() {
            let title = (track["title"] as? String) ?? "Track \(idx + 1)"
            let artist = (track["subtitle"] as? String) ?? "Spotify"
            let durationMs = track["duration"] as? Double
            let uri = (track["uri"] as? String) ?? "sp_\(id)_\(idx)"
            let cleanID = uri.replacingOccurrences(of: ":", with: "_")
            let webURL = URL(string: "https://open.spotify.com/\(kind)/\(id)")!

            items.append(
                YouTubeSearchResult(
                    id: cleanID,
                    title: "\(title) — \(artist)",
                    channel: artist,
                    durationSeconds: durationMs.map { $0 / 1000.0 },
                    thumbnailURL: coverURL,
                    webpageURL: webURL,
                    searchFallbackQuery: "\(title) \(artist) official audio"
                )
            )
        }

        if items.isEmpty {
            throw YouTubeError.searchFailed("No tracks found in this Spotify \(kind).")
        }
        return PlaylistFetchResult(title: playlistName, items: items)
    }

    // MARK: - iTunes Music Fallback

    private static func searchITunesMusic(query: String) async throws -> [YouTubeSearchResult] {
        var components = URLComponents(string: "https://itunes.apple.com/search")
        components?.queryItems = [
            URLQueryItem(name: "term", value: query),
            URLQueryItem(name: "media", value: "music"),
            URLQueryItem(name: "entity", value: "song"),
            URLQueryItem(name: "limit", value: "100")
        ]
        guard let url = components?.url else { return [] }
        let (data, response) = try await directSession(timeout: 8).data(from: url)
        guard let http = response as? HTTPURLResponse, http.statusCode == 200,
              let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let results = json["results"] as? [[String: Any]] else {
            return []
        }

        return results.compactMap { item -> YouTubeSearchResult? in
            guard let trackId = item["trackId"] as? Int,
                  let trackName = item["trackName"] as? String else {
                return nil
            }
            let artist = (item["artistName"] as? String) ?? "Music"
            let durationMs = item["trackTimeMillis"] as? Double
            let artStr = ((item["artworkUrl100"] as? String) ?? "")
                .replacingOccurrences(of: "100x100bb", with: "300x300bb")
            let thumbURL = URL(string: artStr)
            let trackURL = URL(string: (item["trackViewUrl"] as? String) ?? "https://music.apple.com")!
            let previewURL = (item["previewUrl"] as? String).flatMap { URL(string: $0) }

            return YouTubeSearchResult(
                id: "sp_it_\(trackId)",
                title: "\(trackName) — \(artist)",
                channel: artist,
                durationSeconds: durationMs.map { $0 / 1000.0 },
                thumbnailURL: thumbURL,
                webpageURL: trackURL,
                searchFallbackQuery: "\(trackName) \(artist) official audio",
                directPreviewURL: previewURL
            )
        }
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
            process.arguments = [
                "-c", "-k",
                "--sequesterRsrc",
                "--keepParent",
                sourceFolder.path,
                destinationZipURL.path
            ]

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
