# Getting the raw footage into the workspace

Work on copies in the workspace; never edit the user's originals.

## Attached in the chat
Files land in `/mnt/user-data/uploads/` (sometimes with a random prefix like `de0ab1bf-IMG_7905.MOV`). Users often re-send the same clip; `probe.py` drops exact duplicates and says which.

## Google Drive folder link
- Folder id = the part after `/folders/`. List it with the Drive connector: `search_files` with query `'<folderId>' in ancestors`.
- An empty result or "not found" means the folder isn't shared with the Google account connected to Claude. Ask the user to share it with that account (or "Anyone with the link") or to attach the files.
- Download each file with `download_file_content` and `_save_result_to_file: true` (videos are large; never pull the content into the conversation), then decode the base64 it saved into the original file name.

## A folder on the user's Mac
- Needs the chat linked to the Claude desktop app on that Mac. Get the connected folders with `get_device_info`; ask for read-only access to the exact folder with `device_request_folder_access`.
- The linked app runs as one macOS user. A path under another user (`/Users/<someone-else>/…`) can't be granted; ask them to copy the folder to `/Users/Shared/<name>` or attach the files.
- Copy files into the workspace with `device_stage_files` (≤50 files, ≤400 MB each, ≤500 MB per call).

## Anything else
iCloud, WhatsApp or Google Photos links usually need a login: ask for the files to be attached instead. HEIC photos: ask for JPEG (or "Most Compatible" export), since not every tool here reads HEIC.

## What works best as footage
4K iPhone clips (often HLG HDR, 60 fps) are ideal: the renderer tone-maps HDR and 60 fps clips slow down cleanly. 24 fps clips can be slowed too (interpolated), but fast pans may show small warping at 0.5×.
