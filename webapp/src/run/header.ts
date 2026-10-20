// Run header values (design §3.3). The run manifest records the vocabulary hash only; its
// version is shown when the hash is the app's own vocabulary, never assumed otherwise.
import type { Meta } from "./types";

export const VERSION_NOT_RECORDED = "version not recorded in the run";

export function vocabularyVersion(runHash: string, meta: Meta | null): string {
  if (meta === null) {
    return VERSION_NOT_RECORDED;
  }
  if (meta.vocabulary_sha256 !== runHash) {
    return `${VERSION_NOT_RECORDED} (not this app's vocabulary)`;
  }
  return meta.vocabulary_version === null
    ? VERSION_NOT_RECORDED
    : `${meta.vocabulary_version} (this app's vocabulary)`;
}
