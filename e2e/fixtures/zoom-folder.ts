import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

/** Builds temporary "ZOOM" folders with small fake videos; removes them all in cleanup(). */
export class ZoomFolders {
  private readonly roots: string[] = [];

  /** Loose video files in the root, e.g. ["03.12.26 Python.mp4"]. Returns the folder path. */
  create(videoFileNames: string[], folderName = 'ZOOM'): string {
    const base = mkdtempSync(join(tmpdir(), 'videoitk-e2e-'));
    this.roots.push(base);
    const root = join(base, folderName);
    mkdirSync(root);
    for (const name of videoFileNames) writeFileSync(join(root, name), Buffer.alloc(4096, 1));
    return root;
  }

  /** The video disappears from the disk after the folder was chosen. */
  deleteVideo(folder: string, videoFileName: string): void {
    rmSync(join(folder, videoFileName));
  }

  cleanup(): void {
    for (const r of this.roots.splice(0)) rmSync(r, { recursive: true, force: true });
  }
}
