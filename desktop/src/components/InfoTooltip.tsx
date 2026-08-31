import * as Tooltip from "@radix-ui/react-tooltip";
import type { ReactNode } from "react";

export function InfoTooltip({ children, content }: { children: ReactNode; content: ReactNode }) {
  return (
    <Tooltip.Provider delayDuration={0}>
      <Tooltip.Root delayDuration={0} disableHoverableContent={false}>
        <Tooltip.Trigger asChild>{children}</Tooltip.Trigger>
        <Tooltip.Portal>
          <Tooltip.Content className="info-tooltip" sideOffset={8}>
            {content}
            <Tooltip.Arrow />
          </Tooltip.Content>
        </Tooltip.Portal>
      </Tooltip.Root>
    </Tooltip.Provider>
  );
}
