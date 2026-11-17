/*
 * Query keys for the user's setup data. All start with "onboarding", so a
 * step that invalidates ["onboarding"] refreshes the wizard, the sidebar,
 * the header and the home page at once.
 */
export const SETUP_KEY = ["onboarding", "setup"];
export const PROFILE_KEY = ["onboarding", "profile"];
export const SUMMARY_KEY = ["onboarding", "financial-summary"];
export const FINANCES_KEY = ["onboarding", "finances"];
export const BUDGET_KEY = ["onboarding", "budget"];
