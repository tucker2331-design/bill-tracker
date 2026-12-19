// Types for approved_port.mjs, imported by web/vite.config.ts.
export interface Approved { manifest: unknown; port: unknown; css: string; markup: string; script: string; fixture: Record<string, unknown>; amendCss: string }
export function loadApproved(designDir: string): Approved;
export const BODY_CLASS: string;
export function shadowCss(a: Approved): string;
export function moduleSource(a: Approved): string;
export function amendedApprovedHtml(a: Approved, raw: string): string;
