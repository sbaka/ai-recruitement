import { Toast } from "@base-ui/react/toast";
import {
	RiCheckboxCircleFill,
	RiCloseLine,
	RiErrorWarningFill,
} from "@remixicon/react";

/**
 * One manager for the whole app so event handlers and polling callbacks can
 * raise toasts without being inside a hook.
 *
 * Errors never time out: they stay until the person dismisses them.
 * Confirmations clear themselves after a few seconds.
 */
export const toastManager = Toast.createToastManager();

const SUCCESS_MS = 6000;

export const notify = {
	/** Persistent. Pass a stable `id` to update one toast instead of stacking duplicates. */
	error(
		description: string,
		options?: {
			id?: string;
			title?: string;
			action?: { label: string; onClick: () => void };
		},
	) {
		return toastManager.add({
			id: options?.id,
			type: "error",
			title: options?.title ?? "Something went wrong",
			description,
			timeout: 0,
			priority: "high",
			actionProps: options?.action && {
				children: options.action.label,
				onClick: options.action.onClick,
			},
		});
	},
	success(description: string, options?: { id?: string; title?: string }) {
		return toastManager.add({
			id: options?.id,
			type: "success",
			title: options?.title,
			description,
			timeout: SUCCESS_MS,
		});
	},
	dismiss(id?: string) {
		toastManager.close(id);
	},
};

function ToastList() {
	const { toasts } = Toast.useToastManager();
	return toasts.map((toast) => (
		<Toast.Root
			key={toast.id}
			toast={toast}
			className="toast"
			data-type={toast.type}
		>
			<Toast.Content className="toast-content">
				<span className="toast-icon" aria-hidden="true">
					{toast.type === "error" ? (
						<RiErrorWarningFill size={18} />
					) : (
						<RiCheckboxCircleFill size={18} />
					)}
				</span>
				<div className="toast-text">
					<Toast.Title className="toast-title" />
					<Toast.Description className="toast-description" />
					{toast.actionProps && <Toast.Action className="toast-action" />}
				</div>
				<Toast.Close
					className="toast-close"
					aria-label={
						toast.type === "error" ? "Dismiss error" : "Dismiss notification"
					}
				>
					<RiCloseLine size={16} aria-hidden="true" />
				</Toast.Close>
			</Toast.Content>
		</Toast.Root>
	));
}

export function Toaster({ children }: { children: React.ReactNode }) {
	return (
		<Toast.Provider toastManager={toastManager} limit={5}>
			{children}
			<Toast.Portal>
				<Toast.Viewport className="toast-viewport">
					<ToastList />
				</Toast.Viewport>
			</Toast.Portal>
		</Toast.Provider>
	);
}
