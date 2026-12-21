/**
 * Display names of designation codes. The stored code stays as it is (EH is still EH in the database, in the API and
 * in every check), only what the user reads changes: EH is shown as SH (State Head).
 */
const SHOWN_CODE = { EH: 'SH' };
const ROLE_NAME = {
  EH: 'State Head', CPM: 'Chief Project Manager', CI: 'Circle Incharge', DI: 'Division Incharge', SDI: 'Sub-Division Incharge',
};

/** The code as the user sees it: 'EH' -> 'SH', any other code unchanged. */
export const desigCode = (code) => (code ? SHOWN_CODE[code] || code : code);

/** The long name of a line role: 'EH' -> 'State Head'; unknown codes come back as they are. */
export const desigName = (code) => ROLE_NAME[code] || code;
