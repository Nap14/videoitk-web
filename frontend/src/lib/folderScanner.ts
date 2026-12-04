export interface LocalZoomFolder {
  folderName: string;
  mp4File: File | null;
  mp4Filename: string;
  sizeBytes: number;
  markerVideoId: string | null;
  // Directory handle when selected via File System Access API (Chrome/Edge)
  parentDirHandle?: FileSystemDirectoryHandle;
  subDirHandle?: FileSystemDirectoryHandle;
}

export function supportsDirectoryPicker(): boolean {
  return typeof window !== 'undefined' && 'showDirectoryPicker' in window;
}

/**
 * Scan Zoom folder selected via modern File System Access API (Chrome / Edge / Brave).
 * Allows writing .uploaded_to_youtube marker and optional folder removal after upload!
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

  // If user directly picked a single lesson folder instead of parent Zoom directory:
  if (results.length === 0) {
    const selfScan = await inspectDirectoryHandle(undefined, rootHandle);
    if (selfScan && selfScan.mp4File) {
      results.push(selfScan);
    }
  }

  results.sort((a, b) => a.folderName.localeCompare(b.folderName));
  return { rootName: rootHandle.name, folders: results };
}

async function inspectDirectoryHandle(
  parentHandle: FileSystemDirectoryHandle | undefined,
  dirHandle: FileSystemDirectoryHandle
): Promise<LocalZoomFolder | null> {
  let bestMp4: File | null = null;
  let markerVid: string | null = null;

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
    }
  }

  return {
    folderName: dirHandle.name,
    mp4File: bestMp4,
    mp4Filename: bestMp4 ? bestMp4.name : '',
    sizeBytes: bestMp4 ? bestMp4.size : 0,
    markerVideoId: markerVid,
    parentDirHandle: parentHandle,
    subDirHandle: dirHandle,
  };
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
