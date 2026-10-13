import type { ItemStatus } from "@/lib/intake/progress";
import styles from "./documents.module.css";

const LABEL: Record<ItemStatus, string> = {
  missing: "TO DO",
  "in-progress": "IN PROGRESS",
  review: "CHECK FIGURES",
  done: "DONE",
};

export default function StatusStamp({ status }: { status: ItemStatus }) {
  return <span className={`${styles.status} ${styles[`status-${status}`]}`}>{LABEL[status]}</span>;
}
