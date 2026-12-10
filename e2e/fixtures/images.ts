/** A file for setFiles(): Playwright accepts this shape but does not export a type for it. */
export type FilePayload = { name: string; mimeType: string; buffer: Buffer };

// A valid 1×1 PNG: enough for the backend's image pipeline (Pillow)
const ONE_PIXEL_PNG =
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';

export function pngFile(name: string): FilePayload {
  return { name, mimeType: 'image/png', buffer: Buffer.from(ONE_PIXEL_PNG, 'base64') };
}
