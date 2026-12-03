/** biome-ignore-all lint/suspicious/noArrayIndexKey: Comparison rows are fully controlled, stateless fields addressed by position in the workflow schema. */
import { useId } from "react";
import { RiDeleteBinLine } from "@remixicon/react";
import { Button } from "@/components/ui/button";
import { fields, rule, type Step, type Comparison } from "./workflow-types";

export function WorkflowNodeFields({
	step,
	onChange,
}: {
	step: Step;
	onChange: (step: Step) => void;
}) {
	const fieldId = useId();
	const index = 0;
	const update = (_index: number, next: Step) => onChange(next);
	return (
		<div className="workflow-node-fields">
			{step.type === "condition" ? (
				<>
					<label>
						Match
						<select
							value={step.if.mode}
							onChange={(e) =>
								update(index, {
									...step,
									if: { ...step.if, mode: e.target.value as "all" | "any" },
								})
							}
						>
							<option value="all">All conditions</option>
							<option value="any">Any condition</option>
						</select>
					</label>
					{step.if.comparisons.map((r, ri) => {
						const change = (next: Comparison) =>
							update(index, {
								...step,
								if: {
									...step.if,
									comparisons: step.if.comparisons.map((c, i) =>
										i === ri ? next : c,
									),
								},
							});
						return (
							<div className="workflow-comparison" key={fieldId + ri}>
								<label>
									Field
									<select
										value={r.field}
										onChange={(e) =>
											change({
												field: e.target.value,
												operator: ["source", "message_flagged"].includes(
													e.target.value,
												)
													? "="
													: ">=",
												value:
													e.target.value === "source"
														? ""
														: e.target.value === "message_flagged"
															? true
															: 70,
												...(e.target.value === "qualified_count"
													? { threshold: 70 }
													: {}),
											})
										}
									>
										{Object.entries(fields).map(([v, label]) => (
											<option key={v} value={v}>
												{label}
											</option>
										))}
									</select>
								</label>
								<label>
									Comparison
									<select
										value={r.operator}
										onChange={(e) => change({ ...r, operator: e.target.value })}
									>
										{(["source", "message_flagged"].includes(r.field)
											? ["=", "!="]
											: [">=", ">", "<=", "<", "=", "!="]
										).map((op) => (
											<option key={op}>{op}</option>
										))}
									</select>
								</label>
								<label htmlFor={fieldId + "-value-" + ri}>
									Value
									{r.field === "message_flagged" ? (
										<select
											id={fieldId + "-value-" + ri}
											value={String(r.value)}
											onChange={(e) =>
												change({ ...r, value: e.target.value === "true" })
											}
										>
											<option value="true">Yes</option>
											<option value="false">No</option>
										</select>
									) : (
										<input
											required
											id={fieldId + "-value-" + ri}
											type={r.field === "source" ? "text" : "number"}
											min={0}
											max={
												r.field === "qualified_count"
													? 1000000
													: r.field === "source"
														? undefined
														: 100
											}
											value={String(r.value)}
											onChange={(e) =>
												change({
													...r,
													value:
														r.field === "source"
															? e.target.value
															: Number(e.target.value),
												})
											}
										/>
									)}
								</label>
								{r.field === "qualified_count" && (
									<label>
										Minimum score
										<input
											type="number"
											required
											min={0}
											max={100}
											value={r.threshold ?? 70}
											onChange={(e) =>
												change({ ...r, threshold: Number(e.target.value) })
											}
										/>
									</label>
								)}
								<Button
									type="button"
									size="icon"
									variant="ghost"
									aria-label="Remove comparison"
									disabled={step.if.comparisons.length === 1}
									onClick={() =>
										update(index, {
											...step,
											if: {
												...step.if,
												comparisons: step.if.comparisons.filter(
													(_, i) => i !== ri,
												),
											},
										})
									}
								>
									<RiDeleteBinLine size={16} />
								</Button>
							</div>
						);
					})}
					<Button
						type="button"
						size="sm"
						variant="outline"
						disabled={step.if.comparisons.length >= 20}
						onClick={() =>
							update(index, {
								...step,
								if: {
									...step.if,
									comparisons: [...step.if.comparisons, rule()],
								},
							})
						}
					>
						Add comparison
					</Button>
				</>
			) : (
				<div className="workflow-action-fields">
					{step.action === "send_email" && (
						<>
							<label>
								Subject
								<input
									required
									maxLength={200}
									value={step.subject ?? ""}
									onChange={(e) =>
										update(index, { ...step, subject: e.target.value })
									}
								/>
							</label>
							<label>
								Email body
								<textarea
									required
									rows={5}
									maxLength={5000}
									value={step.body ?? ""}
									onChange={(e) =>
										update(index, { ...step, body: e.target.value })
									}
								/>
							</label>
							<p className="muted">
								Available placeholders:{" "}
								{"{first_name}, {last_name}, {job_title}, {meeting_link}"}
							</p>
							<label>
								Meeting link
								<input
									type="url"
									placeholder="https://cal.example.com/your-team"
									maxLength={2000}
									value={step.meeting_link ?? ""}
									onChange={(e) =>
										update(index, { ...step, meeting_link: e.target.value })
									}
								/>
							</label>
							<label>
								Sending mode
								<select
									value={step.mode ?? "draft"}
									onChange={(e) =>
										update(index, {
											...step,
											mode: e.target.value as "draft" | "auto",
										})
									}
								>
									<option value="draft">Draft for HR approval</option>
									<option value="auto">Send automatically</option>
								</select>
							</label>
							{step.mode === "auto" && (
								<p className="workflow-warning">
									This step sends without HR approval. Opt-outs and Pause
									sending still hold the email.
								</p>
							)}
						</>
					)}
					{step.action === "flag_for_review" && (
						<label>
							Reason
							<textarea
								required
								maxLength={1000}
								aria-label="Reason"
								rows={2}
								value={step.reason ?? ""}
								onChange={(e) =>
									update(index, { ...step, reason: e.target.value })
								}
							/>
						</label>
					)}
					{step.action === "close_posting" && (
						<p>
							Close the application's posting to new candidates. Existing
							applications continue processing.
						</p>
					)}
					{step.action === "call_webhook" && (
						<>
							<label>
								Webhook URL
								<input
									type="url"
									required
									maxLength={2000}
									placeholder="http://localhost:5678/webhook/recruitment"
									value={step.url ?? ""}
									onChange={(e) =>
										update(index, { ...step, url: e.target.value })
									}
								/>
							</label>
							<label>
								Shared secret (optional)
								<input
									type="password"
									autoComplete="new-password"
									maxLength={1000}
									value={step.secret ?? ""}
									onChange={(e) =>
										update(index, { ...step, secret: e.target.value })
									}
								/>
							</label>
							<p className="muted">
								Sends applicant contact details and scores once. A failed
								request is logged without retrying.
							</p>
						</>
					)}
				</div>
			)}
		</div>
	);
}
