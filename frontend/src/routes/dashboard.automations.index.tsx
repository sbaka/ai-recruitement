import { createFileRoute } from "@tanstack/react-router";
import { WorkflowList } from "@/components/automations";
export const Route = createFileRoute("/dashboard/automations/")({
	component: WorkflowList,
});
