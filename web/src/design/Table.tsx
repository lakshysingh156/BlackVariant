import type { HTMLAttributes, ReactNode, TdHTMLAttributes, ThHTMLAttributes } from "react";

import { cx } from "../lib/cx";
import styles from "./Table.module.css";

type Align = "left" | "right" | "center";

function alignClass(align?: Align): string | undefined {
  if (align === "right") return styles.alignRight;
  if (align === "center") return styles.alignCenter;
  return undefined;
}

export interface TableProps extends HTMLAttributes<HTMLTableElement> {
  label: string;
  interactive?: boolean;
  children: ReactNode;
}

export function Table({ label, interactive = false, className, children, ...rest }: TableProps) {
  return (
    <div
      className={styles.wrap}
      role="region"
      aria-label={`${label} table, scroll horizontally if needed`}
      tabIndex={0}
    >
      <table
        aria-label={label}
        className={cx(styles.table, interactive && styles.interactive, className)}
        {...rest}
      >
        {children}
      </table>
    </div>
  );
}

export function THead({ children, ...rest }: HTMLAttributes<HTMLTableSectionElement>) {
  return <thead {...rest}>{children}</thead>;
}

export function TBody({ children, ...rest }: HTMLAttributes<HTMLTableSectionElement>) {
  return <tbody {...rest}>{children}</tbody>;
}

export function Tr({ children, ...rest }: HTMLAttributes<HTMLTableRowElement>) {
  return <tr {...rest}>{children}</tr>;
}

export interface ThProps extends ThHTMLAttributes<HTMLTableCellElement> {
  align?: Align;
}

export function Th({ align, className, children, ...rest }: ThProps) {
  return (
    <th scope="col" className={cx(alignClass(align), className)} {...rest}>
      {children}
    </th>
  );
}

export interface TdProps extends TdHTMLAttributes<HTMLTableCellElement> {
  align?: Align;
  mono?: boolean;
  numeric?: boolean;
}

export function Td({
  align,
  mono = false,
  numeric = false,
  className,
  children,
  ...rest
}: TdProps) {
  return (
    <td
      className={cx(alignClass(align), mono && styles.mono, numeric && styles.numeric, className)}
      {...rest}
    >
      {children}
    </td>
  );
}
