// Loads AGENTS.md files from subdirectories the agent works in. Pi itself
// loads context files only from the working directory and its parents, so a
// session started at a monorepo root never sees the instructions in
// packages/foo/AGENTS.md. When a read, edit or write touches a file below the
// working directory, this appends the AGENTS.md of every directory between
// the working directory and that file to the tool result, once per session.
// Calls nested in codemode scripts count too: their results reach only the
// script, so the context goes on the outer codemode result the model sees.
// A line that is only `@file.md` is replaced by that file, one level deep,
// matching the include syntax Claude Code reads.
import { existsSync, readFileSync, realpathSync, statSync } from "node:fs";
import { dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

export const CONTEXT_FILENAMES = ["AGENTS.override.md", "AGENTS.md", "CLAUDE.md"];
const PATH_TOOLS = new Set(["read", "edit", "write"]);
const MARKER = "[subdir-context] ";
const DEFAULT_MAX_FILE_BYTES = 48 * 1024;
const DEFAULT_MAX_RESULT_BYTES = 96 * 1024;
const INCLUDE_LINE = /^\s*@([^\s@]+\.md)\s*$/;

export interface Limits {
	maxFileBytes: number;
	maxResultBytes: number;
}

export function isSubdirContextDisabled(env: NodeJS.ProcessEnv = process.env): boolean {
	const val = (env.AGENT_SUBDIR_CONTEXT_DISABLE ?? "").trim().toLowerCase();
	return val === "1" || val === "true" || val === "yes";
}

function realOrResolved(p: string): string {
	try {
		return realpathSync(p);
	} catch {
		return resolve(p);
	}
}

function isInside(root: string, p: string): boolean {
	const rel = relative(root, p);
	return rel !== "" && !rel.startsWith("..") && !isAbsolute(rel);
}

/** The context file Pi would pick in `dir`, if any. */
export function contextFileIn(dir: string): string | undefined {
	for (const name of CONTEXT_FILENAMES) {
		const candidate = join(dir, name);
		try {
			if (statSync(candidate).isFile()) return candidate;
		} catch {
			// missing: try the next name
		}
	}
	return undefined;
}

/**
 * Context files for the directories strictly between `cwd` and the file at
 * `filePath`, outermost first. Directories at or above `cwd` are Pi's own.
 */
export function contextFilesFor(cwd: string, filePath: string): string[] {
	const root = realOrResolved(cwd);
	const absolute = realOrResolved(isAbsolute(filePath) ? filePath : join(cwd, filePath));
	if (!isInside(root, absolute)) return [];
	let dir = existsSync(absolute) && statSync(absolute).isDirectory() ? absolute : dirname(absolute);
	const found: string[] = [];
	while (isInside(root, dir)) {
		const file = contextFileIn(dir);
		if (file) found.unshift(file);
		dir = dirname(dir);
	}
	return found;
}

function truncate(text: string, maxBytes: number, label: string): string {
	const bytes = Buffer.byteLength(text, "utf8");
	if (bytes <= maxBytes) return text;
	const cut = Buffer.from(text, "utf8").subarray(0, maxBytes).toString("utf8");
	return `${cut}\n[truncated at ${maxBytes} of ${bytes} bytes; read ${label} for the rest]`;
}

/** Replaces whole-line `@file.md` includes with the file, one level deep. */
export function expandIncludes(
	content: string,
	contextFile: string,
	root: string,
	maxFileBytes: number,
): { text: string; included: string[] } {
	const included: string[] = [];
	const base = dirname(contextFile);
	const lines = content.split("\n").map((line) => {
		const match = INCLUDE_LINE.exec(line);
		if (!match) return line;
		const target = realOrResolved(join(base, match[1]));
		if (!isInside(root, target) || !existsSync(target) || !statSync(target).isFile()) return line;
		included.push(target);
		const label = relative(root, target);
		const body = truncate(readFileSync(target, "utf8"), maxFileBytes, label);
		return `<!-- included from ${label} -->\n${body.trimEnd()}\n<!-- end ${label} -->`;
	});
	return { text: lines.join("\n"), included };
}

/**
 * The text to append for `files`, skipping any in `loaded` and adding the
 * rest to it. Returns undefined when nothing is new.
 */
export function buildContextNote(
	cwd: string,
	files: string[],
	loaded: Set<string>,
	limits: Limits = { maxFileBytes: DEFAULT_MAX_FILE_BYTES, maxResultBytes: DEFAULT_MAX_RESULT_BYTES },
): string | undefined {
	const root = realOrResolved(cwd);
	const sections: string[] = [];
	let used = 0;
	for (const file of files) {
		const key = realOrResolved(file);
		if (loaded.has(key)) continue;
		const label = relative(root, key);
		const raw = readFileSync(key, "utf8");
		const { text, included } = expandIncludes(raw, key, root, limits.maxFileBytes);
		const section = `${MARKER}${label}\n${truncate(text, limits.maxFileBytes, label).trimEnd()}`;
		const size = Buffer.byteLength(section, "utf8");
		if (used + size > limits.maxResultBytes) {
			sections.push(`${MARKER}${label}\n[skipped: over the ${limits.maxResultBytes}-byte limit for one result; read it directly]`);
			loaded.add(key);
			continue;
		}
		used += size;
		loaded.add(key);
		for (const inc of included) loaded.add(inc);
		sections.push(section);
	}
	if (sections.length === 0) return undefined;
	return [
		"Directory instructions for files touched above. Follow them for work in those directories.",
		...sections,
	].join("\n\n");
}

interface BranchEntry {
	type?: string;
	id?: string;
	firstKeptEntryId?: string;
	message?: { role?: string; content?: unknown };
}

/** Context files already injected into the part of the session the model still sees. */
export function loadedFromBranch(cwd: string, branch: readonly BranchEntry[]): Set<string> {
	const root = realOrResolved(cwd);
	let start = 0;
	for (let i = branch.length - 1; i >= 0; i--) {
		const entry = branch[i];
		if (entry.type !== "compaction") continue;
		const kept = branch.findIndex((e) => e.id === entry.firstKeptEntryId);
		start = kept >= 0 ? kept : i + 1;
		break;
	}
	const loaded = new Set<string>();
	for (const entry of branch.slice(start)) {
		if (entry.type !== "message" || entry.message?.role !== "toolResult") continue;
		const content = entry.message.content;
		if (!Array.isArray(content)) continue;
		for (const part of content) {
			const text = typeof part?.text === "string" ? part.text : "";
			for (const line of text.split("\n")) {
				if (line.startsWith(MARKER)) loaded.add(realOrResolved(join(root, line.slice(MARKER.length).trim())));
			}
		}
	}
	return loaded;
}

function rootCallId(event: { toolCallId: string; parentToolCallId?: string }): string {
	return event.parentToolCallId ? event.toolCallId.split("/")[0] : event.toolCallId;
}

export default function subdirContextExtension(pi: ExtensionAPI) {
	if (isSubdirContextDisabled()) return;
	let loaded = new Set<string>();
	const pending = new Map<string, Set<string>>();

	const rebuild = (_event: unknown, ctx: any) => {
		pending.clear();
		try {
			loaded = loadedFromBranch(ctx.cwd, ctx.sessionManager.getBranch() as BranchEntry[]);
		} catch {
			loaded = new Set();
		}
	};
	pi.on("session_start", rebuild);
	pi.on("session_compact", rebuild);

	pi.on("tool_call", async (event: any, ctx) => {
		if (!PATH_TOOLS.has(event.toolName)) return undefined;
		const path = event.input?.path;
		if (typeof path !== "string" || path === "") return undefined;
		try {
			const files = contextFilesFor(ctx.cwd, path);
			if (files.length === 0) return undefined;
			const id = rootCallId(event);
			const set = pending.get(id) ?? new Set<string>();
			for (const f of files) set.add(f);
			pending.set(id, set);
		} catch {
			// context loading is best-effort and never blocks a tool
		}
		return undefined;
	});

	pi.on("tool_result", async (event: any, ctx) => {
		if (event.parentToolCallId) return undefined;
		const files = pending.get(event.toolCallId);
		pending.delete(event.toolCallId);
		if (!files || files.size === 0) return undefined;
		try {
			const note = buildContextNote(ctx.cwd, [...files], loaded);
			if (!note) return undefined;
			const content = [...(Array.isArray(event.content) ? event.content : []), { type: "text", text: note }];
			return { content, structuredContent: event.structuredContent };
		} catch {
			return undefined;
		}
	});
}
