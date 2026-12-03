/** biome-ignore-all lint/a11y/noNoninteractiveTabindex: The scrollable node canvas must be focusable for keyboard scrolling. */
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
	RiAddLine,
	RiSubtractLine,
	RiFlashlightLine,
	RiGitBranchLine,
	RiMailLine,
	RiFlagLine,
	RiBriefcaseLine,
	RiWebhookLine,
	RiMore2Line,
	RiCheckLine,
	RiSearchLine,
	RiCloseLine,
	RiDeleteBinLine,
	RiArrowUpLine,
	RiArrowDownLine,
} from "@remixicon/react";
import { Button } from "@/components/ui/button";
import {
	Drawer,
	DrawerContent,
	DrawerHeader,
	DrawerTitle,
	DrawerDescription,
	DrawerFooter,
	DrawerClose,
} from "@/components/ui/drawer";
import { WorkflowNodeFields } from "./workflow-node-fields";
import {
	actions,
	fields,
	action,
	condition,
	type Workflow,
	type Step,
	type Action,
	type Job,
} from "./workflow-types";
import "./workflow-builder.css";

type Branch = "then" | "else";
type NodePath = (number | Branch)[];
type Selection =
	| { kind: "add"; list: NodePath; index: number; step: Step | null }
	| { kind: "edit"; path: NodePath; step: Step }
	| { kind: "trigger"; trigger: string; scope: string | null };
const icons = {
	send_email: RiMailLine,
	flag_for_review: RiFlagLine,
	close_posting: RiBriefcaseLine,
	call_webhook: RiWebhookLine,
};
const triggerLabel = (trigger: string) =>
	trigger === "review_completed"
		? "Candidate review completed"
		: "Application received";
function listAt(steps: Step[], path: NodePath): Step[] {
	let list = steps;
	for (let i = 0; i < path.length; i += 2) {
		const parent = list[path[i] as number];
		if (parent.type !== "condition") throw new Error("Invalid branch");
		const branch = path[i + 1] as Branch;
		if (!parent[branch]) parent[branch] = [];
		list = parent[branch] ?? [];
	}
	return list;
}
function countNodes(steps: Step[]): number {
	return steps.reduce(
		(sum, step) =>
			sum +
			1 +
			(step.type === "condition"
				? countNodes(step.then) + countNodes(step.else ?? [])
				: 0),
		0,
	);
}
function summary(step: Step) {
	if (step.type === "condition")
		return step.if.comparisons
			.map((r) => fields[r.field] + " " + r.operator + " " + String(r.value))
			.join(step.if.mode === "all" ? " and " : " or ");
	if (step.action === "send_email") return step.subject || "Set up your email";
	if (step.action === "flag_for_review")
		return step.reason || "Add a review reason";
	if (step.action === "call_webhook") return step.url || "Set a webhook URL";
	return "Stop new applications for this posting";
}

const categories: Record<Action["action"], string> = {
	send_email: "Email",
	flag_for_review: "Application",
	close_posting: "Job posting",
	call_webhook: "Webhook",
};
function numberNodes(
	steps: Step[],
	path: NodePath = [],
	next = { value: 2 },
	numbers: Record<string, number> = {},
) {
	steps.forEach((step, index) => {
		const location = [...path, index];
		numbers[location.join("/")] = next.value++;
		if (step.type === "condition") {
			numberNodes(step.then, [...location, "then"], next, numbers);
			numberNodes(step.else ?? [], [...location, "else"], next, numbers);
		}
	});
	return numbers;
}
function isConfigured(step: Step) {
	return step.type === "condition"
		? step.if.comparisons.length > 0
		: step.action === "send_email"
			? !!step.subject?.trim() && !!step.body?.trim()
			: step.action === "call_webhook"
				? !!step.url?.trim()
				: step.action === "flag_for_review"
					? !!step.reason?.trim()
					: true;
}

function NodeSequence({
	steps,
	path = [],
	onSelect,
	onAdd,
	disabled,
	numbers,
	selected,
}: {
	steps: Step[];
	path?: NodePath;
	numbers: Record<string, number>;
	selected: string;
	onSelect: (step: Step, path: NodePath) => void;
	onAdd: (path: NodePath, index: number) => void;
	disabled: boolean;
}) {
	const add = (index: number) => (
		<div className="flow-add-slot">
			<span className="flow-wire" aria-hidden="true" />
			<button
				type="button"
				className="flow-add-node"
				disabled={disabled}
				aria-label="Add node"
				onClick={() => onAdd(path, index)}
			>
				<RiAddLine size={15} />
				<span className="sr-only">Add node</span>
			</button>
			<span className="flow-wire" aria-hidden="true" />
		</div>
	);
	return (
		<div className="flow-sequence">
			{steps.map((step, index) => {
				const nodePath = [...path, index];
				const Icon =
					step.type === "condition" ? RiGitBranchLine : icons[step.action];
				return (
					<div className="flow-segment" key={nodePath.join("/")}>
						{add(index)}
						<button
							type="button"
							className={
								"flow-node " +
								(selected === nodePath.join("/") ? "flow-node-selected " : "") +
								(step.type === "condition"
									? "flow-condition"
									: "flow-action-" + step.action)
							}
							disabled={disabled}
							onClick={() => onSelect(step, nodePath)}
							aria-label={
								"Configure " +
								(step.type === "condition" ? "condition" : actions[step.action])
							}
						>
							<span className="flow-node-top">
								<span className="flow-node-app">
									<Icon size={15} />
									{step.type === "condition"
										? "Conditions"
										: categories[step.action]}
								</span>
								<span
									className={
										"flow-node-state " +
										(isConfigured(step) ? "configured" : "")
									}
								>
									{isConfigured(step) ? (
										<RiCheckLine size={13} />
									) : (
										<span className="flow-setup-dot" />
									)}
									<span className="sr-only">
										{isConfigured(step) ? "Configured" : "Needs configuration"}
									</span>
								</span>
								<RiMore2Line size={17} className="flow-node-menu" />
							</span>
							<span className="flow-node-copy">
								<strong>
									{numbers[nodePath.join("/")]}.{" "}
									{step.type === "condition"
										? "Check conditions"
										: actions[step.action]}
								</strong>
								<span>{summary(step)}</span>
								{step.type === "action" && step.action === "send_email" && (
									<small>
										{step.mode === "auto"
											? "Sends automatically"
											: "Draft for HR approval"}
									</small>
								)}
							</span>
						</button>
						{step.type === "condition" && (
							<div className="flow-fork">
								<div className="flow-fork-arms" aria-hidden="true" />
								{(["then", "else"] as const).map((branch) => (
									<div className="flow-lane" key={branch}>
										<span className={"flow-branch-label flow-branch-" + branch}>
											{branch === "then"
												? "Then · matches"
												: "Else · does not match"}
										</span>
										<NodeSequence
											steps={step[branch] ?? []}
											numbers={numbers}
											selected={selected}
											path={[...nodePath, branch]}
											onSelect={onSelect}
											onAdd={onAdd}
											disabled={disabled}
										/>
									</div>
								))}
								<div className="flow-merge-arms" aria-hidden="true" />
							</div>
						)}
					</div>
				);
			})}
			{add(steps.length)}
		</div>
	);
}

export function WorkflowBuilder({
	workflow,
	jobs,
	onChange,
	disabled,
}: {
	workflow: Workflow;
	jobs: Job[];
	onChange: (workflow: Workflow) => void;
	disabled: boolean;
}) {
	const [selection, setSelection] = useState<Selection | null>(null);
	const [zoom, setZoom] = useState(1);
	const [isDesktop, setIsDesktop] = useState(
		() => window.matchMedia("(min-width: 900px)").matches,
	);
	const [nodeSearch, setNodeSearch] = useState("");
	useEffect(() => {
		const media = window.matchMedia("(min-width: 900px)");
		const update = () => setIsDesktop(media.matches);
		media.addEventListener("change", update);
		return () => media.removeEventListener("change", update);
	}, []);
	const matchingActions = Object.entries(actions).filter(([, label]) =>
		label.toLowerCase().includes(nodeSearch.trim().toLowerCase()),
	);
	const showCondition =
		"condition check conditions split then else branches".includes(
			nodeSearch.trim().toLowerCase(),
		);
	const numbers = numberNodes(workflow.definition.steps);
	const selectedPath =
		selection?.kind === "edit" ? selection.path.join("/") : "";
	const step =
		selection && selection.kind !== "trigger" ? selection.step : null;
	const nodeCount = countNodes(workflow.definition.steps);
	const viewportRef = useRef<HTMLElement>(null);
	// biome-ignore lint/correctness/useExhaustiveDependencies: Recenter after node geometry or zoom changes, as well as viewport resizing.
	useLayoutEffect(() => {
		const viewport = viewportRef.current;
		if (!viewport) return;
		const center = () => {
			const active = viewport.querySelector<HTMLElement>(".flow-node-selected");
			if (active) {
				const nodeBounds = active.getBoundingClientRect();
				const viewBounds = viewport.getBoundingClientRect();
				viewport.scrollLeft +=
					nodeBounds.left +
					nodeBounds.width / 2 -
					viewBounds.left -
					viewport.clientWidth / 2;
				return;
			}
			viewport.scrollLeft = Math.max(
				0,
				(viewport.scrollWidth - viewport.clientWidth) / 2,
			);
		};
		center();
		const observer = new ResizeObserver(center);
		observer.observe(viewport);
		return () => observer.disconnect();
	}, [nodeCount, zoom]);
	const apply = () => {
		if (!selection) return;
		if (selection.kind === "trigger")
			onChange({
				...workflow,
				trigger: selection.trigger,
				job_posting_id: selection.scope,
			});
		else if (selection.step) {
			const next = structuredClone(workflow.definition.steps);
			if (selection.kind === "add")
				listAt(next, selection.list).splice(selection.index, 0, selection.step);
			else
				listAt(next, selection.path.slice(0, -1)).splice(
					selection.path.at(-1) as number,
					1,
					selection.step,
				);
			onChange({ ...workflow, definition: { steps: next } });
		}
		setSelection(null);
	};
	const remove = () => {
		if (selection?.kind !== "edit") return;
		const next = structuredClone(workflow.definition.steps);
		listAt(next, selection.path.slice(0, -1)).splice(
			selection.path.at(-1) as number,
			1,
		);
		onChange({ ...workflow, definition: { steps: next } });
		setSelection(null);
	};
	const move = (offset: number) => {
		if (selection?.kind !== "edit") return;
		const next = structuredClone(workflow.definition.steps);
		const list = listAt(next, selection.path.slice(0, -1));
		const index = selection.path.at(-1) as number;
		[list[index], list[index + offset]] = [list[index + offset], list[index]];
		onChange({ ...workflow, definition: { steps: next } });
		setSelection(null);
	};
	const choose = (kind: "condition" | Action["action"]) => {
		if (selection?.kind === "add")
			setSelection({
				...selection,
				step: kind === "condition" ? condition() : action(kind),
			});
	};
	const selectedIndex =
		selection?.kind === "edit" ? (selection.path.at(-1) as number) : 0;
	const selectedLength =
		selection?.kind === "edit"
			? listAt(
					structuredClone(workflow.definition.steps),
					selection.path.slice(0, -1),
				).length
			: 0;
	return (
		<>
			<section
				className={
					"workflow-canvas" + (selection && isDesktop ? " has-node-drawer" : "")
				}
				aria-label="Workflow node panel"
			>
				<div className="flow-panel-toolbar">
					<div>
						<strong>Workflow builder</strong>
						<span>
							{nodeCount} {nodeCount === 1 ? "node" : "nodes"} · Select a node
							to configure
						</span>
					</div>
					<div className="flow-zoom">
						<Button
							type="button"
							size="icon-sm"
							variant="ghost"
							aria-label="Zoom out"
							disabled={zoom <= 0.5}
							onClick={() => setZoom((v) => Math.max(0.5, v - 0.1))}
						>
							<RiSubtractLine />
						</Button>
						<button
							type="button"
							onClick={() => setZoom(1)}
							aria-label="Reset zoom"
						>
							{Math.round(zoom * 100)}%
						</button>
						<Button
							type="button"
							size="icon-sm"
							variant="ghost"
							aria-label="Zoom in"
							disabled={zoom >= 1.3}
							onClick={() => setZoom((v) => Math.min(1.3, v + 0.1))}
						>
							<RiAddLine />
						</Button>
					</div>
				</div>
				<section
					ref={viewportRef}
					className="flow-viewport"
					tabIndex={0}
					aria-label="Scrollable workflow canvas"
				>
					<div className="flow-world" style={{ zoom }}>
						<span className="flow-start">
							<span />
							Starting point
						</span>
						<span className="flow-wire flow-start-wire" aria-hidden="true" />
						<button
							type="button"
							className={
								"flow-node flow-trigger" +
								(selection?.kind === "trigger" ? " flow-node-selected" : "")
							}
							disabled={disabled}
							onClick={() =>
								setSelection({
									kind: "trigger",
									trigger: workflow.trigger,
									scope: workflow.job_posting_id,
								})
							}
							aria-label="Configure starting point"
						>
							<span className="flow-node-top">
								<span className="flow-node-app">
									<RiFlashlightLine size={15} />
									Recruitment app
								</span>
								<span className="flow-node-state configured">
									<RiCheckLine size={13} />
									<span className="sr-only">Configured</span>
								</span>
								<RiMore2Line size={17} className="flow-node-menu" />
							</span>
							<span className="flow-node-copy">
								<strong>1. {triggerLabel(workflow.trigger)}</strong>
								<span>
									{jobs.find((j) => j.id === workflow.job_posting_id)?.title ??
										"All job postings"}
								</span>
								<small>Trigger</small>
							</span>
						</button>
						<NodeSequence
							steps={workflow.definition.steps}
							numbers={numbers}
							selected={selectedPath}
							disabled={disabled}
							onSelect={(step, path) =>
								setSelection({
									kind: "edit",
									path,
									step: structuredClone(step),
								})
							}
							onAdd={(list, index) => {
								setNodeSearch("");
								setSelection({ kind: "add", list, index, step: null });
							}}
						/>
						<span className="flow-end">End of workflow</span>
					</div>
				</section>
				<div className="flow-panel-footer">
					<span>Follow the connectors from the starting point.</span>
					<span>
						{workflow.trigger === "application_received"
							? "Scores are unavailable at intake"
							: "Runs after a completed review"}
					</span>
				</div>
			</section>
			<Drawer
				modal={!isDesktop}
				open={selection !== null}
				onOpenChange={(open, details) => {
					if (
						isDesktop &&
						!open &&
						(details.reason === "outside-press" ||
							details.reason === "focus-out")
					) {
						details.cancel();
						return;
					}
					if (!open) setSelection(null);
				}}
				swipeDirection="right"
			>
				<DrawerContent className="workflow-node-drawer">
					<DrawerHeader className="workflow-drawer-header">
						<div>
							<DrawerTitle>
								{selection?.kind === "trigger"
									? "Starting point"
									: selection?.kind === "add" && !step
										? "Add a node"
										: step?.type === "condition"
											? "Check conditions"
											: step?.type === "action"
												? actions[step.action]
												: "Configure node"}
							</DrawerTitle>
							<DrawerDescription>
								{selection?.kind === "add" && !step
									? "Choose what happens next in this workflow."
									: "Apply changes to the panel, then save your workflow."}
							</DrawerDescription>
						</div>
						<DrawerClose
							render={
								<Button
									type="button"
									variant="ghost"
									size="icon"
									aria-label="Close node configuration"
								/>
							}
						>
							<RiCloseLine />
						</DrawerClose>
					</DrawerHeader>
					<form
						className="workflow-drawer-form"
						onSubmit={(e) => {
							e.preventDefault();
							e.stopPropagation();
							apply();
						}}
					>
						<fieldset className="workflow-drawer-body" disabled={disabled}>
							{selection?.kind === "trigger" ? (
								<>
									<label>
										When this happens
										<select
											value={selection.trigger}
											onChange={(e) =>
												setSelection({ ...selection, trigger: e.target.value })
											}
										>
											<option value="review_completed">
												Candidate review completed
											</option>
											<option value="application_received">
												Application received
											</option>
										</select>
									</label>
									<label>
										For this job posting
										<select
											value={selection.scope ?? ""}
											onChange={(e) =>
												setSelection({
													...selection,
													scope: e.target.value || null,
												})
											}
										>
											<option value="">All job postings</option>
											{jobs.map((j) => (
												<option value={j.id} key={j.id}>
													{j.title}
												</option>
											))}
										</select>
									</label>
									<p className="workflow-drawer-note">
										{selection.trigger === "application_received"
											? "The application is saved before this workflow runs. Scores are not available yet."
											: "The candidate review and combined score must be available. Re-reviewing the same application does not run this workflow again."}
									</p>
								</>
							) : selection?.kind === "add" && !step ? (
								<div className="workflow-node-picker">
									<label className="workflow-picker-search">
										<RiSearchLine size={17} />
										<input
											aria-label="Search nodes"
											placeholder="Search nodes…"
											value={nodeSearch}
											onChange={(e) => setNodeSearch(e.target.value)}
										/>
									</label>
									{showCondition && (
										<>
											<p className="workflow-picker-heading">Logic</p>
											<button
												type="button"
												disabled={
													nodeCount >= 100 || selection.list.length / 2 >= 5
												}
												onClick={() => choose("condition")}
											>
												<RiGitBranchLine />
												<span>
													<strong>Condition</strong>
													<small>Split into Then and Else branches</small>
												</span>
												<RiAddLine size={17} />
											</button>
										</>
									)}
									{matchingActions.length > 0 && (
										<p className="workflow-picker-heading">Actions</p>
									)}
									{!showCondition && !matchingActions.length && (
										<p aria-live="polite">No nodes match your search.</p>
									)}
									{matchingActions.map(([kind, label]) => {
										const Icon = icons[kind as Action["action"]];
										return (
											<button
												key={kind}
												type="button"
												disabled={nodeCount >= 100}
												onClick={() => choose(kind as Action["action"])}
											>
												<Icon />
												<span>
													<strong>{label}</strong>
													<small>
														{kind === "send_email"
															? "Draft an email for HR approval"
															: kind === "flag_for_review"
																? "Mark an application for a closer look"
																: kind === "close_posting"
																	? "Stop accepting new applications"
																	: "Connect to n8n or another service"}
													</small>
												</span>
												<RiAddLine size={17} />
											</button>
										);
									})}
									{nodeCount >= 100 && (
										<p className="workflow-warning">
											This workflow has reached the 100-node limit.
										</p>
									)}
								</div>
							) : (
								step && (
									<>
										<WorkflowNodeFields
											step={step}
											onChange={(next) =>
												setSelection((current) =>
													current && current.kind !== "trigger"
														? { ...current, step: next }
														: current,
												)
											}
										/>
										{selection?.kind === "add" && (
											<Button
												type="button"
												variant="ghost"
												onClick={() =>
													setSelection({ ...selection, step: null })
												}
											>
												Choose a different node
											</Button>
										)}
										{selection?.kind === "edit" && (
											<div className="workflow-node-manage">
												<h4>Node position</h4>
												<div className="workflow-toolbar">
													<Button
														type="button"
														size="sm"
														variant="outline"
														disabled={selectedIndex === 0}
														onClick={() => move(-1)}
													>
														<RiArrowUpLine size={15} />
														Move earlier
													</Button>
													<Button
														type="button"
														size="sm"
														variant="outline"
														disabled={selectedIndex === selectedLength - 1}
														onClick={() => move(1)}
													>
														<RiArrowDownLine size={15} />
														Move later
													</Button>
												</div>
												<Button
													type="button"
													variant="destructive"
													size="sm"
													onClick={remove}
												>
													<RiDeleteBinLine size={15} />
													{step.type === "condition"
														? "Remove node and its branches"
														: "Remove node"}
												</Button>
											</div>
										)}
									</>
								)
							)}
						</fieldset>
						{(step || selection?.kind === "trigger") && (
							<DrawerFooter className="workflow-drawer-footer">
								<DrawerClose
									render={<Button type="button" variant="outline" />}
								>
									Cancel
								</DrawerClose>
								<Button type="submit" disabled={disabled}>
									{selection?.kind === "add" ? "Add node" : "Apply changes"}
								</Button>
							</DrawerFooter>
						)}
					</form>
				</DrawerContent>
			</Drawer>
		</>
	);
}
