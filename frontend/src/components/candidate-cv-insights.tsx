import "./candidate-cv-insights.css";
import { RiArrowDownSLine, RiInformationLine } from "@remixicon/react";
import { Button } from "@/components/ui/button";
import { Tip } from "@/components/ui/tooltip";

type Confidence = "high" | "medium" | "low" | "not_assessed";
export type CvInsightsData = {
	experience: {
		years: number | null;
		evidence: string;
		confidence: Confidence;
	};
	latest_activity: {
		label: string | null;
		evidence: string;
		confidence: Confidence;
	};
	projects: { name: string; description: string; evidence: string }[];
	sentiment: {
		label: "positive" | "neutral" | "negative" | "mixed" | "not_assessed";
		evidence: string;
		confidence: Confidence;
	};
	gaps: {
		kind: "timeline" | "requirement" | "information";
		title: string;
		evidence: string;
		question: string;
	}[];
};

/**
 * CV insights are their own queued job, separate from the candidate review.
 * Whatever happens here never changes the score, summary or message check.
 */
export type InsightsJob = {
	status: string;
	error: { title: string; message: string } | null;
	busy: boolean;
	onRequest: () => void;
};

export function InsightsJobStatus({
	job,
	hasInsights,
}: {
	job?: InsightsJob;
	hasInsights: boolean;
}) {
	if (!job) return null;
	if (job.status === "pending" || job.status === "running")
		return (
			<output className="insights-job">
				<span className="queued-dots" aria-hidden="true">
					<i />
					<i />
					<i />
				</span>
				{job.status === "running"
					? "Extracting CV insights…"
					: "CV insights queued…"}
			</output>
		);
	if (job.status === "failed")
		return (
			<div className="insights-job failed">
				<div>
					<strong>CV insights: {job.error?.title ?? "Could not finish"}</strong>
					<p>
						{job.error?.message}
						{hasInsights ? " Showing the earlier result." : ""} The review and
						score are not affected.
					</p>
				</div>
				<Button
					size="sm"
					variant="outline"
					disabled={job.busy}
					onClick={job.onRequest}
				>
					Retry
				</Button>
			</div>
		);
	// Nothing queued: older applications, or a finished extraction with nothing to show.
	return hasInsights ? null : (
		<div className="insights-job">
			<p>CV insights have not been extracted for this application.</p>
			<Button
				size="sm"
				variant="outline"
				disabled={job.busy}
				onClick={job.onRequest}
			>
				Extract CV insights
			</Button>
		</div>
	);
}

const confidenceLabel = (value: Confidence) =>
	value === "not_assessed"
		? "Not assessed"
		: `${value.charAt(0).toUpperCase()}${value.slice(1)} confidence`;

/** Source quote and AI confidence, shown on hover or focus instead of inline. */
function FactSource({
	label,
	evidence,
	confidence,
}: {
	label: string;
	evidence: string;
	confidence: Confidence;
}) {
	return evidence ? (
		<Tip
			content={
				<>
					<span className="tip-label">
						CV source · {confidenceLabel(confidence)}
					</span>
					<q className="tip-quote">{evidence}</q>
				</>
			}
		>
			<button
				type="button"
				className="info-button"
				aria-label={`Show CV source for ${label}`}
			>
				<RiInformationLine size={14} aria-hidden="true" />
			</button>
		</Tip>
	) : null;
}

export function CvInsights({
	insights,
	job,
}: {
	insights?: CvInsightsData | null;
	job?: InsightsJob;
}) {
	return (
		<section className="cv-insights" aria-label="CV snapshot">
			<h3>CV snapshot</h3>
			<dl className="cv-facts">
				<div>
					<dt>Years of experience</dt>
					<dd>
						<span>
							{!insights
								? "Not extracted"
								: insights.experience.years === null
									? "Not stated"
									: `${insights.experience.years} ${insights.experience.years === 1 ? "year" : "years"}`}
						</span>
						{insights && (
							<FactSource
								label="years of experience"
								evidence={insights.experience.evidence}
								confidence={insights.experience.confidence}
							/>
						)}
					</dd>
				</div>
				<div>
					<dt>Latest CV activity</dt>
					<dd>
						<span>
							{!insights
								? "Not extracted"
								: (insights.latest_activity.label ?? "Not stated")}
						</span>
						{insights && (
							<FactSource
								label="latest activity"
								evidence={insights.latest_activity.evidence}
								confidence={insights.latest_activity.confidence}
							/>
						)}
					</dd>
				</div>
			</dl>
			<InsightsJobStatus job={job} hasInsights={!!insights} />
			<div className="cv-projects">
				<div className="evidence-heading">
					<h4>Listed projects</h4>
					<span>{insights ? insights.projects.length : "Not extracted"}</span>
				</div>
				{insights?.projects.length ? (
					<ul className="project-chips">
						{insights.projects.map((project) => (
							<li key={project.name}>
								<Tip
									content={
										<>
											<strong className="tip-title">{project.name}</strong>
											{project.description && <span>{project.description}</span>}
											{project.evidence && (
												<q className="tip-quote">{project.evidence}</q>
											)}
										</>
									}
								>
									<button type="button" className="project-chip">
										{project.name}
									</button>
								</Tip>
							</li>
						))}
					</ul>
				) : (
					<p className="assessment-state-note">
						{insights
							? "No projects identified in the submitted CV."
							: "Projects will appear once CV insights are extracted."}
					</p>
				)}
			</div>
		</section>
	);
}

export function CvGaps({
	insights,
	job,
}: {
	insights?: CvInsightsData | null;
	job?: InsightsJob;
}) {
	const kinds = {
		timeline: "Timeline to clarify",
		requirement: "Requirement evidence",
		information: "Missing detail",
	};
	return (
		<section className="cv-gaps" aria-label="Gaps to watch">
			<div className="evidence-heading">
				<h3>Gaps to watch</h3>
				{insights && <span>{insights.gaps.length} to clarify</span>}
			</div>
			{insights?.gaps.length ? (
				insights.gaps.map((gap) => (
					<details className="assessment-disclosure cv-gap" key={gap.title}>
						<summary>
							<strong>{gap.title}</strong>
							<RiArrowDownSLine size={16} aria-hidden="true" />
						</summary>
						<span>{kinds[gap.kind]}</span>
						{gap.evidence && <p>{gap.evidence}</p>}
						<div>
							<strong>Ask the candidate</strong>
							<p>{gap.question}</p>
						</div>
					</details>
				))
			) : (
				<>
					<p className="assessment-state-note">
						{insights
							? "No specific gaps identified in this assessment."
							: "Gaps appear once CV insights are extracted."}
					</p>
					{!insights && <InsightsJobStatus job={job} hasInsights={false} />}
				</>
			)}
		</section>
	);
}

export function MessageSentiment({
	insights,
}: {
	insights?: CvInsightsData | null;
}) {
	const tone = insights?.sentiment;
	const assessed = tone && tone.label !== "not_assessed";
	return (
		<div className="message-sentiment">
			<span className="message-sentiment-label">Message tone</span>
			<span className="message-sentiment-value">
				{assessed
					? tone.label.charAt(0).toUpperCase() + tone.label.slice(1)
					: "Not assessed"}
				{assessed && (
					<span className="tone-confidence">
						{confidenceLabel(tone.confidence)}
					</span>
				)}
			</span>
			<Tip
				content={
					<>
						{assessed ? (
							<q className="tip-quote">{tone.evidence}</q>
						) : (
							<span>
								{insights
									? "Not enough meaningful message text to assess tone."
									: "Tone and confidence will appear once CV insights are extracted."}
							</span>
						)}
						<span className="tip-label">
							Text sentiment only. Confidence is AI-reported and does not affect
							the application score.
						</span>
					</>
				}
			>
				<button
					type="button"
					className="info-button"
					aria-label="About message tone"
				>
					<RiInformationLine size={14} aria-hidden="true" />
				</button>
			</Tip>
		</div>
	);
}
