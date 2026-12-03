import {
	RiArrowDownSLine,
	RiCheckLine,
	RiFileTextLine,
	RiFlagLine,
	RiTimeLine,
} from "@remixicon/react";
import type { ReactNode } from "react";
import { GeneratedMarkdown } from "@/components/generated-markdown";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Tip, TooltipProvider } from "@/components/ui/tooltip";
import type { ApplicationScoring } from "@/lib/scoring";
import "./candidate-assessment.css";
import {
	CvGaps,
	CvInsights,
	type CvInsightsData,
	type InsightsJob,
	MessageSentiment,
} from "@/components/candidate-cv-insights";

type Assessment = {
	cv_insights?: CvInsightsData | null;
	insights_status?: string;
	insights_ai_error?: { title: string; message: string } | null;
	scoring?: ApplicationScoring;
	match_score: number | null;
	match_evidence: string | null;
	ai_summary: string | null;
	review_status: string;
	message: string;
	message_review?: {
		status: string;
		score?: number | null;
		inconsistent?: boolean;
		flagged: boolean;
		reason: string | null;
		explanation: string | null;
	};
};

/** Score bands: 75+ strong (green), 50-74 mixed (orange), under 50 weak (coral). */
type Tone = "strong" | "fair" | "weak" | "pending";
const toneFor = (score: number | null | undefined): Tone =>
	score === null || score === undefined
		? "pending"
		: score >= 75
			? "strong"
			: score >= 50
				? "fair"
				: "weak";

// Only split explicit list items. Free-form provider output stays intact.
export function evidenceItems(text: string) {
	const lines = text.trim().split(/\r?\n/);
	const items: string[] = [];
	for (const line of lines) {
		const item = line.match(/^\s*(?:[-*+]\s+|\d+[.)]\s+)(.+)$/);
		if (item) items.push(item[1]);
		else if (line.trim()) {
			if (!items.length) return [text.trim()];
			items[items.length - 1] += `\n${line}`;
		}
	}
	return items;
}

/**
 * Clamps long text to a few lines; the full text opens on hover or focus.
 * Short text renders untouched, so nothing carries a redundant tooltip.
 */
function ClampedText({
	text,
	limit = 120,
	className,
	children,
}: {
	text: string;
	limit?: number;
	className?: string;
	children: ReactNode;
}) {
	if (text.length <= limit)
		return <div className={className}>{children}</div>;
	return (
		<Tip content={children}>
			<div
				className={`clamp-text ${className ?? ""}`}
				// biome-ignore lint/a11y/noNoninteractiveTabindex: keyboard users reach the full text through its tooltip
				tabIndex={0}
			>
				{children}
			</div>
		</Tip>
	);
}

export function MatchEvidence({ text }: { text: string }) {
	if (/^CV mentions:\s*/i.test(text)) {
		return (
			<section
				className="evidence-tags"
				aria-label="Skills mentioned in the CV"
			>
				{text
					.replace(/^CV mentions:\s*/i, "")
					.split(",")
					.map((keyword) => (
						<Badge variant="outline" className="evidence-tag" key={keyword}>
							{keyword.trim()}
						</Badge>
					))}
			</section>
		);
	}
	return (
		<ul className="requirement-evidence" aria-label="Evidence from the CV">
			{evidenceItems(text).map((item) => {
				const fields = item
					.replace(/\*\*/g, "")
					.match(
						/^Requirement:\s*(.+?)\s+[-–—]\s+(?:Evidence from (?:the )?CV:\s*)?([\s\S]+)$/i,
					);
				// These labels reflect explicit wording, never a guessed requirement score.
				const gap =
					/\b(?:no (?:direct |supporting |explicit |clear |requirement )?evidence|not (?:mentioned|demonstrated|found)|missing evidence|no requirement keywords)\b/i.test(
						item,
					);
				const body = fields ? fields[2] : item;
				return (
					<li
						className={gap ? "evidence-row evidence-gap" : "evidence-row"}
						key={item}
					>
						<span className="evidence-row-icon" aria-hidden="true">
							{gap ? <RiFlagLine size={16} /> : <RiFileTextLine size={16} />}
						</span>
						<div>
							<div className="evidence-row-heading">
								{fields && <strong>{fields[1]}</strong>}
								<span className="evidence-row-label">
									{gap ? "Evidence gap" : "CV evidence"}
								</span>
							</div>
							<ClampedText text={body} limit={170}>
								<GeneratedMarkdown>{body}</GeneratedMarkdown>
							</ClampedText>
						</div>
					</li>
				);
			})}
		</ul>
	);
}

export function CandidateAssessment({
	detail,
	onExtractInsights,
	busy = false,
}: {
	detail: Assessment;
	onExtractInsights?: () => void;
	busy?: boolean;
}) {
	const insightsJob: InsightsJob | undefined = onExtractInsights
		? {
				status: detail.insights_status ?? "idle",
				error: detail.insights_ai_error ?? null,
				busy,
				onRequest: onExtractInsights,
			}
		: undefined;
	const previous =
		(detail.ai_summary !== null || detail.match_score !== null) &&
		["pending", "running", "failed"].includes(detail.review_status);
	const message = detail.message_review;
	const hasMessage = !!detail.message.trim();
	const inconsistentMessage =
		hasMessage &&
		(message?.status === "not_provided" || !!message?.inconsistent);
	const messageState = !hasMessage
		? "not_provided"
		: inconsistentMessage ||
				(message?.score !== null &&
					message?.score !== undefined &&
					message.score < 50)
			? "needs_review"
			: (message?.status ?? "not_assessed");
	const messageScore = ["relevant", "needs_review"].includes(messageState)
		? inconsistentMessage
			? null
			: (message?.score ?? null)
		: null;
	const scoring = detail.scoring;
	const applicationScore = scoring?.score ?? null;
	const cvWeight = scoring?.cv_weight ?? (hasMessage ? 70 : 100);
	const messageWeight = scoring?.message_weight ?? (hasMessage ? 30 : 0);
	const verdicts: Record<string, string> = {
		relevant: "Relevant to the application",
		needs_review: "Needs review",
		not_assessed: "Not yet assessed",
		not_provided: "No message provided",
	};
	const MessageIcon =
		messageState === "needs_review"
			? RiFlagLine
			: messageState === "relevant"
				? RiCheckLine
				: RiTimeLine;
	const overallTone = toneFor(applicationScore);
	const cvTone = toneFor(detail.match_score);
	const messageTone: Tone =
		messageState === "needs_review" && messageScore === null
			? "weak"
			: toneFor(messageScore);
	const gapCount = detail.cv_insights?.gaps.length ?? 0;
	const messageFlagged = messageState === "needs_review";
	const messageValue = !hasMessage
		? "Not supplied"
		: messageScore !== null
			? `${messageScore}/100`
			: "Pending";
	const reason = !hasMessage
		? "This application was submitted without a message."
		: (message?.explanation ??
			message?.reason ??
			"Review the candidate to assess their message in the context of this role.");

	return (
		<TooltipProvider>
			<Tabs defaultValue="overview" className="candidate-assessment">
				<TabsList aria-label="Candidate assessment sections">
					<TabsTrigger value="overview">Overview</TabsTrigger>
					<TabsTrigger value="evidence">
						CV evidence
						{gapCount > 0 && (
							<span
								className="tab-count"
								role="img"
								aria-label={`${gapCount} ${gapCount === 1 ? "gap" : "gaps"} to clarify`}
							>
								{gapCount}
							</span>
						)}
					</TabsTrigger>
					<TabsTrigger value="message">
						Message
						{messageFlagged && (
							<RiFlagLine
								size={12}
								className="tab-flag"
								role="img"
								aria-label="Needs review"
							/>
						)}
					</TabsTrigger>
				</TabsList>

				<TabsContent value="overview">
					<section
						className="candidate-section cv-assessment"
						aria-label="Application score assessment"
					>
						<div className="candidate-section-heading">
							<h3>Application score</h3>
						</div>
						<details className="score-card" data-tone={overallTone}>
							<summary>
								<div className="score-card-main">
									<div className="match-score-value">
										<span
											className={
												applicationScore === null ? "pending-score" : undefined
											}
										>
											{applicationScore ?? "Pending"}
										</span>
										{applicationScore !== null && (
											<span className="match-score-unit">/100</span>
										)}
									</div>
									<div className="match-score-context">
										<strong>
											{detail.match_score === null
												? "Awaiting CV review"
												: applicationScore === null
													? "Awaiting message score"
													: "Overall assessment"}
										</strong>
										<span>
											{previous
												? "Previous assessment"
												: "AI-assisted assessment"}
										</span>
									</div>
									<span className="score-card-toggle">
										<span className="score-card-toggle-closed">Details</span>
										<span className="score-card-toggle-open">Hide</span>
										<RiArrowDownSLine size={16} aria-hidden="true" />
									</span>
								</div>
								{applicationScore !== null && (
									<meter
										className="cv-match-meter"
										min={0}
										max={100}
										value={applicationScore}
										aria-label="Application score"
									>
										{applicationScore}/100
									</meter>
								)}
								<div className="score-chips">
									<span className="score-chip" data-tone={cvTone}>
										CV match
										<b>
											{detail.match_score !== null
												? detail.match_score
												: "Pending"}
										</b>
									</span>
									<span className="score-chip" data-tone={messageTone}>
										{messageFlagged && (
											<RiFlagLine size={12} aria-hidden="true" />
										)}
										Message
										<b>
											{!hasMessage
												? "None"
												: messageScore !== null
													? messageScore
													: "Pending"}
										</b>
									</span>
								</div>
							</summary>
							<div className="score-card-body">
								<section
									className="score-breakdown"
									aria-label="Application score breakdown"
								>
									<div data-tone={cvTone}>
										<div>
											<strong>CV match</strong>
											<span>{cvWeight}% weight</span>
										</div>
										<b>
											{detail.match_score !== null
												? `${detail.match_score}/100`
												: "Pending"}
										</b>
										{detail.match_score !== null && (
											<meter
												className="cv-match-meter"
												min={0}
												max={100}
												value={detail.match_score}
												aria-label="CV match to job requirements"
											>
												{detail.match_score}/100
											</meter>
										)}
									</div>
									<div data-tone={messageTone}>
										<div>
											<strong>Message relevance</strong>
											<span>{messageWeight}% weight</span>
										</div>
										<b>{messageValue}</b>
										{messageScore !== null && (
											<meter
												className="cv-match-meter"
												min={0}
												max={100}
												value={messageScore}
												aria-label="Message relevance"
											>
												{messageScore}/100
											</meter>
										)}
										{messageFlagged && (
											<span className="scoring-message-flag">
												<RiFlagLine size={12} aria-hidden="true" /> Message needs
												review
											</span>
										)}
									</div>
								</section>
								{!hasMessage && (
									<p className="assessment-state-note">
										The message is optional. This score uses the CV assessment
										alone.
									</p>
								)}
								{previous && (
									<p className="assessment-state-note">
										The latest review has not completed. This is the earlier
										result.
									</p>
								)}
							</div>
						</details>
					</section>

					<CvInsights insights={detail.cv_insights} job={insightsJob} />

					<details className="assessment-disclosure candidate-summary-disclosure">
						<summary>
							<h3>Candidate summary</h3>
							<span>
								{detail.ai_summary ? "Read overview" : "Awaiting review"}
							</span>
							<RiArrowDownSLine size={18} aria-hidden="true" />
						</summary>
						{previous && (
							<p className="assessment-state-note">
								Previous assessment. The latest review has not completed.
							</p>
						)}
						<GeneratedMarkdown className="summary-copy">
							{detail.ai_summary ??
								"Application safely saved. The summary will appear once review is complete."}
						</GeneratedMarkdown>
					</details>
					<p className="assessment-footnote">
						AI assessment only. Your team makes the hiring decision.
					</p>
				</TabsContent>

				<TabsContent value="evidence">
					<section
						className="candidate-section"
						aria-label="Match evidence from the CV"
					>
						<div className="evidence-heading first">
							<h3>Match evidence</h3>
							<span>Submitted CV</span>
						</div>
						{detail.match_evidence ? (
							<MatchEvidence text={detail.match_evidence} />
						) : (
							<p className="candidate-muted">
								Evidence will appear when the CV has been reviewed.
							</p>
						)}
					</section>
					<CvGaps insights={detail.cv_insights} job={insightsJob} />
				</TabsContent>

				<TabsContent value="message">
					<section
						className="candidate-section application-message-assessment"
						aria-label="Application message assessment"
					>
						<div
							className={`message-verdict message-verdict-${messageState}`}
						>
							<span className="message-verdict-icon" aria-hidden="true">
								<MessageIcon size={20} />
							</span>
							<div>
								<strong>
									{verdicts[messageState] ?? "Assessment unavailable"}
								</strong>
								<span>
									{previous && detail.message
										? "Previous AI relevance assessment"
										: "Message relevance assessment"}
								</span>
							</div>
							<output
								className="message-relevance-score"
								aria-label={
									messageScore !== null
										? `Message relevance: ${messageScore} out of 100`
										: "Message relevance score unavailable"
								}
							>
								{messageScore !== null ? (
									<>
										<strong>
											{messageScore}
											<small>/100</small>
										</strong>
										<span>Relevance</span>
									</>
								) : (
									<span>Score unavailable</span>
								)}
							</output>
						</div>
						<ClampedText
							text={reason}
							limit={170}
							className="message-verdict-reason"
						>
							{reason}
						</ClampedText>
						{inconsistentMessage && (
							<p className="assessment-state-note">
								A message was submitted, but the AI marked it as absent. Review
								again to correct the assessment.
							</p>
						)}
						{detail.message &&
							messageScore === null &&
							["relevant", "needs_review"].includes(messageState) && (
								<p className="assessment-state-note">
									Review again to generate a message relevance score.
								</p>
							)}
						<MessageSentiment insights={detail.cv_insights} />
						{detail.message && (
							<div className="applicant-message-preview">
								<blockquote>
									{detail.message.length > 180
										? `${detail.message.slice(0, 180)}…`
										: detail.message}
								</blockquote>
								{detail.message.length > 180 && (
									<details className="assessment-disclosure message-disclosure">
										<summary>
											<span>Read full message</span>
											<RiArrowDownSLine size={16} aria-hidden="true" />
										</summary>
										<p className="expanded-applicant-message">
											{detail.message}
										</p>
									</details>
								)}
							</div>
						)}
					</section>
				</TabsContent>
			</Tabs>
		</TooltipProvider>
	);
}
