import { createFileRoute } from "@tanstack/react-router";
import { WorkflowEditor } from "@/components/automations";
export const Route = createFileRoute("/dashboard/automations/$workflowId")({
	validateSearch: (search: Record<string, unknown>) => ({
		example: search.example === true || search.example === "true",
	}),
	component: WorkflowEditorPage,
});
function WorkflowEditorPage() {
	const { workflowId } = Route.useParams();
	const { example } = Route.useSearch();
	return (
		<WorkflowEditor
			key={workflowId + String(example)}
			workflowId={workflowId}
			example={example}
		/>
	);
}
