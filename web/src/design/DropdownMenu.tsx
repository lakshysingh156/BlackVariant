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
  /** Expose selectable items as a radio group with aria-checked semantics. */
  selectionMode?: "radio";
}

export function DropdownMenu({
  trigger,
  items,
  label,
  align = "start",
  selectedId,
  selectionMode,
}: DropdownMenuProps) {
  const radio = selectionMode === "radio";
  const renderedItems = items.map((item, index) => {
    if (item === "separator") {
      return (
        <RadixDropdown.Separator key={`separator-${String(index)}`} className={styles.separator} />
      );
    }
    const selected = selectedId === item.id;
    const itemClassName = cx(styles.item, item.danger && styles.itemDanger);
    const content = (
      <>
        <span className={styles.check} aria-hidden="true">
          {selected ? <CheckIcon width={14} height={14} /> : null}
        </span>
        <span className={styles.itemLabel}>{item.label}</span>
        {item.shortcut ? <span className={styles.shortcut}>{item.shortcut}</span> : null}
      </>
    );
    if (radio && !item.danger) {
      return (
        <RadixDropdown.RadioItem
          key={item.id}
          value={item.id}
          disabled={item.disabled}
          className={itemClassName}
          onSelect={item.onSelect}
        >
          {content}
        </RadixDropdown.RadioItem>
      );
    }
    return (
      <RadixDropdown.Item
        key={item.id}
        disabled={item.disabled}
        className={itemClassName}
        onSelect={item.onSelect}
      >
        {content}
      </RadixDropdown.Item>
    );
  });
  return (
    <RadixDropdown.Root>
      <RadixDropdown.Trigger asChild>{trigger}</RadixDropdown.Trigger>
      <RadixDropdown.Portal>
        <RadixDropdown.Content align={align} sideOffset={4} className={styles.content}>
          {label ? (
            <RadixDropdown.Label className={styles.label}>{label}</RadixDropdown.Label>
          ) : null}
          {radio ? (
            <RadixDropdown.RadioGroup value={selectedId ?? ""}>
              {renderedItems}
            </RadixDropdown.RadioGroup>
          ) : (
            renderedItems
          )}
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
