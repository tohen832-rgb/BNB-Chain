/**
 * Utility functions — address normalization, wei conversion, etc.
 */

/**
 * Normalize an Ethereum address to lowercase with 0x prefix.
 */
export function normalizeAddress(address: string): string {
  let addr = address.trim().toLowerCase();
  if (!addr.startsWith("0x")) {
    addr = "0x" + addr;
  }
  return addr;
}

/**
 * Validate that a string looks like an Ethereum address.
 */
export function isValidAddress(address: string): boolean {
  return /^0x[0-9a-fA-F]{40}$/.test(address);
}

/**
 * Validate that a string looks like a transaction hash.
 */
export function isValidTxHash(hash: string): boolean {
  return /^0x[0-9a-fA-F]{64}$/.test(hash);
}

/**
 * Convert wei (string) to BNB (string) with full precision.
 */
export function weiToBnb(wei: string): string {
  const weiNum = BigInt(wei || "0");
  const bnb = Number(weiNum) / 1e18;
  return bnb.toFixed(18);
}

/**
 * Clamp a number between min and max.
 */
export function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}
