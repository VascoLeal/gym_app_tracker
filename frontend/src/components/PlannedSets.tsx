import { plannedSetGroups, type PlannedSet } from "../format";

// A week's sets. When they're all alike they read as one line ("Week 4:
// 2 sets of 26 kg × 8–12 superset"); a mixed week reads as a list, one line
// per group of identical sets, instead of one long run-on line (B7). Spans
// rather than a list element, since this also sits inside a button.
export function PlannedSets({
  sets,
  heading,
  className,
}: {
  sets: PlannedSet[];
  heading?: string;
  className: string;
}) {
  const groups = plannedSetGroups(sets);
  if (groups.length <= 1) {
    return <span className={className}>{[heading, ...groups].filter(Boolean).join(" ")}</span>;
  }
  return (
    <span className={className}>
      {heading && <span className="planned-sets-line">{heading}</span>}
      {groups.map((group, index) => (
        <span key={index} className="planned-sets-line">
          {group}
        </span>
      ))}
    </span>
  );
}
