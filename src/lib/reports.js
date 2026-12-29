import { useCallback } from "react";
import { progressApi } from "../api/endpoints";
import { schoolYear, toDay } from "./domain";
import { useResource } from "./hooks";

/** The year's report of every child, by id. A report that can't be loaded is left out. */
export function useReports(students) {
  const ids = students.map((s) => s.id).join(",");
  const load = useCallback(async () => {
    const today = toDay(new Date());
    const list = ids ? ids.split(",") : [];
    const reports = await Promise.all(list.map((id) => progressApi.report(id, schoolYear(today).from, today).catch(() => null)));
    return Object.fromEntries(list.map((id, i) => [id, reports[i]]).filter(([, r]) => r));
  }, [ids]);
  return useResource(load, { interval: 60000 });
}
