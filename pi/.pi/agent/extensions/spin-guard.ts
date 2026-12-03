import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const DEFAULT_THRESHOLD = 6;
const DEFAULT_REPEAT = 4;

export function isSpinGuardDisabled(env: NodeJS.ProcessEnv = process.env): boolean {
	const val = (env.AGENT_SPIN_GUARD_DISABLE ?? "").trim().toLowerCase();
	return val === "1" || val === "true" || val === "yes" || val === "on";
}

export function getSpinThreshold(env: NodeJS.ProcessEnv = process.env): number {
	const raw = Number.parseInt(env.AGENT_SPIN_GUARD_THRESHOLD ?? "", 10);
	return Number.isFinite(raw) && raw >= 2 ? raw : DEFAULT_THRESHOLD;
}

export function getSpinRepeat(env: NodeJS.ProcessEnv = process.env): number {
	const raw = Number.parseInt(env.AGENT_SPIN_GUARD_REPEAT ?? "", 10);
	return Number.isFinite(raw) && raw >= 1 ? raw : DEFAULT_REPEAT;
}

export interface SpinTracker {
	streak: number;
	tools: string[];
}

export function recordToolOutcome(
	tracker: SpinTracker,
	toolName: string,
	isError: boolean,
	options: { threshold?: number; repeat?: number } = {},
): string | undefined {
	if (!isError) {
		tracker.streak = 0;
		tracker.tools = [];
		return undefined;
	}
	tracker.streak += 1;
	tracker.tools = [...tracker.tools.slice(-9), toolName || "tool"];
	const threshold = options.threshold ?? DEFAULT_THRESHOLD;
	const repeat = options.repeat ?? DEFAULT_REPEAT;
	const shouldWarn =
		tracker.streak === threshold ||
		(tracker.streak > threshold && (tracker.streak - threshold) % repeat === 0);
	if (!shouldWarn) return undefined;
	const recent = tracker.tools.slice(-6).join(", ");
	return (
		`[Spin guard: ${tracker.streak} consecutive failing tool calls (${recent}). ` +
		"Pause before running more retries — summarize what failed, what you already tried, " +
		"and check in with Eric (or propose a different approach) instead of burning more turns.]"
	);
}

export default function spinGuardExtension(pi: ExtensionAPI) {
	const tracker: SpinTracker = { streak: 0, tools: [] };

	pi.on("input", async () => {
		tracker.streak = 0;
		tracker.tools = [];
		return undefined;
	});

	pi.on("session_start", async () => {
		tracker.streak = 0;
		tracker.tools = [];
	});

	pi.on("tool_result", async (event) => {
		if (isSpinGuardDisabled()) return undefined;
		const warning = recordToolOutcome(tracker, event.toolName, Boolean(event.isError), {
			threshold: getSpinThreshold(),
			repeat: getSpinRepeat(),
		});
		if (!warning) return undefined;
		return {
			content: [
				...event.content,
				{
					type: "text" as const,
					text: `\n\n${warning}`,
				},
			],
		};
	});
}
