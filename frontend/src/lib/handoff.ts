import type { createPlan } from "./api";
export const handoff: {pending?: Awaited<ReturnType<typeof createPlan>>} = {};
