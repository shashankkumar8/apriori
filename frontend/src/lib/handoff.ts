import type { createPlan } from "./api";
export const handoff: {active?: Awaited<ReturnType<typeof createPlan>>; pending?: Awaited<ReturnType<typeof createPlan>>} = {};
