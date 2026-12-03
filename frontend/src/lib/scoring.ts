export type ApplicationScoring = {
	score: number | null;
	cv_score: number | null;
	message_score: number | null;
	cv_weight: number;
	message_weight: number;
	message_provided: boolean;
	message_flagged: boolean;
};
