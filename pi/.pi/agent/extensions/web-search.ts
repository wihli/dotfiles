// Web search tool for Pi backed by local Codex (`codex exec`) and/or Claude
// Code (`claude -p`) CLIs so Pi can search and read current web documentation
// without extra search API keys. Defaults to Codex (`gpt-6.2-sol`, medium
// effort) with automatic fallback to Claude (`sonnet`, medium effort) on
// error or timeout; `provider="both"` runs both in parallel for cross-checking.
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

export type SearchProvider = "auto" | "codex" | "claude" | "both";

export interface ProviderResult {
	provider: "claude" | "codex";
	ok: boolean;
	output: string;
	error?: string;
	durationMs: number;
}

export interface RunCommandOptions {
	command: string;
	args: string[];
	cwd: string;
	timeoutMs: number;
	signal?: AbortSignal;
	env?: NodeJS.ProcessEnv;
}

export interface RunCommandResult {
	code: number | null;
	stdout: string;
	stderr: string;
	timedOut: boolean;
	aborted: boolean;
	spawnError?: string;
}

export type CommandRunner = (options: RunCommandOptions) => Promise<RunCommandResult>;

const DEFAULT_TIMEOUT_MS = 90_000;
const MAX_OUTPUT_CHARS = 16_000;
const MAX_STDERR_CHARS = 1_200;

function clip(value: string, max: number): string {
	const trimmed = value.trim();
	if (trimmed.length <= max) return trimmed;
	return `${trimmed.slice(0, max - 1)}…`;
}

export function buildSearchPrompt(query: string, focusUrl?: string): string {
	const lines = [
		"Search the live web to answer the query below accurately and concisely.",
		"Use web search (and fetch pages when needed to verify details). Do not inspect local files or run local commands.",
		"Rules:",
		"- Prefer official documentation, specs, release notes, and primary sources.",
		"- Include exact versions, flags, config keys, or dates when relevant.",
		"- Cite the exact raw URLs you verified next to the claims they support.",
		"- If sources disagree or a detail could not be verified from fetched pages, say so explicitly.",
		"- Keep the response compact and factual (no preamble).",
		"",
		`Query: ${query.trim()}`,
	];
	if (focusUrl?.trim()) {
		lines.push(`Focus URL to check first (if relevant): ${focusUrl.trim()}`);
	}
	return lines.join("\n");
}

export function buildClaudeArgs(
	prompt: string,
	options: { model?: string; effort?: string } = {},
): string[] {
	const model = options.model ?? process.env.PI_WEB_SEARCH_CLAUDE_MODEL ?? "sonnet";
	const effort = options.effort ?? process.env.PI_WEB_SEARCH_CLAUDE_EFFORT ?? "medium";
	return [
		"-p",
		"--no-session-persistence",
		"--tools",
		"WebSearch,WebFetch",
		"--allowedTools",
		"WebSearch,WebFetch",
		"--strict-mcp-config",
		"--permission-mode",
		"dontAsk",
		"--model",
		model,
		"--effort",
		effort,
		prompt,
	];
}

export function buildCodexArgs(
	prompt: string,
	outputFile: string,
	options: { model?: string; effort?: string; workdir?: string } = {},
): string[] {
	const model = options.model ?? process.env.PI_WEB_SEARCH_CODEX_MODEL ?? "gpt-6.2-sol";
	const effort = options.effort ?? process.env.PI_WEB_SEARCH_CODEX_EFFORT ?? "medium";
	const args = [
		"exec",
		"--ephemeral",
		"--skip-git-repo-check",
		"--ignore-user-config",
		"-s",
		"read-only",
		"-c",
		'web_search="live"',
		"-c",
		`model_reasoning_effort="${effort}"`,
		"-c",
		'approval_policy="never"',
		"-C",
		options.workdir ?? tmpdir(),
		"-o",
		outputFile,
	];
	if (model) {
		args.push("-m", model);
	}
	args.push(prompt);
	return args;
}

export function runCommand(options: RunCommandOptions): Promise<RunCommandResult> {
	return new Promise((resolve) => {
		if (options.signal?.aborted) {
			resolve({ code: null, stdout: "", stderr: "", timedOut: false, aborted: true });
			return;
		}

		const child = spawn(options.command, options.args, {
			cwd: options.cwd,
			env: options.env ?? process.env,
			stdio: ["ignore", "pipe", "pipe"],
		});

		let stdout = "";
		let stderr = "";
		let timedOut = false;
		let aborted = false;
		let settled = false;

		const finish = (result: RunCommandResult) => {
			if (settled) return;
			settled = true;
			clearTimeout(timer);
			options.signal?.removeEventListener("abort", onAbort);
			resolve(result);
		};

		const terminate = () => {
			try {
				child.kill("SIGTERM");
			} catch {
				// ignore
			}
			setTimeout(() => {
				if (!settled) {
					try {
						child.kill("SIGKILL");
					} catch {
						// ignore
					}
				}
			}, 1_500).unref();
		};

		const onAbort = () => {
			aborted = true;
			terminate();
		};
		options.signal?.addEventListener("abort", onAbort, { once: true });

		const timer = setTimeout(() => {
			timedOut = true;
			terminate();
		}, options.timeoutMs);
		timer.unref();

		child.stdout?.setEncoding("utf8");
		child.stdout?.on("data", (chunk: string) => {
			if (stdout.length < MAX_OUTPUT_CHARS * 2) stdout += chunk;
		});

		child.stderr?.setEncoding("utf8");
		child.stderr?.on("data", (chunk: string) => {
			if (stderr.length < MAX_OUTPUT_CHARS) stderr += chunk;
		});

		child.on("error", (err) => {
			finish({
				code: null,
				stdout,
				stderr,
				timedOut,
				aborted,
				spawnError: err.message,
			});
		});

		child.on("close", (code) => {
			finish({ code, stdout, stderr, timedOut, aborted });
		});
	});
}

export async function runClaudeSearch(
	prompt: string,
	options: {
		timeoutMs?: number;
		signal?: AbortSignal;
		runner?: CommandRunner;
		command?: string;
	} = {},
): Promise<ProviderResult> {
	const started = Date.now();
	const runner = options.runner ?? runCommand;
	const res = await runner({
		command: options.command ?? "claude",
		args: buildClaudeArgs(prompt),
		cwd: tmpdir(),
		timeoutMs: options.timeoutMs ?? DEFAULT_TIMEOUT_MS,
		signal: options.signal,
	});
	const durationMs = Date.now() - started;

	if (res.spawnError) {
		return { provider: "claude", ok: false, output: "", error: res.spawnError, durationMs };
	}
	if (res.aborted) {
		return { provider: "claude", ok: false, output: "", error: "aborted", durationMs };
	}
	if (res.timedOut) {
		return {
			provider: "claude",
			ok: false,
			output: clip(res.stdout, MAX_OUTPUT_CHARS),
			error: `timed out after ${Math.round((options.timeoutMs ?? DEFAULT_TIMEOUT_MS) / 1000)}s`,
			durationMs,
		};
	}
	const output = clip(res.stdout, MAX_OUTPUT_CHARS);
	if (res.code !== 0 || !output) {
		const detail = clip(res.stderr || res.stdout || `exit code ${res.code ?? "unknown"}`, MAX_STDERR_CHARS);
		return { provider: "claude", ok: false, output, error: detail, durationMs };
	}
	return { provider: "claude", ok: true, output, durationMs };
}

export async function runCodexSearch(
	prompt: string,
	options: {
		timeoutMs?: number;
		signal?: AbortSignal;
		runner?: CommandRunner;
		command?: string;
	} = {},
): Promise<ProviderResult> {
	const started = Date.now();
	const runner = options.runner ?? runCommand;
	const dir = mkdtempSync(join(tmpdir(), "pi-web-search-"));
	const outFile = join(dir, "last-message.txt");
	try {
		const res = await runner({
			command: options.command ?? "codex",
			args: buildCodexArgs(prompt, outFile, { workdir: dir }),
			cwd: dir,
			timeoutMs: options.timeoutMs ?? DEFAULT_TIMEOUT_MS,
			signal: options.signal,
		});
		const durationMs = Date.now() - started;

		let fileOutput = "";
		try {
			fileOutput = readFileSync(outFile, "utf8");
		} catch {
			// fall back to stdout if -o file was not written
		}

		if (res.spawnError) {
			return { provider: "codex", ok: false, output: "", error: res.spawnError, durationMs };
		}
		if (res.aborted) {
			return { provider: "codex", ok: false, output: "", error: "aborted", durationMs };
		}
		if (res.timedOut) {
			return {
				provider: "codex",
				ok: false,
				output: clip(fileOutput || res.stdout, MAX_OUTPUT_CHARS),
				error: `timed out after ${Math.round((options.timeoutMs ?? DEFAULT_TIMEOUT_MS) / 1000)}s`,
				durationMs,
			};
		}
		const output = clip(fileOutput || res.stdout, MAX_OUTPUT_CHARS);
		if (res.code !== 0 || !output) {
			const detail = clip(res.stderr || res.stdout || `exit code ${res.code ?? "unknown"}`, MAX_STDERR_CHARS);
			return { provider: "codex", ok: false, output, error: detail, durationMs };
		}
		return { provider: "codex", ok: true, output, durationMs };
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
}

export function formatSearchReport(
	query: string,
	provider: SearchProvider,
	results: readonly ProviderResult[],
): { text: string; anyOk: boolean } {
	const anyOk = results.some((r) => r.ok);
	const lines: string[] = [`Web search results for: ${query.trim()}`];

	if (provider === "both" && results.length > 1) {
		lines.push(
			"Synthesize both providers below: prefer corroborated facts and official cited URLs, and explicitly note any discrepancies or single-source claims.",
		);
	} else if (provider === "auto" && results.length > 1) {
		lines.push("Codex failed or timed out; fell back to Claude.");
	}

	for (const result of results) {
		const secs = (result.durationMs / 1000).toFixed(1);
		const label = result.provider === "claude" ? "Claude" : "Codex";
		lines.push("");
		if (result.ok) {
			lines.push(`## ${label} (${secs}s)`);
			lines.push(result.output);
		} else {
			lines.push(`## ${label} (failed after ${secs}s)`);
			lines.push(`Error: ${result.error ?? "unknown error"}`);
			if (result.output) {
				lines.push("Partial output:");
				lines.push(result.output);
			}
		}
	}

	return { text: lines.join("\n"), anyOk };
}

export async function executeWebSearch(
	params: {
		query: string;
		provider?: SearchProvider;
		url?: string;
		timeout_seconds?: number;
	},
	options: {
		signal?: AbortSignal;
		runner?: CommandRunner;
		claudeCommand?: string;
		codexCommand?: string;
		onStatus?: (message: string) => void;
	} = {},
): Promise<{ text: string; results: ProviderResult[]; anyOk: boolean }> {
	const query = params.query.trim();
	if (!query) {
		throw new Error("query must be a non-empty string");
	}
	const provider: SearchProvider = params.provider ?? "auto";
	const timeoutSec = Math.max(10, Math.min(300, params.timeout_seconds ?? 90));
	const timeoutMs = timeoutSec * 1000;
	const prompt = buildSearchPrompt(query, params.url);

	let results: ProviderResult[];
	if (provider === "auto") {
		const codexRes = await runCodexSearch(prompt, {
			timeoutMs,
			signal: options.signal,
			runner: options.runner,
			command: options.codexCommand,
		});
		if (codexRes.ok || options.signal?.aborted) {
			results = [codexRes];
		} else {
			options.onStatus?.("Codex failed/timed out; falling back to Claude...");
			const claudeRes = await runClaudeSearch(prompt, {
				timeoutMs,
				signal: options.signal,
				runner: options.runner,
				command: options.claudeCommand,
			});
			results = [codexRes, claudeRes];
		}
	} else {
		const tasks: Promise<ProviderResult>[] = [];
		if (provider === "codex" || provider === "both") {
			tasks.push(
				runCodexSearch(prompt, {
					timeoutMs,
					signal: options.signal,
					runner: options.runner,
					command: options.codexCommand,
				}),
			);
		}
		if (provider === "claude" || provider === "both") {
			tasks.push(
				runClaudeSearch(prompt, {
					timeoutMs,
					signal: options.signal,
					runner: options.runner,
					command: options.claudeCommand,
				}),
			);
		}
		results = await Promise.all(tasks);
	}

	const report = formatSearchReport(query, provider, results);
	return { text: report.text, results, anyOk: report.anyOk };
}

export default function webSearchExtension(pi: ExtensionAPI) {
	pi.registerTool({
		name: "web_search",
		label: "Web search",
		description:
			"Search the live web and read public documentation by delegating to local Codex and/or Claude Code CLI web search in read-only ephemeral mode. Defaults to 'auto' (Codex gpt-6.2-sol medium, with automatic fallback to Claude sonnet medium if Codex fails or times out). Pass provider='both' to run both in parallel when you want cross-checked sources on a tricky question.",
		annotations: {
			readOnlyHint: true,
			destructiveHint: false,
			idempotentHint: true,
			openWorldHint: true,
		},
		promptGuidelines: [
			"Use web_search when you need current public documentation, release notes, library/API references, or live web facts that are not in the local repo or internal Glean.",
			"Leave provider unset ('auto') for normal lookups (Codex gpt-6.2-sol medium with automatic Claude sonnet medium fallback); pass provider='both' only when you want two independent sources synthesized on an ambiguous or high-stakes question.",
			"Never send secrets, tokens, or proprietary internal data in web_search queries.",
		],
		parameters: {
			type: "object",
			additionalProperties: false,
			required: ["query"],
			properties: {
				query: {
					type: "string",
					description: "Self-contained web search question or documentation lookup (no secrets or proprietary code).",
				},
				provider: {
					type: "string",
					enum: ["auto", "codex", "claude", "both"],
					description: "Search backend: 'auto' (default: Codex with Claude fallback), 'codex', 'claude', or 'both' (parallel cross-check).",
				},
				url: {
					type: "string",
					description: "Optional specific public URL to inspect first.",
				},
				timeout_seconds: {
					type: "number",
					description: "Per-provider timeout in seconds (10-300, default 90).",
				},
			},
		} as any,
		async execute(_callId, params, signal, onUpdate) {
			const provider = params.provider ?? "auto";
			const emitStatus = (status: string) =>
				onUpdate?.({
					content: [{ type: "text", text: status }],
					details: { provider, query: params.query },
				});
			emitStatus(
				`Searching web via ${
					provider === "auto"
						? "Codex (Claude fallback)"
						: provider === "both"
							? "Codex + Claude"
							: provider
				}...`,
			);
			const { text, results, anyOk } = await executeWebSearch(params, {
				signal,
				onStatus: emitStatus,
			});
			return {
				content: [{ type: "text", text }],
				details: {
					provider,
					anyOk,
					providers: results.map((r) => ({
						provider: r.provider,
						ok: r.ok,
						durationMs: r.durationMs,
						error: r.error,
					})),
				},
				...(anyOk ? {} : { isError: true }),
			};
		},
	});
}
