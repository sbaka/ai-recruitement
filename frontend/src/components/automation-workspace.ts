import { createContext } from "react";
import type { Job, Applicant } from "./workflow-types";
export const AutomationWorkspace = createContext<{
	jobs: Job[];
	applicants: Applicant[];
	offline: boolean;
}>({ jobs: [], applicants: [], offline: false });
