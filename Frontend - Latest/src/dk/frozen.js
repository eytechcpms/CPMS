/** Every page opens its month filter on this month (frozen) when the user lands; they can change it. '' turns it off. */
export const FROZEN_MONTH = '2026-11';
export const FROZEN_MONTH_END = '2026-11-30';
/** The option to start on: the frozen month when the list has it, else the first (newest). */
export const startMonth = (months) => (months.find((m) => m.id === FROZEN_MONTH) || months[0]).id;
