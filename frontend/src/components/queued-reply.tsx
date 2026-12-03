import { useEffect, useRef, useState } from "react";

/**
 * Ghost message on the team's side of the conversation while the AI drafts a
 * reply. It marks where the draft will land, so the person is never left
 * guessing whether anything is happening.
 *
 * "pending" = waiting in the queue, "running" = being written.
 * The timer starts when this mounts, which is when the person first sees the
 * wait, so it is honest about what they have been looking at.
 */
export function QueuedReply({
	status,
	name,
}: {
	status: "pending" | "running";
	name: string;
}) {
	const [seconds, setSeconds] = useState(0);
	const ref = useRef<HTMLElement>(null);
	useEffect(() => {
		const started = Date.now();
		const timer = setInterval(
			() => setSeconds(Math.floor((Date.now() - started) / 1000)),
			1000,
		);
		return () => clearInterval(timer);
	}, []);
	useEffect(() => {
		const reduce = window.matchMedia(
			"(prefers-reduced-motion: reduce)",
		).matches;
		ref.current?.scrollIntoView({
			block: "nearest",
			behavior: reduce ? "auto" : "smooth",
		});
	}, []);
	const label =
		status === "running"
			? `Writing a reply to ${name}`
			: "Queued, waiting for the AI";
	return (
		<article className="message-item outgoing queued-reply" ref={ref}>
			<div className="message-meta">
				<span>OnePeak team · AI draft</span>
			</div>
			<output className="message-bubble" data-stage={status}>
				<span className="queued-dots" aria-hidden="true">
					<i />
					<i />
					<i />
				</span>
				<span className="queued-label">{label}</span>
				{seconds >= 2 && (
					<span className="queued-elapsed" aria-hidden="true">
						{seconds}s
					</span>
				)}
			</output>
		</article>
	);
}
