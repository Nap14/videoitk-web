export interface LocalZoomFolder {
  folderName: string;
  mp4File: File | null;
  mp4Filename: string;
  sizeBytes: number;
  markerVideoId: string | null;
  hasZoomRawFiles?: boolean;
  // Directory handle when selected via File System Access API (Chrome/Edge)
  parentDirHandle?: FileSystemDirectoryHandle;
  subDirHandle?: FileSystemDirectoryHandle;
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

  const entriesIter = (
    rootHandle as unknown as {
      values: () => AsyncIterable<FileSystemHandle>;
    }
  ).values();

  for await (const entry of entriesIter) {
    if (entry.kind !== 'directory') continue;
    const subDir = entry as FileSystemDirectoryHandle;
    const scanned = await inspectDirectoryHandle(rootHandle, subDir);
    if (scanned) {
      results.push(scanned);
    }
  }

  if (results.length === 0) {
    const selfScan = await inspectDirectoryHandle(undefined, rootHandle);
    if (selfScan && selfScan.mp4File) {
      results.push(selfScan);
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
    if (item.name === '.uploaded_to_youtube') {
      try {
        const f = await fileHandle.getFile();
        markerVid = (await f.text()).trim() || null;
      } catch {
        // ignore
      }
    } else if (item.name.toLowerCase().endsWith('.mp4')) {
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
    parentDirHandle: parentHandle,
    subDirHandle: dirHandle,
  };
}

export async function deleteLocalZoomFolder(folder: LocalZoomFolder): Promise<boolean> {
  if (!folder.parentDirHandle) {
    return false;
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
  let rootName = 'Zoom';

  for (let i = 0; i < fileList.length; i++) {
    const f = fileList[i];
    const rel = f.webkitRelativePath || f.name;
    const parts = rel.split('/').filter(Boolean);
    if (parts.length === 0) continue;

    if (parts.length >= 1) {
      rootName = parts[0];
    }

    // Standard structure: Zoom/<LessonFolder>/<video.mp4> (parts.length >= 3)
    // Or single lesson folder selected directly: <LessonFolder>/<video.mp4> (parts.length === 2)
    const folderName = parts.length >= 3 ? parts[1] : parts[0];
    const rec = byFolder.get(folderName) || { mp4: null, markerFile: null };

    if (f.name === '.uploaded_to_youtube') {
      rec.markerFile = f;
    } else if (f.name.toLowerCase().endsWith('.mp4')) {
      if (!rec.mp4 || f.size > rec.mp4.size) {
        rec.mp4 = f;
      }
    }
    byFolder.set(folderName, rec);
  }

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
    });
  }

  folders.sort((a, b) => a.folderName.localeCompare(b.folderName));
  return { rootName, folders };
}

export async function markAndOptionallyCleanupFolder(
  folder: LocalZoomFolder,
  videoId: string,
  deleteFolderAfterUpload: boolean
): Promise<string> {
  if (!folder.subDirHandle) {
    return '';
  }
  try {
    const markerHandle = await folder.subDirHandle.getFileHandle('.uploaded_to_youtube', {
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
