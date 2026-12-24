import * as RadixDialog from "@radix-ui/react-dialog";
import type { ReactNode } from "react";

import { cx } from "../lib/cx";
import { CloseIcon } from "./icons";
import styles from "./Dialog.module.css";

export interface DialogProps {
  trigger?: ReactNode;
  title: string;
  description?: string;
  children?: ReactNode;
  footer?: ReactNode;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  hideHeader?: boolean;
  className?: string;
}

export function Dialog({
  trigger,
  title,
  description,
  children,
  footer,
  open,
  onOpenChange,
  hideHeader = false,
  className,
}: DialogProps) {
  return (
    <RadixDialog.Root open={open} onOpenChange={onOpenChange}>
      {trigger ? <RadixDialog.Trigger asChild>{trigger}</RadixDialog.Trigger> : null}
      <RadixDialog.Portal>
        <RadixDialog.Overlay className={styles.overlay} />
        <RadixDialog.Content className={cx(styles.content, className)}>
          {hideHeader ? (
            <div className="bv-visually-hidden">
              <RadixDialog.Title>{title}</RadixDialog.Title>
              {description ? (
                <RadixDialog.Description>{description}</RadixDialog.Description>
              ) : null}
            </div>
          ) : (
            <div className={styles.header}>
              <div>
                <RadixDialog.Title className={styles.title}>{title}</RadixDialog.Title>
                {description ? (
                  <RadixDialog.Description className={styles.description}>
                    {description}
                  </RadixDialog.Description>
                ) : null}
              </div>
              <RadixDialog.Close className={styles.close} aria-label="Close dialog">
                <CloseIcon />
              </RadixDialog.Close>
            </div>
          )}
          {children ? hideHeader ? children : <div className={styles.body}>{children}</div> : null}
          {footer ? <div className={styles.footer}>{footer}</div> : null}
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}
