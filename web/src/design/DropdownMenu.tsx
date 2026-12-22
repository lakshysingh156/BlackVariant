import * as RadixDropdown from "@radix-ui/react-dropdown-menu";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { forwardRef } from "react";

import { cx } from "../lib/cx";
import styles from "./DropdownMenu.module.css";
import { CheckIcon, ChevronDownIcon } from "./icons";

export interface DropdownItem {
  id: string;
  label: string;
  onSelect?: () => void;
  danger?: boolean;
  disabled?: boolean;
  shortcut?: string;
}

export interface DropdownMenuProps {
  trigger: ReactNode;
  items: readonly (DropdownItem | "separator")[];
  label?: string;
  align?: "start" | "center" | "end";
  selectedId?: string;
}

export function DropdownMenu({
  trigger,
  items,
  label,
  align = "start",
  selectedId,
}: DropdownMenuProps) {
  return (
    <RadixDropdown.Root>
      <RadixDropdown.Trigger asChild>{trigger}</RadixDropdown.Trigger>
      <RadixDropdown.Portal>
        <RadixDropdown.Content align={align} sideOffset={4} className={styles.content}>
          {label ? (
            <RadixDropdown.Label className={styles.label}>{label}</RadixDropdown.Label>
          ) : null}
          {items.map((item, index) => {
            if (item === "separator") {
              return (
                <RadixDropdown.Separator
                  key={`separator-${String(index)}`}
                  className={styles.separator}
                />
              );
            }
            const selected = selectedId === item.id;
            return (
              <RadixDropdown.Item
                key={item.id}
                disabled={item.disabled}
                className={cx(styles.item, item.danger && styles.itemDanger)}
                onSelect={item.onSelect}
              >
                <span className={styles.check} aria-hidden="true">
                  {selected ? <CheckIcon width={14} height={14} /> : null}
                </span>
                <span className={styles.itemLabel}>{item.label}</span>
                {item.shortcut ? <span className={styles.shortcut}>{item.shortcut}</span> : null}
              </RadixDropdown.Item>
            );
          })}
        </RadixDropdown.Content>
      </RadixDropdown.Portal>
    </RadixDropdown.Root>
  );
}

export type DropdownTriggerProps = ButtonHTMLAttributes<HTMLButtonElement>;

export const DropdownTrigger = forwardRef<HTMLButtonElement, DropdownTriggerProps>(
  function DropdownTrigger({ className, children, type = "button", ...rest }, ref) {
    return (
      <button ref={ref} type={type} className={cx(styles.trigger, className)} {...rest}>
        <span>{children}</span>
        <ChevronDownIcon className={styles.triggerChevron} />
      </button>
    );
  },
);
