# RenderLink

Render Blender files on friends' faster PCs and spare Macs (and your own Mac at the same time) with one button. Link as many devices as you like; each one takes work at its own speed. The finished MP4 comes back to the Mac by itself.

- No server, no cloud: files go straight between the two computers through [Syncthing](https://syncthing.net) (encrypted, works across different homes and networks).
- Every frame is its own file, so a power cut or a closed laptop never loses work. The render continues where it stopped.
- **Updates install by themselves** on every Mac and PC (see [Updates](#updates)).

## Setup (one step, nothing to install first)

**Windows render PC:** download **[RenderLink-Setup.bat](../../releases/latest/download/RenderLink-Setup.bat)** and double-click it.
If Windows says *"Windows protected your PC"*, press **More info** → **Run anyway**.
A window asks where to put RenderLink (it suggests the **D:** drive). Pick a drive or folder and press OK; that's all, RenderLink opens by itself.
App, settings and renders all stay in that one `RenderLink` folder. To move it to another drive later, run the setup again and pick the new place: settings and the link to the Mac move along, and the old folder is removed.

**Main Mac (the one you work on):** open **Terminal**, paste this line and press Return:

```bash
curl -fsSL https://raw.githubusercontent.com/Mukesh7841/RenderLink/main/install.sh | bash
```

**Extra Mac that only renders (a friend's MacBook, a spare Mac at home):** same thing, with `-s node` at the end:

```bash
curl -fsSL https://raw.githubusercontent.com/Mukesh7841/RenderLink/main/install.sh | bash -s node
```

This installs *RenderLink Node*. A Mac is either the main Mac or a node, never both.

Setup takes 1-3 minutes and brings everything it needs (its own Python, Syncthing, ffmpeg).
Run it again any time to repair; settings and renders are kept.

The only other thing: every computer needs the **same Blender version** (same major.minor, e.g. 5.3) from blender.org.

## Linking a render device (repeat for each one)

1. On the Mac, open RenderLink, go to **Devices** and press **Copy** next to the connect code. Send it to your friend (Devices also has *Windows link* and *Mac command* buttons for the setup).
2. On the render device, paste the code and press **Link PC** / **Link Mac**.
3. On the Mac, the Devices page shows "… wants to connect". Press **Allow**. Both sides now say *Connected*.

## Rendering

1. Drop `.blend` files on the window, or press **Choose files**. Many scenes at once are fine.
2. RenderLink checks the Blender version, camera, frame range, missing textures and output settings.
3. The Mac renders a first, middle and last preview frame at full quality. Add any other frame by number (`2:150` = scene 2, frame 150).
4. Press **Start render**. Nothing goes to the PC before this.
5. When the PC's first frame arrives, it is shown next to your preview ("Matches preview" or the difference).
6. Watch progress, time left and the **Frame map** (which machine renders which part). **Stop** and **Resume** at any time.
7. When all frames are in, the MP4 is made and plays inside the app. The PNG frames stay in the output folder.

**Speed test**: import a .blend, open **Speed test** and press *Run speed test*. Both machines render the same 10 frames and the app says how much faster the PC is.

### What RenderLink never does

- Change samples, resolution or the look. It only sets the output to PNG and picks the right GPU (Mac: Metal, PC: OptiX/CUDA/HIP). Your original `.blend` is not touched; a packed copy is sent.
- Run scripts stored inside `.blend` files (on either computer).
- Delete frames. Black or very different frames get a warning, and **Re-render** moves the old one to `rejected/`.
- Start when the two computers have different Blender versions.

## Use with Claude Code (MCP)

RenderLink can be driven by Claude Code: import a `.blend`, look at the preview frames, start the render, follow it and get the MP4 path.
On the main Mac open **Settings › Use with Claude Code**, press **Copy**, paste the command into Terminal once, then start a new Claude Code session. Then just ask, e.g. *"render ~/Desktop/reel.blend with RenderLink"*.
Tools: `status`, `import_blend`, `preview`, `start_render`, `stop_render`, `resume_render`, `speed_test`, `wait`, `redo_frames`, `open_app`. Claude cannot link or remove devices.

## Updates

Each installed copy checks this repository's latest release every 30 minutes and at start.
When there is a newer version it:

1. downloads it and checks it (SHA-256),
2. waits until nothing is rendering on that computer (at most 30 minutes, then installs anyway),
3. restarts itself on the new version. A render in progress pauses for a few seconds and continues where it stopped.

The open window reloads by itself. **Settings › About & updates** on the Mac (and *This PC* on the render PC) shows the state, with *Check now* and *Install now*.
The previous version is kept in `update/previous/` inside the app folder.

### Publishing a fix (maintainer)

```bash
git commit -am "Fix …"
./release.sh 1.0.1 "What changed"
```

`release.sh` sets the version, builds the app package, tags the commit and creates the GitHub release with `gh`. All copies pick it up automatically. `./release.sh --build-only` just builds into `dist/`.

Updates never run from a developer checkout (a folder with `.git` or a `DEV` file), so working on the code never replaces it.

## Where things are

| What | Where |
| --- | --- |
| Final MP4 + frames | `~/RenderLink/output/<name>/` (change in Settings) |
| Logs | `~/RenderLink/logs/` |
| App (Mac) | `~/Library/Application Support/RenderLink/app` |
| App + data (Windows) | the folder picked in setup, e.g. `D:\RenderLink` |

## Code

- `install.sh` / `install.ps1`: one-step setup (Mac / Windows). `RenderLink-Setup.bat` runs `install.ps1`.
- `launch.py`: starter; installs a downloaded update before the app loads.
- `renderlink/app.py`: local web server + window (pywebview). UI in `renderlink/ui/`.
- `renderlink/coordinator.py` (Mac only): splits the job into chunks of 10 frames, sends the first to the PC, renders the rest on the Mac too, reassigns work from a machine that goes quiet.
- `renderlink/worker.py` (both): renders its chunks, a small JPG first, then the final PNG.
- `renderlink/syncthing.py`: file transfer.
- `renderlink/updater.py`: automatic updates from GitHub Releases.
- `renderlink/bl_scripts/rl_blender.py`: inspect / pack / render inside Blender.
- Tests: `tests/e2e_local.py` (whole pipeline without Syncthing).
