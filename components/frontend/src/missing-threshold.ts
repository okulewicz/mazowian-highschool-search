import { NO_THRESHOLD_TEXT, REPORT_LINK_TEXT, REPORT_PROMPT, REPORT_URL } from "./school-classes";

/** The "no official threshold" notice with a link (new tab) to the issue where known sources can be reported. */
export function missingThresholdNotice(tag: string, className?: string): HTMLElement {
  const element = document.createElement(tag);
  if (className) element.className = className;
  const link = document.createElement("a");
  link.href = REPORT_URL;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.textContent = REPORT_LINK_TEXT;
  element.append(`${NO_THRESHOLD_TEXT} ${REPORT_PROMPT} `, link);
  return element;
}
