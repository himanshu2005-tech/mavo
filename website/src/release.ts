export const REPOSITORY = "https://github.com/himanshu2005-tech/mavo";
export interface WindowsRelease { version: string; tag: string; fileName: string; sha256: string; sizeBytes: number; publisher: string; signatureStatus: "Valid"; url: string }
export function windowsRelease(input: unknown): WindowsRelease | null {
  if (!input || typeof input !== "object") return null;
  const value = input as { version?: unknown; asset?: unknown };
  if (typeof value.version !== "string" || !/^\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?$/.test(value.version) || !value.asset || typeof value.asset !== "object") return null;
  const a = value.asset as Record<string, unknown>;
  const tag = `v${value.version}`;
  const fileName = `Mavo_${value.version}_x64-setup.exe`;
  const url = `${REPOSITORY}/releases/download/${encodeURIComponent(tag)}/${encodeURIComponent(fileName)}`;
  if (a.tag !== tag || a.fileName !== fileName || a.url !== url || typeof a.sha256 !== "string" || !/^[a-f0-9]{64}$/.test(a.sha256) || typeof a.sizeBytes !== "number" || !Number.isSafeInteger(a.sizeBytes) || a.sizeBytes <= 0 || a.signatureStatus !== "Valid" || typeof a.publisher !== "string" || !a.publisher.trim() || a.publisher.length > 200) return null;
  return { version: value.version, tag, fileName, url, sha256: a.sha256, sizeBytes: a.sizeBytes, publisher: a.publisher, signatureStatus: "Valid" };
}
export function fileSize(bytes: number): string { return `${(bytes / 1024 / 1024).toFixed(1)} MB`; }
