import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { basename, extname, join } from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

export interface ModelPromptTier {
	name?: string;
	file: string;
	patterns: string[];
}

export interface ModelPromptMap {
	tiers?: ModelPromptTier[];
	default?: string;
}

export interface ResolvedModelPrompt {
	model: string;
	tier: string;
	file: string;
	content: string;
}

export function isModelPromptDisabled(env: NodeJS.ProcessEnv = process.env): boolean {
	const val = (env.AGENT_MODEL_PROMPT_DISABLE ?? "").trim().toLowerCase();
	return val === "1" || val === "true" || val === "yes" || val === "on";
}

export function getModelPromptConfigDir(env: NodeJS.ProcessEnv = process.env): string {
	const override = env.AGENT_MODEL_PROMPT_CONFIG_DIR;
	if (override) return override;
	const xdgConfig = env.XDG_CONFIG_HOME;
	const base = xdgConfig || join(homedir(), ".config");
	return join(base, "agent-model-prompts");
}

export function normalizeModelId(raw: string): string {
	let value = raw.trim();
	if (value.includes("[") && value.endsWith("]")) {
		value = value.slice(0, value.lastIndexOf("[")).trim();
	}
	return value;
}

export function globMatch(value: string, pattern: string): boolean {
	const escaped = pattern.replace(/[.+^${}()|[\]\\]/g, "\\$&");
	const regexStr = `^${escaped.replace(/\*/g, ".*").replace(/\?/g, ".")}$`;
	return new RegExp(regexStr, "i").test(value);
}

/**
 * Reject absolute paths, Windows drives, backslashes, and `..` segments lexically.
 * Checked lexically rather than via realpath so Stow's per-file symlinks keep working.
 */
export function isSafeRelativePath(relPath: string): boolean {
	if (!relPath || relPath.startsWith("/") || relPath.includes("\\")) {
		return false;
	}
	const parts = relPath.split("/");
	if (parts.length === 0 || parts.some((part) => part === "" || part === "..")) {
		return false;
	}
	if (parts[0].includes(":")) {
		return false;
	}
	return true;
}

function fileStem(relPath: string): string {
	const base = basename(relPath);
	const ext = extname(base);
	return ext ? base.slice(0, -ext.length) : base;
}

export function resolveModelPrompt(
	model: string,
	options: { configDir?: string; env?: NodeJS.ProcessEnv } = {},
): ResolvedModelPrompt | undefined {
	if (isModelPromptDisabled(options.env)) return undefined;

	const normalized = normalizeModelId(model);
	if (!normalized) return undefined;

	const candidates = [normalized.toLowerCase()];
	const slashIdx = normalized.indexOf("/");
	if (slashIdx !== -1) {
		const stripped = normalized.slice(slashIdx + 1).toLowerCase();
		if (stripped && !candidates.includes(stripped)) {
			candidates.push(stripped);
		}
	}

	const cfgDir = options.configDir ?? getModelPromptConfigDir(options.env);
	let mapping: ModelPromptMap;
	try {
		const parsed = JSON.parse(readFileSync(join(cfgDir, "map.json"), "utf8"));
		if (!parsed || typeof parsed !== "object") return undefined;
		mapping = parsed as ModelPromptMap;
	} catch {
		return undefined;
	}

	let tierName: string | undefined;
	let filename: string | undefined;

	if (Array.isArray(mapping.tiers)) {
		for (const entry of mapping.tiers) {
			if (!entry || typeof entry.file !== "string" || !Array.isArray(entry.patterns)) {
				continue;
			}
			const matched = entry.patterns.some(
				(pat) => typeof pat === "string" && candidates.some((cand) => globMatch(cand, pat)),
			);
			if (matched) {
				tierName = entry.name || fileStem(entry.file);
				filename = entry.file;
				break;
			}
		}
	}

	if (!filename) {
		if (typeof mapping.default === "string" && mapping.default.trim()) {
			tierName = "default";
			filename = mapping.default.trim();
		} else {
			return undefined;
		}
	}

	if (!isSafeRelativePath(filename)) {
		return undefined;
	}

	try {
		const promptPath = join(cfgDir, filename);
		const content = readFileSync(promptPath, "utf8").trim();
		if (!content) return undefined;
		return {
			model: normalized,
			tier: tierName || "default",
			file: filename,
			content,
		};
	} catch {
		return undefined;
	}
}

export function formatSection(resolved: ResolvedModelPrompt): string {
	return `[Model prompt — model: ${resolved.model}, tier: ${resolved.tier}]\n${resolved.content}`;
}

function modelIdFromContext(model: { provider?: string; id?: string } | undefined): string {
	if (!model?.id) return "";
	return model.provider ? `${model.provider}/${model.id}` : model.id;
}

export default function modelPromptExtension(pi: ExtensionAPI) {
	const updateStatus = (
		model: { provider?: string; id?: string } | undefined,
		ui?: { setStatus?: (id: string, text: string | undefined) => void },
	) => {
		if (!ui?.setStatus) return;
		const modelId = modelIdFromContext(model);
		const resolved = modelId ? resolveModelPrompt(modelId) : undefined;
		ui.setStatus("model-prompt", resolved ? `prompt:${resolved.tier}` : undefined);
	};

	pi.on("session_start", async (_event, ctx) => {
		try {
			updateStatus(ctx.model, ctx.ui);
		} catch {
			// Best-effort status indicator only.
		}
	});

	pi.on("model_select", async (event, ctx) => {
		try {
			updateStatus(event.model, ctx.ui);
		} catch {
			// Best-effort status indicator only.
		}
	});

	pi.on("before_agent_start", async (event, ctx) => {
		try {
			const modelId = modelIdFromContext(ctx.model);
			const resolved = modelId ? resolveModelPrompt(modelId) : undefined;
			if (!event.systemPromptOptions?.sections) return undefined;
			if (resolved) {
				event.systemPromptOptions.sections.model_guidance = formatSection(resolved);
			} else {
				delete event.systemPromptOptions.sections.model_guidance;
			}
			updateStatus(ctx.model, ctx.ui);
			return undefined;
		} catch {
			return undefined;
		}
	});
}
