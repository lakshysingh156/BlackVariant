import * as RadixTabs from "@radix-ui/react-tabs";
import type { ComponentPropsWithoutRef, ElementRef, ReactNode } from "react";
import { forwardRef } from "react";

import { cx } from "../lib/cx";
import styles from "./Tabs.module.css";

export const Tabs = RadixTabs.Root;

export const TabsList = forwardRef<
  ElementRef<typeof RadixTabs.List>,
  ComponentPropsWithoutRef<typeof RadixTabs.List>
>(function TabsList({ className, ...rest }, ref) {
  return <RadixTabs.List ref={ref} className={cx(styles.list, className)} {...rest} />;
});

export interface TabsTriggerProps extends ComponentPropsWithoutRef<typeof RadixTabs.Trigger> {
  size?: "sm" | "md";
}

export const TabsTrigger = forwardRef<ElementRef<typeof RadixTabs.Trigger>, TabsTriggerProps>(
  function TabsTrigger({ size = "sm", className, ...rest }, ref) {
    return (
      <RadixTabs.Trigger
        ref={ref}
        className={cx(styles.trigger, size === "md" && styles.md, className)}
        {...rest}
      />
    );
  },
);

export interface TabsContentProps extends ComponentPropsWithoutRef<typeof RadixTabs.Content> {
  children?: ReactNode;
}

export const TabsContent = forwardRef<ElementRef<typeof RadixTabs.Content>, TabsContentProps>(
  function TabsContent({ className, ...rest }, ref) {
    return <RadixTabs.Content ref={ref} className={cx(styles.content, className)} {...rest} />;
  },
);
