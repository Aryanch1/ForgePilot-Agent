export interface ForgeApproval {
  id: number;
  action: string;
  command: string;
  risk: string;
  consequence: string;
  status: string;
  expires: string;
}

export interface ForgeState {
  preferences: Record<string, string>;
  approvals: ForgeApproval[];
  reminders: { id: number; text: string; due: string; done: boolean }[];
  followups: { id: number; text: string; status: string }[];
  stats: { reviews: number; explains: number; generated: number };
  nextId: number;
}

export interface HandleResult {
  state: ForgeState;
  tool: string;
  reply: string;
  verified: boolean;
  plan: string;
  mode: string;
}

export function blankState(): ForgeState;
export function handle(
  state: ForgeState,
  command: string,
  options?: { now?: Date; geminiAnswer?: string | null; mode?: string }
): HandleResult;
export function briefing(state: ForgeState, now: Date): string;
export const HELP_TEXT: string;
