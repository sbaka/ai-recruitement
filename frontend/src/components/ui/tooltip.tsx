import { Tooltip as TooltipPrimitive } from "@base-ui/react/tooltip"
import type * as React from "react"

function TooltipProvider({
  delay = 250,
  closeDelay = 80,
  ...props
}: TooltipPrimitive.Provider.Props) {
  return (
    <TooltipPrimitive.Provider
      delay={delay}
      closeDelay={closeDelay}
      {...props}
    />
  )
}

/**
 * Wraps one focusable element. The tooltip repeats or expands what the
 * element already communicates; it opens on hover and keyboard focus.
 */
function Tip({
  content,
  children,
  side = "top",
}: {
  content: React.ReactNode
  children: React.ReactElement<Record<string, unknown>>
  side?: "top" | "bottom" | "left" | "right"
}) {
  return (
    <TooltipPrimitive.Root>
      <TooltipPrimitive.Trigger render={children} />
      <TooltipPrimitive.Portal>
        <TooltipPrimitive.Positioner
          side={side}
          sideOffset={8}
          collisionPadding={12}
          className="tip-positioner"
        >
          <TooltipPrimitive.Popup className="tip-popup">
            {content}
          </TooltipPrimitive.Popup>
        </TooltipPrimitive.Positioner>
      </TooltipPrimitive.Portal>
    </TooltipPrimitive.Root>
  )
}

export { Tip, TooltipProvider }
