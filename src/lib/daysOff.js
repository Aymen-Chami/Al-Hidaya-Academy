import { calendarApi } from "../api/endpoints";
import { useResource } from "./hooks";

/** The "No class" date from the school calendar that covers this day, if there is one. */
export function useDayOff(day) {
  const cal = useResource(calendarApi.get, { interval: 300000 });
  return cal.data?.events.find((e) => e.kind === "no_class" && e.first_day <= day && e.last_day >= day);
}
