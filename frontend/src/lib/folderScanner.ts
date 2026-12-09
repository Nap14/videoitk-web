export interface LocalZoomFolder {
  folderName: string;
  mp4File: File | null;
  mp4Filename: string;
  sizeBytes: number;
  markerVideoId: string | null;
  hasZoomRawFiles?: boolean;
  /** A video lying directly in the chosen folder (not in a Zoom lesson subfolder); folderName = file name */
  isLooseFile?: boolean;
  /** File modification time (ms) — for a loose file roughly when the recording ended */
  lastModified?: number;
  // Directory handle when selected via File System Access API (Chrome/Edge)
  parentDirHandle?: FileSystemDirectoryHandle;
  subDirHandle?: FileSystemDirectoryHandle;
}

const MARKER_FILE = '.uploaded_to_youtube';
/**
 * In the chosen folder, for loose videos: { "<file name>": { "id": "<youtube id>", "size": <bytes> } }.
 * The size tells a new video saved under an old name ("Blender.mp4" next week) from the uploaded one.
 */
const LOOSE_MARKERS_FILE = '.uploaded_to_youtube.json';

const isVideoFile = (name: string) => /\.(mp4|m4v|mov)$/i.test(name);

/** Zoom names a lesson folder "2026-12-07 18.00.00 Topic": such a folder is one lesson, not a set of videos */
const looksLikeZoomLessonFolder = (name: string) => /^\d{4}-\d{2}-\d{2}\s+\d{2}[.:-]\d{2}/.test(name);

type LooseMarker = { id: string; size?: number };

function parseLooseMarkers(text: string): Record<string, LooseMarker> {
  const out: Record<string, LooseMarker> = {};
  try {
    const data = JSON.parse(text);
    if (data && typeof data === 'object' && !Array.isArray(data)) {
      for (const [name, v] of Object.entries(data)) {
        if (typeof v === 'string') out[name] = { id: v };
        else if (v && typeof v === 'object' && typeof (v as LooseMarker).id === 'string') {
          const m = v as LooseMarker;
          out[name] = { id: m.id, size: typeof m.size === 'number' ? m.size : undefined };
        }
      }
    }
  } catch {
    // ignore broken marker file
  }
  return out;
}

function looseMarkerId(markers: Record<string, LooseMarker>, file: File): string | null {
  const m = markers[file.name];
  if (!m || (m.size !== undefined && m.size !== file.size)) return null;
  return m.id;
}

function looseFolder(
  file: File,
  markers: Record<string, LooseMarker>,
  parentDirHandle?: FileSystemDirectoryHandle
): LocalZoomFolder {
  return {
    folderName: file.name,
    mp4File: file,
    mp4Filename: file.name,
    sizeBytes: file.size,
    markerVideoId: looseMarkerId(markers, file),
    isLooseFile: true,
    lastModified: file.lastModified,
    parentDirHandle,
  };
}

export function supportsDirectoryPicker(): boolean {
  return typeof window !== 'undefined' && 'showDirectoryPicker' in window;
}

const IDB_NAME = 'videoitk_fs_store';
const IDB_STORE = 'handles';
const ZOOM_DIR_KEY = 'zoom_root_dir';

function openHandleDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(IDB_NAME, 1);
    req.onupgradeneeded = () => {
      if (!req.result.objectStoreNames.contains(IDB_STORE)) {
        req.result.createObjectStore(IDB_STORE);
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export async function saveZoomDirHandle(handle: FileSystemDirectoryHandle): Promise<void> {
  try {
    const db = await openHandleDb();
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(IDB_STORE, 'readwrite');
      tx.objectStore(IDB_STORE).put(handle, ZOOM_DIR_KEY);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
  } catch {
    // ignore IndexedDB errors
  }
}

export async function loadSavedZoomDirHandle(): Promise<FileSystemDirectoryHandle | null> {
  try {
    const db = await openHandleDb();
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(IDB_STORE, 'readonly');
      const req = tx.objectStore(IDB_STORE).get(ZOOM_DIR_KEY);
      req.onsuccess = () => resolve((req.result as FileSystemDirectoryHandle) || null);
      req.onerror = () => reject(req.error);
    });
  } catch {
    return null;
  }
}

export async function scanDirectoryHandle(
  rootHandle: FileSystemDirectoryHandle
): Promise<{ rootName: string; folders: LocalZoomFolder[] }> {
  const results: LocalZoomFolder[] = [];
  const looseFiles: File[] = [];
  let looseMarkers: Record<string, LooseMarker> = {};

  const entriesIter = (
    rootHandle as unknown as {
      values: () => AsyncIterable<FileSystemHandle>;
    }
  ).values();

  for await (const entry of entriesIter) {
    if (entry.kind === 'directory') {
      const subDir = entry as FileSystemDirectoryHandle;
      const scanned = await inspectDirectoryHandle(rootHandle, subDir);
      if (scanned) {
        results.push(scanned);
      }
    } else if (entry.name === LOOSE_MARKERS_FILE) {
      try {
        looseMarkers = parseLooseMarkers(await (await (entry as FileSystemFileHandle).getFile()).text());
      } catch {
        // ignore
      }
    } else if (isVideoFile(entry.name)) {
      looseFiles.push(await (entry as FileSystemFileHandle).getFile());
    }
  }

  const hasLessonSubfolders = results.some((r) => r.mp4File);
  if (looseFiles.length > 0 && !hasLessonSubfolders && looksLikeZoomLessonFolder(rootHandle.name)) {
    // The teacher picked one Zoom lesson folder itself: it is a single lesson (largest video wins)
    const selfScan = await inspectDirectoryHandle(undefined, rootHandle);
    if (selfScan && selfScan.mp4File) {
      results.push(selfScan);
    }
  } else {
    // Videos dropped straight into the folder ("07.12.26 Blender Pro3.mp4"): each one is a lesson
    for (const file of looseFiles) {
      results.push(looseFolder(file, looseMarkers, rootHandle));
    }
  }

  results.sort((a, b) => a.folderName.localeCompare(b.folderName));
  return { rootName: rootHandle.name, folders: results };
}

export async function tryRestoreSavedZoomFolder(requestPermissionIfNeeded: boolean): Promise<{
  status: 'restored' | 'needs_permission' | 'none';
  rootName?: string;
  folders?: LocalZoomFolder[];
}> {
  if (!supportsDirectoryPicker()) {
    return { status: 'none' };
  }
  const handle = await loadSavedZoomDirHandle();
  if (!handle) {
    return { status: 'none' };
  }

  type PermHandle = FileSystemDirectoryHandle & {
    queryPermission: (opts: { mode: string }) => Promise<'granted' | 'denied' | 'prompt'>;
    requestPermission: (opts: { mode: string }) => Promise<'granted' | 'denied' | 'prompt'>;
  };
  const permHandle = handle as PermHandle;

  try {
    let state = await permHandle.queryPermission({ mode: 'readwrite' });
    if (state !== 'granted' && requestPermissionIfNeeded) {
      state = await permHandle.requestPermission({ mode: 'readwrite' });
    }
    if (state !== 'granted') {
      return { status: 'needs_permission', rootName: handle.name };
    }
    const scanned = await scanDirectoryHandle(handle);
    return { status: 'restored', rootName: scanned.rootName, folders: scanned.folders };
  } catch {
    return { status: 'none' };
  }
}

/**
 * Scan Zoom folder selected via modern File System Access API (Chrome / Edge / Brave).
 * Persists handle in IndexedDB so teacher does not have to re-select it on next login!
 */
export async function scanViaDirectoryPicker(): Promise<{
  rootName: string;
  folders: LocalZoomFolder[];
}> {
  const picker = (
    window as unknown as {
      showDirectoryPicker: (opts?: { mode?: string }) => Promise<FileSystemDirectoryHandle>;
    }
  ).showDirectoryPicker;

  const rootHandle = await picker({ mode: 'readwrite' });
  await saveZoomDirHandle(rootHandle);
  return await scanDirectoryHandle(rootHandle);
}

async function inspectDirectoryHandle(
  parentHandle: FileSystemDirectoryHandle | undefined,
  dirHandle: FileSystemDirectoryHandle
): Promise<LocalZoomFolder | null> {
  let bestMp4: File | null = null;
  let markerVid: string | null = null;
  let hasZoomRawFiles = false;

  const subIter = (
    dirHandle as unknown as {
      values: () => AsyncIterable<FileSystemHandle>;
    }
  ).values();

  for await (const item of subIter) {
    if (item.kind !== 'file') continue;
    const fileHandle = item as FileSystemFileHandle;
    if (item.name === MARKER_FILE) {
      try {
        const f = await fileHandle.getFile();
        markerVid = (await f.text()).trim() || null;
      } catch {
        // ignore
      }
    } else if (isVideoFile(item.name)) {
      const f = await fileHandle.getFile();
      if (!bestMp4 || f.size > bestMp4.size) {
        bestMp4 = f;
      }
    } else if (item.name.toLowerCase().endsWith('.zoom')) {
      hasZoomRawFiles = true;
    }
  }

  return {
    folderName: dirHandle.name,
    mp4File: bestMp4,
    mp4Filename: bestMp4 ? bestMp4.name : '',
    sizeBytes: bestMp4 ? bestMp4.size : 0,
    markerVideoId: markerVid,
    hasZoomRawFiles,
    lastModified: bestMp4 ? bestMp4.lastModified : undefined,
    parentDirHandle: parentHandle,
    subDirHandle: dirHandle,
  };
}

export async function deleteLocalZoomFolder(folder: LocalZoomFolder): Promise<boolean> {
  if (!folder.parentDirHandle) {
    return false;
  }
  if (folder.isLooseFile) {
    await folder.parentDirHandle.removeEntry(folder.folderName);
    return true;
  }
  await folder.parentDirHandle.removeEntry(folder.folderName, { recursive: true });
  return true;
}

/**
 * Fallback scanner for Safari / Firefox using <input type="file" webkitdirectory multiple />
 */
export async function scanViaFileList(fileList: FileList): Promise<{
  rootName: string;
  folders: LocalZoomFolder[];
}> {
  const byFolder = new Map<
    string,
    { mp4: File | null; markerFile: File | null }
  >();
  const looseFiles: File[] = [];
  let looseMarkersFile: File | null = null;
  let rootName = 'Zoom';

  for (let i = 0; i < fileList.length; i++) {
    const f = fileList[i];
    const rel = f.webkitRelativePath || f.name;
    const parts = rel.split('/').filter(Boolean);
    if (parts.length === 0) continue;

    if (parts.length >= 1) {
      rootName = parts[0];
    }

    // Files lying directly in the chosen folder: Zoom/<video.mp4> (parts.length <= 2)
    if (parts.length <= 2) {
      if (f.name === LOOSE_MARKERS_FILE) {
        looseMarkersFile = f;
        continue;
      }
      if (isVideoFile(f.name)) {
        looseFiles.push(f);
        continue;
      }
    }

    // Standard structure: Zoom/<LessonFolder>/<video.mp4> (parts.length >= 3)
    const folderName = parts.length >= 3 ? parts[1] : parts[0];
    const rec = byFolder.get(folderName) || { mp4: null, markerFile: null };

    if (f.name === MARKER_FILE) {
      rec.markerFile = f;
    } else if (isVideoFile(f.name)) {
      if (!rec.mp4 || f.size > rec.mp4.size) {
        rec.mp4 = f;
      }
    }
    byFolder.set(folderName, rec);
  }

  const hasLessonSubfolders = Array.from(byFolder.entries()).some(([name, d]) => name !== rootName && d.mp4);
  if (looseFiles.length > 0 && !hasLessonSubfolders && looksLikeZoomLessonFolder(rootName)) {
    // A single Zoom lesson folder was picked: it is one lesson (largest video wins)
    const rec = byFolder.get(rootName) || { mp4: null, markerFile: null };
    for (const f of looseFiles) {
      if (!rec.mp4 || f.size > rec.mp4.size) rec.mp4 = f;
    }
    byFolder.set(rootName, rec);
    looseFiles.length = 0;
  }
  const looseMarkers = looseMarkersFile ? parseLooseMarkers(await looseMarkersFile.text()) : {};

  const folders: LocalZoomFolder[] = [];
  for (const [folderName, data] of byFolder.entries()) {
    let markerVid: string | null = null;
    if (data.markerFile) {
      try {
        markerVid = (await data.markerFile.text()).trim() || null;
      } catch {
        // ignore
      }
    }
    folders.push({
      folderName,
      mp4File: data.mp4,
      mp4Filename: data.mp4 ? data.mp4.name : '',
      sizeBytes: data.mp4 ? data.mp4.size : 0,
      markerVideoId: markerVid,
      lastModified: data.mp4 ? data.mp4.lastModified : undefined,
    });
  }
  for (const f of looseFiles) {
    folders.push(looseFolder(f, looseMarkers));
  }

  folders.sort((a, b) => a.folderName.localeCompare(b.folderName));
  return { rootName, folders };
}

export async function markAndOptionallyCleanupFolder(
  folder: LocalZoomFolder,
  videoId: string,
  deleteFolderAfterUpload: boolean
): Promise<string> {
  if (folder.isLooseFile) {
    return markLooseFile(folder, videoId, deleteFolderAfterUpload);
  }
  if (!folder.subDirHandle) {
    return '';
  }
  try {
    const markerHandle = await folder.subDirHandle.getFileHandle(MARKER_FILE, {
      create: true,
    });
    const writable = await (
      markerHandle as unknown as {
        createWritable: () => Promise<{ write: (d: string) => Promise<void>; close: () => Promise<void> }>;
      }
    ).createWritable();
    await writable.write(videoId);
    await writable.close();

    if (deleteFolderAfterUpload && folder.parentDirHandle) {
      await folder.parentDirHandle.removeEntry(folder.folderName, { recursive: true });
      return 'папку очищено з диска';
    }
    return 'маркер збережено';
  } catch {
    return '';
  }
}

type WritableHandle = {
  createWritable: () => Promise<{ write: (d: string) => Promise<void>; close: () => Promise<void> }>;
};

async function markLooseFile(
  folder: LocalZoomFolder,
  videoId: string,
  deleteFileAfterUpload: boolean
): Promise<string> {
  const dir = folder.parentDirHandle;
  if (!dir) {
    return '';
  }
  try {
    if (deleteFileAfterUpload) {
      await dir.removeEntry(folder.folderName);
      return 'відео видалено з диска';
    }
    const markerHandle = await dir.getFileHandle(LOOSE_MARKERS_FILE, { create: true });
    const markers = parseLooseMarkers(await (await markerHandle.getFile()).text());
    markers[folder.folderName] = { id: videoId, size: folder.sizeBytes };
    const writable = await (markerHandle as unknown as WritableHandle).createWritable();
    await writable.write(JSON.stringify(markers, null, 2));
    await writable.close();
    return 'маркер збережено';
  } catch {
    return '';
  }
}
