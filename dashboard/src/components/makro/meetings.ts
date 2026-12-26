import type { PolicyRateChange } from "./types";

/** The change that the given MPC meeting produced (effective within a few days after it), if any. */
export function changeFromMeeting(changes: readonly PolicyRateChange[] | undefined, meetingDay: string | undefined): PolicyRateChange | null {
  if (!changes || !meetingDay) return null;
  const start = Date.parse(`${meetingDay}T00:00:00Z`);
  return (
    changes.find((change) => {
      const at = Date.parse(`${change.date}T00:00:00Z`);
      return at >= start && at - start <= 5 * 86_400_000;
    }) ?? null
  );
}

/**
 * Whether the last meeting left the rate alone. The CBRT table lists only changes, effective the
 * business day after the decision, so "no change listed" means a hold only once that day is over.
 */
export function heldAtMeeting(changes: readonly PolicyRateChange[] | undefined, meetingDay: string | undefined, today: string | null): boolean {
  if (!changes || !meetingDay || !today || changeFromMeeting(changes, meetingDay)) return false;
  const effective = new Date(`${meetingDay}T00:00:00Z`);
  do effective.setUTCDate(effective.getUTCDate() + 1);
  while (effective.getUTCDay() === 0 || effective.getUTCDay() === 6);
  return today > effective.toISOString().slice(0, 10);
}
