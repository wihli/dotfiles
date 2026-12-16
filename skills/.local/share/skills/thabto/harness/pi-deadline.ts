import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

// The driver still owns the hard timeout. Reserve a final model turn for reporting.
export default function deadline(pi: ExtensionAPI) {
    const finishAt = Number(process.env.THABTO_FINISH_AT_MS);
    if (!Number.isFinite(finishAt)) return;

    // A one-shot review has no next prompt to compact the finished answer for.
    let answered = false;
    pi.on("turn_end", event => {
        answered = event.message?.stopReason === "stop"
            && event.toolResults.length === 0;
    });
    pi.on("session_before_compact", event => {
        if (answered && event.reason === "threshold" && !event.willRetry) return { cancel: true };
    });

    let finishing = false;
    pi.on("turn_start", () => {
        answered = false;
        if (finishing || Date.now() < finishAt) return;
        finishing = true;
        pi.setActiveTools([]);
    });
    pi.on("context", event => {
        if (!finishing) return;
        return {
            messages: [...event.messages, {
                role: "user" as const,
                content: "The investigation budget has ended. Give your final answer now using the evidence gathered. State any gaps and unverified claims explicitly. Do not call more tools.",
                timestamp: Date.now(),
            }],
        };
    });
}
