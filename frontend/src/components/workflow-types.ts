export type Comparison = {
	field: string;
	operator: string;
	value: string | number | boolean;
	threshold?: number;
};
export type Condition = {
	type: "condition";
	if: { mode: "all" | "any"; comparisons: Comparison[] };
	then: Step[];
	else?: Step[];
};
export type Action = {
	type: "action";
	action: "send_email" | "flag_for_review" | "close_posting" | "call_webhook";
	subject?: string;
	body?: string;
	mode?: "draft" | "auto";
	meeting_link?: string;
	reason?: string;
	url?: string;
	secret?: string;
};
export type Step = Condition | Action;
export type Workflow = {
	id?: string;
	name: string;
	enabled: boolean;
	job_posting_id: string | null;
	trigger: string;
	definition: { steps: Step[] };
	run_count?: number;
	last_run?: number | null;
};
export type Job = { id: string; title: string };
export type Applicant = {
	id: string;
	first_name: string;
	last_name: string;
	job_title: string;
};
export type LogEntry = {
	step?: string;
	type?: string;
	status: string;
	branch?: string;
	reason?: string;
	error?: string;
	subject?: string;
	body?: string;
	status_code?: number;
	[key: string]: unknown;
};
export type Run = {
	id: string;
	workflow_name: string;
	applicant_name: string;
	status: string;
	started_at: number;
	log: LogEntry[];
};
export const fields: Record<string, string> = {
	score: "Application score",
	cv_score: "CV score",
	message_score: "Message score",
	message_flagged: "Message flagged",
	source: "Application source",
	qualified_count: "Qualified candidates for this posting",
};
export const actions: Record<Action["action"], string> = {
	send_email: "Create an email",
	flag_for_review: "Flag for HR review",
	close_posting: "Close job posting",
	call_webhook: "Call a webhook",
};
export const fresh = (): Workflow => ({
	name: "",
	enabled: false,
	job_posting_id: null,
	trigger: "review_completed",
	definition: { steps: [] },
});
export const rule = (): Comparison => ({
	field: "score",
	operator: ">=",
	value: 70,
});
export const action = (kind: Action["action"]): Action =>
	kind === "send_email"
		? {
				type: "action",
				action: kind,
				subject: "Next steps for {job_title}",
				body: "Hi {first_name},\n\nWe would like to meet you. Choose a time here: {meeting_link}",
				mode: "draft",
				meeting_link: "",
			}
		: kind === "flag_for_review"
			? {
					type: "action",
					action: kind,
					reason: "Please review this application.",
				}
			: kind === "call_webhook"
				? { type: "action", action: kind, url: "", secret: "" }
				: { type: "action", action: kind };
export const condition = (): Condition => ({
	type: "condition",
	if: { mode: "all", comparisons: [rule()] },
	// biome-ignore lint/suspicious/noThenProperty: The API stores workflow branches as arrays named then and else.
	then: [],
	else: [],
});
export const timestamp = (v: number) => new Date(v * 1000).toLocaleString();
