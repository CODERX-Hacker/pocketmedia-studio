#!/usr/bin/env python3
"""Zero-dependency local browser UI for MP3 Name Fixer.
Run: python3 web_ui.py
Opens an interactive dashboard in your default browser where you can pick any
mounted drive or folder, scan it, toggle fix options, review every rename,
and apply selected fixes.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import threading
import webbrowser

from mp3_fixer import FixOptions, apply_plan, build_plan, list_drives, scan_drive

STATE: dict[str, object] = {"last_scan": None}
STATE_LOCK = threading.Lock()

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>MP3 Name Fixer</title>
<style>
  :root {
    --bg: #0f1117;
    --card: #181c26;
    --border: #2a3040;
    --text: #e6eaf2;
    --muted: #9aa3b2;
    --accent: #4f8cff;
    --green: #22c55e;
    --amber: #f59e0b;
    --red: #ef4444;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    background: var(--bg); color: var(--text); padding: 24px;
  }
  .container { max-width: 1120px; margin: 0 auto; }
  h1 { margin: 0 0 6px; font-size: 24px; }
  .sub { color: var(--muted); margin-bottom: 20px; font-size: 14px; }
  .card {
    background: var(--card); border: 1px solid var(--border);
    border-radius: 12px; padding: 18px; margin-bottom: 16px;
  }
  .row { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
  select, input[type="text"] {
    background: #10131a; color: var(--text); border: 1px solid var(--border);
    border-radius: 8px; padding: 9px 12px; font-size: 14px; min-width: 260px;
  }
  button {
    background: var(--accent); color: #fff; border: none; border-radius: 8px;
    padding: 9px 16px; font-size: 14px; font-weight: 600; cursor: pointer;
  }
  button.secondary { background: #262c3a; }
  button.success { background: var(--green); color: #08130c; }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
  .options { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; margin-top: 12px; }
  label.chk { display: flex; gap: 8px; align-items: flex-start; font-size: 14px; cursor: pointer; }
  .stats { display: flex; gap: 16px; flex-wrap: wrap; font-size: 14px; color: var(--muted); }
  .stats strong { color: var(--text); }
  table { width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 13px; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }
  th { color: var(--muted); font-weight: 600; }
  .badge {
    display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 11px;
    font-weight: 600; margin-right: 4px; background: #262c3a; color: var(--text);
  }
  .badge.strip_prefix, .badge.strip_suffix { background: #1e3a5f; color: #93c5fd; }
  .badge.swap_singer_song { background: #14532d; color: #86efac; }
  .badge.collision { background: #7f1d1d; color: #fca5a5; }
  .folders { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
  .folder-pill {
    background: #10131a; border: 1px solid var(--border); border-radius: 8px;
    padding: 5px 10px; font-size: 12px; display: flex; gap: 6px; align-items: center;
  }
  #status { margin-top: 10px; font-size: 13px; color: var(--amber); }
</style>
</head>
<body>
<div class="container">
  <h1>MP3 Name Fixer</h1>
  <div class="sub">Choose a drive or folder, scan all MP3s, pick which fixes to apply, preview changes, and rename safely.</div>

  <div class="card">
    <div class="row">
      <select id="driveSelect"></select>
      <input type="text" id="customPath" placeholder="Or enter custom folder path (e.g. /Volumes/NO NAME)" style="flex:1" />
      <button class="secondary" onclick="loadDrives()">Refresh Drives</button>
      <button id="scanBtn" onclick="scanDrive()">Scan Full Drive</button>
    </div>
    <div id="status"></div>
  </div>

  <div class="card" id="optionsCard" style="display:none">
    <div class="stats" id="scanStats"></div>
    <div class="options">
      <label class="chk"><input type="checkbox" id="optPrefixes" checked onchange="rebuildPlan()" />
        <span>Remove downloader prefixes (<code>spotifydown.com</code>, <code>SpotiDown.App</code>, <code>spotidownloader.com</code>, <code>[SPOTDOWNLOADER.COM]</code>)</span>
      </label>
      <label class="chk"><input type="checkbox" id="optSuffixes" checked onchange="rebuildPlan()" />
        <span>Remove downloader suffixes (<code>_spotdown.org</code>, <code>_SpotiDost</code>, <code>- Spotimate.app</code>, <code>(SPOTISAVER)</code>)</span>
      </label>
      <label class="chk"><input type="checkbox" id="optSwap" checked onchange="rebuildPlan()" />
        <span>Swap <code>&lt;Singer&gt; - &lt;Song&gt;</code> to <code>&lt;Song&gt; - &lt;Singer&gt;</code> (ID3-verified)</span>
      </label>
      <label class="chk"><input type="checkbox" id="optSwapUnknown" onchange="rebuildPlan()" />
        <span>Also swap <code>&lt;Left&gt; - &lt;Right&gt;</code> files missing ID3 tags</span>
      </label>
    </div>
    <div style="margin-top:12px; font-size:13px; color:var(--muted);">Filter folders (all selected by default):</div>
    <div class="folders" id="folderList"></div>
  </div>

  <div class="card" id="previewCard" style="display:none">
    <div class="row" style="justify-content: space-between;">
      <div class="stats" id="planStats"></div>
      <div class="row">
        <button class="secondary" onclick="toggleAllRows(true)">Select All</button>
        <button class="secondary" onclick="toggleAllRows(false)">Deselect All</button>
        <button class="success" id="applyBtn" onclick="applyFixes()">Apply Selected Fixes</button>
      </div>
    </div>
    <table>
      <thead>
        <tr>
          <th style="width:32px;">Fix</th>
          <th>Folder</th>
          <th>Current Filename</th>
          <th>New Filename</th>
          <th>Actions</th>
        </tr>
      </thead>
      <tbody id="previewBody"></tbody>
    </table>
  </div>
</div>

<script>
let currentPlan = null;
let selectedFolders = new Set();

async function api(url, body) {
  const res = await fetch(url, body ? {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  } : undefined);
  return res.json();
}

async function loadDrives() {
  const data = await api('/api/drives');
  const sel = document.getElementById('driveSelect');
  sel.innerHTML = '';
  for (const d of data.drives) {
    const opt = document.createElement('option');
    opt.value = d.path;
    opt.textContent = `${d.name} (${d.path})`;
    sel.appendChild(opt);
  }
}

async function scanDrive() {
  const custom = document.getElementById('customPath').value.trim();
  const path = custom || document.getElementById('driveSelect').value;
  if (!path) return;
  const status = document.getElementById('status');
  const btn = document.getElementById('scanBtn');
  btn.disabled = true;
  status.textContent = `Scanning ${path} and reading ID3 tags... (USB flash drives may take a moment)`;
  try {
    const data = await api('/api/scan', { path });
    if (data.error) {
      status.textContent = 'Error: ' + data.error;
      return;
    }
    status.textContent = `Scan complete: ${data.total_mp3s} MP3 files found.`;
    document.getElementById('optionsCard').style.display = 'block';
    document.getElementById('scanStats').innerHTML =
      `<span>Total MP3s: <strong>${data.total_mp3s}</strong></span>` +
      `<span>Folders: <strong>${Object.keys(data.folders).length}</strong></span>`;
    selectedFolders = new Set(Object.keys(data.folders));
    const fl = document.getElementById('folderList');
    fl.innerHTML = '';
    for (const [folder, st] of Object.entries(data.folders).sort()) {
      const lbl = document.createElement('label');
      lbl.className = 'folder-pill';
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.checked = true;
      cb.onchange = () => {
        if (cb.checked) selectedFolders.add(folder); else selectedFolders.delete(folder);
        rebuildPlan();
      };
      lbl.appendChild(cb);
      lbl.appendChild(document.createTextNode(`${folder} (${st.total})`));
      fl.appendChild(lbl);
    }
    await rebuildPlan();
  } finally {
    btn.disabled = false;
  }
}

async function rebuildPlan() {
  const body = {
    remove_prefixes: document.getElementById('optPrefixes').checked,
    remove_suffixes: document.getElementById('optSuffixes').checked,
    swap_singer_song: document.getElementById('optSwap').checked,
    swap_unknown_dash: document.getElementById('optSwapUnknown').checked,
    folders: Array.from(selectedFolders)
  };
  const plan = await api('/api/plan', body);
  if (plan.error) return;
  currentPlan = plan;
  document.getElementById('previewCard').style.display = 'block';
  document.getElementById('planStats').innerHTML =
    `<span>Planned renames: <strong>${plan.total_changes}</strong></span>` +
    `<span>Collisions: <strong style="color:${plan.collision_count ? 'var(--red)' : 'var(--green)'}">${plan.collision_count}</strong></span>`;
  const tb = document.getElementById('previewBody');
  tb.innerHTML = '';
  for (const ch of plan.changes) {
    const tr = document.createElement('tr');
    const badges = ch.actions.map(a => `<span class="badge ${a}">${a}</span>`).join('') +
      (ch.collision ? `<span class="badge collision">${ch.collision_reason}</span>` : '');
    tr.innerHTML = `
      <td><input type="checkbox" class="row-chk" data-path="${encodeURIComponent(ch.path)}" ${ch.collision ? '' : 'checked'} /></td>
      <td>${escapeHtml(ch.folder)}</td>
      <td>${escapeHtml(ch.old_name)}</td>
      <td><strong>${escapeHtml(ch.new_name)}</strong></td>
      <td>${badges}</td>
    `;
    tb.appendChild(tr);
  }
  document.getElementById('applyBtn').disabled = plan.total_changes === 0;
}

function toggleAllRows(checked) {
  document.querySelectorAll('.row-chk').forEach(cb => cb.checked = checked);
}

async function applyFixes() {
  const checked = Array.from(document.querySelectorAll('.row-chk:checked'))
    .map(cb => decodeURIComponent(cb.dataset.path));
  if (!checked.length) {
    alert('No files selected.');
    return;
  }
  if (!confirm(`Rename ${checked.length} MP3 file(s) on disk?`)) return;
  const res = await api('/api/apply', {
    remove_prefixes: document.getElementById('optPrefixes').checked,
    remove_suffixes: document.getElementById('optSuffixes').checked,
    swap_singer_song: document.getElementById('optSwap').checked,
    swap_unknown_dash: document.getElementById('optSwapUnknown').checked,
    folders: Array.from(selectedFolders),
    selected_paths: checked
  });
  if (res.error) {
    alert('Error: ' + res.error);
    return;
  }
  document.getElementById('status').textContent =
    `Applied! Renamed: ${res.renamed_count}, Skipped: ${res.skipped_count}, Errors: ${res.error_count}. Rescanning...`;
  await scanDrive();
}

function escapeHtml(str) {
  return str.replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

loadDrives();
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/":
            raw = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif self.path == "/api/drives":
            self._send_json(200, {"drives": list_drives()})
        else:
            self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        try:
            body = self._read_json()
            if self.path == "/api/scan":
                target = body.get("path", "")
                if not target or not os.path.isdir(target):
                    self._send_json(400, {"error": f"Invalid folder/drive path: {target}"})
                    return
                scan = scan_drive(target, read_id3=True)
                with STATE_LOCK:
                    STATE["last_scan"] = scan
                self._send_json(
                    200,
                    {
                        "root": scan["root"],
                        "total_mp3s": scan["total_mp3s"],
                        "folders": scan["folders"],
                    },
                )
            elif self.path == "/api/plan":
                with STATE_LOCK:
                    scan = STATE.get("last_scan")
                if not scan:
                    self._send_json(400, {"error": "Scan a drive first"})
                    return
                opts = FixOptions(
                    remove_prefixes=bool(body.get("remove_prefixes", True)),
                    remove_suffixes=bool(body.get("remove_suffixes", True)),
                    swap_singer_song=bool(body.get("swap_singer_song", True)),
                    swap_unknown_dash=bool(body.get("swap_unknown_dash", False)),
                    folders=body.get("folders"),
                )
                plan = build_plan(scan, opts)
                self._send_json(200, plan)
            elif self.path == "/api/apply":
                with STATE_LOCK:
                    scan = STATE.get("last_scan")
                if not scan:
                    self._send_json(400, {"error": "Scan a drive first"})
                    return
                opts = FixOptions(
                    remove_prefixes=bool(body.get("remove_prefixes", True)),
                    remove_suffixes=bool(body.get("remove_suffixes", True)),
                    swap_singer_song=bool(body.get("swap_singer_song", True)),
                    swap_unknown_dash=bool(body.get("swap_unknown_dash", False)),
                    folders=body.get("folders"),
                )
                sel = body.get("selected_paths")
                selected_set = set(sel) if sel is not None else None
                plan = build_plan(scan, opts, selected_paths=selected_set)
                result = apply_plan(plan, skip_collisions=True)
                self._send_json(200, result)
            else:
                self._send_json(404, {"error": "Not found"})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    print(f"MP3 Name Fixer Web UI running at {url}")
    print("Press Ctrl+C to stop.")
    threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
