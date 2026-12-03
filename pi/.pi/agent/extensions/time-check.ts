import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const CONTEXT_SWITCH_GAP_MS = 15 * 60 * 1000;
const SHORT_GAP_MS = 60 * 60 * 1000;
const LONG_GAP_MS = 6 * 60 * 60 * 1000;

const CONTEXT_SWITCH_HINT =
	"User likely just context-switched in from another tmux window — " +
	"lead with a 3-line decision card (what changed / 1-line recommendation / exact next action) before details.";

export function contextSwitchGapMs(
	env: Record<string, string | undefined> = process.env,
): number | null {
	const raw = env.AGENT_TIME_CHECK_CONTEXT_SWITCH_MINUTES;
	if (raw === undefined || raw.trim() === "") {
		return CONTEXT_SWITCH_GAP_MS;
	}
	const minutes = Number(raw.trim());
	if (!Number.isFinite(minutes)) {
		return CONTEXT_SWITCH_GAP_MS;
	}
	if (minutes <= 0) {
		return null;
	}
	return minutes * 60 * 1000;
}

export interface TimeCheckBranchEntry {
	type?: string;
	timestamp?: string;
	message?: {
		role?: string;
		timestamp?: number;
	};
}

export function formatLocalTime(date: Date, timeZone?: string): string {
	const parts = new Intl.DateTimeFormat("en-US", {
		weekday: "short",
		year: "numeric",
		month: "2-digit",
		day: "2-digit",
		hour: "2-digit",
		minute: "2-digit",
		hour12: false,
		timeZoneName: "short",
		...(timeZone ? { timeZone } : {}),
	}).formatToParts(date);

	const get = (type: string) => parts.find((part) => part.type === type)?.value ?? "";
	const hour = get("hour") === "24" ? "00" : get("hour");
	const tz = get("timeZoneName");
	const base = `${get("weekday")} ${get("year")}-${get("month")}-${get("day")} ${hour}:${get("minute")}`;
	return tz ? `${base} ${tz}` : base;
}

export function localCalendarDay(date: Date, timeZone?: string): string {
	const parts = new Intl.DateTimeFormat("en-US", {
		year: "numeric",
		month: "2-digit",
		day: "2-digit",
		...(timeZone ? { timeZone } : {}),
	}).formatToParts(date);
	const get = (type: string) => parts.find((part) => part.type === type)?.value ?? "";
	return `${get("year")}-${get("month")}-${get("day")}`;
}

export function formatDuration(ms: number): string {
	const totalMinutes = Math.max(1, Math.round(ms / 60_000));
	if (totalMinutes < 60) return `~${totalMinutes}m`;
	const totalHours = totalMinutes / 60;
	if (totalHours < 48) return `~${Math.round(totalHours)}h`;
	return `~${Math.round(totalHours / 24)}d`;
}

export function findLastActivityMs(entries: readonly TimeCheckBranchEntry[]): number | undefined {
	let latest: number | undefined;
	for (const entry of entries) {
		if (entry.type !== "message" || !entry.message) continue;
		const role = entry.message.role;
		if (role !== "user" && role !== "assistant" && role !== "toolResult") continue;

		let ts: number | undefined;
		if (typeof entry.message.timestamp === "number" && Number.isFinite(entry.message.timestamp)) {
			ts = entry.message.timestamp;
		} else if (typeof entry.timestamp === "string") {
			const parsed = Date.parse(entry.timestamp);
			if (Number.isFinite(parsed)) ts = parsed;
		}
		if (ts !== undefined && (latest === undefined || ts > latest)) {
			latest = ts;
		}
	}
	return latest;
}

export function buildTimeCheckNote(
	nowMs: number,
	previousMs: number | undefined,
	options: {
		shortGapMs?: number;
		longGapMs?: number;
		contextSwitchMs?: number | null;
		timeZone?: string;
	} = {},
): string | undefined {
	const now = new Date(nowMs);
	const stamp = formatLocalTime(now, options.timeZone);
	if (previousMs === undefined) {
		return `[Time check — informational: session start, ${stamp}.]`;
	}

	const elapsed = nowMs - previousMs;
	if (elapsed < 0) return undefined;

	const shortGapMs = options.shortGapMs ?? SHORT_GAP_MS;
	const longGapMs = options.longGapMs ?? LONG_GAP_MS;
	const contextSwitchMs =
		options.contextSwitchMs === undefined ? CONTEXT_SWITCH_GAP_MS : options.contextSwitchMs;
	const dayChanged =
		localCalendarDay(now, options.timeZone) !==
		localCalendarDay(new Date(previousMs), options.timeZone);
	const isContextSwitch = contextSwitchMs !== null && elapsed >= contextSwitchMs;

	if (elapsed < shortGapMs && !dayChanged && !isContextSwitch) {
		return undefined;
	}

	const gap = formatDuration(elapsed);
	const parts = [`Time check — informational: it is now ${stamp} (${gap} since last activity).`];
	if (elapsed >= longGapMs) {
		parts.push(
			"External state like PRs, CI, git branches, or Slack may have changed if relevant to the current request.",
		);
	}
	if (isContextSwitch) {
		parts.push(CONTEXT_SWITCH_HINT);
	}
	return `[${parts.join(" ")}]`;
}

export default function timeCheckExtension(pi: ExtensionAPI) {
	pi.on("before_agent_start", async (event, ctx) => {
		try {
			if (event.messageType !== "user") return undefined;
			const branch = ctx.sessionManager.getBranch() as readonly TimeCheckBranchEntry[];
			const previousMs = findLastActivityMs(branch);
			const note = buildTimeCheckNote(Date.now(), previousMs, {
				contextSwitchMs: contextSwitchGapMs(),
			});
			if (!note) return undefined;
			return {
				message: {
					customType: "time-check",
					content: note,
					display: false,
				},
			};
		} catch {
			return undefined;
		}
	});
}
