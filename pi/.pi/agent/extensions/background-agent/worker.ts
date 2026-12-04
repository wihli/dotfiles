// Only these tools are loaded into the headless Pi process. Repository code,
// tests and model-authored commands execute below the macOS sandbox boundary.
import { execFile } from "node:child_process";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { Type } from "typebox";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const run = promisify(execFile);
const profile = join(dirname(fileURLToPath(import.meta.url)), "worker.sb");
const result = (text: string) => ({ content: [{ type: "text" as const, text }], details: {} });
const tools = ["workspace", "ci_read", "request_action"];

export default function worker(pi: ExtensionAPI) {
	const job = process.cwd();
	const info = JSON.parse(readFileSync(join(job, "status.json"), "utf8"));
	const work = info.workspace;
	const scratch = join(job, "scratch");
	const request = join(job, "request.json");
	const args = ["-D", "SOURCE=" + (info.checkout ? work : info.root), "-D", "WORK=" + work, "-D", "SCRATCH=" + scratch, "-D", "ACCESS=" + info.access, "-f", profile];
	const env = { HOME: scratch, TMPDIR: scratch, PATH: "/usr/bin:/bin:/opt/homebrew/bin:/opt/local/bin", LC_ALL: "C" };

	pi.on("session_start", async (_event, ctx) => {
		if (ctx.mode !== "json" || pi.getActiveTools().sort().join() !== [...tools].sort().join())
			throw new Error("Unexpected background agent tool set");
		await run("/usr/bin/sandbox-exec", [...args, "/usr/bin/true"], { cwd: work, env });
		writeFileSync(join(job, "ready"), info.revision, { mode: 0o600, flag: "wx" });
	});
	pi.on("tool_call", event => {
		if (!existsSync(join(job, "ready")) || !tools.includes(event.toolName) || existsSync(request))
			return { block: true, terminate: true, reason: "Agent scope unavailable or an owner decision is pending" };
	});
	pi.registerTool({
		name: "workspace", label: "Workspace command",
		description: "Run a POSIX shell command to investigate, edit, or test within the assigned workspace. Network is disabled. Reads and writes depend on assigned scope. Use relative paths. No Git metadata or host credentials.",
		parameters: Type.Object({ command: Type.String({minLength: 1, maxLength: 64000}) }),
		async execute(_id, {command}, signal) {
			try {
				const out = await run("/usr/bin/sandbox-exec", [...args, "/bin/sh", "-c", command],
					{ cwd: work, env, signal, timeout: 120000, maxBuffer: 1024 * 1024 });
				return result((out.stdout + out.stderr).slice(-32000) || "(exit 0)");
			} catch (error: any) {
				throw new Error(("Command failed (" + (error.code ?? error.signal) + ")\n" + (error.stdout || "") + (error.stderr || "")).slice(-32000));
			}
		},
	});
	pi.registerTool({
		name: "ci_read", label: "Read Buildkite",
		description: "Fetch Buildkite jobs for a build (org, pipeline, build) or the log of one job (org, job UUID).",
		parameters: Type.Object({ org: Type.String({pattern: "^[a-zA-Z0-9][a-zA-Z0-9_-]*$"}),
			pipeline: Type.Optional(Type.String({pattern:"^[a-zA-Z0-9][a-zA-Z0-9_-]*$"})),
			build: Type.Optional(Type.Integer({minimum:1})), state: Type.Optional(Type.Union([Type.Literal("failed"), Type.Literal("running"), Type.Literal("passed")])),
			job: Type.Optional(Type.String({pattern:"^[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12}$"})) }),
		async execute(_id, p, signal) {
			const command = p.job ? ["job", "log", p.job, "--agent", "--max-tokens", "4000"] :
				p.pipeline && p.build ? ["job", "list", "--pipeline", p.pipeline, "--build", String(p.build), "--limit", "100", "--json", ...(p.state ? ["--state", p.state] : [])] : undefined;
			if (!command) throw new Error("Provide a job UUID or a pipeline and build");
			const out = await run("/opt/homebrew/bin/bk", [...command, "--org", p.org, "--no-input", "--no-pager"],
				{ cwd: job, signal, timeout: 30000, maxBuffer: 2 * 1024 * 1024 });
			if (p.job) return result(out.stdout.slice(-32000));
			const jobs = JSON.parse(out.stdout);
			if (!Array.isArray(jobs)) throw new Error("Unexpected job-list response");
			return result(JSON.stringify({ limit: 100, returned: jobs.length, jobs: jobs.map(
				({ id, name, state, exit_status, step_key }) => ({ id, name, state, exit_status, step_key })
			) }));
		},
	});
	pi.registerTool({
		name: "request_action", label: "Ask owner", description: "Stop and return the exact requested action, target, and reason to the owning chat when authority or information is missing.",
		parameters: Type.Object({ action: Type.String({minLength:1,maxLength:4000}), target: Type.String({maxLength:2000}), reason: Type.String({maxLength:2000}) }),
		async execute(_id, params) {
			writeFileSync(request, JSON.stringify(params), { mode: 0o600, flag: "wx" });
			return result("Request saved. Finish with a short handoff to the owner.");
		},
	});
}
